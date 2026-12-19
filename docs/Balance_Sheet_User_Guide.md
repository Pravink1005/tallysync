# Balance Sheet in TallyFlow: user guide

For accountants and the Chartered Accountant who reviews the books. The Balance Sheet is read from Tally Prime's own report.
TallyFlow only reads: it never changes anything in Tally.

## 1. Where it is

Left menu, **Reports, Balance Sheet** (after Trial Balance). You need the **Reports** permission. Choose the company at the top right.
Only companies open in Tally Prime are listed.

## 2. The header: As on, View, Download

Three small menus sit next to the company name, the same as on Profit & Loss and Trial Balance.

- **As on:** Today (the default), FY end, Last month end, Last quarter end, or a date of your choice. A date before the books began is refused
  with a message saying when the books begin.
- **View:** **Groups** *Closed* (the default; click a group or its arrow to open its ledgers) or *All open*, remembered for next time. **Show Rs.0 ledgers**
  also lists lines with nothing.
- **Download:** Excel or PDF, following the View choices. **Include ledger lines** (on by default) puts the ledgers in the file.
- **Liabilities | Assets:** side by side as Tally prints them; on a phone they stack one under the other.

## 3. The cards

Working capital (current assets less current liabilities) and Nett profit or loss. The two totals are under the statement.

## 4. The three checks (one line above the statement)

| Check | Green means |
|---|---|
| Both sides equal | Liabilities = Assets to the paisa. |
| Nett profit agrees with Profit & Loss | The profit on the Balance Sheet equals the Profit & Loss report (shown as "Not compared" where it cannot be, for example when the books began in an earlier year). |
| Every group = its lines added up | Each group's total equals the lines listed under it. |

When all is well they are **one green line** (click **Details** to see each). A failed check turns the line **red and opens it by itself**: compare with Tally's own Balance Sheet before relying on the figures.

## 5a. Click a line to see its vouchers

Every group and ledger on the statement (except the **Profit & Loss A/c** line, **Closing Stock** and the **Difference in Opening Balances** row, which are not built from vouchers) has a small list button. Click it to open the vouchers behind that figure: this financial year, up to the **As on** date. Under the list a proof line shows **Opening + Debit - Credit = Closing**. Opening is brought forward from earlier years, worked out as the closing balance less these vouchers, so the proof always ties to the figure on the sheet.

## 5. "Difference in Opening Balances"

If the opening balances of the ledgers do not agree, Tally keeps the amount as a **Difference in opening balances**, but leaves it out of
the report it sends to other programs. TallyFlow works it out from the Trial Balance of the year before the books began. When that
equals the gap between the two sides, it adds the line on its own in amber with a small **explained** tag, and the sides become equal. It is shown once, as that row. Correct the
opening balances in Tally to make it disappear. A gap that this does not explain stays red.

## 6. Excel and PDF

**Excel** (sheets *Balance Sheet* and *Checks*) and **PDF** (landscape, checks printed at the bottom) use the same date and the same View choices as the screen. Money in the Excel file is a number, so it can be totalled.

## 7. Pending entries

Entries still in TallyFlow's **Pending** list are not in Tally, so they are left out; a note says how many.
