<p align="center">
  <img src="assets/thoorigai_logo.jpg" alt="ThoorigAi Logo" width="110" style="border-radius: 50%; box-shadow: 0 4px 16px rgba(0,0,0,0.25);" />
</p>

<h1 align="center">🌊 TallyFlow Bookkeeper</h1>

<p align="center">
  <b>Enterprise Bill & Payment Automation for Tally Prime ERP</b><br/>
  <i>Developed by <b>ThoorigAi</b> — Colour Your Future through Intelligent Automation</i>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-blue?logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Streamlit-1.40%2B-FF4B4B?logo=streamlit&logoColor=white" alt="Streamlit" />
  <img src="https://img.shields.io/badge/Tally%20Prime-Port%209000%20XML-green?logo=tally&logoColor=white" alt="Tally Prime Port 9000" />
  <img src="https://img.shields.io/badge/Accounting-Double--Entry%20Balanced-success" alt="Balanced Books" />
  <img src="https://img.shields.io/badge/Tests-74%2B%20Passing-brightgreen" alt="Tests" />
</p>

---

## 📖 1. What is TallyFlow?

In traditional accounting, bill entry and cheque disbursement are maintained across disparate Excel files or paper registers:
- Purchase invoices are recorded by the store or billing department (`Bill_Entry.xlsx`).
- Cheque, UPI, and bank transfers are tracked separately by the finance department (`Cheque_Issue_with_Groups.xlsx`).
- Neither spreadsheet contains the complete double-entry transaction required by Tally Prime.
- Accountants spend hours manually keying in vouchers, matching ledgers, and resolving invoice references.

**TallyFlow eliminates this friction completely.** It provides:
1. **Interactive Web Application (`app.py`):** A human-friendly, high-contrast FinTech dashboard for fast bill entry, multi-mode bank payments, and real-time vendor ledger audits.
2. **Two-Way Synchronization:** Every bill and payment entered in the web UI is **instantly posted directly to Tally Prime via native XML** and **auto-saved to monthly Excel worksheets** (`Bill_Entry.xlsx` & `Payment_Entry.xlsx`).
3. **Smart Split Overpayment Engine:** Intelligently allocates payments exceeding the invoice amount into **Bill Clearance (`Agst Ref`)** and **Supplier Advance (`ADV-<ref>`)** in a single atomic transaction.
4. **Tally Snapshot Cache (`.state/tally_snapshot.json`):** Guarantees **real, mathematically verified Tally data** is always displayed on the dashboard — whether Tally Prime is running (`● Live Tally`) or closed (`🕒 Tally Snapshot`).
5. **Excel Lock & Conflict Guard:** Detects if an Excel spreadsheet is currently open on someone's desktop, displays a warning banner, and prevents data entry until closed to eliminate file locks and corrupted writes.
6. **Zero-Setup File Engine:** If the `data/input` directory or Excel workbooks do not exist, TallyFlow **automatically creates the folders, files, and monthly tabs** with bold formatted headers.
7. **Autonomous Background Worker (`tally_worker.py`):** An event-driven daemon that monitors Excel files on disk and automatically syncs Tally Prime whenever an accountant hits "Save" in Microsoft Excel.

---

## 💎 2. What Makes TallyFlow Unique? (The Architectural Breakthroughs)

Unlike standard scripts, basic importers, or generic accounting dashboards, TallyFlow was engineered to solve the real-world operational problems encountered when integrating modern web applications with enterprise ERPs like Tally Prime:

