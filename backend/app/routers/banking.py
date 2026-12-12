"""Bank reconciliation: bank accounts, statements (read / add / remove), matching with Tally, the user's decisions, Excel."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.deps import get_current_active_user, require_permission, verify_company_scope
from backend.app.models import User
from backend.app.services import bank_recon as rc
from backend.app.services import direct_entry

router = APIRouter(prefix="/api/banking", tags=["Bank reconciliation"])
PERM = require_permission("bank_reconcile")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _mapping(text: Optional[str]) -> Optional[Dict[str, int]]:
    if not text:
        return None
    try:
        m = {k: int(v) for k, v in json.loads(text).items() if v is not None and str(v) != ""}
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(422, "The column choice could not be read.")
    if "date" not in m or not (("out" in m and "in" in m) or "amount" in m):
        raise HTTPException(422, "Choose at least the date column, and money out + money in (or one amount column).")
    return m


async def _read(file: UploadFile) -> bytes:
    content = await file.read()
    if len(content) > 15 * 1024 * 1024:
        raise HTTPException(413, "The file is bigger than 15 MB. Download a shorter period.")
    return content


@router.get("/accounts")
def accounts(company: str = Query(...), current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """The company's bank ledgers in Tally, their balance and how far they are reconciled."""
    verify_company_scope(company, current_user)
    return {"company": company, "accounts": rc.accounts(db, company)}


class NewBank(BaseModel):
    company: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1, max_length=120)
    opening: float = 0.0


