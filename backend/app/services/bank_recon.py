"""Bank reconciliation (phase 1): statements, matching with Tally, the review data, the user's decisions, the Excel.

A reconciliation is one bank ledger + one period. Its statements' lines are kept in TallyFlow; Tally's entries for the
ledger are read fresh (they can change in Tally). Matches link lines to entries by MasterID:
  auto      made by the matching rules (rounds 1-3);   suggested  rounds 4-7, the user accepts or changes them;
  accepted  a suggestion the user accepted;              manual     linked by the user.
"Match again" redoes auto / suggested ones and never touches the user's (accepted / manual) or the explained lines.
Nothing here changes Tally.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.models import AppSetting, BankLine, BankMatch, BankRecon, BankStatement, User
from backend.app.services import bank_match as bm
from backend.app.services import bank_reader as br
from backend.app.services import tally_gateway

LOOK_BACK_DAYS = 90      # entries this long before the period are candidates (a cheque given earlier, cleared now)
AFTER_DAYS = 10          # and this long after it: money in the bank on the 31st, entered in Tally on the 2nd
KEEP = ("accepted", "manual")


def _key(s: Any) -> str:
    return " ".join(str(s or "").split()).lower()


def _err(code: int, msg: str) -> HTTPException:
    return HTTPException(code, msg)


# ----------------------------------------------------------------------------- the company's bank accounts

def accounts(db: Session, company: str) -> List[Dict[str, Any]]:
    m = tally_gateway.fetch_masters(company)
    bal = m.get("bank_balances") or {}
    out = []
    for name in m.get("bank_ledgers") or []:
        recs = [r for r in db.query(BankRecon).all() if _key(r.company) == _key(company) and _key(r.bank_ledger) == _key(name)]
        recs.sort(key=lambda r: r.period_to, reverse=True)
        finished = [r for r in recs if r.status == "finished"]
        open_ = [r for r in recs if r.status == "open"]
        out.append({"bank_ledger": name, "balance": bal.get(name),
                    "reconciled_to": finished[0].period_to if finished else None,
                    "open": [{"id": r.id, "period_from": r.period_from, "period_to": r.period_to} for r in open_]})
    return out


def add_account(db: Session, user: User, company: str, name: str, opening: float) -> Dict[str, Any]:
    """A company with no bank ledger yet: create it in Tally (Bank Accounts) with the opening balance. Never touches a ledger that exists."""
    from src.audit_service import log_activity
    from src.tally_service import create_bank_account
    name = " ".join((name or "").split())
    if not name:
        raise _err(422, "Type the bank's name, as you want it in Tally (for example: TMB Bank).")
    m = tally_gateway.fetch_masters(company)
    if _key(name) in {_key(n) for n in (m.get("all_ledgers") or []) + (m.get("bank_ledgers") or [])}:
        raise _err(409, f"A ledger named '{name}' already exists in {company}. Choose it from the list instead.")

    def _call():
        return create_bank_account(company, name, opening, tally_gateway._tally_host(), tally_gateway._tally_port())
    res = tally_gateway.execute_tally_write(_call)
    if not (res.get("success") or (res.get("created") or 0) > 0):
        raise _err(400, f"Tally did not create the bank ledger: {res.get('line_error') or 'no details from Tally'}")
    tally_gateway.forget_company_reads(company)
    try:
        log_activity(username=user.username, role=user.role, action="BANK_LEDGER_CREATED", company=company, target_ref=name,
                     diff_summary=f"Created bank ledger '{name}' with opening balance {_rs(opening)}", status="SUCCESS")
    except Exception:  # noqa: BLE001 - the audit log must not undo a ledger that now exists
        pass
    return {"bank_ledger": name, "opening": round(float(opening or 0), 2)}


def statement_opening(content: bytes, file_name: str) -> Dict[str, Any]:
    """What a statement says before its first line: the balance it starts from (None when the file has no balance column) and its dates.
    Used to suggest the opening balance of a bank ledger that is about to be created. Nothing is saved."""
    r = br.read(content, file_name, None, None)
    return {"opening": r["opening"], "closing": r["closing"], "first_date": r["first_date"], "last_date": r["last_date"],
            "lines": len(r["lines"]), "balance_ok": r["balance_ok"]}


def _mapping_key(company: str, ledger: str) -> str:
    return f"bank_cols|{_key(company)}|{_key(ledger)}"


def saved_mapping(db: Session, company: str, ledger: str) -> Optional[Dict[str, int]]:
    row = db.get(AppSetting, _mapping_key(company, ledger))
    try:
        return json.loads(row.value) if row and row.value else None
    except ValueError:
        return None


def _save_mapping(db: Session, company: str, ledger: str, mapping: Dict[str, int]) -> None:
    k = _mapping_key(company, ledger)
    row = db.get(AppSetting, k)
    if row is None:
        db.add(AppSetting(key=k, value=json.dumps(mapping)))
    else:
        row.value = json.dumps(mapping)


# ----------------------------------------------------------------------------- reconciliations and statements

def open_recon(db: Session, user: User, company: str, ledger: str, period_from: str, period_to: str) -> BankRecon:
    """The open reconciliation of this bank and period (made if there is none)."""
    if not (period_from and period_to and period_from <= period_to):
        raise _err(422, "Choose the period: the From date must be on or before the To date.")
    names = {_key(n): n for n in tally_gateway.fetch_masters(company).get("bank_ledgers") or []}
    if _key(ledger) not in names:
        raise _err(422, f"'{ledger}' is not a bank ledger in {company} in Tally.")
    ledger = names[_key(ledger)]
    for r in db.query(BankRecon).filter(BankRecon.status == "open").all():
        if _key(r.company) == _key(company) and _key(r.bank_ledger) == _key(ledger):
            if (r.period_from, r.period_to) == (period_from, period_to):
                return r
            if r.period_from <= period_to and period_from <= r.period_to:
                raise _err(409, f"{ledger} already has an open reconciliation for {r.period_from} to {r.period_to}. Open that one, "
                                "or delete it first.")
    for r in db.query(BankRecon).filter(BankRecon.status == "finished").all():
        if _key(r.company) == _key(company) and _key(r.bank_ledger) == _key(ledger) and r.period_from <= period_to and period_from <= r.period_to:
            raise _err(409, f"{ledger} is already reconciled for {r.period_from} to {r.period_to}. Choose a period after it "
                            "(an admin can undo the finished month).")
    r = BankRecon(id=uuid.uuid4().hex[:12], company=company, bank_ledger=ledger, period_from=period_from, period_to=period_to,
                  status="open", created_by=user.username, created_at=datetime.now())
    db.add(r)
    db.commit()
    return r


def get(db: Session, user: User, recon_id: str) -> BankRecon:
    from backend.app.deps import verify_company_scope
    r = db.get(BankRecon, recon_id)
    if r is None:
        raise _err(404, "This reconciliation was not found.")
    verify_company_scope(r.company, user)
    return r


def preview(db: Session, company: str, ledger: str, content: bytes, file_name: str, period: Tuple[str, str],
            mapping: Optional[Dict[str, int]] = None) -> Dict[str, Any]:
    """Read a statement without saving it: the columns found (or the saved ones), the first lines, the checks, the repeats."""
    use = mapping or saved_mapping(db, company, ledger)
    try:
        r = br.read(content, file_name, use, period)
    except HTTPException:
        if use and not mapping:                                   # the saved columns do not fit this file: find them again
            r = br.read(content, file_name, None, period)
        else:
            raise
    keys = br.dup_keys(company, ledger, r["lines"])
    known = {k for (k,) in db.query(BankLine.dup_key).filter(BankLine.dup_key.in_(keys)).all()}
    return {"columns": br.to_dict_mapping(r["mapping"], r["headers"]), "mapping": r["mapping"], "headers": r["headers"],
            "header_row": r["header_row"], "lines": r["lines"][:10], "count": len(r["lines"]), "skipped": r["skipped"],
            "repeats": sum(1 for k in keys if k in known), "opening": r["opening"], "closing": r["closing"],
            "balance_ok": r["balance_ok"], "first_date": r["first_date"], "last_date": r["last_date"], "problems": r["problems"],
            "outside": r.get("outside", 0)}


def add_statement(db: Session, user: User, recon: BankRecon, content: bytes, file_name: str,
                  mapping: Optional[Dict[str, int]] = None) -> Dict[str, Any]:
    if recon.status != "open":
        raise _err(409, "This reconciliation is finished. Undo it first to add a statement.")
    use = mapping or saved_mapping(db, recon.company, recon.bank_ledger)
    try:
        r = br.read(content, file_name, use, (recon.period_from, recon.period_to))
    except HTTPException:
        if use and not mapping:
            r = br.read(content, file_name, None, (recon.period_from, recon.period_to))
        else:
            raise
    lines = [x for x in r["lines"] if recon.period_from <= x["date"] <= recon.period_to]
    keys = br.dup_keys(recon.company, recon.bank_ledger, r["lines"])
    key_of = {id(x): k for x, k in zip(r["lines"], keys)}
    known = {k for (k,) in db.query(BankLine.dup_key).filter(BankLine.dup_key.in_(keys)).all()}
    sid = uuid.uuid4().hex[:12]
    new = [x for x in lines if key_of[id(x)] not in known]
    st = BankStatement(id=sid, recon_id=recon.id, file_name=(file_name or "")[:200], uploaded_by=user.username, uploaded_at=datetime.now(),
                       lines=len(new), skipped=r["skipped"], duplicates=len(lines) - len(new), outside=len(r["lines"]) - len(lines),
                       opening=r["opening"], closing=r["closing"], first_date=r["first_date"], last_date=r["last_date"],
                       balance_ok=None if r["balance_ok"] is None else int(bool(r["balance_ok"])), mapping=json.dumps(r["mapping"]))
    db.add(st)
    for x in new:
        db.add(BankLine(recon_id=recon.id, statement_id=sid, company=recon.company, bank_ledger=recon.bank_ledger, dup_key=key_of[id(x)],
                        row_no=x["row"], txn_date=x["date"], value_date=x.get("value_date"), narration=x["narration"][:500],
                        ref=x["ref"][:80], out_amt=x["out"], in_amt=x["in"], balance=x["balance"]))
    if mapping:
        _save_mapping(db, recon.company, recon.bank_ledger, mapping)   # remembered for this bank's next statement
    db.commit()
    _audit(user, "BANK_STATEMENT_UPLOADED", recon, f"Statement '{file_name}' for {recon.bank_ledger} {recon.period_from} to {recon.period_to}: "
           f"{len(new)} lines, {len(lines) - len(new)} already uploaded, {st.outside} outside the period")
    rematch(db, recon)
    return {"statement_id": sid, "lines": len(new), "duplicates": len(lines) - len(new), "outside": st.outside, "problems": r["problems"]}


def delete_statement(db: Session, user: User, recon: BankRecon, statement_id: str) -> None:
    if recon.status != "open":
        raise _err(409, "This reconciliation is finished. Undo it first.")
    st = db.get(BankStatement, statement_id)
    if st is None or st.recon_id != recon.id:
        raise _err(404, "This statement was not found.")
    gone = {i for (i,) in db.query(BankLine.id).filter(BankLine.statement_id == statement_id).all()}
    for mt in db.query(BankMatch).filter(BankMatch.recon_id == recon.id).all():
        if gone & set(json.loads(mt.line_ids)):
            db.delete(mt)
    db.query(BankLine).filter(BankLine.statement_id == statement_id).delete(synchronize_session=False)
    db.delete(st)
    db.commit()
    _audit(user, "BANK_STATEMENT_DELETED", recon, f"Statement '{st.file_name}' removed from {recon.bank_ledger} {recon.period_from} to {recon.period_to}")


# ----------------------------------------------------------------------------- Tally's entries and the matching

def _bank_recons(db: Session, recon: BankRecon, *, include_self: bool = False) -> List[BankRecon]:
    """The other (not undone) reconciliations of the same bank."""
    return [r for r in db.query(BankRecon).filter(BankRecon.status != "undone").all()
            if (include_self or r.id != recon.id) and _key(r.company) == _key(recon.company) and _key(r.bank_ledger) == _key(recon.bank_ledger)]


def start_of(db: Session, recon: BankRecon) -> str:
    """Where this bank's reconciliation began: Tally entries before it are taken as already cleared."""
    return min([r.period_from for r in _bank_recons(db, recon, include_self=True)] + [recon.period_from])