| Breakthrough Feature | The Traditional Problem in Accounting | How TallyFlow Solves It |
| :--- | :--- | :--- |
| **⚡ "Smart Split" Overpayment Engine** | When a business pays more than the invoice due amount (e.g. paying ₹50,000 against a ₹15,000 bill), standard software either throws a validation error or distorts the bill balance. | TallyFlow automatically bifurcates the payment into two XML `<BILLALLOCATIONS.LIST>` tags: 1) `<BILLTYPE>Agst Ref</BILLTYPE>` to clear the bill 100%, and 2) `<BILLTYPE>Advance</BILLTYPE>` (`ADV-<ref>`) to credit the surplus as an advance on the vendor's ledger. |
| **📦 Clean Product Ledger Intelligence** | Accidental keystrokes or single-letter placeholders (e.g. `"B"`) pollute Tally's ledger chart and clutter UI dropdowns with cryptic strings like `"Bill from ... for B"`. | Enforces strict validation (`>= 2 chars`), cleanses narration prefixes, and automatically filters single-character items out of all master dropdowns, displaying clean product names (e.g. `📦 Commercial Deep Freezer 300L` or `📦 Book`). |
| **🏦 In-Line Bank Ledger Auto-Provisioning** | If a payment is made from a new bank account not yet created in Tally, accountants must exit their workflow, launch Tally Prime, navigate menus, and create the ledger. | Users simply select **`➕ Add New Bank Account...`** directly in the payment dropdown and type the bank name. TallyFlow automatically provisions the genuine bank ledger (under `Bank Accounts`) in Tally Prime on the fly. |
| **🔒 Statutory Audit Invoice Immutability** | Modifying invoice numbers on already recorded bills destroys statutory audit trails, breaks GST e-way bill matching, and creates reconciliation errors. | In the Edit Bill modal, invoice numbers are audit-locked (`🔒 Bill / Invoice Number (Audit Locked)`). If an invoice reference is wrong, users must explicitly delete and re-issue the bill with a clear audit trail. |
| **🧠 Zero-Friction Multi-Company Intelligence** | When Tally Prime is restarted, secondary companies remain dormant on disk until an accountant manually presses `Alt + F3`, causing "disappearing company" confusion. | A single click on **`🔄 Refresh`** scans Tally's data folder (`C:\Users\Public\TallyPrime\data`), discovers all company database IDs (`100000`, `100001`...), automatically configures `tally.ini` to auto-load them on startup, and auto-loads dormant companies into memory with background RPA in under 2 seconds. Zero missing companies ever. |
| **⚡ Sub-Millisecond Streamlit Caching Layer** | Streamlit re-executes on every keystroke and click. Querying Tally Prime's single-threaded XML engine repeatedly creates an unbearable **~6.2-second UI lag per click**. | Multi-tiered `@st.cache_data` memory layer with strictly budgeted TTLs and instant write-through cache invalidation on bill/payment save. Rerun lag dropped from **6,264 ms to 1.48 ms (99.98% faster / 4,215x acceleration)**. |
| **🛡️ Native OS Desktop Excel Lock Guard** | If an accountant leaves `Bill_Entry.xlsx` open on their computer, automated scripts crash with `PermissionError` or corrupt the workbook. | Uses native Windows `kernel32 CreateFileW` to check for desktop locks before writing, displays an alert banner, and safely disposes of openpyxl workbook handles in `finally:` blocks. |
| **🔄 Dual-Engine Tally Snapshot Cache** | When Tally Prime is closed, web dashboards either crash with connection errors or guess inaccurate figures from spreadsheets. | Automatically captures live mathematically verified Tally state into `.state/tally_snapshot.json`. Displays live verified Tally data whether Tally is running (`● Live Tally`) or closed (`🕒 Tally Snapshot`), showing true ₹0.00 balances. |
| **🏦 Precision Multi-Mode Bank Allocations** | Basic importers post generic vouchers without banking references, making bank reconciliation a manual nightmare. | Supports Cheques (mandatory cheque numbers), UPI/GPay (mandatory transaction IDs/UTRs), NEFT/RTGS, and Cash, tagging exact XML `<BANKALLOCATIONS.LIST>` in Tally. |
| **📁 Zero-Setup Autonomous Storage Engine** | Users must manually create directories and Excel sheets with exact column names before running scripts. | Fully self-bootstrapping: auto-creates `data/input/<Company>/`, workbooks, and monthly worksheets (e.g. `Nov-2026`) with bold styled accounting headers automatically. |
| **🤖 Smart Owner Rule Daemon** | Background sync tools either require Tally to stay open 24/7 or force-close it, disrupting the accountant's workday. | Event-driven watcher that auto-launches Tally Prime if closed, syncs entries, and gracefully exits; or, if Tally was already open, leaves it undisturbed for the user. |

---

## 🏗️ 3. System Architecture & Workflow