@router.post("/accounts", status_code=201)
def add_account(body: NewBank, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Create the company's bank ledger in Tally (group Bank Accounts) with its opening balance, so a statement can be read against it."""
    if current_user.role != "admin" and (current_user.permissions or "").strip() != "ALL":
        raise HTTPException(403, "Only an administrator can create a bank account (a new ledger) in Tally.")
    verify_company_scope(body.company, current_user)
    return rc.add_account(db, current_user, body.company, body.name, body.opening)


@router.post("/direct-entry", status_code=201)
def post_direct_entry(body: direct_entry.DirectEntryRequest, current_user: User = Depends(get_current_active_user),
                      db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Money received or paid with no invoice / bill, posted straight to a ledger (needs the Receipt or Payment permission)."""
    require_permission("receive_payment" if body.direction == "in" else "pay_bill")(current_user)
    verify_company_scope(body.company, current_user)
    return direct_entry.post(db, current_user, body)


@router.post("/statement-opening")
async def statement_opening(company: str = Form(...), file: UploadFile = File(...), current_user: User = Depends(PERM)) -> Dict[str, Any]:
    """The balance a statement starts from, to suggest as the opening balance of a new bank ledger. Nothing is saved."""
    verify_company_scope(company, current_user)
    return rc.statement_opening(await _read(file), file.filename or "")


@router.get("/ledgers")
def ledgers(company: str = Query(...), current_user: User = Depends(PERM)) -> Dict[str, Any]:
    """Ledgers a bank line can be posted to: every ledger, its Tally groups, and the bank / cash accounts (for a transfer)."""
    verify_company_scope(company, current_user)
    from backend.app.services import tally_gateway
    m = tally_gateway.fetch_masters(company)
    return {
        "all_ledgers": sorted(m.get("all_ledgers") or []),
        "bank_ledgers": sorted(m.get("bank_ledgers") or []),
        "cash": sorted(m.get("cash") or []),
        "entry_groups": list(m.get("entry_groups") or []),
        "groups": sorted(m.get("groups") or []),
        "ledger_groups": {n: d.get("parent") or "" for n, d in (m.get("ledger_details") or {}).items() if d.get("parent")},
    }


@router.post("/preview")
async def preview(company: str = Form(...), bank_ledger: str = Form(...), period_from: str = Form(...), period_to: str = Form(...),
                  mapping: Optional[str] = Form(None), file: UploadFile = File(...),
                  current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Read a statement without saving it: the columns found, the first lines and the checks."""
    verify_company_scope(company, current_user)
    return rc.preview(db, company, bank_ledger, await _read(file), file.filename or "", (period_from, period_to), _mapping(mapping))


@router.post("/reconciliations")
async def start(company: str = Form(...), bank_ledger: str = Form(...), period_from: str = Form(...), period_to: str = Form(...),
                mapping: Optional[str] = Form(None), file: UploadFile = File(...),
                current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Add a statement to the bank's reconciliation of that period (made if there is none) and match it with Tally."""
    verify_company_scope(company, current_user)
    content = await _read(file)
    recon = rc.open_recon(db, current_user, company, bank_ledger, period_from, period_to)
    added = rc.add_statement(db, current_user, recon, content, file.filename or "", _mapping(mapping))
    return {**rc.review(db, recon), "added": added}


@router.get("/reconciliations/{recon_id}")
def one(recon_id: str, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    return rc.review(db, rc.get(db, current_user, recon_id))


@router.post("/reconciliations/{recon_id}/rematch")
def rematch(recon_id: str, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Match again with Tally as it is now (the user's own matches and explanations stay)."""
    recon = rc.get(db, current_user, recon_id)
    rc._check_open(recon)
    rc.rematch(db, recon)
    return rc.review(db, recon)


@router.delete("/reconciliations/{recon_id}/statements/{statement_id}")
def drop_statement(recon_id: str, statement_id: str, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    recon = rc.get(db, current_user, recon_id)
    rc.delete_statement(db, current_user, recon, statement_id)
    return rc.review(db, recon)


class Accept(BaseModel):
    match_ids: List[int] = Field(..., min_length=1)


class Link(BaseModel):
    line_ids: List[int] = Field(..., min_length=1)
    master_ids: List[str] = Field(..., min_length=1)


class Explain(BaseModel):
    reason: str = Field("", max_length=300)


@router.post("/reconciliations/{recon_id}/accept")
def accept(recon_id: str, body: Accept, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    recon = rc.get(db, current_user, recon_id)
    rc.accept(db, current_user, recon, body.match_ids)
    return rc.review(db, recon)


@router.post("/reconciliations/{recon_id}/link")
def link(recon_id: str, body: Link, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    recon = rc.get(db, current_user, recon_id)
    rc.link(db, current_user, recon, body.line_ids, body.master_ids)
    return rc.review(db, recon)


@router.delete("/reconciliations/{recon_id}/matches/{match_id}")
def unlink(recon_id: str, match_id: int, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    recon = rc.get(db, current_user, recon_id)
    rc.unlink(db, current_user, recon, match_id)
    return rc.review(db, recon)


@router.put("/reconciliations/{recon_id}/lines/{line_id}/explain")
def explain(recon_id: str, line_id: int, body: Explain, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    recon = rc.get(db, current_user, recon_id)
    rc.explain(db, current_user, recon, line_id, body.reason)
    return rc.review(db, recon)


@router.get("/reconciliations/{recon_id}/lines/{line_id}/candidates")
def candidates(recon_id: str, line_id: int, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    return {"entries": rc.candidates(db, rc.get(db, current_user, recon_id), line_id)}


@router.get("/reconciliations/{recon_id}/excel")
def excel(recon_id: str, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Response:
    recon = rc.get(db, current_user, recon_id)
    name = "".join(c if c.isalnum() or c in "._-" else "_" for c in f"Bank_reconciliation_{recon.bank_ledger}_{recon.period_from}_{recon.period_to}.xlsx")
    rv = rc.review(db, recon)
    if recon.status == "finished" and recon.snapshot:     # a finished month: its BRS figures as they were when finished
        snap = json.loads(recon.snapshot)["brs"]
        rv["bridge"].update({k: snap.get(k) for k in ("books", "bank_closing", "expected_bank", "unexplained")}, **snap["totals"])
    return Response(rc.to_xlsx(rv), media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ----------------------------------------------------------------------------- phase 2 and 3

class PostLine(BaseModel):
    kind: str = Field(..., pattern="^(charges|interest|contra|other)$")
    ledger: str = Field("", max_length=200)
    gst_rate: float = Field(0, ge=0, le=28)
    gst_kind: str = Field("intra", pattern="^(intra|inter)$")
    date: str = Field("", max_length=10)
    narration: str = Field("", max_length=200)
    new_group: str = Field("", max_length=120)
    new_group_parent: str = Field("", max_length=120)


class Finish(BaseModel):
    note: str = Field("", max_length=500)
    bank_closing: Optional[float] = None


class PostBulk(BaseModel):
    line_ids: List[int] = Field(..., min_length=1)
    kind: str = Field(..., pattern="^(charges|interest|contra|other)$")
    ledger: str = Field("", max_length=200)
    gst_rate: float = Field(0, ge=0, le=28)
    gst_kind: str = Field("intra", pattern="^(intra|inter)$")
    new_group: str = Field("", max_length=120)
    new_group_parent: str = Field("", max_length=120)


@router.post("/reconciliations/{recon_id}/post-bulk")
def post_bulk(recon_id: str, body: PostBulk, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Post several bank-only lines together to one ledger / charges / interest / contra (undoable as one batch)."""
    recon = rc.get(db, current_user, recon_id)
    verify_company_scope(recon.company, current_user)
    out = rc.post_bulk(db, current_user, recon, body.line_ids, body.kind, body.ledger, body.gst_rate,
                       body.gst_kind, body.new_group, body.new_group_parent)
    return {**rc.review(db, recon), "bulk": out}


@router.post("/reconciliations/{recon_id}/lines/{line_id}/post")
def post_line(recon_id: str, line_id: int, body: PostLine, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Post a bank-only line into Tally (charges, interest, a transfer, another ledger) and match it with the new entry."""
    recon = rc.get(db, current_user, recon_id)
    posted = rc.post_line(db, current_user, recon, line_id, body.kind, body.ledger, body.gst_rate, body.gst_kind,
                          body.date, body.narration, body.new_group, body.new_group_parent)
    return {**rc.review(db, recon), "posted": posted}


class ReceiveLine(BaseModel):
    customer: str = Field(..., min_length=1)
    invoice_ref: str = ""
    date: str = ""
    writeoff: float = Field(0.0, ge=0)
    roundoff: float = Field(0.0, ge=0)


@router.post("/reconciliations/{recon_id}/lines/{line_id}/receive")
def receive_line(recon_id: str, line_id: int, body: ReceiveLine, current_user: User = Depends(require_permission("receive_payment")),
                 _bank: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """A customer's deposit not in Tally: post the Receipt against the invoice (with the bank line's UTR) and match it."""
    from backend.app.deps import verify_company_scope
    recon = rc.get(db, current_user, recon_id)
    verify_company_scope(recon.company, current_user)
    posted = rc.receive_line(db, current_user, recon, line_id, body.customer, body.invoice_ref, body.date, body.writeoff, body.roundoff)
    return {**rc.review(db, recon), "posted": posted}


def _money_perm(user: User, direction: str) -> None:
    """Money in settles invoices (needs Receive Payment); money out settles bills (needs Pay Bill)."""
    perm = "receive_payment" if direction == "in" else "pay_bill"
    if user.role == "admin" or (user.permissions or "").strip() == "ALL":
        return
    if perm not in [p.strip().lower() for p in (user.permissions or "").split(",") if p.strip()]:
        raise HTTPException(403, f"Access Denied: Account lacks required permission '{perm}'")


@router.get("/reconciliations/{recon_id}/settle-plan")
def settle_plan(recon_id: str, direction: str = Query("in", pattern="^(in|out)$"), current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Each deposit (direction=in) or payment (direction=out) not in Tally, with the open invoice / bill it settles (when sure). Nothing is posted."""
    _money_perm(current_user, direction)
    recon = rc.get(db, current_user, recon_id)
    verify_company_scope(recon.company, current_user)
    return rc.settle_plan(db, recon) if direction == "in" else rc.pay_plan(db, recon)


class Settle(BaseModel):
    line_ids: List[int] = Field(..., min_length=1)
    direction: str = Field("in", pattern="^(in|out)$")


@router.post("/reconciliations/{recon_id}/settle")
def settle(recon_id: str, body: Settle, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Post the Receipts (direction=in) or Payments (direction=out) of the chosen lines against their invoices / bills."""
    _money_perm(current_user, body.direction)
    recon = rc.get(db, current_user, recon_id)
    verify_company_scope(recon.company, current_user)
    out = rc.settle(db, current_user, recon, body.line_ids) if body.direction == "in" else rc.settle_out(db, current_user, recon, body.line_ids)
    return {**rc.review(db, recon), "settled": out}


@router.get("/reconciliations/{recon_id}/unmatched-template")
def unmatched_template(recon_id: str, kind: str = Query("both", pattern="^(in|out|both)$"), current_user: User = Depends(PERM),
                       db: Session = Depends(get_db)) -> Response:
    """An Excel file of the bank lines with no match (deposits and payments) to fill in with who they are for, then import."""
    from backend.app.services import bank_import
    recon = rc.get(db, current_user, recon_id)
    verify_company_scope(recon.company, current_user)
    body, counts = bank_import.template_bytes(db, recon, kind)
    safe = "".join(ch if ch.isalnum() else "_" for ch in recon.bank_ledger)[:40] or "bank"
    what = {"in": "Invoices_Money_In", "out": "Bills_Money_Out"}.get(kind, "No_Match")
    filename = f"TallyFlow_{what}_{safe}_{recon.period_from}_{recon.period_to}.xlsx"
    return Response(content=body, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"',
                             "X-In-Rows": str(counts["in"]), "X-Out-Rows": str(counts["out"]),
                             "Access-Control-Expose-Headers": "Content-Disposition, X-In-Rows, X-Out-Rows"})


@router.post("/reconciliations/{recon_id}/unmatched-import")
async def unmatched_import(recon_id: str, file: UploadFile = File(...), post: bool = Form(False), current_user: User = Depends(PERM),
                           db: Session = Depends(get_db)) -> Dict[str, Any]:
    """The filled template. post=false: every row checked, nothing posted. post=true: each ready row's invoice / bill and then its Receipt /
    Payment are posted, and the bank line is matched."""
    from backend.app.services import bank_import
    recon = rc.get(db, current_user, recon_id)
    verify_company_scope(recon.company, current_user)
    content = await _read(file)
    if not post:
        return {**bank_import.check(db, current_user, recon, content), "id": recon.id}
    out = bank_import.post(db, current_user, recon, content)
    return {**rc.review(db, recon), "imported": out}


class SettleLedgers(BaseModel):
    line_ids: List[int] = Field(..., min_length=1)
    direction: str = Field("in", pattern="^(in|out)$")


@router.post("/reconciliations/{recon_id}/settle-ledgers")
def settle_ledgers(recon_id: str, body: SettleLedgers, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Post lines to the ledger TallyFlow remembers for their payer / payee (salary, rent, capital...)."""
    recon = rc.get(db, current_user, recon_id)
    verify_company_scope(recon.company, current_user)
    out = rc.settle_ledgers(db, current_user, recon, body.line_ids, body.direction)
    return {**rc.review(db, recon), "settled": out}


class Split(BaseModel):
    customer: str = Field(..., min_length=1)
    allocations: List[Dict[str, Any]] = Field(..., min_length=2)
    date: str = ""


@router.post("/reconciliations/{recon_id}/lines/{line_id}/receive-split")
def receive_split(recon_id: str, line_id: int, body: Split, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """One deposit for several invoices: one Receipt per invoice, the amounts adding up to the deposit."""
    _money_perm(current_user, "in")
    recon = rc.get(db, current_user, recon_id)
    verify_company_scope(recon.company, current_user)
    posted = rc.receive_split(db, current_user, recon, line_id, body.customer, body.allocations, body.date)
    return {**rc.review(db, recon), "posted": posted}


@router.get("/reconciliations/{recon_id}/batches")
def batches(recon_id: str, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    recon = rc.get(db, current_user, recon_id)
    verify_company_scope(recon.company, current_user)
    return {"batches": rc.batches(db, recon)}


@router.post("/reconciliations/{recon_id}/batches/{batch_id}/undo")
def undo_batch(recon_id: str, batch_id: str, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Delete in Tally every voucher one batch posted (each by its MasterID) and match again."""
    recon = rc.get(db, current_user, recon_id)
    verify_company_scope(recon.company, current_user)
    b = next((x for x in rc.batches(db, recon) if x["id"] == batch_id), None)
    if b is not None and b.get("kind") in ("deposits", "payments"):
        _money_perm(current_user, b.get("direction") or "in")
    out = rc.undo_batch(db, current_user, recon, batch_id)
    return {**rc.review(db, recon), "undone": out}


@router.get("/remembered")
def remembered(company: str = Query(...), current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """What TallyFlow remembers for this company: which payer pays for which customer, which payee goes to which ledger."""
    verify_company_scope(company, current_user)
    return rc.remembered(db, company)


@router.delete("/remembered")
def forget(company: str = Query(...), what: str = Query(..., pattern="^(payer|ledger)$"), key: str = Query(...),
           current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    verify_company_scope(company, current_user)
    rc.forget(db, current_user, company, what, key)
    return rc.remembered(db, company)


class PayLine(BaseModel):
    vendor: str = Field(..., min_length=1)
    bill_ref: str = ""
    date: str = ""


@router.post("/reconciliations/{recon_id}/lines/{line_id}/pay")
def pay_line(recon_id: str, line_id: int, body: PayLine, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """A supplier payment not in Tally: post the Payment against the bill (with the bank line's UTR) and match it."""
    _money_perm(current_user, "out")
    recon = rc.get(db, current_user, recon_id)
    verify_company_scope(recon.company, current_user)
    posted = rc.pay_line(db, current_user, recon, line_id, body.vendor, body.bill_ref, body.date)
    return {**rc.review(db, recon), "posted": posted}


@router.post("/reconciliations/{recon_id}/finish")
def finish(recon_id: str, body: Finish, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    recon = rc.get(db, current_user, recon_id)
    rc.finish(db, current_user, recon, body.note, body.bank_closing)
    return rc.review(db, recon)


@router.delete("/reconciliations/{recon_id}/finish")
def undo_finish(recon_id: str, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    recon = rc.get(db, current_user, recon_id)
    rc.undo_finish(db, current_user, recon)
    return rc.review(db, recon)


@router.delete("/reconciliations/{recon_id}")
def delete(recon_id: str, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    rc.delete_recon(db, current_user, rc.get(db, current_user, recon_id))
    return {"deleted": recon_id}


@router.get("/history")
def history(company: str = Query(...), bank_ledger: str = Query(...), current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    verify_company_scope(company, current_user)
    return {"reconciliations": rc.history(db, company, bank_ledger)}


@router.get("/check")
def check(company: str = Query(...), current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Every finished month of the company against Tally now: entries deleted or changed since it was finished."""
    verify_company_scope(company, current_user)
    res = rc.check_all(db, company)
    return {"checked": len(res), "problems": [r for r in res if not r["ok"]]}


@router.get("/reconciliations/{recon_id}/brs")
def brs(recon_id: str, format: str = Query("json", pattern="^(json|pdf)$"), current_user: User = Depends(PERM), db: Session = Depends(get_db)):
    """The bank reconciliation statement (a finished month's as it was when finished), on screen or as a PDF."""
    recon = rc.get(db, current_user, recon_id)
    rep = rc.report(db, recon)
    if format == "json":
        return rep
    name = "".join(c if c.isalnum() or c in "._-" else "_" for c in f"BRS_{recon.bank_ledger}_{recon.period_to}.pdf")
    return Response(rc.to_pdf(rep), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})
