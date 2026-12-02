# Excel import (bills and invoices): full plan

Status: BUILT (Enter > Import from Excel, page `/import`). Bills and invoices, tested live on TF QA Co.
Templates (this folder, made by `backend/app/services/import_templates.py`; the app also gives one per company
with its own names as drop-downs): `TallyFlow_Bill_Import_Template.xlsx`, `TallyFlow_Invoice_Import_Template.xlsx`.
Code: `services/excel_import.py`, `routers/imports.py` (`/api/imports`), `pages/ImportPage.tsx`; tables `import_batches`, `import_docs`.
Only these two are planned. Payments and Receipts stay on the Pay Bill and Receive Payment screens.

## Why

- Saves hours at month-end or when there is a backlog (50-200 bills at a time).
- Helps companies moving to TallyFlow from another system.
- As safe as typing: every row goes through the same checks, TDS and GST rules as Add Bill / Add Invoice.

---

## 1. The flow, step by step

### Step 1 - Download the template
**Bill > Import from Excel** (button on the Add Bill page) or **Invoice > Import from Excel**.
The downloaded template already has the chosen company's suppliers / customers, ledgers and groups as drop-downs,
so names match Tally from the start.

### Step 2 - Fill and upload
Fill the Bills (or Invoices) sheet. Red headings must be filled. Upload the file and choose the company.
**Nothing goes to Tally yet.**

### Step 3 - TallyFlow reads the file
- Checks the headings first. A deleted, moved or renamed column stops the import with a clear message
  ("column 'Bill date' is missing"). Nothing goes to Tally.
- Reads amounts flexibly (₹ sign, commas, spaces, numbers stored as text).
- Reads dates; a doubtful date (03/04/2026: 3 April or 4 March?) is marked Check, never guessed silently.
- Rows are worked in date order so TDS totals per supplier build up correctly.
- Limit: 500 rows per file.

### Step 4 - Preview (nothing in Tally yet)
Each row gets one label, with the reason in plain words:

| Label | Meaning | Example |
|---|---|---|
| ✅ Ready | Everything is right | |
| ⚠️ Check | Can be posted, but look at it | GST not near 5/12/18/28%; name close to a Tally name but not exact; month's GST or TDS already paid; doubtful date |
| ❌ Problem | Cannot be posted until fixed | Date or amount missing; bill number already in Tally; TDS more than the bill |
| 🆕 Will be created | A new customer or sales ledger will be made in Tally | Must be ticked to allow |

The preview also shows:
- For bills: the TDS worked out on each row (same engine as Add Bill).
- For invoices: the lines grouped into invoices, with GST and invoice total.
- **Totals**: number of rows, total amount, total GST, total TDS - to compare with your own figures.
- Filters: All / Ready / Check / Problem.

### Step 5 - Fix (two ways)

**a) Edit on the preview screen - for small mistakes**

| Mistake | Fix on screen |
|---|---|
| Supplier / customer name spelled differently | Pick the right name from the Tally list. TallyFlow remembers the match for next time. |
| Wrong or doubtful date | Change the date in the row |
| Wrong GST type or amount | Change it in the row |
| TDS section or rate | Pick it, same as on Add Bill |
| Sales or expense ledger | Pick from the Tally ledger list |
| Row not wanted | Untick it (skipped) |

After each edit the row is checked again at once and its label changes (for example ❌ to ✅).

**b) Fix in Excel and upload again - for big mistakes**
A whole column wrong (all amounts without GST), wrong month on every row, or very many problems.
Rows already posted are recognised and skipped as "already entered".

Edits are kept with the import (the result file shows the corrected values). The original Excel file is not changed.
Every edit is written to the Audit Log: who, which row, from what, to what.

### Step 6 - Post to Tally
- Button: **Post N rows to Tally** (Ready rows, plus Check rows you accepted). Problem rows are never posted.
- Rows go one at a time through the **same code as Add Bill / Add Invoice**, so each gets the Tally voucher,
  the TDS entry, the audit log, the TF tag, and the SQLite and Excel copies.