```mermaid
flowchart TD
    subgraph UI ["💻 TallyFlow Interactive Web App (app.py)"]
        A1["📥 1. Add Bill<br/>(Item, Vendor, Amount, Expense Group)"]
        A2["💵 2. Pay Bill<br/>(Cheque, UPI / GPay, Cash, NEFT)"]
        A3["📋 3. Bills & Statements<br/>(Real-Time Supplier Ledger & 1-Click Delete)"]
        A4["🛡️ Desktop Excel Lock Guard<br/>(Blocks entry if Excel open on desktop)"]
    end

    subgraph Service ["⚡ TallyFlow Service Engine (src/tally_service.py)"]
        B1["Double-Entry Accounting Validator"]
        B2["Auto-Master Ledger Provisioning<br/>(Sundry Creditors, Banks, Expense Groups)"]
        B3["Auto-Directory & Excel Monthly Appender"]
        B4["⚡ Tally Snapshot Engine<br/>(.state/tally_snapshot.json)"]
    end

    subgraph Storage ["📁 Spreadsheets (data/input/)"]
        C1["Bill_Entry.xlsx<br/>(Sheets: Jan-2026, Feb-2026, Nov-2026...)"]
        C2["Payment_Entry.xlsx<br/>(Sheets: Jan-2026, Feb-2026, Nov-2026...)"]
    end

    subgraph Tally ["🏢 Tally Prime ERP (Port 9000 XML Server)"]
        D1["Ledger Masters<br/>(Auto-created on the fly)"]
        D2["Journal Vouchers<br/>(Dr. Product / Cr. Vendor)"]
        D3["Payment Vouchers<br/>(Dr. Vendor / Cr. Bank or Cash)"]
        D4["Zero Vendor Liability<br/>(100% Balanced at ₹0.00)"]
    end

    A1 -->|Lock Check| A4
    A2 -->|Lock Check| A4
    A4 -->|File Free| B1
    B1 --> B2
    B1 -->|Auto-Save Transaction| B3
    B3 -->|Append Row| Storage
    B2 -->|XML Request| D1
    B1 -->|Post Bill XML| D2
    B1 -->|Post Payment XML| D3
    D2 --> D4
    D3 --> D4
    Tally -->|Real-time Query & Audit| A3
    Tally -->|Capture Verified State| B4
    B4 -->|Always Real Data: Open or Closed| UI
```

---

## 💳 4. Multi-Mode Payment Settlement Workflow

TallyFlow supports all modern business payment methods with strict banking allocation tags and an intelligent **Smart Split** allocation engine:

```mermaid
flowchart TD
    P["Select Pending Supplier Bill<br/>(e.g., Pravin LP ₹15,000)"] --> AMT{"Enter Payment Amount"}
    
    AMT -->|"Exact Amount (₹15,000)"| FULL["✨ Full Settlement<br/>• 100% Clears Invoice<br/>• Agst Ref #36521 (-₹15,000)"]
    AMT -->|"Underpayment (e.g. ₹10,000)"| PART["⚠️ Partial Payment<br/>• Agst Ref #36521 (-₹10,000)<br/>• ₹5,000 Remains Pending"]
    AMT -->|"Overpayment (e.g. ₹50,000)"| SPLIT["⚡ Smart Split Engine<br/>• 1. Agst Ref #36521 (-₹15,000) 100% Cleared<br/>• 2. Advance ADV-36521 (-₹35,000) Credited"]
    
    FULL --> M{"Select Payment Mode"}
    PART --> M
    SPLIT --> M
    
    M -->|Cheque| C["Cheque Payment<br/>• Mandatory Cheque Number<br/>• Bank Name & Cheque Date<br/>• Tags BANKALLOCATIONS in XML"]
    M -->|UPI / GPay| U["UPI / GPay<br/>• Mandatory UTR / Trans ID<br/>• Tags Electronic Cheque in XML"]
    M -->|Cash| CS["Cash Payment<br/>• Direct Cash-in-hand Debit<br/>• Clean Voucher without Bank Tags"]
    M -->|Net Banking / NEFT| N["NEFT / RTGS Transfer<br/>• Mandatory Bank UTR Ref<br/>• Tags Inter Bank Transfer in XML"]
    
    C --> V["Generate Tally XML & Post Single Voucher"]
    U --> V
    CS --> V
    N --> V
    V --> S["Balanced Ledger in Tally Prime<br/>& Auto-Saved to Payment_Entry.xlsx"]
```

