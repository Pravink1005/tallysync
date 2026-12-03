"""Bank reconciliation: bank accounts, statements (read / add / remove), matching with Tally, the user's decisions, Excel."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.deps import require_permission, verify_company_scope
from backend.app.models import User
from backend.app.services import bank_recon as rc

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


@router.get("/ledgers")
def ledgers(company: str = Query(...), current_user: User = Depends(PERM)) -> Dict[str, Any]:
    """Ledgers a bank line can be posted to: every ledger, and the bank / cash accounts (for a transfer)."""
    verify_company_scope(company, current_user)
    from backend.app.services import tally_gateway
    m = tally_gateway.fetch_masters(company)
    return {"all_ledgers": m.get("all_ledgers") or [], "bank_ledgers": m.get("bank_ledgers") or [], "cash": m.get("cash") or []}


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


class Finish(BaseModel):
    note: str = Field("", max_length=500)
    bank_closing: Optional[float] = None


@router.post("/reconciliations/{recon_id}/lines/{line_id}/post")
def post_line(recon_id: str, line_id: int, body: PostLine, current_user: User = Depends(PERM), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Post a bank-only line into Tally (charges, interest, a transfer, another ledger) and match it with the new entry."""
    recon = rc.get(db, current_user, recon_id)
    posted = rc.post_line(db, current_user, recon, line_id, body.kind, body.ledger, body.gst_rate, body.gst_kind, body.date, body.narration)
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