def entries(recon: BankRecon, start: Optional[str] = None) -> List[Dict[str, Any]]:
    """The bank ledger's entries in Tally from LOOK_BACK_DAYS before the period (or from where the bank's reconciliation
    began, if earlier: cheques still not presented) to AFTER_DAYS after its end (for matching only: the books side of
    the BRS stops at the period's end). Read fresh, cached 15 s."""
    frm = (date.fromisoformat(recon.period_from) - timedelta(days=LOOK_BACK_DAYS)).isoformat()
    if start and start < frm:
        frm = start
    to = (date.fromisoformat(recon.period_to) + timedelta(days=AFTER_DAYS)).isoformat()

    def _read():
        from src.tally_service import get_bank_entries
        return get_bank_entries(recon.company, recon.bank_ledger, frm, to, tally_gateway._tally_host(), tally_gateway._tally_port())
    try:
        return list(tally_gateway.execute_cached_read(f"bank_entries|{recon.company}|{recon.bank_ledger}|{frm}|{to}", _read, ttl=15.0))
    except LookupError:
        raise _err(409, f"Company '{recon.company}' is not open in Tally Prime. Open it in Tally and try again.")
    except ConnectionError:
        raise _err(503, "Tally Prime is offline. Open Tally Prime: the bank lines are matched with its entries.")


def _lines(db: Session, recon: BankRecon) -> List[BankLine]:
    return db.query(BankLine).filter(BankLine.recon_id == recon.id).order_by(BankLine.txn_date, BankLine.row_no, BankLine.id).all()


def _line_dict(x: BankLine) -> Dict[str, Any]:
    return {"id": x.id, "date": x.txn_date, "out": x.out_amt, "in": x.in_amt, "ref": x.ref, "narration": x.narration}


def rematch(db: Session, recon: BankRecon, ents: Optional[List[Dict[str, Any]]] = None) -> None:
    """Run the matching rules again for everything the user has not decided."""
    ents = entries(recon, start_of(db, recon)) if ents is None else ents
    kept = [mt for mt in db.query(BankMatch).filter(BankMatch.recon_id == recon.id).all() if mt.state in KEEP]
    db.query(BankMatch).filter(BankMatch.recon_id == recon.id, BankMatch.state.notin_(KEEP)).delete(synchronize_session=False)
    used_l = {i for mt in kept for i in json.loads(mt.line_ids)}
    used_e = {m for mt in kept for m in json.loads(mt.master_ids)}
    used_e |= _used_elsewhere(db, recon)
    free_lines = [_line_dict(x) for x in _lines(db, recon) if x.id not in used_l and not x.explained]
    free_ents = [e for e in ents if e["master_id"] and e["master_id"] not in used_e]
    found = bm.match(free_lines, free_ents)
    for r in found:
        db.add(BankMatch(recon_id=recon.id, line_ids=json.dumps(r["line_ids"]), master_ids=json.dumps(r["master_ids"]), how=r["how"],
                         state=r["state"], others=r.get("others", 0), created_by="TallyFlow", created_at=datetime.now()))
    # a bounced cheque / failed transfer with neither side in Tally: the two bank lines cancel out (suggested)
    taken = {i for r in found for i in r["line_ids"]}
    for orig, rev in bm.pair_reversals([x for x in free_lines if x["id"] not in taken]):
        db.add(BankMatch(recon_id=recon.id, line_ids=json.dumps([orig, rev]), master_ids="[]", how="reversed in the bank",
                         state="suggested", others=0, created_by="TallyFlow", created_at=datetime.now()))
    db.commit()


def _used_elsewhere(db: Session, recon: BankRecon, earlier_only: bool = False) -> set:
    """Entries already matched in another reconciliation of this bank: not offered again. `earlier_only`: only months
    before this one (an entry cleared in a later month was still outstanding at the end of this one)."""
    others = [r.id for r in _bank_recons(db, recon) if not earlier_only or r.period_to < recon.period_from]
    if not others:
        return set()
    return {m for mt in db.query(BankMatch).filter(BankMatch.recon_id.in_(others), BankMatch.state != "suggested").all()
            for m in json.loads(mt.master_ids)}


# ----------------------------------------------------------------------------- the user's decisions

def _check_open(recon: BankRecon) -> None:
    if recon.status != "open":
        raise _err(409, "This reconciliation is finished. Undo it first to change it.")


def accept(db: Session, user: User, recon: BankRecon, match_ids: List[int]) -> int:
    _check_open(recon)
    n = 0
    for mt in db.query(BankMatch).filter(BankMatch.recon_id == recon.id, BankMatch.id.in_(match_ids)).all():
        if mt.state == "suggested":
            mt.state, mt.created_by, n = "accepted", user.username, n + 1
    db.commit()
    if n:
        _audit(user, "BANK_MATCH_ACCEPTED", recon, f"{n} suggested match(es) accepted in {recon.bank_ledger} {recon.period_from} to {recon.period_to}")
    return n


def unlink(db: Session, user: User, recon: BankRecon, match_id: int) -> None:
    _check_open(recon)
    mt = db.get(BankMatch, match_id)
    if mt is None or mt.recon_id != recon.id:
        raise _err(404, "This match was not found.")
    db.delete(mt)
    db.commit()
    _audit(user, "BANK_MATCH_REMOVED", recon, f"Match of bank line(s) {json.loads(mt.line_ids)} with Tally {json.loads(mt.master_ids)} removed")


def link(db: Session, user: User, recon: BankRecon, line_ids: List[int], master_ids: List[str]) -> None:
    """The user's own match: bank line(s) and Tally entry(ies) that are the same money; the amounts must agree exactly."""
    _check_open(recon)
    if not line_ids or not master_ids:
        raise _err(422, "Choose at least one bank line and one Tally entry.")
    lines = [x for x in _lines(db, recon) if x.id in set(line_ids)]
    if len(lines) != len(set(line_ids)):
        raise _err(404, "A bank line was not found.")
    ents = {e["master_id"]: e for e in entries(recon, start_of(db, recon))}
    chosen = [ents.get(m) for m in master_ids]
    if any(e is None for e in chosen):
        raise _err(404, "A Tally entry was not found (deleted or changed in Tally?). Refresh and try again.")
    dirs = {bm.direction(_line_dict(x)) for x in lines} | {e["direction"] for e in chosen}
    if len(dirs) != 1:
        raise _err(422, "Money in and money out cannot be matched together.")
    a_bank = sum(bm.paise(x.out_amt or x.in_amt) for x in lines)
    a_tally = sum(bm.paise(e["amount"]) for e in chosen)
    if a_bank != a_tally:
        raise _err(422, f"The amounts do not agree: bank {_rs(a_bank / 100)}, Tally {_rs(a_tally / 100)}.")
    for mt in db.query(BankMatch).filter(BankMatch.recon_id == recon.id).all():   # whatever these were matched with goes
        if set(json.loads(mt.line_ids)) & set(line_ids) or set(json.loads(mt.master_ids)) & set(master_ids):
            db.delete(mt)
    for x in lines:
        x.explained = None
    db.add(BankMatch(recon_id=recon.id, line_ids=json.dumps(sorted(set(line_ids))), master_ids=json.dumps(list(dict.fromkeys(master_ids))),
                     how="by hand", state="manual", created_by=user.username, created_at=datetime.now()))
    db.commit()
    _audit(user, "BANK_MATCH_ACCEPTED", recon, f"Bank line(s) {sorted(set(line_ids))} linked by hand with Tally "
           + ", ".join(f"{e['type']} {e['number']}" for e in chosen) + f" ({_rs(a_bank / 100)})")


def explain(db: Session, user: User, recon: BankRecon, line_id: int, reason: str) -> None:
    """A bank-only line that will not be posted: the user's reason (it is listed in the BRS). Empty reason = take it back."""
    _check_open(recon)
    x = db.get(BankLine, line_id)
    if x is None or x.recon_id != recon.id:
        raise _err(404, "This bank line was not found.")
    reason = (reason or "").strip()[:300]
    if reason:
        for mt in db.query(BankMatch).filter(BankMatch.recon_id == recon.id).all():
            if line_id in json.loads(mt.line_ids):
                raise _err(409, "This line is matched. Unlink it first.")
    x.explained = reason or None
    db.commit()
    _audit(user, "BANK_LINE_EXPLAINED", recon, f"Bank line {x.txn_date} {_rs((x.out_amt or x.in_amt))}: "
           + (f"explained: {reason}" if reason else "explanation removed"))


# ----------------------------------------------------------------------------- the review data

STALE_DAYS = 90         # a cheque is valid for 3 months: older ones not presented are stale


def _age(e: Dict[str, Any], on: str) -> Dict[str, Any]:
    days = (date.fromisoformat(on) - date.fromisoformat(e["date"])).days
    return {**e, "age_days": days, "stale": days > STALE_DAYS}


def review(db: Session, recon: BankRecon) -> Dict[str, Any]:
    start = start_of(db, recon)
    ents = entries(recon, start)
    by_mid = {e["master_id"]: e for e in ents}
    lines = _lines(db, recon)
    matches = db.query(BankMatch).filter(BankMatch.recon_id == recon.id).all()
    line_match: Dict[int, BankMatch] = {}
    used_e = set()
    for mt in matches:
        for i in json.loads(mt.line_ids):
            line_match[i] = mt
        used_e |= set(json.loads(mt.master_ids))
    elsewhere = _used_elsewhere(db, recon, earlier_only=True)
    rows = []
    for x in lines:
        mt = line_match.get(x.id)
        status = ("matched" if mt.state != "suggested" else "suggested") if mt else ("explained" if x.explained else "bank_only")
        # matched with an entry dated after the period: not in the books on its last day, so in the BRS as bank-only
        late = [by_mid[m] for m in (json.loads(mt.master_ids) if mt and status == "matched" else []) if m in by_mid and by_mid[m]["date"] > recon.period_to]
        rows.append({"late": round(sum(e["amount"] for e in late), 2), "late_date": max((e["date"] for e in late), default=None),"id": x.id, "date": x.txn_date, "narration": x.narration, "ref": x.ref, "out": x.out_amt, "in": x.in_amt,
                     "pay_ref": bm.reference_of(_line_dict(x)), "pay_mode": bm.mode_of(_line_dict(x)),
                     "balance": x.balance, "row": x.row_no, "statement_id": x.statement_id, "status": status, "explained": x.explained,
                     "kind": bm.kind_of_line(_line_dict(x)) if status in ("bank_only", "explained") else None,
                     "match": None if not mt else {"id": mt.id, "how": mt.how, "state": mt.state, "others": mt.others, "line_ids": json.loads(mt.line_ids),
                                                     "entries": [by_mid.get(m) or {"master_id": m, "missing": True} for m in json.loads(mt.master_ids)]}})
    # in the books, not (yet) in the bank: this period's entries and older ones since the reconciliation began
    books_only = [_age(e, recon.period_to) for e in ents if start <= e["date"] <= recon.period_to and e["master_id"] not in used_e
                  and e["master_id"] not in elsewhere]
    _bounces(rows, by_mid)
    missing = [m for mt in matches for m in json.loads(mt.master_ids) if m not in by_mid]   # matched entries deleted / changed in Tally
    sts = db.query(BankStatement).filter(BankStatement.recon_id == recon.id).order_by(BankStatement.last_date).all()
    last = max(sts, key=lambda s: (s.last_date or "", s.uploaded_at)) if sts else None
    try:
        from src.tally_service import ledger_balance_on
        books = ledger_balance_on(recon.company, recon.bank_ledger, recon.period_to, tally_gateway._tally_host(), tally_gateway._tally_port())
    except Exception:  # noqa: BLE001
        books = None
    r2 = lambda v: round(v, 2)  # noqa: E731
    bank_only = [x for x in rows if x["status"] in ("bank_only", "explained")]
    bridge = {
        "books": books,
        "issued_not_presented": r2(sum(e["amount"] for e in books_only if e["direction"] == "out")),
        "deposits_not_credited": r2(sum(e["amount"] for e in books_only if e["direction"] == "in")),
        "bank_only_in": r2(sum(x["in"] for x in bank_only) + sum(x["late"] for x in rows if x["late"] and x["in"])),
        "bank_only_out": r2(sum(x["out"] for x in bank_only) + sum(x["late"] for x in rows if x["late"] and x["out"])),
        "bank_closing": last.closing if last else None,
        "bank_closing_date": last.last_date if last else None,
    }
    if books is not None and bridge["bank_closing"] is not None:
        # Bank = Books + cheques issued not presented - deposits not credited + credited by bank not in books - debited by bank not in books
        expected = books + bridge["issued_not_presented"] - bridge["deposits_not_credited"] + bridge["bank_only_in"] - bridge["bank_only_out"]
        bridge["expected_bank"] = r2(expected)
        bridge["unexplained"] = r2(bridge["bank_closing"] - expected)
    count = lambda st: sum(1 for x in rows if x["status"] == st)  # noqa: E731
    return {
        "id": recon.id, "company": recon.company, "bank_ledger": recon.bank_ledger, "period_from": recon.period_from, "period_to": recon.period_to,
        "status": recon.status, "finished_by": recon.finished_by, "note": recon.note or "",
        "finished_at": recon.finished_at.isoformat(timespec="seconds") if recon.finished_at else None, "started": start,
        "lines": rows, "books_only": books_only, "missing_in_tally": missing,
        "counts": {"lines": len(rows), "matched": count("matched"), "suggested": count("suggested"), "bank_only": count("bank_only"),
                   "explained": count("explained"), "books_only": len(books_only), "entries": len(ents),
                   "stale": sum(1 for e in books_only if e["stale"] and e["direction"] == "out")},
        "statements": [{"id": s.id, "file_name": s.file_name, "lines": s.lines, "duplicates": s.duplicates, "outside": s.outside,
                        "skipped": s.skipped, "first_date": s.first_date, "last_date": s.last_date, "opening": s.opening, "closing": s.closing,
                        "balance_ok": None if s.balance_ok is None else bool(s.balance_ok), "uploaded_by": s.uploaded_by,
                        "uploaded_at": s.uploaded_at.isoformat(timespec="seconds")} for s in sts],
        "bridge": bridge,
    }


