"""A large company (thousands of ledgers, groups inside groups, tens of thousands of vouchers) must stay correct and quick."""
import time

from backend.app.services import profit_loss as pl, trial_balance as tb
from backend.tests import large_company as big

FROM, TO = "2026-04-01", "2026-12-19"


def test_large_company_trial_balance_full_view_checks_and_speed():
    vs = big.vouchers(30_000)
    r = tb.build("Big", FROM, TO, big.tb_xml(vs), big.groups, FROM)
    assert r["totals"]["debit"] == r["totals"]["credit"] and all(r["checks"][k]["ok"] for k in ("balanced", "groups"))
    t0 = time.perf_counter()
    tb.add_full(r, vs, big.parents, big.groups)
    assert time.perf_counter() - t0 < 5
    assert r["full"]["checks"]["movement"]["ok"] and r["full"]["checks"]["opening"]["ok"], r["full"]["checks"]
    assert len(tb.to_xlsx(r, "full")) > 1000 and tb.to_pdf(r, "full").startswith(b"%PDF")


def test_large_company_a_group_click_equals_its_sub_groups():
    """Click-through on a group with many ledgers: its vouchers net to the sum of its sub-groups' and is quick."""
    vs = big.vouchers(30_000)
    t0 = time.perf_counter()
    names = pl.group_ledgers("Sundry Debtors", big.parents, big.groups)
    rows = pl.ledger_vouchers(vs, names)
    assert time.perf_counter() - t0 < 5 and len(names) > 1000 and rows
    subs = [g for g, p in big.groups if p == "Sundry Debtors"]
    total = sum(sum(r["amount"] for r in pl.ledger_vouchers(vs, pl.group_ledgers(g, big.parents, big.groups))) for g in subs)
    assert total == sum(r["amount"] for r in rows)


def test_vouchers_are_read_one_month_at_a_time(monkeypatch):
    """A year of vouchers in one request can outrun Tally's time limit; the gateway asks month by month and joins the answers."""
    from backend.app.services import tally_gateway as gw
    assert gw.month_chunks("2026-04-01", "2026-12-19")[0] == ("2026-04-01", "2026-04-30")
    assert gw.month_chunks("2026-04-01", "2026-12-19")[-1] == ("2026-12-01", "2026-12-19")
    assert len(gw.month_chunks("2026-04-01", "2027-03-31")) == 12 and gw.month_chunks("2026-02-10", "2026-02-20") == [("2026-02-10", "2026-02-20")]
    assert gw.month_chunks("2026-12-15", "2027-01-05") == [("2026-12-15", "2026-12-31"), ("2027-01-01", "2027-01-05")]
    asked = []

    def fake(company, date_from, date_to, host=None, port=None, timeout=300):
        asked.append((date_from, date_to))
        return [{"date": date_from, "number": date_from}]
    import src.tally_service as ts
    monkeypatch.setattr(ts, "get_gst_vouchers", fake)
    monkeypatch.setattr(gw, "ensure_tally_online", lambda: None)
    gw.clear_read_cache()
    out = gw.fetch_gst_vouchers("Big", "2026-04-01", "2026-06-15")
    assert asked == [("2026-04-01", "2026-04-30"), ("2026-05-01", "2026-05-31"), ("2026-06-01", "2026-06-15")]
    assert [v["number"] for v in out] == ["2026-04-01", "2026-05-01", "2026-06-01"]
    gw.fetch_gst_vouchers("Big", "2026-04-01", "2026-06-15")                      # months already over are kept: Tally is not asked again
    assert len(asked) == 3
    gw.clear_read_cache()