---

## 🚀 5. Step-by-Step Setup Guide

Follow these steps to set up and run TallyFlow on your machine:

### Step 1: Prerequisites
* **Operating System:** Windows 10 or 11 (64-bit).
* **Python:** Python 3.10 or higher.
* **Tally Prime:** Tally Prime installed and licensed (or running in Educational Mode).

---

### Step 2: Configure Tally Prime XML Server
Before running TallyFlow, ensure Tally Prime is accepting XML requests:
1. Open **Tally Prime** and open your company (e.g. `Demo`).
2. Press **`F12`** (Configure) on the Gateway of Tally.
3. Select **Advanced Configuration** (or press **`Alt + F1`** ➔ **Settings** ➔ **Connectivity**).
4. Verify the following settings:
   * **TallyPrime is acting as:** `Both` (or `Server`)
   * **Enable ODBC:** `Yes`
   * **Port:** `9000`
5. Restart Tally Prime if prompted.

> [!TIP]
> TallyFlow has a built-in **Auto-Launcher**! If Tally Prime is closed, you can start it with a single click from the web header (`🚀 Start Tally Prime`).

---

### Step 3: Clone the Repository & Set Up Environment
Open PowerShell or Command Prompt:

```powershell
# 1. Clone the repository
git clone https://github.com/your-org/tallysync_poc.git
cd tallysync_poc

# 2. (Recommended) Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\Activate.ps1

# 3. Install required Python packages
pip install -r requirements.txt
```

---

### Step 4: Launch the TallyFlow Web Application
Run the Streamlit application:

```powershell
streamlit run app.py
```

The app will open automatically in your browser at:
👉 **`http://localhost:8501`**

---

## 🖥️ 6. Using the TallyFlow Web Dashboard

### 📥 1. Add Bill (Purchase Invoices)
* **Smart Multi-Company Selection:** Pick between active or dormant companies. If a company on disk is closed in Tally, TallyFlow automatically loads it via RPA.
* **Single-Click `🔄 Refresh`:** Scans Tally's data directory, updates `tally.ini` to auto-load all companies on startup, and awakens dormant companies into memory.
* **Supplier Typeahead:** Choose from existing suppliers fetched live from Tally Prime, or select `➕ Type New Supplier Name...` to auto-create the ledger on the fly.
* **Product or Expense Item Selector:** Pick an existing item ledger or type a new one (`>= 2 chars`). Single-character phantom ledgers (`"B"`, `"A"`) are permanently filtered out to maintain chart-of-accounts hygiene.
* **Smart Accounting Category:** Auto-infers the parent group (`Fixed Assets`, `Indirect Expenses`, `Direct Expenses`, `Purchase Accounts`) based on item keywords.
* **Audit-Proof Invoice Numbering:** Type the supplier's actual bill number or use the auto-generated reference.
* **Auto-Save & Post:** Posts the Journal voucher into Tally Prime via XML, auto-appends the entry to `data/input/<Company>/Bill_Entry.xlsx`, and resets the form cleanly.

---

### 💵 2. Pay Bill (Multi-Mode Payments & Smart Split)
* **Automatic Bill Picker:** Selects from all open unpaid bills across all companies, showing supplier names, bill numbers, and outstanding amounts.
* **Seamless Settle Handoff:** Arriving from "Settle This Bill" instantly pre-populates the exact live bill balance with zero stale data.
* **⚡ Smart Split Overpayment Flow:**
  * Enter any payment amount. If you pay more than the invoice due balance, TallyFlow bifurcates the payment: clearing 100% of the invoice under `Agst Ref` and crediting the excess as `Advance` (`ADV-<ref>`).
  * Live dynamic status box displays whether your payment is a **Full Settlement**, **Partial Payment**, or **Smart Split Breakdown**.
* **➕ In-Line Bank Ledger Auto-Provisioning:** If paying via bank transfer or cheque from a new account, select **`➕ Add New Bank Account...`** from the bank dropdown and type the name. TallyFlow creates the genuine `Bank Accounts` ledger in Tally Prime automatically when recording the payment.
* **Multi-Mode Support:**
  * **Cheque:** Requires Bank selection, Cheque Date, and a mandatory Cheque Number.
  * **UPI / GPay:** Requires Bank/UPI account and mandatory UTR / Transaction ID.
  * **Cash:** Posts directly to Cash account without bank allocation tags.
  * **Net Banking (NEFT/RTGS):** Requires Bank account and transfer UTR reference.