- A progress bar shows "45 of 100". The screen posts 3 at a time. If you leave the page, posting pauses;
  open the import again (Earlier imports) and click **Continue**. Nothing is posted twice.
- Each row's status is saved as soon as it is posted (with its Tally MasterID).
- If one row fails in Tally, it is marked Problem with Tally's reason and the rest go on.
- If Tally is offline, rows go to **Pending**, as with a typed bill.

### Step 7 - Result screen
- Counts: posted, skipped, failed - with reasons.
- **Download result Excel**: every row + Status + Tally voucher number + Reason.
- **Undo this import**: deletes every voucher of this upload from Tally (by MasterID) in one click,
  and removes their TDS entries. Asks twice before deleting.
- **Continue**: if Tally closed halfway, posts only the rows still waiting. Nothing is posted twice.
- Each import is saved (who, when, file name, company, rows posted/skipped) and can be opened again later.

### Step 8 - After the import
Imported entries are the same as typed ones everywhere:
- Bills: What to Pay, Supplier Statements, TDS register, quarterly TDS return, GST summary.
- Invoices: Unpaid Invoices, Customer Statements, GST summary.
- Both: SQLite entries, TallyFlow_Entries.xlsx, Audit Log.

---

## 2. Problems and solutions

| # | Problem | What could go wrong | Solution |
|---|---|---|---|
| 1 | One mistake becomes 100 mistakes | Wrong column or month puts many wrong entries in Tally | Preview first with totals; **Undo this import** by MasterID |
| 2 | Name spelling | "Sharma Stationers" vs "Sharma Stationery" | Closest-name suggestion, pick on screen, remember the match; template with drop-downs |
| 3 | Same file uploaded twice | Every bill entered twice | Check bill numbers against Tally and within the file; skip "already entered" |
| 4 | Dates and numbers | 03/04 ambiguous; "₹1,180.00" as text | Flexible reading of amounts; doubtful dates marked Check, date shown as understood |
| 5 | TDS across many rows | Supplier crosses the TDS limit mid-file | Work in date order with running totals per supplier; TDS shown per row |
| 6 | Tally closes halfway | 60 of 100 posted | Status saved per row; **Continue** posts only waiting rows, or they go to Pending |
| 7 | Slow for big files | ~1 second per entry | Progress bar, background running, 500 rows maximum |
| 8 | Months already closed | Bill in a month whose GST/TDS is already paid | Check label: "TDS/GST of Nov already paid; this changes it" - you decide |
| 9 | Template changed | Column deleted or moved | Check headings first; refuse with a clear message |
| 10 | GST looks wrong | Odd rate; IGST for a same-state party | Check label when GST is not near a standard rate; compare GSTIN state with the company's |
| 11 | New customers by mistake | Typo creates a new customer | 🆕 "Will be created in Tally" list; must tick to allow |
| 12 | Gaps in invoice numbers | Failed invoices leave gaps | Automatic numbers given only when an invoice is actually posted |

Problems 1 and 6 matter most: Undo and Continue mean Tally is never left half-done.

---

## 3. Bills template