def _bounces(rows: List[Dict[str, Any]], by_mid: Dict[str, Dict[str, Any]]) -> None:
    """A bank-only reversal (a bounced cheque, a returned transfer) whose original bank line is matched with a Tally
    entry: the money came back, so the entry needs undoing. `reverses` tells the screen which entry and party."""
    for x in rows:
        if x["status"] != "bank_only" or not bm.is_reversal(x):
            continue
        cs = [o for o in rows if o["status"] == "matched" and o["match"] and o["match"]["entries"]
              and bm.direction(o) != bm.direction(x) and bm.amount(o) == bm.amount(x)
              and 0 <= (date.fromisoformat(x["date"]) - date.fromisoformat(o["date"])).days <= bm.PAIR_DAYS]
        if cs:
            o = max(cs, key=lambda o: o["date"])
            e = o["match"]["entries"][0]
            x["reverses"] = {"line_id": o["id"], "date": o["date"], "master_id": e.get("master_id"), "type": e.get("type"),
                             "number": e.get("number"), "party": e.get("party") or ""}


def candidates(db: Session, recon: BankRecon, line_id: int) -> List[Dict[str, Any]]:
    """Tally entries that could be this bank line's money (same direction, 90 days before to 10 days after), nearest first."""
    x = db.get(BankLine, line_id)
    if x is None or x.recon_id != recon.id:
        raise _err(404, "This bank line was not found.")
    d = bm.direction(_line_dict(x))
    taken = {m for mt in db.query(BankMatch).filter(BankMatch.recon_id == recon.id, BankMatch.state.in_(KEEP)).all()
             for m in json.loads(mt.master_ids)} | _used_elsewhere(db, recon)
    out = []
    for e in entries(recon, start_of(db, recon)):
        if e["direction"] != d or e["master_id"] in taken:
            continue
        days = (date.fromisoformat(x.txn_date) - date.fromisoformat(e["date"])).days
        if -10 <= days <= LOOK_BACK_DAYS:
            out.append({**e, "days": days, "same_amount": bm.paise(e["amount"]) == bm.paise(x.out_amt or x.in_amt)})
    out.sort(key=lambda e: (not e["same_amount"], abs(e["days"])))
    return out[:60]


# ----------------------------------------------------------------------------- phase 2: posting a bank-only line

NEW_LEDGER = {"charges": ("Bank Charges", "Indirect Expenses"), "interest": ("Bank Interest", "Indirect Incomes")}


def _prepare_post_target(recon: BankRecon, d: str, kind: str, ledger: str, gst_rate: float,
                         new_group: str = "", new_group_parent: str = "") -> Tuple[str, str, str]:
    """Validate and resolve `(ledger, resolved_group, make_inside_parent)` for posting to Tally."""
    from backend.app.services import direct_entry
    m = tally_gateway.fetch_masters(recon.company)
    names = {_key(n): n for n in m.get("all_ledgers") or []}
    ledger = " ".join((ledger or "").split())
    resolved_group = make_inside = ""
    if kind in NEW_LEDGER:
        if kind == "charges" and d != "out":
            raise _err(422, "Bank charges are money out of the bank. For a refund of charges choose 'Another ledger'.")
        if kind == "interest" and d != "in":
            raise _err(422, "Interest received is money into the bank. For interest charged on a loan choose 'Another ledger'.")
        ledger = ledger or NEW_LEDGER[kind][0]
        if _key(ledger) not in names:
            if (new_group or "").strip():
                resolved_group, make_inside = direct_entry.resolve_new_group(m, new_group, new_group_parent)
            else:
                resolved_group = NEW_LEDGER[kind][1]
    elif kind == "contra":
        own = {_key(n): n for n in list(m.get("bank_ledgers") or []) + list(m.get("cash") or [])}
        if _key(ledger) not in own or _key(ledger) == _key(recon.bank_ledger):
            raise _err(422, "Choose the other bank or cash account of the transfer.")
    elif not ledger:
        raise _err(422, "Choose the ledger.")
    elif _key(ledger) not in names:
        if (new_group or "").strip():
            resolved_group, make_inside = direct_entry.resolve_new_group(m, new_group, new_group_parent)
        else:
            raise _err(422, f"'{ledger}' is not a ledger in {recon.company} in Tally. To create it, choose the group it goes under.")
    if _key(ledger) in names:
        ledger = names[_key(ledger)]
    if gst_rate and kind != "charges":
        raise _err(422, "GST can only be split from bank charges.")
    return ledger, resolved_group, make_inside


def _post_single_line(db: Session, user: User, recon: BankRecon, x: BankLine, d: str, kind: str, ledger: str,
                      resolved_group: str, gst_rate: float, gst_kind: str, on: str, narration: str,
                      *, forget_after: bool = True) -> Dict[str, Any]:
    from src.tally_service import post_bank_entry
    amt = round(x.out_amt or x.in_amt or 0, 2)
    gst_lines: List[Tuple[str, float]] = []
    if gst_rate:
        from backend.app.services import bill_gst
        gst = round(amt - round(amt * 100 / (100 + float(gst_rate)), 2), 2)
        gst_lines = bill_gst.lines(gst, "inter" if gst_kind == "inter" else "intra")
    res = tally_gateway.execute_tally_write(
        post_bank_entry, recon.company, on, recon.bank_ledger, d, amt, ledger, gst_lines=gst_lines, reference=bm.reference_of(_line_dict(x)),
        narration=(narration or x.narration or "").strip()[:200], contra=kind == "contra", new_ledger_group=resolved_group,
        host=tally_gateway._tally_host(), port=tally_gateway._tally_port())
    if not res.get("success") or not res.get("master_id"):
        err = res.get("message") or "Tally did not accept the entry."
        if any(w in err.lower() for w in ("date", "period", "financial year")):
            err += " (Check the date: Tally refuses a date before the company's 'Books beginning from' date or outside its financial year; see Alt+F2 in Tally."
            err += ")" if "out of range" in err.lower() else " TallyPrime EDU (Educational mode) also accepts only the 1st, 2nd and 31st of a month.)"
        raise _err(400, f"Tally did not accept the entry: {err}")
    x.explained = None
    db.add(BankMatch(recon_id=recon.id, line_ids=json.dumps([x.id]), master_ids=json.dumps([str(res["master_id"])]),
                     how="posted from the bank line", state="manual", created_by=user.username, created_at=datetime.now()))
    db.commit()
    if forget_after:
        tally_gateway.forget_company_reads(recon.company)
    gst_txt = f" incl. GST {sum(a for _k, a in gst_lines):,.2f}" if gst_lines else ""
    _audit(user, "BANK_ENTRY_POSTED", recon, f"{res['vch_type']} posted from bank line {x.txn_date} {_rs(amt)}{gst_txt}: "
           f"{ledger} / {recon.bank_ledger} (Tally MasterID {res['master_id']})")
    if kind == "other":
        remember_ledger(db, user, recon.company, d, x.narration or "", ledger)
    return {"master_id": str(res["master_id"]), "vch_type": res["vch_type"], "ledger": ledger, "amount": amt, "gst": gst_lines,
            "new_ledger": bool(resolved_group)}


def post_line(db: Session, user: User, recon: BankRecon, line_id: int, kind: str, ledger: str = "", gst_rate: float = 0,
              gst_kind: str = "intra", on: str = "", narration: str = "", new_group: str = "",
              new_group_parent: str = "") -> Dict[str, Any]:
    """Post a bank line that is not in Tally (bank charges, interest, a transfer to your own bank or cash, or any other
    ledger — creating a new Tally group / ledger if needed) and match the line with the new entry. Receipts from
    customers / payments to suppliers go through Receive Payment / Pay Bill instead (they settle bills)."""
    from backend.app.services import direct_entry
    _check_open(recon)
    x = db.get(BankLine, line_id)
    if x is None or x.recon_id != recon.id:
        raise _err(404, "This bank line was not found.")
    if any(line_id in json.loads(mt.line_ids) for mt in db.query(BankMatch).filter(BankMatch.recon_id == recon.id).all()):
        raise _err(409, "This line is already matched. Unlink it first.")
    if kind not in ("charges", "interest", "contra", "other"):
        raise _err(422, "Choose what this line is: bank charges, interest, a transfer between your own accounts, or another ledger.")
    d = bm.direction(_line_dict(x))
    on = on or x.txn_date
    try:
        date.fromisoformat(on)
    except ValueError:
        raise _err(422, "The date must be YYYY-MM-DD.")
    if not (recon.period_from <= on <= recon.period_to):
        raise _err(422, f"The date must be in the period {recon.period_from} to {recon.period_to}.")
    ledger, resolved_group, make_inside = _prepare_post_target(recon, d, kind, ledger, gst_rate, new_group, new_group_parent)
    direct_entry.create_group_if_needed(recon.company, resolved_group, make_inside)
    try:
        return _post_single_line(db, user, recon, x, d, kind, ledger, resolved_group, gst_rate, gst_kind, on, narration)
    except HTTPException:
        if make_inside:
            tally_gateway.forget_company_reads(recon.company)
        raise