* **Auto-Reset Form Controller:** Automatically increments the form state ID and resets all inputs to a clean slate after every payment.

---

### 📋 3. Bills & Statements (Ledger & Audit)
* **Clean Item Display:** Shows the exact product name (e.g. `📦 Book` or `📦 Commercial Deep Freezer 300L`), cleanly stripping out confusing narration prefixes like `"Bill from ... for "`.
* **Company & Supplier Filters:** Easily filter unpaid bills across all loaded companies or isolate a single company.
* **1-Click "💳 Settle This Bill":** Immediately routes the bill into Pay Bill with company, vendor, reference, and exact amount pre-configured.
* **🔒 Statutory Audit-Locked Bill Editing:** Click **`✏️ Edit`** on any unpaid bill to modify amounts, dates, items, or expense categories. The **Bill / Invoice Number is audit-locked** to ensure statutory audit compliance and GST consistency.
* **1-Click Delete:** Safely deletes mistake bills from Tally Prime and local registers. Paid bills are strictly protected against deletion.

---

### ⚙️ Settings Modal
Click the **⚙️ Settings** button in the top right header to:
* Switch active Tally Prime company.
* Change HTTP host and port (default `127.0.0.1:9000`).
* Scan open companies from Tally Prime.
* Toggle **Auto-Close Tally Prime on Exit** (Smart Owner Rule).
* Manually sync `tally.ini` and company databases.

---

## 📁 7. Autonomous Multi-Company Sync, Excel Engine & Desktop Lock Guard

TallyFlow guarantees zero manual file setup, multi-company persistence, and complete concurrency protection:

| Capability | How TallyFlow Protects Your Data |
| :--- | :--- |
| **🧠 Multi-Company Auto-Preload** | Reads `C:\Users\Public\TallyPrime\data`, identifies all company folders (`100000`, `100001`...), and auto-configures `tally.ini` with `Load=<id>` entries so companies never disappear after closing Tally Prime. |
| **🔄 1-Click Awakening (RPA)** | If a company exists on disk but is dormant in Tally, clicking **`🔄 Refresh`** or choosing it from the dropdown triggers automated background keystrokes (`Alt + F3` ➔ select ➔ enter) to bring it into memory in <2s. |
| **Missing Directory** | Creates `data/input/<Company>/` directory structure instantly. |
| **Missing File** | Generates `Bill_Entry.xlsx` or `Payment_Entry.xlsx` from scratch. |
| **Missing Month Sheet** | Detects the invoice date (e.g. `2026-11-06`) and creates the `Nov-2026` worksheet tab. |
| **Headers & Formatting** | Adds bold, professional accounting column headers. |
| **Desktop Excel Lock Guard** | Uses native Windows file-sharing detection (`kernel32 CreateFileW`) to check if `Bill_Entry.xlsx` or `Payment_Entry.xlsx` is open in Microsoft Excel on the desktop. |
| **Visual Warning Banner** | Displays an alert banner at the top of the form warning the user that Excel is open on their desktop. |
| **Hard Block on Entry** | If a user clicks **"Save Bill"** or **"Record Payment"** while Excel is open, TallyFlow **blocks the entry** and prompts the user to close Microsoft Excel first, preventing corrupt writes and permission errors. |

---

## ⚡ 8. Tally Snapshot Cache (Real Data: Open or Closed)

In real accounting, **Tally Prime is the Single Source of Truth**. TallyFlow ensures your KPI dashboard always shows real, verified figures:

* **When Tally Prime is OPEN (`● Live Tally`):**
  * Displays live balances directly from Tally Prime port 9000.
  * Every new transaction automatically captures and saves an instant snapshot to `.state/tally_snapshot.json`.
* **When Tally Prime is CLOSED (`🕒 Tally Snapshot`):**
  * Reads the **last verified snapshot from Tally Prime**.
  * Shows **0 Bills to Pay**, **₹ 0.00 Outstanding**, and **6 Settled Accounts** with 100% precision instead of miscalculating raw Excel differences.