One row = one LINE of a bill (bills can have several items / GST rates, like Add Bill's "Several items or GST rates").
Rows with the same supplier and bill number are one bill. The bill's own fields are read from its first row.

| Column | Must fill | Maps to (Add Bill) |
|---|---|---|
| Bill date | yes | `date` |
| Supplier name | yes | `vendor` (must match a Tally ledger) |
| Bill / invoice no | yes | `ref` |
| Item / service | no | `lines[].item` (empty = Goods/Services) |
| Goes to (Tally group) | no | `lines[].group` (empty = Fixed Assets) |
| Amount before GST | yes | `lines[].amount` |
| GST rate % | no | `lines[].gst_rate` |
| GST amount as on bill | no | `lines[].gst_amount` (only when it differs by paise from amount x rate) |
| GST type (CGST + SGST / IGST) | no | `gst_kind` (empty = CGST + SGST, shown as Check) |
| Credit days | no | `credit_days` |
| TDS (Deduct / Exempt / Not applicable) | when TDS is on | `tds.mode` |
| TDS section code | Deduct / Exempt | `tds.section_id` (code = schedule + serial) |
| TDS rate % | "rate in force" sections | `tds.typed_rate` |
| Why TDS does not apply | Not applicable | `tds.reference` |
| Line total (worked out) | formula | not imported |

Other sheets: **How to fill**, **TDS sections** (all 74 codes with rate, no-PAN rate, when TDS starts),
**Example** (4 rows, never imported), hidden **Lists** for the drop-downs.

Checks on every bill row (same rules as Add Bill, so the import can never post what the screen would refuse):
- Required cells filled; real date; amounts are numbers; total > 0; GST < total.
- Supplier exists in the company in Tally (closest name suggested when not).
- Bill number not already in Tally for that supplier, and not twice in the file.
- GST amount without GST type, or the other way round.
- TDS: section code exists; "rate in force" sections have a rate; Not applicable has a reason;
  TDS required when the company has TDS switched on.
- TDS worked out with the real engine (PAN, threshold, year's total so far including earlier rows of the file);
  TDS more than the bill is a Problem.

## 4. Invoices template

One row = one invoice line. Rows with the same invoice number become one invoice;
a row with an empty invoice number is its own invoice and gets the next automatic number.

| Column | Must fill | Maps to (Add Invoice) |
|---|---|---|
| Invoice date | yes | `invoice_date` |
| Customer name | yes | `customer` (a new name is created in Tally, after ticking) |
| Invoice no | no | `invoice_no` (empty = next number); also groups the lines |
| Sales ledger | yes | `lines[].ledger` (a new name is created under Sales Accounts, after ticking) |
| Description | no | `lines[].description` |
| Amount before GST | yes | `lines[].amount` (before GST, unlike the bill template) |
| GST rate % | no | `lines[].gst_rate` (empty = 0) |
| GST type | no | `gst_kind` (empty = CGST + SGST) |
| Credit days | no | `credit_days` |
| New customer group | no | `customer_group` (only for a new customer) |
| GST / Line total (worked out) | formula | not imported; shown so totals can be checked |

Extra checks for invoices:
- All rows of one invoice have the same date, customer, GST type and credit days.
- A typed invoice number is not already in Tally, and not used for two customers in the file.
- New customers and sales ledgers listed as 🆕 Will be created.
- Automatic numbers given in file order, only when posted.

---

## 5. Who can use it

- Bill import: users with the **add_bill** permission. Invoice import: **add_invoice**.
- Undo this import: the same permission, and only for imports in that company.
- Only the chosen company is touched.

## 6. Build steps

Phases 1 and 2 are built (bills and invoices together, with multi-line bills). What was planned and how it ended up:

**Phase 1 - Bills** (preview, edit, Undo and Continue are part of phase 1, not later)
1. Backend `services/excel_import.py`: read the sheet (openpyxl), check headings, map columns, check rows (dry run).
2. Tables: `imports` (who, when, file, company, kind, status) and `import_rows` (row data, edits, label, reason,
   Tally MasterID, posted status).
3. API:
   - `GET  /api/imports/template?kind=bill&company=` - template with the company's names as drop-downs
   - `POST /api/imports/check` - upload, returns the preview
   - `PATCH /api/imports/{id}/rows/{n}` - edit one row, re-checked at once
   - `POST /api/imports/{id}/post` - post Ready/accepted rows in the background
   - `GET  /api/imports/{id}` - progress and results
   - `POST /api/imports/{id}/continue` - post rows still waiting
   - `DELETE /api/imports/{id}` - Undo: delete posted vouchers by MasterID
   - `GET  /api/imports/{id}/result.xlsx` - result file
4. Frontend: Import page - upload, preview table with labels and filters, inline edit, totals,
   post button with progress, result screen with Undo / Continue / download.
5. Tests: heading check, column mapping, every row check, TDS across rows, duplicates (file and Tally),
   inline edit re-check, partial failure and Continue, Undo, offline to Pending, permissions.
   Then a live test on TF QA Co with cleanup by MasterID.

**Phase 2 - Invoices**: the same parts, plus line grouping, new customer/ledger ticks and automatic numbering.

**Later (optional)**: match the columns of the user's own Excel once and reuse that mapping.