def post_bulk(db: Session, user: User, recon: BankRecon, line_ids: List[int], kind: str, ledger: str = "", gst_rate: float = 0,
              gst_kind: str = "intra", new_group: str = "", new_group_parent: str = "") -> Dict[str, Any]:
    """Post several bank-only lines together to one ledger / charges / interest / contra (using each line's own date,
    narration and reference), and record one undoable batch."""
    from backend.app.services import direct_entry
    _check_open(recon)
    if kind not in ("charges", "interest", "contra", "other"):
        raise _err(422, "Choose what these lines are: bank charges, interest, a transfer between your own accounts, or another ledger.")
    ordered_ids = list(dict.fromkeys(line_ids))
    by_id = {x.id: x for x in db.query(BankLine).filter(BankLine.recon_id == recon.id, BankLine.id.in_(ordered_ids)).all()}
    matched_ids = {lid for mt in db.query(BankMatch).filter(BankMatch.recon_id == recon.id).all() for lid in json.loads(mt.line_ids)}
    eligible = [by_id[lid] for lid in ordered_ids if lid in by_id and lid not in matched_ids]
    if not eligible:
        if any(lid in matched_ids for lid in ordered_ids):
            raise _err(409, "These lines are already matched. Unlink them first.")
        raise _err(404, "No matching bank lines were found.")
    dirs = {bm.direction(_line_dict(x)) for x in eligible}
    if len(dirs) != 1:
        raise _err(422, "Select only Money out or only Money in lines together — not both in one post.")
    d = next(iter(dirs))
    target_ledger, resolved_group, make_inside = _prepare_post_target(recon, d, kind, ledger, gst_rate, new_group, new_group_parent)
    direct_entry.create_group_if_needed(recon.company, resolved_group, make_inside)
    done: List[Dict[str, Any]] = []
    failed: List[Dict[str, Any]] = []
    items: List[Dict[str, Any]] = []
    created_ledger = False
    for lid in ordered_ids:
        x = by_id.get(lid)
        if x is None:
            failed.append({"line_id": lid, "message": "This bank line was not found."})
            continue
        if lid in matched_ids:
            failed.append({"line_id": lid, "date": x.txn_date, "message": "This line is already matched. Unlink it first."})
            continue
        try:
            r = _post_single_line(
                db, user, recon, x, d, kind, target_ledger,
                resolved_group if not created_ledger else "",
                gst_rate, gst_kind, x.txn_date, x.narration or "",
                forget_after=False,
            )
            created_ledger = True
            done.append({"line_id": lid, "date": x.txn_date, "ledger": r["ledger"], "amount": r["amount"],
                         "master_id": r["master_id"], "vch_type": r["vch_type"]})
            items.append({"line_id": lid, "vch_type": r["vch_type"], "amount": r["amount"], "party": r["ledger"],
                          "date": x.txn_date, "voucher_no": "", "master_ids": [r["master_id"]]})
        except HTTPException as exc:
            failed.append({"line_id": lid, "date": x.txn_date, "ledger": target_ledger, "message": str(exc.detail)})
    if created_ledger or make_inside:
        tally_gateway.forget_company_reads(recon.company)
    kind_label = "bank charges" if kind == "charges" else "bank transfers" if kind == "contra" else "ledger postings"
    batch = _record_batch(db, user, recon, kind_label, d, items) if items else None
    return {"done": done, "failed": failed, "batch": batch, "ledger": target_ledger, "new_ledger": bool(resolved_group and created_ledger)}


def receive_line(db: Session, user: User, recon: BankRecon, line_id: int, customer: str, invoice_ref: str = "", on: str = "",
                 writeoff: float = 0.0, roundoff: float = 0.0) -> Dict[str, Any]:
    """A customer's money in the bank that is not in Tally: post it as a Receipt (against the invoice, or on account) with
    the bank line's date, UTR and way of payment, then match again so the line pairs with the new entry."""
    from backend.app.services import customer_posting
    from backend.app.services.customer_posting import ReceiptRequest
    from backend.app.services import voucher_folders
    _check_open(recon)
    x = db.get(BankLine, line_id)
    if x is None or x.recon_id != recon.id:
        raise _err(404, "This bank line was not found.")
    if any(line_id in json.loads(mt.line_ids) for mt in db.query(BankMatch).filter(BankMatch.recon_id == recon.id).all()):
        raise _err(409, "This line is already matched. Unlink it first.")
    if not x.in_amt:
        raise _err(422, "Only money received in the bank can be posted as a customer's receipt.")
    on = on or x.txn_date
    try:
        date.fromisoformat(on)
    except ValueError:
        raise _err(422, "The date must be YYYY-MM-DD.")
    if not (recon.period_from <= on <= recon.period_to):
        raise _err(422, f"The date must be in the period {recon.period_from} to {recon.period_to}.")
    line = _line_dict(x)
    req = ReceiptRequest(company=recon.company, customer=customer.strip(), invoice_ref=(invoice_ref or "").strip(),
                         receipt_mode=bm.mode_of(line), receipt_date=on, amount=round(x.in_amt, 2), bank_account=recon.bank_ledger,
                         instrument_ref=bm.reference_of(line), instrument_date=x.txn_date, writeoff_amount=round(float(writeoff or 0), 2),
                         roundoff_amount=round(float(roundoff or 0), 2))
    res = customer_posting.post_receipt(db, req, user, voucher_folders.new_tag())
    tally_gateway.forget_company_reads(recon.company)      # match against Tally as it is now, with the new Receipt in it
    rematch(db, recon)
    _audit(user, "BANK_RECEIPT_POSTED", recon, f"{res.get('vch_type', 'Receipt')} {res.get('voucher_no') or ''} posted from bank line {x.txn_date} "
           f"{_rs(x.in_amt)}: {customer} {('against ' + invoice_ref) if invoice_ref else '(on account)'} / {recon.bank_ledger}")
    remember_payer(db, user, recon.company, x.narration or "", customer.strip())
    return {"customer": customer, "invoice": invoice_ref, "amount": round(x.in_amt, 2), "voucher_no": res.get("voucher_no"),
            "vch_type": res.get("vch_type"), "message": res.get("message")}


NEAR_LIMIT = 5.0   # a deposit this close to an invoice (GST rounding) is settled with a small write-off / round-off


def _is_deposit(x: Dict[str, Any]) -> bool:
    return x["status"] == "bank_only" and bool(x["in"]) and x.get("kind") == "receipt"


# ----------------------------------------------------------------------------- what TallyFlow remembers (per company)

_MODE_WORDS = {"UPI", "NEFT", "RTGS", "IMPS", "MBANK", "TR", "MB", "IB", "ACH", "BY", "TRANSFER", "CLG", "CHQ", "CHEQUE", "CASH", "DEP", "DEPOSIT"}


def payer_parts(narration: str) -> Tuple[str, str]:
    """(letters-only upper-case key, readable name) of the payer / payee in a bank narration, or ('', ''):
    UPI/123456789012/RAVI STEELS/..., NEFT-UTR-RAVI STEELS, MBank/ref/Tr by RAVI STEELS ..."""
    nar = narration or ""
    for tok in re.split(r"[/|]" if ("/" in nar or "|" in nar) else r"-", nar):
        t = re.sub(r"(?i)^(tr|transfer)\s+by\s+", "", tok.strip())
        if not t or re.search(r"\d", t):
            continue
        key = re.sub(r"[^A-Z]", "", t.upper())
        if len(key) >= 3 and key not in _MODE_WORDS:
            return key, " ".join(t.split()).title()
    return "", ""


def payer_of(narration: str) -> str:
    return payer_parts(narration)[0]


def _kv_key(kind: str, company: str, extra: str = "") -> str:
    return f"{kind}|{_key(company)}" + (f"|{extra}" if extra else "")


def _kv_get(db: Session, key: str, default: Any) -> Any:
    row = db.get(AppSetting, key)
    try:
        return json.loads(row.value) if row and row.value else default
    except ValueError:
        return default


def _kv_set(db: Session, user: Optional[User], key: str, value: Any) -> None:
    row = db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=json.dumps(value), updated_at=datetime.now(), updated_by=getattr(user, "username", None)))
    else:
        row.value, row.updated_at, row.updated_by = json.dumps(value), datetime.now(), getattr(user, "username", None)
    db.commit()


def remembered(db: Session, company: str) -> Dict[str, Any]:
    """{'payers': {KEY: {customer, n}}, 'ledgers': {'in|KEY' / 'out|KEY': {ledger, n}}}"""
    return {"payers": _kv_get(db, _kv_key("bank_alias", company), {}), "ledgers": _kv_get(db, _kv_key("bank_ledger_rules", company), {})}


def remember_payer(db: Session, user: User, company: str, narration: str, customer: str) -> None:
    """A deposit was posted to a customer whose name is not in the narration: next time this payer is that customer."""
    key = payer_of(narration)
    if not key or not customer or bm._name_in(customer, narration or "") or bm.name_like(customer, narration or ""):
        return
    al = _kv_get(db, _kv_key("bank_alias", company), {})
    cur = al.get(key)
    al[key] = {"customer": customer, "name": payer_parts(narration)[1], "n": (cur["n"] + 1) if cur and cur.get("customer") == customer else 1}
    _kv_set(db, user, _kv_key("bank_alias", company), al)


def remember_ledger(db: Session, user: User, company: str, direction: str, narration: str, ledger: str) -> None:
    key = payer_of(narration)
    if not key or not ledger:
        return
    rules = _kv_get(db, _kv_key("bank_ledger_rules", company), {})
    k = f"{direction}|{key}"
    cur = rules.get(k)
    rules[k] = {"ledger": ledger, "name": payer_parts(narration)[1], "n": (cur["n"] + 1) if cur and cur.get("ledger") == ledger else 1}
    _kv_set(db, user, _kv_key("bank_ledger_rules", company), rules)


def forget(db: Session, user: User, company: str, what: str, key: str) -> None:
    kind = "bank_alias" if what == "payer" else "bank_ledger_rules"
    data = _kv_get(db, _kv_key(kind, company), {})
    if key not in data:
        raise _err(404, "TallyFlow does not remember this.")
    data.pop(key)
    _kv_set(db, user, _kv_key(kind, company), data)


def _ledger_for(rules: Dict[str, Any], direction: str, narration: str, names: Dict[str, str]) -> Tuple[str, str]:
    """(ledger, readable payer name) remembered for this narration, only while the ledger still exists in Tally."""
    key, label = payer_parts(narration)
    r = rules.get(f"{direction}|{key}") if key else None
    if r and _key(r["ledger"]) in names:
        return names[_key(r["ledger"])], r.get("name") or label
    return "", label


# ----------------------------------------------------------------------------- batches: what one click posted, so one click can undo it

def _master_ids_of(db: Session, recon: BankRecon, line_id: int) -> List[str]:
    out: List[str] = []
    for mt in db.query(BankMatch).filter(BankMatch.recon_id == recon.id).all():
        if line_id in json.loads(mt.line_ids):
            out += [str(m) for m in json.loads(mt.master_ids)]
    return out


def _record_batch(db: Session, user: User, recon: BankRecon, kind: str, direction: str, items: List[Dict[str, Any]]) -> Optional[str]:
    """Remember what was posted (with the Tally MasterIDs found after matching) so the whole batch can be undone."""
    # The MasterIDs: the ones the posting returned, else the entries the bank line was matched with, else (matching missed it, e.g. a
    # deposit split over four or more invoices) the vouchers found in Tally by their number, type and date. Never guessed.
    looked: Optional[List[Dict[str, Any]]] = None
    out_items: List[Dict[str, Any]] = []
    for it in items:
        mids = [str(m) for m in (it.get("master_ids") or [])] or _master_ids_of(db, recon, it["line_id"])
        if not mids and (it.get("voucher_nos") or it.get("voucher_no")):
            if looked is None:
                try:
                    looked = entries(recon, start_of(db, recon))
                except Exception:  # noqa: BLE001 - Tally not reachable: the batch is simply not recorded
                    looked = []
            nos = {str(n).strip() for n in (it.get("voucher_nos") or [it.get("voucher_no")]) if str(n or "").strip()}
            vt = str(it.get("vch_type") or "").lower()
            mids = [str(e["master_id"]) for e in looked if str(e.get("number") or "").strip() in nos and e.get("date") == (it.get("date") or e.get("date"))
                    and (not vt or str(e.get("type") or "").lower().startswith(vt[:4]))]
        out_items.append({**it, "master_ids": list(dict.fromkeys(mids))})
    items = [it for it in out_items if it["master_ids"]]
    if not items:
        return None
    key = f"bank_batch|{recon.id}"
    batches = _kv_get(db, key, [])
    bid = uuid.uuid4().hex[:8]
    batches.append({"id": bid, "at": datetime.now().isoformat(timespec="seconds"), "by": user.username, "kind": kind, "direction": direction,
                    "items": items, "undone": False})
    _kv_set(db, user, key, batches)
    return bid