---

## 🚀 9. High-Performance Streamlit Caching & Zero-Lag Architecture

Because Streamlit re-executes the Python script from top to bottom on every user interaction (e.g. typing in a field, clicking a radio button, selecting a dropdown), un-cached network calls to Tally Prime's single-threaded XML engine caused severe UI sluggishness (**~6.2 seconds of latency per click**).

TallyFlow eliminates this latency using an intelligent **In-Memory Caching and Write-Through Invalidation Engine**.

### Caching Layer & TTL Strategy
All read queries to Tally Prime use `@st.cache_data` with strictly budgeted TTLs to balance near-instant UI reactivity with real-time accuracy:

| Function | TTL | Purpose |
| :--- | :--- | :--- |
| `cached_get_open_companies` | 45s | Queries loaded companies in Tally Prime. |
| `cached_get_master_ledgers` | 60s | Fetches Sundry Creditors, Banks, and expense accounts. |
| `cached_get_all_unpaid_bills_multicompany` | 30s | Cross-company unpaid bill scanner (cached using company tuple hashing). |
| `cached_get_all_unpaid_bills` | 30s | Single-company unpaid bill scanner. |
| `cached_get_unsettled_vendors` | 30s | Vendors with outstanding payable balances. |
| `cached_get_all_vouchers_summary` | 30s | High-level voucher count and summary. |
| `cached_get_vendor_statement` | 30s | Comprehensive historical ledger statements per vendor. |

### Zero-Cost In-Memory Snapshot
Previously, `capture_tally_snapshot()` initiated redundant synchronous XML roundtrips across all open companies. The optimized architecture builds the snapshot **in-memory** directly from the pre-cached variables, reducing snapshot capture time from **2,842 ms to 1.48 ms**.

### Instant Write-Through Cache Invalidation
To guarantee that data never goes stale when transactions occur, TallyFlow executes `st.cache_data.clear()` on every mutation event:
* **Saving a Bill:** Invalidates cache so unpaid bills and vendor totals refresh instantly.
* **Recording a Payment:** Invalidates cache so the paid bill vanishes from "Pay a Bill" and liability sinks to ₹0.00.
* **Editing a Bill:** Invalidates cache to reflect the modified invoice amount or ledger group.
* **Deleting a Bill:** Invalidates cache to purge deleted entries immediately.
* **Creating a Company:** Invalidates cache so newly registered companies appear in all dropdowns.
* **Manual Sync:** Users can click the header **`🔄 Sync`** button or the Tab 1 **`🔄 Refresh`** button to force a fresh fetch at any time.

### Benchmark Results (Live Tally Prime Port 9000)
Benchmarked via `tests/benchmark_caching_speed.py`:

```text
=================== BENCHMARK REPORT ===================
  Baseline (Uncached Rerun Lag):     6.265 seconds (6,264.6 ms)
  Optimized (Cached Rerun Time):    1.49 ms (0.00149 s)
  SPEEDUP IMPROVEMENT:              99.98% FASTER
  LATENCY MULTIPLIER:               4,215.4x Speed Acceleration
========================================================
```

---

## 🛠️ 10. CLI Maintenance & Background Worker

For automated server deployments or power users, TallyFlow includes standalone CLI tools:

### 1. Continuous Background File Watcher
Monitors `data/input/*.xlsx` files on disk. Whenever an accountant edits and saves a spreadsheet in Excel, the worker waits 1.5s for the write lock to release and syncs Tally Prime automatically:
```powershell
python tally_worker.py --company "Demo"
```

### 2. 1-Second Live Status Audit
Query live voucher counts and verify financial reconciliation without opening Tally:
```powershell
python tally_sync.py --company "Demo" --status
```

### 3. Dry-Run Validation (No Network Mode)
Parse and mathematically balance all spreadsheets without contacting Tally Prime:
```powershell
python tally_sync.py --dry-run
```

### 4. Clean Re-import (Reset & Sync Fresh)
Clear vouchers from Tally Prime and re-import freshly from Excel:
```powershell
python tally_sync.py --company "Demo" --reimport
```

---

## 🧪 11. Running Automated Unit Tests

