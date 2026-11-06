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
  <img src="https://img.shields.io/badge/Tests-40%20Passing-brightgreen" alt="Tests" />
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
3. **Tally Snapshot Cache (`.state/tally_snapshot.json`):** Guarantees **real, mathematically verified Tally data** is always displayed on the dashboard — whether Tally Prime is running (`● Live Tally`) or closed (`🕒 Tally Snapshot`).
4. **Excel Lock & Conflict Guard:** Detects if an Excel spreadsheet is currently open on someone's desktop, displays a warning banner, and prevents data entry until closed to eliminate file locks and corrupted writes.
5. **Zero-Setup File Engine:** If the `data/input` directory or Excel workbooks do not exist, TallyFlow **automatically creates the folders, files, and monthly tabs** with bold formatted headers.
6. **Autonomous Background Worker (`tally_worker.py`):** An event-driven daemon that monitors Excel files on disk and automatically syncs Tally Prime whenever an accountant hits "Save" in Microsoft Excel.

---

## 🏗️ 2. System Architecture & Workflow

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

## 💳 3. Multi-Mode Payment Settlement Workflow

TallyFlow supports all modern business payment methods with strict banking allocation tags:

```mermaid
flowchart LR
    P["Select Pending Supplier Bill<br/>(e.g., Pravin LLP ₹50,000)"] --> M{"Choose Payment Mode"}
    
    M -->|Cheque| C["Cheque Payment<br/>• Mandatory Cheque Number<br/>• Bank Name & Cheque Date<br/>• Tags BANKALLOCATIONS in XML"]
    M -->|UPI / GPay| U["UPI / GPay<br/>• Mandatory UTR / Trans ID<br/>• Tags Electronic Cheque in XML"]
    M -->|Cash| CS["Cash Payment<br/>• Direct Cash-in-hand Debit<br/>• Clean Voucher without Bank Tags"]
    M -->|Net Banking / NEFT| N["NEFT / RTGS Transfer<br/>• Mandatory Bank UTR Ref<br/>• Tags Inter Bank Transfer in XML"]
    
    C --> V["Generate Tally XML & Post Payment Voucher"]
    U --> V
    CS --> V
    N --> V
    V --> S["Liability Sunk to ₹0.00<br/>& Row Appended to Payment_Entry.xlsx"]
```

---

## 🚀 4. Step-by-Step Setup Guide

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

## 🖥️ 5. Using the TallyFlow Web Dashboard

### 📥 1. Add Bill (Purchase Invoices)
* **Supplier Typeahead:** Choose from existing suppliers fetched live from Tally Prime, or select `➕ Type New Supplier Name...` to auto-create the ledger on the fly.
* **Smart Bill Numbering:** Automatically suggests the next bill reference (`INV-0001`, `INV-0002`, etc.).
* **Expense Categories:** Choose from standard accounting groups (`Fixed Assets`, `Direct Expenses`, `Indirect Expenses`, `Bank Charges`).
* **Live Accounting Preview:** View the exact double-entry ledger impact (`Dr. Air Conditioner / Cr. Pravin LLP`) before posting.
* **Auto-Save & Post:** Generates the Tally XML voucher, posts it in real time, auto-saves to `data/input/Bill_Entry.xlsx`, and displays a clean confirmation dialog.

---

### 💵 2. Pay Bill (Multi-Mode Payments)
* **Automatic Bill Picker:** Shows all open, unpaid bills with vendor names and pending liability amounts.
* **Multi-Mode Support:**
  * **Cheque:** Requires Bank selection, Cheque Date, and a mandatory Cheque Number.
  * **UPI / GPay:** Requires Bank/UPI account and mandatory UTR / Transaction ID.
  * **Cash:** Posts directly to Cash account without bank allocation tags.
  * **Net Banking (NEFT/RTGS):** Requires Bank account and transfer UTR reference.
* **Settlement Engine:** Automatically credits the payment against the bill, sinking the supplier liability to **₹0.00**.

---

### 📋 3. Bills & Statements (Ledger & Audit)
* **Supplier Ledger Filter:** Select any vendor to inspect their entire transaction ledger.
* **Chronological Timeline:** Shows all bills, payments, voucher numbers, payment modes, and current outstanding liability.
* **1-Click Delete Mistaken Voucher:** If an invoice or payment was entered with an error, delete it directly from Tally Prime with 1 click (`🛠️ Delete Mistaken or Duplicate Entry`).

