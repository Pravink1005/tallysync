"""Money received or paid with no invoice / bill: a loan, the owner's own money, rent, salary, bank interest...

It is posted straight to the ledger the user chooses:
    money in :  Receipt  Dr Bank / Cash   Cr <ledger>
    money out:  Payment  Dr <ledger>      Cr Bank / Cash
(the other side being the user's own bank / cash account: a Contra). No invoice, no GST, no bill-wise entry.
Customers and suppliers are refused here: their money goes against an invoice / bill (or as an advance).
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Dict, List, Tuple

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.models import User
from backend.app.services import cash_limit, receipts, tally_gateway

TAG = "TF-DIRECT"
MODES = ("Cash", "UPI", "Bank Cheque", "Net Banking (NEFT)")
# where a NEW ledger may be created from this screen
NEW_GROUPS: List[str] = [
    "Capital Account", "Reserves & Surplus", "Current Assets", "Deposits (Asset)", "Loans & Advances (Asset)", "Stock-in-Hand",
    "Current Liabilities", "Duties & Taxes", "Provisions", "Direct Expenses", "Direct Incomes", "Fixed Assets",
    "Indirect Expenses", "Indirect Incomes", "Investments", "Loans (Liability)", "Secured Loans", "Unsecured Loans",
    "Misc. Expenses (ASSET)", "Purchase Accounts", "Sales Accounts", "Suspense A/c", "Branch / Divisions",
]
# never made or used from here: money accounts, customers and suppliers
NOT_HERE = {"bank accounts", "bank od a/c", "bank occ a/c", "cash-in-hand", "sundry debtors", "sundry creditors"}


class DirectEntryRequest(BaseModel):
    company: str
    direction: str = Field(..., pattern="^(in|out)$", description="in = money received, out = money paid")
    ledger: str = Field(..., min_length=1, max_length=120)
    amount: float = Field(..., gt=0)
    entry_date: str
    mode: str = "UPI"
    bank_account: str = ""
    reference: str = ""
    instrument_date: str = Field(default="", description="Date written on the cheque (YYYY-MM-DD); empty = the entry date")
    note: str = Field(default="", max_length=200)
    new_group: str = Field(default="", description="Set only to create the ledger: the Tally group it goes under")
    new_group_parent: str = Field(default="", description="Set only when new_group is a NEW group: the group it is made inside")


def _err(msg: str, code: int = 422) -> HTTPException:
    return HTTPException(code, msg)


def _key(s: str) -> str:
    return " ".join((s or "").split()).lower()


def resolve_new_group(masters: Dict[str, Any], raw_group: str, raw_parent: str = "") -> Tuple[str, str]:
    """Validate and resolve `(ledger_group, make_inside_parent)` for creating a new ledger.

    `make_inside_parent` is non-empty when `ledger_group` itself does not exist yet
    and must be created inside one of `NEW_GROUPS` first.
    """
    usable = {_key(g): g for g in NEW_GROUPS + list(masters.get("entry_groups") or [])}
    key = _key(raw_group)
    if key in usable:
        return usable[key], ""
    parent = next((g for g in NEW_GROUPS if _key(g) == _key(raw_parent)), "")
    if parent:
        clean = " ".join((raw_group or "").split())
        if not clean:
            raise _err("Choose the group for the new ledger from the list.")
        if _key(clean) in NOT_HERE | {_key(g) for g in masters.get("groups") or []}:
            raise _err(f"'{clean}' is already a group in Tally that cannot be used here. Type another name.")
        return clean, parent
    raise _err("Choose the group for the new ledger from the list.")


def create_group_if_needed(company: str, group_name: str, parent_group: str) -> None:
    """Create `group_name` inside `parent_group` in Tally when `parent_group` is set."""
    if not parent_group:
        return
    from src.tally_service import create_master_if_new
    made = tally_gateway.execute_tally_write(
        create_master_if_new, company, "GROUP", group_name, parent_group, False,
        tally_gateway._tally_host(), tally_gateway._tally_port())
    if not made.get("success") and "already exists" not in str(made.get("line_error") or "").lower():
        raise _err(f"Tally could not create the group '{group_name}': {made.get('line_error') or made.get('message')}", 400)


def post(db: Session, user: User, req: DirectEntryRequest) -> Dict[str, Any]:
    try:
        date.fromisoformat(req.entry_date)
    except ValueError:
        raise _err("The date must be YYYY-MM-DD.")
    if req.instrument_date:
        try:
            date.fromisoformat(req.instrument_date)
        except ValueError:
            raise _err("The cheque date must be YYYY-MM-DD.")
    if req.mode not in MODES:
        raise _err("Choose Cash, UPI, Bank Cheque or NEFT / RTGS.")
    amount = round(float(req.amount), 2)
    if amount <= 0:
        raise _err("The amount must be more than 0.")
    ref = req.reference.strip()
    if req.mode != "Cash":
        if not ref:
            raise _err("Type the UTR or cheque number: a bank entry needs one.")
        if req.mode == "UPI" and (len(ref) != 12 or not ref.isalnum()):
            raise _err("The UPI reference must be 12 letters / digits.")
        if req.mode.startswith("Net Banking") and (len(ref) < 8 or not re.match(r"^[A-Za-z0-9_-]+$", ref)):
            raise _err("The NEFT / RTGS reference must be at least 8 letters / digits.")
    elif req.direction == "out":
        limit = cash_limit.get_rule(db)["single_limit"]
        if amount > limit:
            raise _err(f"One cash payment cannot be more than Rs. {limit:,.0f}. Pay it from the bank.")
    elif amount >= receipts.get_rules(db)["cash_limit"]:
        raise _err(f"Cash of Rs. {receipts.get_rules(db)['cash_limit']:,.0f} or more cannot be received (Income Tax s.269ST). Take it into the bank.")

    tally_gateway.ensure_tally_online()
    m = tally_gateway.fetch_masters(req.company)
    names = {_key(n): n for n in m.get("all_ledgers") or []}
    banks = {_key(n): n for n in m.get("bank_ledgers") or []}
    cash = {_key(n): n for n in m.get("cash") or []}
    if req.mode == "Cash":
        money = cash.get(_key(req.bank_account)) or next(iter(cash.values()), "Cash")
    else:
        money = banks.get(_key(req.bank_account))
        if not money:
            raise _err("Choose the bank account.")
    ledger = " ".join(req.ledger.split())
    parties = {_key(n): "customer" for n in m.get("customers") or []}
    parties.update({_key(n): "supplier" for n in m.get("vendors") or []})
    if _key(ledger) in parties:
        kind = parties[_key(ledger)]
        raise _err(f"'{names.get(_key(ledger), ledger)}' is a {kind}. Record it against their {'invoice' if kind == 'customer' else 'bill'} "
                   f"(or as an advance), not here.")
    new_group = make_inside = ""
    if _key(ledger) in names:
        ledger = names[_key(ledger)]
    elif req.new_group:
        new_group, make_inside = resolve_new_group(m, req.new_group, req.new_group_parent)
    else:
        raise _err(f"'{ledger}' is not a ledger in {req.company} in Tally. To create it, choose the group it goes under.")
    if _key(ledger) == _key(money):
        raise _err("The ledger and the bank / cash account are the same.")
    contra = _key(ledger) in banks or _key(ledger) in cash

    from src.tally_service import post_bank_entry
    create_group_if_needed(req.company, new_group, make_inside)
    note = " ".join(req.note.split())
    narration = f"{'Received' if req.direction == 'in' else 'Paid'} with no {'invoice' if req.direction == 'in' else 'bill'}: {note or ledger}"
    if ref:
        narration += f" ({req.mode} {ref})"
    res = tally_gateway.execute_tally_write(
        post_bank_entry, req.company, req.entry_date, money, req.direction, amount, ledger, reference=ref, narration=narration,
        contra=contra, new_ledger_group=new_group, bank_details=req.mode != "Cash", tag=TAG,
        instrument_mode=req.mode, instrument_date=req.instrument_date,
        host=tally_gateway._tally_host(), port=tally_gateway._tally_port())
    if not res.get("success") or not res.get("master_id"):
        why = res.get("message") or "Tally did not accept the entry."
        raise _err(f"Tally did not accept the entry: {why}", 400)
    tally_gateway.forget_company_reads(req.company)
    try:
        from src.audit_service import log_activity
        log_activity(username=user.username, role=user.role, action="DIRECT_ENTRY_POSTED", company=req.company, target_ref=ledger,
                     diff_summary=f"{res['vch_type']} with no {'invoice' if req.direction == 'in' else 'bill'}: Rs. {amount:,.2f} "
                                  f"{ledger} / {money} (Tally MasterID {res['master_id']})", status="SUCCESS")
    except Exception:  # noqa: BLE001 - the entry is in Tally; a log failure must not say otherwise
        pass
    return {"success": True, "vch_type": res["vch_type"], "master_id": str(res["master_id"]), "ledger": ledger, "money": money,
            "amount": amount, "new_ledger": bool(new_group),
            "message": f"{res['vch_type']} of Rs. {amount:,.2f} saved in Tally: {ledger}" + (" (new ledger)" if new_group else "")}
