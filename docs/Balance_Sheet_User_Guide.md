# Balance Sheet in TallyFlow: user guide

For accountants and the Chartered Accountant who reviews the books. The Balance Sheet is read from Tally Prime's own report.
TallyFlow only reads: it never changes anything in Tally.

## 1. Where it is

Left menu, **Reports, Balance Sheet** (after Trial Balance). You need the **Reports** permission. Choose the company at the top right.
Only companies open in Tally Prime are listed.

## 2. Choose the date and the detail

- **As on:** Today (the default), FY end, Last month end, Last quarter end, or type any date. A date before the books began is refused
  with a message saying when the books begin.
- **Detailed / Condensed:** Condensed shows group totals only. **Show ₹0 ledgers** also lists lines with nothing.
- **Liabilities | Assets:** side by side as Tally prints them; on a phone they stack one under the other.

## 3. The cards

Total assets, Total liabilities, Working capital (current assets less current liabilities) and Nett profit or loss.

## 4. The three checks

| Check | Green means |
|---|---|
| Both sides equal | Liabilities = Assets to the paisa. |
| Nett profit agrees with Profit & Loss | The profit on the Balance Sheet equals the Profit & Loss report (shown as "Not compared" where it cannot be, for example when the books began in an earlier year). |
| Every group = its lines added up | Each group's total equals the lines listed under it. |

A red check means: compare with Tally's own Balance Sheet before relying on the figures.

## 5. "Difference in Opening Balances"

If the opening balances of the ledgers do not agree, Tally keeps the amount as a **Difference in opening balances**, but leaves it out of
the report it sends to other programs. TallyFlow works it out from the Trial Balance of the year before the books began. When that
equals the gap between the two sides, it adds the line on its own in amber, the sides become equal, and a note says so. Correct the
opening balances in Tally to make it disappear. A gap that this does not explain stays red.

## 6. Excel and PDF

**Excel** (sheets *Balance Sheet* and *Checks*) and **PDF** (landscape, checks printed at the bottom) hold exactly what is on screen:
the same date, Detailed or Condensed, and ₹0 switch. Money in the Excel file is a number, so it can be totalled.

## 7. Pending entries

Entries still in TallyFlow's **Pending** list are not in Tally, so they are left out; a note says how many.
