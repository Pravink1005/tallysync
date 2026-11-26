# TDS in TallyFlow: user guide

For accountants and the Chartered Accountant who reviews the books. TDS is under the Income-tax Act, 2025, section 393.

> **Before first use.** The rates and limits in TallyFlow come from a compiled reference, not the Act. Your CA must check them
> (Settings, then **TDS master**) and tick **CA verified** on each section you use. Until then every bill carries a warning.
> Try TDS on a **test company** in Tally first: the voucher shape has not yet been checked against a live Tally.

## 1. Switch it on (administrator)

1. **Settings, Rules, "TDS on supplier bills"**: tick **Use TDS for this company**. It is off by default, and while it is off
   bills are posted exactly as before.
2. Decide the two CA questions on the same card:
   - **Catch-up**: when a supplier crosses a yearly limit, also deduct on the payments made earlier in the year (on by default).
   - **Rounding**: nearest rupee (default) or paise.
3. Tick the purchase-of-goods box only if your CA says the company is a buyer covered by the 0.1% rule.
4. **TDS master**: review and verify every section you use. You can add a custom section, and hide or show whole schedules.

## 2. Supplier PAN (the "Supplier PAN" tab)

Enter each supplier's **PAN**. It is checked as you type (AAAAA9999A; the 4th letter shows Individual, Company, HUF, Firm and so on,
which fills in the supplier type). Several supplier names can share one PAN: their payments are added together for the yearly limits.

Also here: a **default section** for the supplier, a **lower-deduction certificate** (rate and dates), and a **Form 15G/15H**
declaration where the law allows one.

A supplier **without a PAN** is taxed at the higher rate. Get the PAN.

## 3. Entering a bill

When TDS is on, Add Bill shows **GST included in the amount** and a **TDS** panel. You must choose one:

| Choice | Use it when | Result |
|---|---|---|
| **Deduct TDS** | tax applies | pick the Schedule, then the Category. The panel shows the rate, the limit, the PAN's year total, the TDS, what you pay the supplier, and **why** |
| **No TDS: exempt** | a 393(4) to (11) exemption applies | pick the exemption; it is saved as the reason |
| **Not applicable** | TDS does not apply (for example a refund) | type the reason (3 letters or more) |

TDS is worked out on the amount **before GST** (GST shown separately on the invoice). The Tally voucher is:
the item debited with the full amount, the supplier credited with the amount **less TDS**, and a **TDS Payable** ledger (under
Duties & Taxes) credited with the tax. So the supplier's balance in Tally is what you actually owe them.

**Every bill gets a decision, including "no TDS"**, saved with its reason: *Deducted*, *Below threshold*, *Exempt* or *Not applicable*.

Optional on a bill: **a different rate** (a reason is required) and **company bears the tax** (gross-up: the supplier gets the full amount).

### How the year total is counted

The yearly limits are about the supplier's whole tax year (1 April to 31 March). TallyFlow reads the supplier's vouchers from Tally
and adds TallyFlow's own records:

- Bills entered **directly in Tally** are counted at their full amount, **GST included** (TallyFlow does not know their GST). The panel says so.
- A record whose bill was **deleted in Tally** is not counted, and the panel says so.
- If **Tally cannot be read**, TallyFlow's own records are used and the bill is marked **Check incomplete**.

## 4. Changing a bill

- **Edit** (Unpaid Bills): the bill's TDS choice is kept and worked out again on the new amount. Check the bill total and GST in the dialog.
  The old record is **voided** (kept, marked void) and a new one written.
- **Delete**: the TDS record is voided.
- **Saved while Tally was offline** (Pending): the bill keeps the TDS you saw. It becomes final only when the voucher posts. Editing the
  saved bill works out TDS again; deleting it voids the record.

## 5. The TDS register (the "TDS" tab) and the Excel

Choose the **tax year** and filter by supplier, PAN, invoice number, section, outcome and dates. Click a row for the full reason.
**Download Excel** gives a workbook with the same filters:

| Sheet | For |
|---|---|
| **TDS Register** | one row per bill: voucher, supplier, PAN, invoice, gross, GST, base, section, rate, outcome, **reason**, TDS, net payable, PAN totals, who entered it |
| **PAN Summary** | per PAN: bills, base paid, TDS deducted, limit status, certificate |
| **Section Summary** | section by month: the amount to deposit and report |
| **Exceptions** | missing PAN, rate overrides, incomplete checks, expired certificates, voided records, unverified sections |
| **Rules used** | the rate and limit each bill actually used, and whether the master has changed since |

## 6. What it does not do yet

- It does not deposit the tax or file returns. Use the Section Summary for the deposit and the return.
- No TDS on **payments with no bill** (advances) yet.
- Non-resident payments (393(2)) are hidden; they need DTAA rates and Forms 15CA/15CB.
- Bills entered directly in Tally have no TDS record; they are counted in the totals but not shown in the register.

## 7. Checklist for the CA

1. Review every section used in **TDS master** and tick **CA verified**.
2. Decide **catch-up** and **rounding**, and the **rate when there is no PAN** (20% is a placeholder).
3. Confirm the contractor limit is "single payment **or** yearly" (the reference contradicts itself).
4. Confirm who the purchase-of-goods rule covers.
5. Try a few bills on a test company and compare the register with the Tally TDS Payable ledger.
