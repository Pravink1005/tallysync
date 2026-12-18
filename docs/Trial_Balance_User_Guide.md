# Trial Balance in TallyFlow: user guide

For accountants and the Chartered Accountant who reviews the books. The Trial Balance is read from Tally Prime's own report.
TallyFlow only reads: it never changes anything in Tally.

## 1. Where it is

Left menu, **Reports, Trial Balance** (between Profit & Loss and Balance Sheet). You need the **Reports** permission, the same as
Profit & Loss. Choose the company at the top right. Only companies open in Tally Prime are listed.

## 2. Choose the period and the view

- **Period:** This FY (the default), This month, Last month, This quarter, or type any From and To dates. The financial year runs April to March.
  If the From date is after the To date, the screen says so. If the books began later than From, the report starts from that day, and a note says so.
- **Closing only:** Tally's own layout: every group with its ledgers, and a **Debit** and a **Credit** column.
- **Full CA view:** **Opening**, **Transactions** and **Closing**, each with Debit and Credit, with grand totals. One balance per line
  (its net Debit or Credit), so a group that holds both debit and credit ledgers shows its net. For that reason the Closing totals of
  the Full CA view can differ from the Closing only totals; both balance.
- **Detailed / Condensed:** Condensed shows group totals only. **Show ₹0 ledgers** also lists lines with nothing.

## 3. The four cards

| Card | Meaning |
|---|---|
| Total debit / Total credit | All debit balances and all credit balances. |
| Difference | Must be 0.00. Green when Debit and Credit agree. |
| Profit or Loss | Income less expenses in these ledgers. |

## 4. The checks (always shown under the table)

| Check | What it proves |
|---|---|
| **Debit = Credit** | The books agree. |
| **Every group = its lines** | Each group total equals the lines listed under it. |
| **Profit agrees with Profit & Loss** | Income less expenses equals the nett profit on the Profit & Loss screen. Shown as **not compared** (grey, never green) when Tally has valued stock, because the Trial Balance does not carry stock. |
| **Transactions: every voucher line is in a group** (Full CA view) | The period's vouchers balance and each ledger they touch sits in one of the groups above. |
| **Closing = Opening + Debit − Credit** (Full CA view) | Each line adds up. Income and expense lines must start nil. When the period starts after the books began, Opening is also compared with Tally's own balance on the day before. |

A red check turns the screen red with a warning. TallyFlow never hides or quietly fixes a difference: compare with Tally's Trial Balance.

## 5. Two lines you may see

- **Difference in opening balances.** Tally keeps this line when the opening balances entered do not agree. Tally's export leaves the
  line out, so TallyFlow adds it on its own, in amber, only when the same amount sits in the books before they begin. Debit then equals Credit.
  If a difference cannot be explained that way it is shown in red as **Difference**, with a warning. Fix it in Tally (check the opening balances).
- **Profit & Loss A/c** (mid-year periods only). Tally shows the result before the period as a row of its own. It is real; it is not a ledger.

## 6. Find a ledger by name

Type in **Find**. A group whose name matches keeps all its lines; otherwise a group stays with only the lines that match. The totals and
checks are always for the whole Trial Balance, and the downloads include everything.
Tally lists a group's own lines only: a ledger inside a sub-group (for example a customer under Sundry Debtors) is not listed, so search the sub-group's name instead.

## 7. See the vouchers behind a number (Full CA view)

Click a group or ledger name. Its vouchers for the period appear below the table, with a proof line:
**Opening + Debit − Credit = Closing**. Close it with the X.

## 8. Excel and PDF

Both follow what is on screen: the view, Detailed or Condensed, and the ₹0 switch.

- **Excel** has three sheets: **Trial Balance**, **Ledger-wise** (one flat line per ledger with its group, for filtering) and **Checks**. Amounts are numbers, so you can add and filter them.
- **PDF**: Closing only prints portrait, the Full CA view prints landscape. The checks are printed under the table.
- File names carry the company and period, for example `Trial_Balance_Demo_2026-04-01_2027-03-31.xlsx`.

## 9. Good to know

- **Pending entries** (not yet posted to Tally) are left out, and a yellow note says how many.
- Tally must be open. If it is not reachable the screen says so; open Tally Prime and try again.
- A large company can take a little while: the Trial Balance is read from Tally one report at a time so posting is not held up.
- The Full CA view needs the period's vouchers, so it is slower than Closing only.
- A period entirely before the books began is refused; a period that starts before them starts from the day they began.
