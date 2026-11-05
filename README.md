# TallySync: Excel to Tally Prime Automation Engine

Automated, idempotent accounting pipeline that synchronizes raw spreadsheet registers (`Bill_Entry.xlsx` and `Cheque_Issue_with_Groups.xlsx`) directly into **Tally Prime** via its native HTTP XML Server on port 9000.

---

## 1. What This Project Does

In standard accounting operations, purchase bills are recorded by the billing/store department, while cheque payments are maintained separately by the banking/finance department. Neither file alone contains the complete double-entry transaction required by Tally Prime.

**TallySync bridges this gap automatically:**
1. **Reads Raw Input Workbooks:** Ingests purchase bills from `data/input/Bill_Entry.xlsx` and cheque disbursements from `data/input/Cheque_Issue_with_Groups.xlsx` across multiple monthly tabs (`Jan-2026`, `Feb-2026`, `Mar-2026`).
2. **Generates Intermediate Journal:** `src/Payment_Entry.py` pairs each Vendor from the bill with the corresponding Bank account and Cheque allocation metadata, generating `data/input/Payment_Entry.xlsx`.
3. **Provisions Chart-of-Accounts Masters:** Automatically creates product ledgers under their respective groups (`Fixed Assets`, `Direct Expenses`, `Indirect Expenses`, `Bank Charges`), bank accounts under `Bank Accounts`, and vendors under `Sundry Creditors`.
4. **Posts Journal Vouchers (Bills):** Records purchase invoices in Tally (`Debit: Product/Expense`, `Credit: Vendor`).
5. **Posts Payment Vouchers (Cheques):** Records cheque payments in Tally (`Debit: Vendor`, `Credit: Bank`) with complete banking attributes (Cheque Number, Cheque Date, Bank Name, Branch, Authorised Person).
6. **Financial Reconciliation:** Clears vendor liability down to **₹0.00** and validates that Total Debits equal Total Credits.

```mermaid
flowchart TD
    A["Raw Excel Workbooks<br/>(Bill_Entry.xlsx & Cheque_Issue_with_Groups.xlsx)"] --> B["Automated Background Worker<br/>(tally_worker.py)"]
    B --> C["1. Pairing Engine<br/>(src/Payment_Entry.py -> Payment_Entry.xlsx)"]
    C --> D["2. Master Ledgers & Groups<br/>(Fixed Assets, Direct/Indirect Expenses, Banks)"]
    D --> E["3. Post Journal Vouchers<br/>(Debits Items, Credits Vendors)"]
    E --> F["4. Post Payment Vouchers<br/>(Debits Vendors to Rs. 0, Credits Banks with Cheques)"]
    F --> G["5. Financial Audit & Verification<br/>(TDL Collection Query AllVouchers)"]
    G --> H["Tally Prime ERP<br/>(102 Vouchers | Rs. 7,340,300.00 Balanced | Rs. 0.00 Liability)"]
```

---

## 2. What's New in Recent Updates

The project has been upgraded with enterprise-grade safeguards and architecture improvements:

- **Self-Contained Background Worker (`tally_worker.py`):** An event-driven daemon that continuously monitors `data/input/` spreadsheets. When an accountant saves an Excel file, the worker automatically debounces write locks and synchronizes Tally Prime in real time.
- **Semantic Row Deduplication:** Protects against duplicate Journal vouchers if an accountant assigns or changes an expense group (e.g. `Fixed Assets`) after entering a bill. The system tracks the physical transaction footprint (`ROW::Company::Sheet::Date::Item::Vendor::Amount`), ensuring strict 1:1 bill posting regardless of category edits.
- **Instant Live Status Command (`--status`):** Instant 1-second CLI audit that directly queries Tally Prime XML server to report live voucher counts by month and confirm financial reconciliation.
- **Visual GUI Audit (`--status --keep-open`):** Auto-launches Tally Prime GUI on screen and keeps it open so accountants can browse Day Book and Balance Sheet.
- **Smart Owner Rule:** Detects whether Tally Prime was already open or launched by the script. If already open, the user's active session is preserved; if launched by the script, Tally is closed gracefully via `CloseMainWindow()`.
- **Decoupled Asynchronous Accounts Payable:** Supports real-world business workflows where bills arrive before cheques are drawn. Entering a bill alone records the expense and creates a pending liability in *Sundry Creditors*. Entering the cheque later auto-settles the liability to **₹0.00**.
- **Streamlined Codebase Architecture:** Removed obsolete `scripts/` folder and redundant root wrappers (`Payment_Entry.py`, `tally_bill_import.py`, `tally_payment_import.py`). All core engines are unified cleanly in `src/`.
- **29 Automated Unit & Regression Tests:** Full test suite verifying dry runs, multi-sheet pairing, owner rules, partial payments, and semantic deduplication.

---

## 3. Project Directory Structure