---

### ⚙️ Settings Modal
Click the **⚙️ Settings** button in the top right header to:
* Switch Tally Prime companies (e.g. `Demo`).
* Change HTTP host and port (default `127.0.0.1:9000`).
* Toggle **Auto-Close Tally Prime on Exit** (Smart Owner Rule).
* Run batch Excel synchronization directly from the UI.

---

## 📁 6. Autonomous Excel Creation & Desktop Lock Guard

TallyFlow guarantees zero manual file setup and complete file concurrency protection:

| Capability | How TallyFlow Protects Your Data |
| :--- | :--- |
| **Missing Directory** | Creates `data/input/` directory structure instantly. |
| **Missing File** | Generates `Bill_Entry.xlsx` or `Payment_Entry.xlsx` from scratch. |
| **Missing Month Sheet** | Detects the invoice date (e.g. `2026-11-06`) and creates the `Nov-2026` worksheet tab. |
| **Headers & Formatting** | Adds bold, professional accounting column headers. |
| **Desktop Excel Lock Guard** | Uses native Windows file-sharing detection (`kernel32 CreateFileW`) to check if `Bill_Entry.xlsx` or `Payment_Entry.xlsx` is open in Microsoft Excel on the desktop. |
| **Visual Warning Banner** | Displays an alert banner at the top of the form warning the user that Excel is open on their desktop. |
| **Hard Block on Entry** | If a user clicks **"Save Bill"** or **"Record Payment"** while Excel is open, TallyFlow **blocks the entry** and prompts the user to close Microsoft Excel first, preventing corrupt writes and permission errors. |

---

## ⚡ 7. Tally Snapshot Cache (Real Data: Open or Closed)

In real accounting, **Tally Prime is the Single Source of Truth**. TallyFlow ensures your KPI dashboard always shows real, verified figures:

* **When Tally Prime is OPEN (`● Live Tally`):**
  * Displays live balances directly from Tally Prime port 9000.
  * Every new transaction automatically captures and saves an instant snapshot to `.state/tally_snapshot.json`.
* **When Tally Prime is CLOSED (`🕒 Tally Snapshot`):**
  * Reads the **last verified snapshot from Tally Prime**.
  * Shows **0 Bills to Pay**, **₹ 0.00 Outstanding**, and **6 Settled Accounts** with 100% precision instead of miscalculating raw Excel differences.

---

## 🛠️ 8. CLI Maintenance & Background Worker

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

## 🧪 9. Running Automated Unit Tests

TallyFlow comes with an exhaustive test suite covering the entire pipeline:
- Two-way Tally Prime XML communication
- Cheque number validations & multi-mode payments
- Desktop Excel file lock detection (`kernel32 CreateFileW`)
- Tally Snapshot Cache creation & offline fallback
- Auto-directory and Excel spreadsheet creation
- Reconciled vendor liabilities down to ₹0.00
- CLI batch synchronizers and dry-run balance checks

Run the complete test suite:
```powershell
pytest tests/
```

*Output:*
```text
============================= 40 passed in 15.56s =============================
```

---

## 📂 10. Project Directory Layout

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
│   │   └── Payment_Entry.xlsx       <-- Auto-generated payment journal
│   └── samples/
│       └── Sample.xlsx              <-- Reference template
│
├── src/
│   ├── __init__.py
│   ├── tally_service.py             <-- Interactive Tally XML bridge, snapshot cache & Excel guard
│   ├── tally_sync.py                <-- CLI batch synchronizer orchestrator
│   ├── tally_bill_import.py         <-- Bill parser & master ledger creator
│   ├── tally_payment_import.py      <-- Cheque payment parser & bank allocator
│   └── Payment_Entry.py             <-- Multi-sheet FIFO bill/cheque pairing engine
│
├── tests/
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

## 📜 11. Copyright & Attribution

Developed with ❤️ by **ThoorigAi**.
> *"Colour Your Future through Intelligent Automation"*

&copy; 2026 ThoorigAi. All rights reserved.