def batches(db: Session, recon: BankRecon) -> List[Dict[str, Any]]:
    return list(reversed(_kv_get(db, f"bank_batch|{recon.id}", [])))


def undo_batch(db: Session, user: User, recon: BankRecon, batch_id: str) -> Dict[str, Any]:
    """Delete, in Tally, every voucher the batch posted (each by its MasterID, never by number), then match again.
    The bank lines become 'not in Tally' again."""
    from backend.app.services import customer_changes, voucher_folders
    _check_open(recon)
    key = f"bank_batch|{recon.id}"
    bl = _kv_get(db, key, [])
    b = next((x for x in bl if x["id"] == batch_id), None)
    if b is None:
        raise _err(404, "This batch was not found.")
    if b.get("undone"):
        raise _err(409, "This batch was already undone.")
    done, failed = [], []
    gone: List[str] = []
    for it in b["items"]:
        for mid in it["master_ids"]:
            raw = {"date": it.get("date") or "", "voucher_no": it.get("voucher_no") or "", "master_id": mid}
            try:
                tally_gateway.execute_tally_write(lambda r=raw, t=it.get("vch_type") or "Receipt": customer_changes.delete_voucher(recon.company, r, t))
                gone.append(mid)
                done.append({"line_id": it["line_id"], "party": it.get("party") or "", "amount": it.get("amount"), "voucher_no": it.get("voucher_no") or ""})
                try:
                    voucher_folders.mark_deleted_by_vch(db, recon.company, (it.get("vch_type") or "Receipt").lower(), str(it.get("voucher_no") or ""))
                except Exception:  # noqa: BLE001 - the attachment record is secondary
                    pass
            except HTTPException as exc:
                failed.append({"line_id": it["line_id"], "party": it.get("party") or "", "message": str(exc.detail)})
        # the invoice / bill that was posted only for this line (a no-match template import): deleted once its Receipt / Payment is gone
        doc = it.get("doc")
        if doc and not doc.get("deleted") and all(m in gone for m in it["master_ids"]) and not any(f["line_id"] == it["line_id"] for f in failed):
            try:
                tally_gateway.forget_company_reads(recon.company)
                _delete_document(db, user, recon, doc)
                doc["deleted"] = True
                done.append({"line_id": it["line_id"], "party": doc.get("party") or "", "amount": None, "voucher_no": doc.get("ref") or "",
                             "document": f"{doc['kind']} {doc.get('ref') or ''}".strip()})
            except HTTPException as exc:
                failed.append({"line_id": it["line_id"], "party": doc.get("party") or "",
                               "message": f"The {doc['kind']} {doc.get('ref') or ''} stays in Tally: {exc.detail if isinstance(exc.detail, str) else (exc.detail or {}).get('message') or exc.detail}"})
    for mt in db.query(BankMatch).filter(BankMatch.recon_id == recon.id).all():
        if set(json.loads(mt.master_ids)) & set(gone):
            db.delete(mt)
    db.commit()
    tally_gateway.forget_company_reads(recon.company)
    rematch(db, recon)
    if not failed:
        b["undone"], b["undone_by"], b["undone_at"] = True, user.username, datetime.now().isoformat(timespec="seconds")
    else:
        for it in b["items"]:
            it["master_ids"] = [m for m in it["master_ids"] if m not in gone]
        b["items"] = [it for it in b["items"] if it["master_ids"] or (it.get("doc") and not it["doc"].get("deleted"))]
    _kv_set(db, user, key, bl)
    _audit(user, "BANK_BATCH_UNDONE", recon, f"{len(done)} voucher(s) of the {b['kind']} batch {b['id']} deleted from Tally (by MasterID)"
           + (f"; {len(failed)} could not be deleted" if failed else ""))
    return {"done": done, "failed": failed}


def _delete_document(db: Session, user: User, recon: BankRecon, doc: Dict[str, Any]) -> None:
    """Delete the invoice / bill a template import posted (each by its MasterID, only while nothing else is paid against it)."""
    reason = "Undo of a bank reconciliation batch"
    if doc["kind"] == "invoice":
        from backend.app.services import customer_changes
        customer_changes.delete_invoice(db, user, recon.company, doc["party"], doc["ref"], reason)
    else:
        from backend.app.services import excel_import
        excel_import._undo_bill(db, user, recon.company, doc["party"], doc["ref"], doc.get("tag"), reason)