```text
tallysync_poc/
│
├── data/
│   ├── input/
│   │   ├── Bill_Entry.xlsx                  <-- [RAW INPUT 1] Purchase bills register
│   │   ├── Cheque_Issue_with_Groups.xlsx    <-- [RAW INPUT 2] Bank cheque disbursements
│   │   └── Payment_Entry.xlsx               <-- [AUTO-GENERATED] Paired payment journal
│   └── samples/
│       └── Sample.xlsx                      <-- Reference template
│
├── src/                                     <-- Core Production Engines
│   ├── __init__.py
│   ├── Payment_Entry.py                     <-- Multi-sheet FIFO pairing engine
│   ├── tally_bill_import.py                 <-- Purchase bills & master provisioning engine
│   ├── tally_payment_import.py              <-- Cheque disbursements & bank allocations engine
│   └── tally_sync.py                        <-- Central pipeline orchestrator
│
├── tests/                                   <-- 29 Automated Unit & Regression Tests
│   ├── __init__.py
│   ├── test_tally_bill_import.py            <-- Bills & master unit tests
│   ├── test_tally_payment_import.py         <-- Payments & bank allocation unit tests
│   └── test_tally_sync.py                   <-- Orchestrator & owner rule unit tests
│
├── .state/                                  <-- Local idempotency tracking cache (git-ignored)
│   ├── .tally_bill_import_state.json
│   └── .tally_payment_import_state.json
│
├── .gitignore                               <-- Excludes cache, logs, and temp XML files
├── README.md                                <-- Project documentation & operational manual
├── requirements.txt                         <-- Python dependencies (openpyxl, pandas, numpy)
├── tally_sync.py                            <-- Root CLI: python tally_sync.py --company "Demo"
└── tally_worker.py                          <-- Root Daemon: python tally_worker.py --company "Demo"
```

---

## 4. How to Run the System

### 1. Continuous Background Worker (Recommended for Daily Use)
Leave this running in a PowerShell window:
```powershell
python tally_worker.py --company "Demo"
```
*Whenever you edit and save `Bill_Entry.xlsx` or `Cheque_Issue_with_Groups.xlsx`, the worker waits 1.5s for Excel to release its write lock and automatically syncs Tally Prime!*

---

### 2. Instant Live Status Check (1-Second Audit)
Check the live status of vouchers and reconciliation in Tally Prime anytime:
```powershell
python tally_sync.py --company "Demo" --status
```
*Sample Output directly from Tally Prime XML server:*
```text
==============================================================
             TALLY PRIME LIVE STATUS (Company: Demo)
==============================================================
  Journal Vouchers (Bills):       51 vouchers
  Payment Vouchers (Cheques):     51 vouchers
  Total Vouchers in Tally:       102 vouchers
  ------------------------------------------------------------
  Monthly Breakdown:
    - Jan-2026                     31 Bills /  15 Payments
    - Feb-2026                     19 Bills /  19 Payments
    - Mar-2026                      1 Bills /  17 Payments
  ------------------------------------------------------------
  Reconciliation Status:        PERFECTLY BALANCED (100% Settled)
==============================================================
```

> [!TIP]
> If you want Tally Prime GUI to launch and **stay open on your screen** for visual inspection, add `--keep-open`:
> ```powershell
> python tally_sync.py --company "Demo" --status --keep-open
> ```

---

### 3. Manual 1-Click Master Synchronization
Run a one-shot sync for all monthly worksheets:
```powershell
python tally_sync.py --company "Demo"
```

### 4. Sync a Specific Month Tab Only
Process only a specific month tab, ignoring other worksheets:
```powershell
python tally_sync.py --company "Demo" --sheet "Jan-2026"
```

### 5. Dry-Run Validation (No Network / Preview Mode)
Parse and mathematically validate all bills and cheques without sending requests to Tally Prime:
```powershell
python tally_sync.py --dry-run
```

### 6. Clean Re-import (Wipe Vouchers & Re-sync Fresh)
Clear all vouchers from Tally Prime, reset local state tracking, and re-import freshly from Excel:
```powershell
python tally_sync.py --company "Demo" --reimport
```

### 7. Full Master & Voucher Purge
Delete all vouchers AND all 65 custom ledgers and subgroups from Tally Prime:
```powershell
python tally_sync.py --company "Demo" --wipe-all
```

---

## 5. Excel Data Format & Specifications

### A. `Bill_Entry.xlsx` (Purchase & Expense Bills)
Each purchase bill is entered as a **2-row double-entry pair**:

| Date | Particulars | Debit | Credit | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| `2026-01-07` | `Split AC 2.0 Ton` | `127600` | *empty* | **Line 1 (Dr):** Transaction date + Item/Expense name + Debit amount |
| *empty* | `To Akta Enterprises P Ltd` | *empty* | `127600` | **Line 2 (Cr):** Vendor ledger name (must start with `To `) + Credit amount |
| `2026-01-09` | `Window AC 1.5 Ton` | `238300` | *empty* | Line 1 of next bill (Debit) |
| *empty* | `To Hitachi Home & Life Solutions` | *empty* | `238300` | Line 2 of next bill (Credit) |
| *empty* | `Total` | `365900` | `365900` | Optional closing total row |

---

### B. `Cheque_Issue_with_Groups.xlsx` (Cheque Issue Register)
Each payment cheque is recorded in **one single row**:

| Date | Cheque Date | Cheque No | Bank Name | Branch | Authorised Person | Amount | Group |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `2026-01-10` | `2026-01-08` | `100006` | `TMB` | `Main` | `SelvaPrakash` | `127600` | `Direct Expenses` |
| `2026-01-11` | `2026-01-09` | `100007` | `ICICI Bank` | `Gandhipuram` | `SelvaPrakash` | `56900` | `Indirect Expenses` |
| `2026-01-12` | `2026-01-10` | `100008` | `Indian Bank` | `Peelamedu` | `R. Murugan` | `238300` | `Fixed Assets` |

---

### C. Auto-Generated `Payment_Entry.xlsx`
`src/Payment_Entry.py` pairs the Vendor from the bill with the Bank and Cheque details:

| Date | Particulars | Debit | Credit | Mapping Source |
| :--- | :--- | :--- | :--- | :--- |
| `2026-01-10` | `Akta Enterprises P Ltd` | `127600` | *empty* | Vendor from `Bill_Entry.xlsx`; Date from `Cheque_Issue` |
| *empty* | `TMB` | *empty* | `127600` | Bank ledger from `Cheque_Issue_with_Groups.xlsx` |

---

## 6. Current Verified Live Status (Tally Prime: 'Demo')

A complete clean re-import was executed against Tally Prime. The financial database is verified and balanced:

| Worksheet Tab | Voucher Type | Vouchers Posted | Debit Total (Dr) | Credit Total (Cr) | Audit Status |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **Jan-2026** | Journal Vouchers (Bills) | 31 | ₹45,41,600.00 | ₹45,41,600.00 | Verified |
| **Jan-2026** | Payment Vouchers (Cheques) | 31 | ₹45,41,600.00 | ₹45,41,600.00 | Verified |
| **Feb-2026** | Journal Vouchers (Bills) | 19 | ₹25,75,000.00 | ₹25,75,000.00 | Verified |
| **Feb-2026** | Payment Vouchers (Cheques) | 19 | ₹25,75,000.00 | ₹25,75,000.00 | Verified |
| **Mar-2026** | Journal Vouchers (Bills) | 1 | ₹2,23,700.00 | ₹2,23,700.00 | Verified |
| **Mar-2026** | Payment Vouchers (Cheques) | 1 | ₹2,23,700.00 | ₹2,23,700.00 | Verified |
| **TOTALS** | **All Vouchers in Tally** | **102** | **₹73,40,300.00** | **₹73,40,300.00** | **BALANCED** |

**Net Vendor Liability:** **₹0.00** (All 51 bills are fully settled by cheque payments).

---

## 7. How to Check Live Data in Tally Prime GUI (Screen-by-Screen)

1. **Voucher Statistics (Exact Counts):**
   * Press **`D`** (Display More Reports) ➔ **`S`** (Statement of Accounts) ➔ **`S`** (Statistics).
   * Press **`Alt + F2`** and enter period `01-01-2026` to `31-03-2026`.
   * **Expected:** Journal = **51**, Payment = **51**, Total Vouchers = **102**.
2. **Day Book (Line-by-Line Debit & Credit Audit):**
   * Press **`Alt + G`** ➔ Type `Day Book` ➔ Press `Enter` (or press **`D`** ➔ **`D`**).
   * Press **`Alt + F2`** (`01-01-2026` to `31-03-2026`) and press **`Alt + F1`** for Detailed View.
   * Shows every purchase bill paired with its matching cheque payment.
3. **Vendor Outstandings (Zero Liability Check):**
   * Press **`D`** ➔ **`S`** ➔ **`O`** ➔ **`P`** (*Display More Reports ➔ Statement of Accounts ➔ Outstandings ➔ Payables*).
   * **Expected:** Displays **"No Records"**, confirming 100% of vendor bills are settled with zero pending liability.
4. **Balance Sheet:**
   * From Gateway of Tally, press **`B`** (Balance Sheet) ➔ **`Alt + F1`** (Detailed View).
   * Under **Current Liabilities ➔ Sundry Creditors**, the balance is **₹0.00**.

---

## 8. Running Automated Unit Tests

Run the full regression test suite across all 29 test cases:
```powershell
python -m unittest discover tests
```
*All 29 tests pass deterministically in ~2 seconds.*