TallyFlow comes with an exhaustive test suite covering the entire pipeline:
- Two-way Tally Prime XML communication & ledger provisioning
- **Smart Split Overpayment Engine (`Agst Ref` + `Advance` bifurcated allocation)**
- **Clean Product Name Intelligence & single-letter (`len <= 1`) dummy item exclusion**
- **In-flight on-demand Bank Account creation (`➕ Add Bank`)**
- **Statutory Audit Invoice Reference Immutability Locks**
- Cheque number validations & multi-mode banking allocations
- Desktop Excel file lock detection (`kernel32 CreateFileW`)
- Tally Snapshot Cache creation & offline fallback
- Auto-directory and Excel spreadsheet creation
- Reconciled vendor liabilities down to ₹0.00
- CLI batch synchronizers and dry-run balance checks
- High-performance caching layer & write-through invalidation
- Smart multi-company auto-load & `tally.ini` startup sync

Run the complete test suite:
```powershell
pytest tests/
```

*Output:*
```text
======================= 74 passed in 115.42s (0:01:55) ========================
```

---

## 📂 12. Project Directory Layout

```text
tallysync_poc/
│
├── .state/
│   ├── tally_snapshot.json          <-- Instant verified Tally Prime snapshot
│   └── ui_vouchers_log.json         <-- Historical UI transactions log
│
├── .streamlit/
│   └── config.toml                  <-- FinTech executive theme configuration
│
├── assets/
│   └── thoorigai_logo.jpg           <-- ThoorigAi brand asset & favicon
│
├── data/
│   ├── input/
│   │   ├── Bill_Entry.xlsx          <-- Purchase invoice spreadsheet
│   │   ├── Cheque_Issue_with_Groups.xlsx <-- Bank cheque register
│   │   ├── Payment_Entry.xlsx       <-- Auto-generated payment journal
│   │   ├── Demo/                    <-- Company-isolated spreadsheets
│   │   └── Demo_new/                <-- Multi-company test spreadsheets
│   └── samples/
│       └── Sample.xlsx              <-- Reference template
│
├── src/
│   ├── __init__.py
│   ├── tally_service.py             <-- Interactive Tally XML bridge, snapshot cache & Excel guard
│   ├── tally_rpa.py                 <-- Windows RPA automator & tally.ini startup sync engine
│   ├── tally_sync.py                <-- CLI batch synchronizer orchestrator
│   ├── tally_bill_import.py         <-- Bill parser & master ledger creator
│   ├── tally_payment_import.py      <-- Cheque payment parser & bank allocator
│   └── Payment_Entry.py             <-- Multi-sheet FIFO bill/cheque pairing engine
│
├── tests/
│   ├── test_smart_split_and_item_clean.py <-- Smart Split allocation & clean product tests
│   ├── test_edit_dialog_and_bank_addition.py <-- Bank creation & locked invoice audit tests
│   ├── test_bill_edit_delete.py     <-- Bill alteration & deletion test suite
│   ├── benchmark_caching_speed.py   <-- Real-time latency benchmark & speedup profiling
│   ├── test_caching_layer.py        <-- Caching & snapshot consistency test suite
│   ├── test_resilience_and_edge_cases.py <-- Adversarial error & edge-case test suite
│   ├── test_smart_company_sync.py   <-- Multi-company startup & tally.ini sync tests
│   ├── test_pay_form_auto_reset.py  <-- Auto-reset controller test
│   ├── test_company_excel_and_form_reset.py <-- Multi-company & isolation tests
│   ├── test_interactive_ui_pipeline.py <-- Full interactive UI & multi-mode pipeline tests
│   └── test_tally_service.py        <-- TallyService unit tests
│
├── app.py                           <-- Streamlit Web Application (TallyFlow)
├── tally_worker.py                  <-- Continuous background file watcher daemon
├── tally_sync.py                    <-- Root CLI execution wrapper
├── requirements.txt                 <-- Python package dependencies
├── .gitignore                       <-- Excludes cache, logs, backups, and XML temp files
└── README.md                        <-- Project documentation & manual
```

---

## 📜 13. Copyright & Attribution

Developed with ❤️ by **ThoorigAi**.
> *"Colour Your Future through Intelligent Automation"*

&copy; 2026 ThoorigAi. All rights reserved.