def settle_plan(db: Session, recon: BankRecon, rv: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """For every deposit still not in Tally: the open invoice it pays, found by amount (and the customer's name in the
    narration). `ready` lines can be posted in one go; `needs_you` lines say why not (no invoice of that amount, two
    invoices of the same amount, the customer unknown...). Nothing is posted here."""
    from backend.app.services import receipts, tally_gateway
    rv = rv or review(db, recon)
    limit = min(NEAR_LIMIT, receipts.get_rules(db)["writeoff_limit"])
    try:
        rows = tally_gateway.fetch_unpaid_invoices([recon.company])
    except Exception:  # noqa: BLE001 - Tally not reachable: nothing can be suggested
        rows = []
    invs = sorted(({"customer": r.get("customer") or r.get("vendor") or "", "ref": str(r.get("ref") or ""), "balance": round(float(r.get("amount") or 0), 2),
                    "date": str(r.get("date") or "")[:10]} for r in rows if float(r.get("amount") or 0) > 0 and not r.get("pending")),
                  key=lambda i: i["date"])
    mem = remembered(db, recon.company)
    names = {_key(n): n for n in (tally_gateway.fetch_masters(recon.company).get("all_ledgers") or [])} if mem["ledgers"] else {}
    taken: set = set()                       # invoices a `ready` line will settle in full
    # What a part payment / split of an EARLIER line would leave on an invoice. It is used only to plan the NEXT instalment of the same
    # customer, never to find a `ready` match (that earlier line is not ticked for you, so it may never be posted): each such line
    # says which earlier line it depends on (`after`), and settle() refuses it unless that line is posted with it.
    spec: Dict[Tuple[str, str], float] = {}
    staken: set = set()                      # invoices a split would settle in full
    touched: Dict[Tuple[str, str], int] = {}
    ready: List[Dict[str, Any]] = []
    part: List[Dict[str, Any]] = []
    split: List[Dict[str, Any]] = []
    to_ledger: List[Dict[str, Any]] = []
    needs: List[Dict[str, Any]] = []
    free = lambda: [i for i in invs if (i["customer"], i["ref"]) not in taken]  # noqa: E731
    k_of = lambda i: (i["customer"], i["ref"])  # noqa: E731
    bal = lambda i: spec.get(k_of(i), i["balance"])  # noqa: E731
    for x in sorted((x for x in rv["lines"] if _is_deposit(x)), key=lambda x: (x["date"], x["id"])):
        dep, nar = bm.paise(x["in"]), x["narration"] or ""
        base = {"line_id": x["id"], "date": x["date"], "amount": round(x["in"], 2), "narration": nar, "ref": x.get("pay_ref") or x.get("ref") or ""}
        payer = payer_of(nar)
        al = ((mem["payers"].get(payer) or {}).get("customer") or "") if payer else ""
        payer_name = (mem["payers"].get(payer) or {}).get("name") or payer.title()
        named = [i for i in free() if bm._name_in(i["customer"], nar) or (al and _key(i["customer"]) == _key(al))]
        like = [] if named else [i for i in free() if bm.name_like(i["customer"], nar)]                    # a spelling slip: only suggested
        named_one = len({i["customer"] for i in named}) == 1
        same = [i for i in free() if bm.paise(i["balance"]) == dep]
        pick, how = None, ""
        by_memory = lambda c: bool(al) and _key(c) == _key(al) and not bm._name_in(c, nar)  # noqa: E731
        if len([i for i in same if i in named]) >= 1:
            pick = [i for i in same if i in named][0]
            how = (f"Same amount; remembered from before: {payer_name} pays for {pick['customer']}" if by_memory(pick["customer"])
                   else "Same amount and the customer's name is in the narration")
        elif not named_one and len(same) == 1:
            pick, how = same[0], "The only open invoice of exactly this amount"
        elif not named_one and len(same) > 1:
            who = sorted({i["customer"] for i in same if i in like})           # several invoices of this amount: say which customer the name points to
            needs.append({**base, "customer": who[0] if len(who) == 1 else "",
                          "why": f"{len(same)} open invoices have exactly this amount ({', '.join(sorted({i['customer'] for i in same})[:4])}). Open the line and choose."})
            continue
        else:
            near = [i for i in named if 0 < abs(bm.paise(i["balance"]) - dep) <= limit * 100]
            chain = sorted((i for i in (named or like) if k_of(i) not in staken), key=lambda i: i["date"])
            if len(near) == 1:
                pick, how = near[0], "The customer's name is in the narration and the amount differs by a few paise or rupees"
            elif len({i["customer"] for i in (named or like)}) == 1 and chain:
                # one customer's name (or nearly: a spelling slip) is in the narration and the deposit is less than their oldest open
                # invoice: an instalment
                cands = chain
                whose = ("remembered from before: " + payer_name + " pays for them") if (named and by_memory(cands[0]["customer"])) else \
                        f"the customer's name{'' if named else ' (spelt a little differently)'} is in the narration"
                if bm.paise(bal(cands[0])) >= dep:      # (equal: the last instalment, which an earlier unposted one left exactly)
                    tgt = cands[0]
                    cur = bal(tgt)
                    left = round(cur - x["in"], 2)
                    part.append({**base, "customer": tgt["customer"], "invoice_ref": tgt["ref"], "invoice_balance": cur, "invoice_date": tgt["date"],
                                 "writeoff": 0.0, "roundoff": 0.0, "left": left, "named": bool(named),
                                 "after": [touched[k_of(tgt)]] if k_of(tgt) in touched else [],
                                 "how": (f"Part payment: {whose}; {_rs(left)} stays due on the oldest open invoice" if left > 0 else f"Last instalment: {whose}; it settles the invoice after the earlier part payment")})
                    spec[k_of(tgt)] = left                     # only the next instalment of this customer is planned against what is left
                    touched[k_of(tgt)] = x["id"]
                    continue
                if dep <= sum(bm.paise(bal(i)) for i in cands):
                    # one deposit for several invoices: the oldest first, the last one maybe in part
                    left_p, allocs, after = dep, [], set()
                    for i in cands:
                        if left_p <= 0:
                            break
                        cur_p = bm.paise(bal(i))
                        take = min(left_p, cur_p)
                        allocs.append({"invoice_ref": i["ref"], "invoice_date": i["date"], "balance": round(cur_p / 100, 2), "amount": round(take / 100, 2),
                                       "full": take == cur_p})
                        left_p -= take
                        if k_of(i) in touched:
                            after.add(touched[k_of(i)])
                        if take == cur_p:
                            staken.add(k_of(i))
                        else:
                            spec[k_of(i)] = round((cur_p - take) / 100, 2)
                        touched[k_of(i)] = x["id"]
                    split.append({**base, "customer": cands[0]["customer"], "allocations": allocs, "named": bool(named), "after": sorted(after),
                                  "how": f"One deposit for {len(allocs)} invoices, the oldest first: {whose}"})
                    continue
        if pick:
            diff = round(pick["balance"] - x["in"], 2)
            taken.add((pick["customer"], pick["ref"]))
            ready.append({**base, "customer": pick["customer"], "invoice_ref": pick["ref"], "invoice_balance": pick["balance"], "invoice_date": pick["date"],
                          "writeoff": diff if diff > 0 else 0.0, "roundoff": -diff if diff < 0 else 0.0, "how": how,
                          "named": pick in named})        # matched by the name as well as the amount; an amount-only match is not ticked for you
            continue
        guess = (next((i["customer"] for i in invs if bm._name_in(i["customer"], nar)), "") or next((i["customer"] for i in invs if bm.name_like(i["customer"], nar)), "")
                 or next((i["customer"] for i in invs if al and _key(i["customer"]) == _key(al)), ""))
        led, lkey = _ledger_for(mem["ledgers"], "in", nar, names)
        if led and not guess:
            to_ledger.append({**base, "ledger": led, "payer": lkey, "how": f"Remembered: money from {lkey} was posted to {led} before"})
            continue
        if guess:
            left = round(sum(i["balance"] for i in free() if i["customer"] == guess), 2)
            why = (f"{guess} has open invoices of {_rs(left)} in all, none of {_rs(x['in'])}. A part payment or a payment for several invoices: open the line and choose."
                   if left else f"{guess} has no other open invoice. An advance or a part payment: post it on account, or enter the invoice in Tally first.")
            if left and bm.paise(x["in"]) > bm.paise(left):
                why = f"{guess} has open invoices of {_rs(left)} in all, and this deposit of {_rs(x['in'])} is more: an advance. Open the line and post the rest on account."
        else:
            why = "No open invoice of this amount, and no customer's name in the narration. A deposit that is not for an invoice (capital, a loan, a refund), or an invoice not yet entered in Tally."
        needs.append({**base, "customer": guess, "why": why})
    return {"ready": ready, "part": part, "split": split, "to_ledger": to_ledger, "needs_you": needs, "open_invoices": len(invs)}


def settle(db: Session, user: User, recon: BankRecon, line_ids: List[int]) -> Dict[str, Any]:
    """Post the receipts of the chosen `ready` lines (worked out again now, so only what is still right is posted)."""
    _check_open(recon)
    sp = settle_plan(db, recon)
    plan = {p["line_id"]: p for p in sp["ready"] + sp["part"]}
    splits = {p["line_id"]: p for p in sp["split"]}
    done: List[Dict[str, Any]] = []
    failed: List[Dict[str, Any]] = []
    items: List[Dict[str, Any]] = []
    # oldest first: a part payment is planned against what the earlier instalment of the same customer leaves
    order = {p["line_id"]: n for n, p in enumerate(sorted(sp["ready"] + sp["part"] + sp["split"], key=lambda p: (p["date"], p["line_id"])))}
    chosen = set(line_ids)
    bad: set = set()
    for lid in sorted(dict.fromkeys(line_ids), key=lambda l: order.get(l, 10 ** 9)):
        p = plan.get(lid) or splits.get(lid)
        miss = [a for a in ((p or {}).get("after") or []) if a not in chosen or a in bad]
        if p is not None and miss:
            # planned against what an earlier part payment / split would leave on the invoice, and that line is not being posted with it
            failed.append({"line_id": lid, "customer": p["customer"], "invoice": p.get("invoice_ref") or "",
                           "message": "This deposit is planned against what an earlier part payment of the same customer leaves on the invoice, and that "
                                      "earlier line is not posted. Tick it too (it comes first), or post it first and match again."})
            bad.add(lid)
            continue
        if p is None:
            failed.append({"line_id": lid, "message": "This deposit is no longer a sure match (it was posted, or the invoice changed). Match again and look at it."})
            bad.add(lid)
            continue
        if lid in splits and lid not in plan:
            s = splits[lid]
            try:
                r = receive_split(db, user, recon, lid, s["customer"], [{"invoice_ref": a["invoice_ref"], "amount": a["amount"]} for a in s["allocations"]])
                done.append({"line_id": lid, "customer": s["customer"], "invoice": ", ".join(a["invoice_ref"] for a in s["allocations"]), "amount": s["amount"],
                             "voucher_no": ", ".join(r["voucher_nos"])})
                items.append({"line_id": lid, "vch_type": r["vch_type"], "amount": s["amount"], "party": s["customer"], "date": s["date"],
                              "voucher_no": r["voucher_nos"][0] if r["voucher_nos"] else "", "voucher_nos": r["voucher_nos"]})
            except HTTPException as exc:
                failed.append({"line_id": lid, "customer": s["customer"], "invoice": "", "message": str(exc.detail)})
                bad.add(lid)
            continue
        try:
            r = receive_line(db, user, recon, lid, p["customer"], p["invoice_ref"], "", p["writeoff"], p["roundoff"])
            done.append({"line_id": lid, "customer": p["customer"], "invoice": p["invoice_ref"], "amount": p["amount"], "voucher_no": r.get("voucher_no")})
            items.append({"line_id": lid, "vch_type": r.get("vch_type") or "Receipt", "amount": p["amount"], "party": p["customer"], "date": p["date"], "voucher_no": r.get("voucher_no") or ""})
        except HTTPException as exc:
            failed.append({"line_id": lid, "customer": p["customer"], "invoice": p["invoice_ref"], "message": str(exc.detail)})
            bad.add(lid)
    batch = _record_batch(db, user, recon, "receipts", "in", items) if items else None
    return {"done": done, "failed": failed, "batch": batch}


def receive_split(db: Session, user: User, recon: BankRecon, line_id: int, customer: str, allocations: List[Dict[str, Any]], on: str = "") -> Dict[str, Any]:
    """One deposit that pays several invoices: one Receipt per invoice, each with the deposit's date and UTR, the amounts
    adding up to the deposit exactly. Then match again: the line pairs with all of its Receipts."""
    from backend.app.services import customer_posting, voucher_folders
    from backend.app.services.customer_posting import ReceiptRequest
    _check_open(recon)
    x = db.get(BankLine, line_id)
    if x is None or x.recon_id != recon.id:
        raise _err(404, "This bank line was not found.")
    if any(line_id in json.loads(mt.line_ids) for mt in db.query(BankMatch).filter(BankMatch.recon_id == recon.id).all()):
        raise _err(409, "This line is already matched. Unlink it first.")
    if not x.in_amt:
        raise _err(422, "Only money received in the bank can be posted as a customer's receipt.")
    if len(allocations) < 2:
        raise _err(422, "Choose at least two invoices. For one invoice use the normal receipt.")
    if sum(bm.paise(a.get("amount") or 0) for a in allocations) != bm.paise(x.in_amt) or any(bm.paise(a.get("amount") or 0) <= 0 for a in allocations):
        raise _err(422, f"The amounts must add up to the deposit of {_rs(x.in_amt)}.")
    on = on or x.txn_date
    if not (recon.period_from <= on <= recon.period_to):
        raise _err(422, f"The date must be in the period {recon.period_from} to {recon.period_to}.")
    line = _line_dict(x)
    nos: List[str] = []
    vt = "Receipt"
    for n, a in enumerate(allocations, 1):
        req = ReceiptRequest(company=recon.company, customer=customer.strip(), invoice_ref=str(a["invoice_ref"]).strip(), receipt_mode=bm.mode_of(line),
                             receipt_date=on, amount=round(float(a["amount"]), 2), bank_account=recon.bank_ledger, instrument_ref=bm.reference_of(line),
                             instrument_date=x.txn_date)
        try:
            res = customer_posting.post_receipt(db, req, user, voucher_folders.new_tag())
        except HTTPException as exc:
            if nos:    # some of the Receipts are in Tally already: say which, so nothing is posted twice
                exc.detail = f"{exc.detail} (Receipt {', '.join(nos)} of this deposit were already posted: use Undo or unlink them.)"
            tally_gateway.forget_company_reads(recon.company)
            rematch(db, recon)
            raise
        nos.append(str(res.get("voucher_no") or ""))
        vt = res.get("vch_type") or vt
    tally_gateway.forget_company_reads(recon.company)
    rematch(db, recon)
    _audit(user, "BANK_RECEIPT_POSTED", recon, f"{len(allocations)} receipts posted from one bank line {x.txn_date} {_rs(x.in_amt)}: {customer} against "
           + ", ".join(f"{a['invoice_ref']} {_rs(a['amount'])}" for a in allocations) + f" / {recon.bank_ledger}")
    remember_payer(db, user, recon.company, x.narration or "", customer.strip())
    return {"customer": customer, "voucher_nos": nos, "vch_type": vt, "amount": round(x.in_amt, 2)}


def settle_ledgers(db: Session, user: User, recon: BankRecon, line_ids: List[int], direction: str) -> Dict[str, Any]:
    """Post the lines whose payer / payee has a remembered ledger (salary, rent, a capital account...) to that ledger."""
    _check_open(recon)
    sp = settle_plan(db, recon) if direction == "in" else pay_plan(db, recon)
    plan = {p["line_id"]: p for p in sp["to_ledger"]}
    done: List[Dict[str, Any]] = []
    failed: List[Dict[str, Any]] = []
    items: List[Dict[str, Any]] = []
    for lid in line_ids:
        p = plan.get(lid)
        if p is None:
            failed.append({"line_id": lid, "message": "This line no longer has a remembered ledger (it was posted, or the ledger is gone). Open it and choose."})
            continue
        try:
            r = post_line(db, user, recon, lid, "other", ledger=p["ledger"])
            done.append({"line_id": lid, "ledger": p["ledger"], "amount": p["amount"]})
            items.append({"line_id": lid, "vch_type": r.get("vch_type") or ("Receipt" if direction == "in" else "Payment"), "amount": p["amount"],
                          "party": p["ledger"], "date": p["date"], "voucher_no": "", "master_ids": [r["master_id"]] if r.get("master_id") else []})
        except HTTPException as exc:
            failed.append({"line_id": lid, "ledger": p["ledger"], "message": str(exc.detail)})
    batch = _record_batch(db, user, recon, "ledger postings", direction, items) if items else None
    return {"done": done, "failed": failed, "batch": batch}


def ref_problem(mode: str, ref: str) -> str:
    """Why Tally's payment rules would refuse this UTR / cheque number for a bank payment ('' when it is fine)."""
    ref = (ref or "").strip()
    if not ref:
        return "The bank line has no UTR or cheque number, and a bank payment needs one. Open the line and type it."
    if mode == "UPI" and (len(ref) != 12 or not ref.isalnum()):
        return f"The UPI reference '{ref}' is not 12 letters / digits. Open the line and correct it."
    if mode.startswith("Net Banking") and (len(ref) < 8 or not re.match(r"^[A-Za-z0-9_-]+$", ref)):
        return f"The NEFT / RTGS reference '{ref}' is not at least 8 letters / digits. Open the line and correct it."
    return ""


def pay_line(db: Session, user: User, recon: BankRecon, line_id: int, vendor: str, bill_ref: str, on: str = "") -> Dict[str, Any]:
    """A supplier's money that left the bank but is not in Tally: post the Payment against the bill with the bank line's date,
    UTR / cheque number and way of payment (the same checks as Pay Bill), then match again so the line pairs with it."""
    from backend.app.routers import payments
    from backend.app.schemas import PaymentRequest
    _check_open(recon)
    x = db.get(BankLine, line_id)
    if x is None or x.recon_id != recon.id:
        raise _err(404, "This bank line was not found.")
    if any(line_id in json.loads(mt.line_ids) for mt in db.query(BankMatch).filter(BankMatch.recon_id == recon.id).all()):
        raise _err(409, "This line is already matched. Unlink it first.")
    if not x.out_amt:
        raise _err(422, "Only money paid out of the bank can be posted as a supplier's payment.")
    on = on or x.txn_date
    try:
        date.fromisoformat(on)
    except ValueError:
        raise _err(422, "The date must be YYYY-MM-DD.")
    if not (recon.period_from <= on <= recon.period_to):
        raise _err(422, f"The date must be in the period {recon.period_from} to {recon.period_to}.")
    line = _line_dict(x)
    req = PaymentRequest(company=recon.company, ref=(bill_ref or "").strip() or "On Account", vendor=vendor.strip(), payment_mode=bm.mode_of(line),
                         payment_date=on, amount=round(x.out_amt, 2), bank_account=recon.bank_ledger, instrument_ref=bm.reference_of(line),
                         instrument_date=x.txn_date)
    res = payments.record_payment(req, user, db)
    if getattr(res, "queued", False):
        raise _err(409, "Tally Prime could not be reached, so the payment was only saved in Pending. Post it from there, then match again.")
    tally_gateway.forget_company_reads(recon.company)
    rematch(db, recon)
    _audit(user, "BANK_PAYMENT_POSTED", recon, f"{res.vch_type or 'Payment'} {res.voucher_no or ''} posted from bank line {x.txn_date} "
           f"{_rs(x.out_amt)}: {vendor} against {bill_ref} / {recon.bank_ledger}")
    return {"vendor": vendor, "bill": bill_ref, "amount": round(x.out_amt, 2), "voucher_no": res.voucher_no, "vch_type": res.vch_type, "message": res.message}


def pay_plan(db: Session, recon: BankRecon, rv: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """For every payment still not in Tally: the open supplier bill it pays (exact amount, with the supplier's name in the
    narration or the only bill of that amount). `ready` lines can be posted together; `needs_you` say why not. `not_bills` counts
    payments that are not for a bill at all (salaries, expenses): those are posted to their own ledger. Nothing is posted here."""
    from backend.app.services import tally_gateway as tg
    rv = rv or review(db, recon)
    try:
        rows, _as_of = tg.fetch_unpaid_bills_or_last_known([recon.company])
    except Exception:  # noqa: BLE001 - Tally not reachable: nothing can be suggested
        rows = []
    bills = sorted(({"vendor": r.get("vendor") or "", "ref": str(r.get("ref") or ""), "balance": round(float(r.get("amount") or 0), 2),
                     "date": str(r.get("date") or "")[:10]} for r in rows if float(r.get("amount") or 0) > 0 and not r.get("pending")),
                   key=lambda b: b["date"])
    mem = remembered(db, recon.company)
    names = {_key(n): n for n in (tg.fetch_masters(recon.company).get("all_ledgers") or [])} if mem["ledgers"] else {}
    taken: set = set()
    ready: List[Dict[str, Any]] = []
    needs: List[Dict[str, Any]] = []
    to_ledger: List[Dict[str, Any]] = []
    not_bills = 0
    free = lambda: [b for b in bills if (b["vendor"], b["ref"]) not in taken]  # noqa: E731
    lines = [x for x in rv["lines"] if x["status"] == "bank_only" and x["out"] and x.get("kind") == "payment"]
    for x in sorted(lines, key=lambda x: (x["date"], x["id"])):
        amt, nar = bm.paise(x["out"]), x["narration"] or ""
        ref, mode = x.get("pay_ref") or x.get("ref") or "", x.get("pay_mode") or ""
        base = {"line_id": x["id"], "date": x["date"], "amount": round(x["out"], 2), "narration": nar, "ref": ref, "mode": mode}
        named = [b for b in free() if bm._name_in(b["vendor"], nar)]
        same = [b for b in free() if bm.paise(b["balance"]) == amt]
        pick, how = None, ""
        if [b for b in same if b in named]:
            pick, how = [b for b in same if b in named][0], "Same amount and the supplier's name is in the narration"
        elif len(same) == 1:
            pick, how = same[0], "The only open bill of exactly this amount"
        elif len(same) > 1:
            who = sorted({b["vendor"] for b in same if bm.name_like(b["vendor"], nar)})
            needs.append({**base, "vendor": who[0] if len(who) == 1 else "",
                          "why": f"{len(same)} open bills have exactly this amount ({', '.join(sorted({b['vendor'] for b in same})[:4])}). Open the line and choose."})
            continue
        if pick:
            bad = ref_problem(mode, ref)
            if bad:
                needs.append({**base, "vendor": pick["vendor"], "why": f"Looks like {pick['vendor']} bill {pick['ref']}, but {bad[0].lower() + bad[1:]}"})
                continue
            taken.add((pick["vendor"], pick["ref"]))
            ready.append({**base, "vendor": pick["vendor"], "bill_ref": pick["ref"], "bill_balance": pick["balance"], "bill_date": pick["date"], "how": how, "named": pick in named})
            continue
        guess = next((b["vendor"] for b in bills if bm._name_in(b["vendor"], nar)), "") or next((b["vendor"] for b in bills if bm.name_like(b["vendor"], nar)), "")
        if guess:
            left = round(sum(b["balance"] for b in free() if b["vendor"] == guess), 2)
            needs.append({**base, "vendor": guess, "why": (f"{guess} has open bills of {_rs(left)} in all, none of {_rs(x['out'])}. A part payment or one payment for several bills: open the line and choose."
                                                         if left else f"{guess} has no other open bill. Enter the bill in Tally first, or post it to another ledger.")})
        else:
            led, lkey = _ledger_for(mem["ledgers"], "out", nar, names)
            if led:
                to_ledger.append({**base, "ledger": led, "payer": lkey, "how": f"Remembered: payments to {lkey} were posted to {led} before"})
            else:
                not_bills += 1
    return {"ready": ready, "to_ledger": to_ledger, "needs_you": needs, "not_bills": not_bills, "open_bills": len(bills)}


def settle_out(db: Session, user: User, recon: BankRecon, line_ids: List[int]) -> Dict[str, Any]:
    """Post the Payments of the chosen `ready` lines (worked out again now, so only what is still right is posted)."""
    _check_open(recon)
    plan = {p["line_id"]: p for p in pay_plan(db, recon)["ready"]}
    done: List[Dict[str, Any]] = []
    failed: List[Dict[str, Any]] = []
    items: List[Dict[str, Any]] = []
    for lid in line_ids:
        p = plan.get(lid)
        if p is None:
            failed.append({"line_id": lid, "message": "This payment is no longer a sure match (it was posted, or the bill changed). Match again and look at it."})
            continue
        try:
            r = pay_line(db, user, recon, lid, p["vendor"], p["bill_ref"], "")
            done.append({"line_id": lid, "vendor": p["vendor"], "bill": p["bill_ref"], "amount": p["amount"], "voucher_no": r.get("voucher_no")})
            items.append({"line_id": lid, "vch_type": r.get("vch_type") or "Payment", "amount": p["amount"], "party": p["vendor"], "date": p["date"], "voucher_no": r.get("voucher_no") or ""})
        except HTTPException as exc:
            failed.append({"line_id": lid, "vendor": p["vendor"], "bill": p["bill_ref"], "message": str(exc.detail)})
    batch = _record_batch(db, user, recon, "payments", "out", items) if items else None
    return {"done": done, "failed": failed, "batch": batch}


# ----------------------------------------------------------------------------- finishing a month, history, the BRS

def brs(rv: Dict[str, Any]) -> Dict[str, Any]:
    """The bank reconciliation statement out of the review data."""
    b = rv["bridge"]
    bank_only = [x for x in rv["lines"] if x["status"] in ("bank_only", "explained")]
    ln = lambda x, side: {"date": x["date"], "narration": x["narration"], "ref": x["ref"], "amount": x[side], "why": x.get("explained") or ""}  # noqa: E731
    late = lambda x, side: {"date": x["date"], "narration": x["narration"], "ref": x["ref"], "amount": x["late"],  # noqa: E731
                            "why": f"entered in Tally on {x['late_date']}, after the period"}
    en = lambda e: {k: e.get(k) for k in ("date", "type", "number", "party", "refs", "amount", "age_days", "stale", "master_id")}  # noqa: E731
    return {
        "company": rv["company"], "bank_ledger": rv["bank_ledger"], "period_from": rv["period_from"], "period_to": rv["period_to"],
        "status": rv["status"], "finished_by": rv.get("finished_by"), "finished_at": rv.get("finished_at"), "note": rv.get("note") or "",
        "books": b.get("books"), "bank_closing": b.get("bank_closing"), "expected_bank": b.get("expected_bank"), "unexplained": b.get("unexplained"),
        "issued_not_presented": [en(e) for e in rv["books_only"] if e["direction"] == "out"],
        "deposits_not_credited": [en(e) for e in rv["books_only"] if e["direction"] == "in"],
        "bank_only_in": [ln(x, "in") for x in bank_only if x["in"]] + [late(x, "in") for x in rv["lines"] if x.get("late") and x["in"]],
        "bank_only_out": [ln(x, "out") for x in bank_only if x["out"]] + [late(x, "out") for x in rv["lines"] if x.get("late") and x["out"]],
        "totals": {k: b[k] for k in ("issued_not_presented", "deposits_not_credited", "bank_only_in", "bank_only_out")},
        "counts": rv["counts"],
    }


def report(db: Session, recon: BankRecon) -> Dict[str, Any]:
    """The BRS: a finished month's as it was when finished, an open one's as it is now."""
    if recon.status == "finished" and recon.snapshot:
        return json.loads(recon.snapshot)["brs"]
    return brs(review(db, recon))


def finish(db: Session, user: User, recon: BankRecon, note: str = "", bank_closing: Optional[float] = None) -> Dict[str, Any]:
    """Finish and lock the month. Everything on the statement must be matched, posted or explained, every suggestion
    decided; a difference left over needs a note. The BRS and the matched entries are kept as they are now."""
    _check_open(recon)
    note = (note or "").strip()[:500]
    rv = review(db, recon)
    c, b = rv["counts"], rv["bridge"]
    if not rv["statements"]:
        raise _err(409, "Add the bank statement first.")
    if c["suggested"]:
        raise _err(409, f"{c['suggested']} suggested match(es) are not decided yet: accept or unlink them.")
    if c["bank_only"]:
        raise _err(409, f"{c['bank_only']} bank line(s) are not in Tally: post them, link them, or explain why not.")
    if rv["missing_in_tally"]:
        raise _err(409, "Some matched entries were deleted or changed in Tally. Click 'Match again' and check them.")
    if b.get("books") is None:
        raise _err(503, "The bank's balance in Tally could not be read. Check that Tally Prime is open.")
    if b.get("bank_closing") is None:
        if bank_closing is None:
            raise _err(422, "The statement has no closing balance. Type the closing balance from the statement.")
        b["bank_closing"] = round(float(bank_closing), 2)
        b["unexplained"] = round(b["bank_closing"] - b["expected_bank"], 2) if b.get("expected_bank") is not None else None
        if b.get("expected_bank") is None:
            exp = b["books"] + b["issued_not_presented"] - b["deposits_not_credited"] + b["bank_only_in"] - b["bank_only_out"]
            b["expected_bank"] = round(exp, 2)
            b["unexplained"] = round(b["bank_closing"] - exp, 2)
    if abs(b.get("unexplained") or 0) >= 0.01 and not note:
        raise _err(422, f"{_rs(b['unexplained'])} is not explained. Find it, or write a note on why you finish anyway.")
    if any(s["balance_ok"] is False for s in rv["statements"]) and not note:
        raise _err(422, "A statement's running balance does not add up (a line may be missing). Check it, or write a note.")
    ents = {}
    for x in rv["lines"]:
        for e in ((x["match"] or {}).get("entries") or []):
            if not e.get("missing"):
                ents[e["master_id"]] = {k: e.get(k) for k in ("date", "amount", "direction", "type", "number")}
    for e in rv["books_only"]:
        ents[e["master_id"]] = {k: e.get(k) for k in ("date", "amount", "direction", "type", "number")}
    recon.status, recon.finished_by, recon.finished_at, recon.note = "finished", user.username, datetime.now(), note
    rv.update(status="finished", finished_by=user.username, finished_at=recon.finished_at.isoformat(timespec="seconds"), note=note)
    recon.snapshot = json.dumps({"brs": brs(rv), "entries": ents, "books": b["books"]})
    db.commit()
    _audit(user, "BANK_RECON_FINISHED", recon, f"{recon.bank_ledger} reconciled {recon.period_from} to {recon.period_to}: books "
           f"{_rs(b['books'])}, bank {_rs(b['bank_closing'])}, not explained {_rs((b.get('unexplained') or 0))}" + (f". Note: {note}" if note else ""))
    return report(db, recon)


def undo_finish(db: Session, user: User, recon: BankRecon) -> None:
    """Open a finished month again (admin): only the bank's latest finished month, so later months stay right."""
    if user.role != "admin":
        raise _err(403, "Only an admin can undo a finished reconciliation.")
    if recon.status != "finished":
        raise _err(409, "This reconciliation is not finished.")
    later = [r for r in _bank_recons(db, recon) if r.period_from > recon.period_to]
    if later:
        raise _err(409, f"{recon.bank_ledger} has a later reconciliation ({later[0].period_from} to {later[0].period_to}). "
                        "Undo or delete the later months first.")
    recon.status, recon.finished_by, recon.finished_at, recon.snapshot = "open", None, None, None
    db.commit()
    _audit(user, "BANK_RECON_UNDONE", recon, f"Finished reconciliation of {recon.bank_ledger} {recon.period_from} to {recon.period_to} opened again")


def delete_recon(db: Session, user: User, recon: BankRecon) -> None:
    """Remove an open reconciliation with its statements, lines and matches (Tally is not touched)."""
    if recon.status == "finished":
        raise _err(409, "A finished reconciliation cannot be deleted. Undo it first.")
    db.query(BankMatch).filter(BankMatch.recon_id == recon.id).delete(synchronize_session=False)
    db.query(BankLine).filter(BankLine.recon_id == recon.id).delete(synchronize_session=False)
    db.query(BankStatement).filter(BankStatement.recon_id == recon.id).delete(synchronize_session=False)
    db.delete(recon)
    db.commit()
    _audit(user, "BANK_RECON_DELETED", recon, f"Reconciliation of {recon.bank_ledger} {recon.period_from} to {recon.period_to} deleted")


def history(db: Session, company: str, ledger: str) -> List[Dict[str, Any]]:
    out = []
    for r in db.query(BankRecon).filter(BankRecon.status != "undone").all():
        if _key(r.company) != _key(company) or _key(r.bank_ledger) != _key(ledger):
            continue
        snap = json.loads(r.snapshot)["brs"] if r.snapshot else {}
        n_lines = db.query(BankLine).filter(BankLine.recon_id == r.id).count()
        out.append({"id": r.id, "period_from": r.period_from, "period_to": r.period_to, "status": r.status, "lines": n_lines,
                    "created_by": r.created_by, "finished_by": r.finished_by, "note": r.note or "",
                    "finished_at": r.finished_at.isoformat(timespec="seconds") if r.finished_at else None,
                    "books": snap.get("books"), "bank_closing": snap.get("bank_closing"), "unexplained": snap.get("unexplained")})
    out.sort(key=lambda r: r["period_to"], reverse=True)
    return out


def _rs(v: Any) -> str:
    """'Rs. 4,96,650.00': Indian digit grouping, as on every TallyFlow screen."""
    from backend.app.services.tds_engine import money
    t = money(str(round(float(v or 0), 2)))
    return t if "." in t.split("Rs. ")[-1] else t + ".00"


def check(db: Session, recon: BankRecon) -> Dict[str, Any]:
    """A finished month against Tally now: entries it relied on that were deleted or changed, and a books balance that
    moved (an entry added, changed or deleted on or before the month's end after it was finished)."""
    if recon.status != "finished" or not recon.snapshot:
        raise _err(409, "Only a finished reconciliation can be checked.")
    snap = json.loads(recon.snapshot)
    tally_gateway.forget_company_reads(recon.company)   # what Tally has now, not a read from a few seconds ago
    now = {e["master_id"]: e for e in entries(recon, start_of(db, recon))}
    problems = []
    for mid, was in snap.get("entries", {}).items():
        e = now.get(mid)
        label = f"{was.get('type', '')} {was.get('number', '')}".strip()
        if e is None:
            problems.append({"master_id": mid, "what": "deleted", "text": f"{label} of {was.get('date')} ({_rs(float(was.get('amount') or 0))}) is no longer in Tally."})
        elif bm.paise(e["amount"]) != bm.paise(was.get("amount")) or e["date"] != was.get("date") or e["direction"] != was.get("direction"):
            problems.append({"master_id": mid, "what": "changed", "text": f"{label} was changed in Tally: {_rs(float(was.get('amount') or 0))} on "
                             f"{was.get('date')} is now {_rs(e['amount'])} on {e['date']}."})
    try:
        from src.tally_service import ledger_balance_on
        books = ledger_balance_on(recon.company, recon.bank_ledger, recon.period_to, tally_gateway._tally_host(), tally_gateway._tally_port())
    except Exception:  # noqa: BLE001
        books = None
    if books is not None and snap.get("books") is not None and bm.paise(books) != bm.paise(snap["books"]):
        problems.append({"master_id": None, "what": "balance", "text": f"The balance in Tally on {recon.period_to} is now {_rs(books)}; it was "
                         f"{_rs(snap['books'])} when the month was finished. An entry on or before that date was added, changed or deleted."})
    return {"id": recon.id, "bank_ledger": recon.bank_ledger, "period_from": recon.period_from, "period_to": recon.period_to,
            "ok": not problems, "problems": problems}


def check_all(db: Session, company: str) -> List[Dict[str, Any]]:
    """Every finished month of the company, checked against Tally (Tally is read once per bank and month)."""
    rs = [r for r in db.query(BankRecon).filter(BankRecon.status == "finished").all() if _key(r.company) == _key(company)]
    rs.sort(key=lambda r: (r.bank_ledger, r.period_to))
    return [check(db, r) for r in rs]


def to_pdf(rep: Dict[str, Any]) -> bytes:
    """The BRS as a PDF (A4), like the other TallyFlow reports."""
    import io
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    def dmy(d: Any) -> str:
        return f"{d[8:10]}-{d[5:7]}-{d[:4]}" if isinstance(d, str) and len(d) >= 10 else (d or "")

    def rs(v: Any) -> str:
        return "" if v is None else _rs(v).replace("Rs. ", "")

    st = getSampleStyleSheet()
    small = st["BodyText"].clone("small", fontSize=8, leading=10)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=14 * mm, bottomMargin=14 * mm,
                            title=f"BRS {rep['bank_ledger']} {rep['period_to']}")
    state = "Finished" + (f" by {rep['finished_by']} on {dmy((rep.get('finished_at') or '')[:10])}" if rep.get("finished_by") else "") \
        if rep["status"] == "finished" else "Draft (not finished)"
    story = [Paragraph(f"Bank Reconciliation Statement", st["Title"]),
             Paragraph(f"{rep['company']} &nbsp;|&nbsp; {rep['bank_ledger']} &nbsp;|&nbsp; {dmy(rep['period_from'])} to {dmy(rep['period_to'])}", st["Normal"]),
             Paragraph(state, small), Spacer(1, 6 * mm)]
    t = rep["totals"]
    rows = [["", "Rs."],
            ["Balance as per books (Tally) on " + dmy(rep["period_to"]), rs(rep.get("books"))],
            ["Add: cheques / payments issued but not presented", rs(t["issued_not_presented"])],
            ["Less: deposits not yet credited by the bank", rs(t["deposits_not_credited"])],
            ["Add: credited by the bank, not in books", rs(t["bank_only_in"])],
            ["Less: debited by the bank, not in books", rs(t["bank_only_out"])],
            ["Balance as per bank (worked out)", rs(rep.get("expected_bank"))],
            ["Balance as per bank statement", rs(rep.get("bank_closing"))],
            ["Difference not explained", rs(rep.get("unexplained"))]]
    tb = Table(rows, colWidths=[130 * mm, 40 * mm])
    tb.setStyle(TableStyle([("FONT", (0, 0), (-1, 0), "Helvetica-Bold"), ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                            ("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.grey), ("LINEABOVE", (0, 6), (-1, 6), 0.6, colors.grey),
                            ("FONT", (0, 6), (-1, 8), "Helvetica-Bold"), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                            ("TEXTCOLOR", (0, 8), (-1, 8), colors.red if abs(rep.get("unexplained") or 0) >= 0.01 else colors.darkgreen)]))
    story += [tb, Spacer(1, 4 * mm)]
    if rep.get("note"):
        story += [Paragraph(f"<b>Note:</b> {rep['note']}", small), Spacer(1, 3 * mm)]

    def section(title: str, head: List[str], body: List[List[Any]], widths: List[float]) -> None:
        if not body:
            return
        story.append(Paragraph(title, st["Heading4"]))
        data = [head] + [[Paragraph(str(c), small) if i in (1, 2) else c for i, c in enumerate(r)] for r in body]
        tbl = Table(data, colWidths=[w * mm for w in widths], repeatRows=1)
        tbl.setStyle(TableStyle([("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8), ("FONT", (0, 1), (-1, -1), "Helvetica", 8),
                                 ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF2F7")), ("ALIGN", (-1, 0), (-1, -1), "RIGHT"),
                                 ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#DDDDDD"))]))
        story.extend([tbl, Spacer(1, 4 * mm)])

    def ents(lst: List[Dict[str, Any]]) -> List[List[Any]]:
        return [[dmy(e["date"]), f"{e.get('type', '')} {e.get('number', '')}" + (" (stale, over 90 days)" if e.get("stale") else ""),
                 e.get("party") or "", ", ".join(e.get("refs") or []), rs(e["amount"])] for e in lst]

    def lns(lst: List[Dict[str, Any]]) -> List[List[Any]]:
        return [[dmy(x["date"]), x["narration"], x.get("why") or "", x.get("ref") or "", rs(x["amount"])] for x in lst]

    section("Cheques / payments issued but not presented", ["Date", "Tally entry", "Party", "UTR / cheque", "Rs."], ents(rep["issued_not_presented"]), [20, 42, 50, 36, 26])
    section("Deposits not yet credited", ["Date", "Tally entry", "Party", "UTR / cheque", "Rs."], ents(rep["deposits_not_credited"]), [20, 42, 50, 36, 26])
    section("Credited by the bank, not in books", ["Date", "Narration", "Why", "Reference", "Rs."], lns(rep["bank_only_in"]), [20, 62, 42, 24, 26])
    section("Debited by the bank, not in books", ["Date", "Narration", "Why", "Reference", "Rs."], lns(rep["bank_only_out"]), [20, 62, 42, 24, 26])
    doc.build(story)
    return buf.getvalue()


# ----------------------------------------------------------------------------- Excel and audit

def to_xlsx(rv: Dict[str, Any]) -> bytes:
    from backend.app.services import excel_export as xl
    status = {"matched": "Matched", "suggested": "Suggested", "bank_only": "Bank only", "explained": "Explained"}
    lines = []
    for x in rv["lines"]:
        ents = (x["match"] or {}).get("entries") or []
        lines.append([xl.dmy(x["date"]), x["narration"], x["ref"], x["out"] or None, x["in"] or None, x["balance"], status[x["status"]],
                      ", ".join(f"{e.get('type', '')} {e.get('number', '')}".strip() for e in ents),
                      (x["match"] or {}).get("how") or x.get("explained") or ""])
    books = [[xl.dmy(e["date"]), f"{e['type']} {e['number']}", e["party"], ", ".join(e["refs"]),
              e["amount"] if e["direction"] == "out" else None, e["amount"] if e["direction"] == "in" else None,
              e.get("age_days"), "Stale (over 90 days)" if e.get("stale") and e["direction"] == "out" else ""] for e in rv["books_only"]]
    b = rv["bridge"]
    brs = [["Balance as per books (Tally)", b.get("books")], ["Add: cheques issued, not yet presented", b["issued_not_presented"]],
           ["Less: deposits not yet credited", b["deposits_not_credited"]], ["Add: credited by bank, not in books", b["bank_only_in"]],
           ["Less: debited by bank, not in books", b["bank_only_out"]], ["Balance as per bank (worked out)", b.get("expected_bank")],
           ["Balance as per bank statement", b.get("bank_closing")], ["Difference not explained", b.get("unexplained")]]
    title = [f"Bank reconciliation - {rv['company']} - {rv['bank_ledger']}", f"{xl.dmy(rv['period_from'])} to {xl.dmy(rv['period_to'])}" + (" (finished)" if rv["status"] == "finished" else " (draft)")]
    return xl.workbook(title, [
        ("BRS", ["", "Rs."], brs, [2], [44, 18]),
        ("Bank lines", ["Date", "Narration", "Reference", "Out", "In", "Balance", "Status", "Tally entry", "How / why"], lines, [4, 5, 6],
         [12, 60, 22, 14, 14, 14, 12, 22, 30]),
        ("Books only", ["Date", "Tally entry", "Party", "UTR / cheque", "Out", "In", "Days", "Note"], books, [5, 6], [12, 18, 30, 24, 14, 14, 8, 20]),
    ])


def _audit(user: User, action: str, recon: BankRecon, summary: str) -> None:
    from src.audit_service import log_activity
    try:
        log_activity(username=user.username, role=user.role, action=action, company=recon.company, target_ref=f"{recon.bank_ledger} {recon.period_from}",
                     diff_summary=summary, status="SUCCESS")
    except Exception:
        pass
