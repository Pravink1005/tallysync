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
  <img src="https://img.shields.io/badge/Security-Zero--Trust%20Auth%20%26%20RBAC-blueviolet" alt="Security & RBAC" />
  <img src="https://img.shields.io/badge/Audit-Dual--Party%20Activity%20Trail-orange" alt="Audit & Activity Trail" />
  <img src="https://img.shields.io/badge/Tests-91%2B%20Passing-brightgreen" alt="Tests 91+ Passing" />
  <img src="https://img.shields.io/badge/Accounting-Double--Entry%20Balanced-success" alt="Balanced Books" />
</p>

---

## 📸 Visual Showcase & User Interface

<div align="center">

### 1. Zero-Trust Sign-In Screen (Cold-Start Gate)
*Blocks all accounting data and tabs until credentials are authenticated against the secure bcrypt/hash user store.*
<img src="assets/screenshots/01_login_screen.png" alt="TallyFlow Login Screen" width="90%" style="border-radius: 8px; border: 1px solid #ddd; margin-bottom: 20px;" />

### 2. Administrator Executive Dashboard & Security Warning Banner
*Features real-time Tally sync metrics, quick-action dialogs, and a default-password warning banner when `admin123` is active.*
<img src="assets/screenshots/02_admin_dashboard.png" alt="TallyFlow Admin Dashboard" width="90%" style="border-radius: 8px; border: 1px solid #ddd; margin-bottom: 20px;" />

### 3. Customer Role Isolation (Zero Audit / User Management Access)
*Role-based views strictly hide administrative actions (`👥 Users`) and compliance records (`🛡️ Audit Logs`).*
<img src="assets/screenshots/03_customer_view.png" alt="Customer Role Restricted View" width="90%" style="border-radius: 8px; border: 1px solid #ddd; margin-bottom: 20px;" />

### 4. Interactive Pay Bill (UPI / NEFT / Cheque / Cash Validation)
*Strict mandatory instrument validation (12-char UPI UTR, 8+ char NEFT reference, Cheque number) with instant Tally XML posting.*
<img src="assets/screenshots/04_upi_payment.png" alt="Pay Bill Flow & Smart Split" width="90%" style="border-radius: 8px; border: 1px solid #ddd; margin-bottom: 20px;" />

### 5. Live Bills & Statements Overview
*Multi-company live outstanding lookup, 1-click settlement navigation, and audit-locked invoice editing.*
<img src="assets/screenshots/05_bills_overview.png" alt="Bills & Statements Overview" width="90%" style="border-radius: 8px; border: 1px solid #ddd; margin-bottom: 20px;" />

### 6. Live Day Book & Zero-Liability Reconciliation
*Vouchers confirmed in Tally Prime's Day Book with mathematically verified ₹0.00 balances.*
<img src="assets/screenshots/06_tally_day_book_clean.png" alt="Tally Prime Day Book Clean State" width="90%" style="border-radius: 8px; border: 1px solid #ddd; margin-bottom: 20px;" />

</div>

---

## 📖 1. What is TallyFlow?

In traditional accounting, invoice booking and payment disbursements are maintained across disparate Excel sheets, bank slips, and paper vouchers:
- Invoices are received and keyed in by billing or warehouse staff (`Bill_Entry.xlsx`).
- Cheques, UPI transfers, and NEFT payments are handled separately by the treasury or management desk (`Payment_Entry.xlsx`).
- Disconnected records lead to ledger mismatches, orphaned payments, and extensive manual reconciliation.
- Standard imports lack verification: non-existent bills report false success, missing UTR numbers make bank audits impossible, and unauthorized users can view sensitive company books.

**TallyFlow eliminates these operational bottlenecks:**
1. **Interactive Web Application (`app.py`):** An intuitive Streamlit-powered dashboard for real-time purchase bill entry, multi-mode bank disbursements, and live vendor balance queries.
2. **Instant Two-Way Synchronization:** Every transaction submitted in the web UI is **instantly posted directly to Tally Prime via native XML on Port 9000** and auto-appended to Excel worksheets (`Bill_Entry.xlsx` & `Payment_Entry.xlsx`).
3. **Smart Split Overpayment Engine:** Automatically bifurcates payments exceeding the invoice amount into **Bill Clearance (`Agst Ref`)** and **Supplier Advance (`ADV-<ref>`)** in a single atomic transaction.
4. **Zero-Trust Login Gate & RBAC:** Comprehensive sign-in enforcement, salted password hashing, minimum 8-character passwords, and role isolation distinguishing `admin` from `customer`.
5. **Dual CA & Customer Audit Trail:** Dedicated `🛡️ 4. Audit & Activity Logs` tab powered by an immutable SQLite ledger capturing every login, bill creation, edit, deletion, and payment with before/after diffs.
6. **Strict Instrument Validation:** Mandatory 12-character alphanumeric UPI UTRs, 8+ character NEFT transaction references, and mandatory Cheque numbers before any XML is posted.
7. **XML Deletion & Edit Safeguards:** Validates genuine `<DELETED>` counts returned by Tally Prime. Returns `(False, "Bill not found in Tally Prime")` on missing records and preserves local `.state/` snapshot files.
8. **Autonomous Multi-Company RPA:** Automatically provisions new companies in Tally Prime, scans `tally.ini`, and loads dormant companies into memory in seconds.
9. **Desktop Excel Lock Guard:** Native Windows `kernel32 CreateFileW` check prevents corrupt writes and data collisions if a spreadsheet is currently open on an accountant's desktop.

---

## 💎 2. Architectural Breakthroughs & Core Features

| Breakthrough Feature | Traditional Challenge | TallyFlow Solution |
| :--- | :--- | :--- |
| **🔐 Zero-Trust Authentication Gate** | Default app startup exposes accounting tabs, balances, and company books without login verification. | Immediate `st.stop()` execution on cold-start until credentials authenticate via `src/auth_service.py`. Enforces 8+ char passwords and warns admins while `admin123` is active. |
| **🛡️ Dual-Party Audit Trail** | Accounting changes and bill deletions occur without attribution, leaving CAs unable to verify who modified records. | SQLite-backed immutable audit log (`src/audit_service.py`). Tracks every user action with diff summaries, date/user filters, and Excel audit export. Hidden from customer profiles. |
| **💳 Mandatory Banking Instrument Validation** | Payments saved with blank or incomplete UTR numbers create reconciliation chaos during bank audits. | Blocking client-side & server-side validation: UPI requires exactly 12 alphanumeric characters; NEFT requires at least 8 alphanumeric characters; Cheque requires cheque number. |
| **🔍 Tally Prime XML Delete/Update Verification** | Tally returns `ERRORS=0` and `DELETED=0` for missing vouchers, which naive integrations report as successful deletions. | Strict parser inspection of `<DELETED>`. Returns `(False, "Bill not found in Tally Prime")` if count is zero, aborting state modifications and preventing phantom voucher creation. |
| **⚡ "Smart Split" Overpayment Engine** | Paying ₹50,000 against a ₹15,000 bill creates accounting anomalies or crashes standard import tools. | Automatically splits transactions into two XML allocations: 1) `<BILLTYPE>Agst Ref</BILLTYPE>` (₹15,000), and 2) `<BILLTYPE>Advance</BILLTYPE>` (₹35,000 credited under `ADV-<ref>`). |
| **📦 Clean Product Ledger Intelligence** | Single-character dummy items (e.g. `"B"`) pollute Tally's ledger chart and dropdowns. | Cleans narration strings, validates `>= 2 characters`, and filters single-character items out of all master dropdowns. |
| **🏦 On-Demand Bank Account Provisioning** | Paying from a new bank requires opening Tally, navigating menus, and manually creating the ledger. | Users select **`➕ Add New Bank Account...`** directly in the payment dropdown. TallyFlow automatically creates the ledger under `Bank Accounts` in Tally Prime. |
| **🔒 Statutory Audit Invoice Immutability** | Altering invoice references on booked bills breaks statutory audit trails and GST e-way matching. | Invoice references are audit-locked in the Edit modal. If an invoice reference is wrong, users must explicitly delete and re-book with a logged audit trail. |
| **🧠 Multi-Company Intelligence & RPA** | Dormant companies on disk require manual `Alt + F3` loading, leading to "missing company" confusion. | `🔄 Refresh` scans Tally's data directory, synchronizes `tally.ini` for auto-load on startup, and provisions new companies via background keystroke automation. |
| **⚡ Sub-Millisecond Streamlit Cache** | Querying Tally Prime's single-threaded XML engine on every click creates a **~6.2-second UI lag**. | Multi-tiered `@st.cache_data` memory layer with budgeted TTLs and write-through cache invalidation. Re-executes in **1.48 ms (4,215x acceleration)**. |
| **🛡️ Desktop Excel File Lock Guard** | Writing to open spreadsheets crashes scripts with `PermissionError` or corrupts workbooks. | Uses Windows `kernel32 CreateFileW` to check for open locks before attempting writes, showing an advisory banner in the UI. |

---

## 🏗️ 3. System Architecture & Workflow

```mermaid
flowchart TD
    subgraph Client ["💻 Web Interface (Streamlit / app.py)"]
        AUTH{"🔐 Auth Gate<br/>(src/auth_service.py)"}
        A1["📥 1. Add Bill"]
        A2["💵 2. Pay Bill (UPI / NEFT / Cheque / Cash)"]
        A3["📋 3. Bills & Statements (Live Unpaid)"]
        A4["🛡️ 4. Audit & Activity Logs (Admin Exclusive)"]
    end

    subgraph Core ["⚡ TallyFlow Service Layer (src/tally_service.py)"]
        V1["Voucher & Instrument Validator<br/>(12-char UPI, 8-char NEFT, Cheque No)"]
        V2["Smart Split Engine<br/>(Bill Clearance + Advance Allocation)"]
        V3["XML Request & Response Engine<br/>(Strict DELETED/ERRORS Check)"]
        V4["Audit Logger<br/>(src/audit_service.py)"]
        V5["Excel Lock Guard<br/>(kernel32 CreateFileW)"]
    end

    subgraph Storage ["📁 Local Storage & Excel Engine"]
        S1["Bill_Entry.xlsx (Monthly Tabs)"]
        S2["Payment_Entry.xlsx (Monthly Tabs)"]
        S3[".state/tally_audit.db (SQLite Audit Trail)"]
        S4[".state/tally_snapshot.json (Offline Cache)"]
    end

    subgraph Tally ["🏢 Tally Prime ERP (Port 9000 XML Server)"]
        T1["Auto-Created Ledger Masters<br/>(Sundry Creditors, Bank Accounts, Expenses)"]
        T2["Journal Vouchers<br/>(Dr. Expense / Cr. Vendor)"]
        T3["Payment Vouchers<br/>(Dr. Vendor / Cr. Bank or Cash)"]
        T4["Day Book & Balanced Ledger<br/>(₹0.00 Liability)"]
    end

    AUTH -->|Authenticated Admin| A1 & A2 & A3 & A4
    AUTH -->|Authenticated Customer| A1 & A2 & A3
    A1 & A2 --> V5
    V5 -->|Free| V1
    V1 --> V2
    V2 --> V3
    V3 -->|XML Import Request| T1 & T2 & T3
    T3 --> T4
    V3 -->|On Success| S1 & S2
    V3 -->|Log Activity| V4 --> S3
```

---

## 🚀 4. Quickstart & Installation

### Prerequisites
- **Python:** 3.10 or higher
- **Tally Prime:** Running locally or over LAN with ODBC/XML Server enabled on **Port 9000**
  - In Tally Prime: Press `F12` > *Advanced Configuration* > Set *TallyPrime acts as* to **Both / Server** and *Port* to **9000**.
- **Operating System:** Windows 10/11 or Windows Server

### Installation Steps

1. **Clone the repository:**
   ```bash
   git clone https://github.com/your-username/tallysync_poc.git
   cd tallysync_poc
   ```

2. **Create and activate a virtual environment:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. **Install dependencies:**
   ```powershell
   pip install -r requirements.txt
   pip install pytest playwright
   playwright install chromium
   ```

4. **Launch the TallyFlow web application:**
   ```powershell
   streamlit run app.py
   ```
   Open your browser at `http://localhost:8501`.

5. **Default Credentials:**
   - **Username:** `admin`
   - **Password:** `admin123`
   *(A security banner will appear reminding you to change this default password upon login).*

---

## 🧪 5. Testing & Verification

TallyFlow includes a dual testing suite: unit tests with fake Tally mocking and live end-to-end Playwright browser automation against real Tally Prime.

### 1. Automated Pytest Suite (91+ Tests)
Runs without requiring a live Tally Prime instance by leveraging in-memory XML mocks:
```powershell
pytest tests/ -v
```

### 2. Live Browser E2E Suite (Playwright)
Validates all UI dialogs, login gates, UPI/NEFT blocking validations, voucher deletions, and Day Book purges against live Tally Prime (`Demo_new`):
```powershell
python -u tests/test_playwright_qa.py
```

---

## 📂 6. Project Directory Layout

```text
tallysync_poc/
│
├── .state/                          <-- Runtime state, offline snapshot & SQLite audit DB
│   ├── tally_snapshot.json          <-- Instant verified Tally Prime snapshot
│   ├── tally_audit.db               <-- Immutable SQLite audit log database
│   └── ui_vouchers_log.json         <-- Historical UI transactions log
│
├── .streamlit/
│   └── config.toml                  <-- FinTech executive theme configuration
│
├── assets/
│   ├── thoorigai_logo.jpg           <-- ThoorigAi brand asset & favicon
│   └── screenshots/                 <-- Real-world Playwright evidence screenshots
│       ├── 01_login_screen.png
│       ├── 02_admin_dashboard.png
│       ├── 03_customer_view.png
│       ├── 04_upi_payment.png
│       ├── 05_bills_overview.png
│       └── 06_tally_day_book_clean.png
│
├── data/
│   ├── input/
│   │   ├── Bill_Entry.xlsx          <-- Purchase invoice spreadsheet
│   │   ├── Payment_Entry.xlsx       <-- Payment disbursement spreadsheet
│   │   ├── Demo/                    <-- Company-isolated spreadsheets
│   │   └── Demo_new/                <-- Multi-company test spreadsheets
│   └── samples/
│       └── Sample.xlsx              <-- Reference spreadsheet template
│
├── src/
│   ├── __init__.py
│   ├── auth_service.py              <-- PBKDF2/SHA-256 user authentication & RBAC engine
│   ├── audit_service.py             <-- SQLite immutable audit & activity trail engine
│   ├── tally_service.py             <-- Interactive Tally XML bridge, snapshot cache & Excel guard
│   ├── tally_rpa.py                 <-- Windows RPA automator & tally.ini startup sync engine
│   ├── tally_sync.py                <-- CLI batch synchronizer orchestrator
│   ├── tally_bill_import.py         <-- Bill parser & master ledger creator
│   ├── tally_payment_import.py      <-- Cheque/UPI/NEFT payment parser & bank allocator
│   └── Payment_Entry.py             <-- Multi-sheet FIFO bill/payment pairing engine
│
├── tests/
│   ├── test_auth_and_audit.py       <-- Auth gate, RBAC, password length & audit tests
│   ├── test_bug_fixes.py            <-- Pytest tests for UPI/NEFT UTRs and delete validation
│   ├── test_playwright_qa.py        <-- Live Playwright E2E browser verification suite
│   ├── test_smart_split_and_item_clean.py <-- Smart Split & clean product ledger tests
│   ├── test_edit_dialog_and_bank_addition.py <-- Bank creation & locked invoice audit tests
│   ├── test_bill_edit_delete.py     <-- Bill alteration & deletion test suite
│   ├── benchmark_caching_speed.py   <-- Real-time latency benchmark & speedup profiling
│   ├── test_caching_layer.py        <-- Caching & snapshot consistency test suite
│   ├── test_resilience_and_edge_cases.py <-- Adversarial error & edge-case test suite
│   ├── test_smart_company_sync.py   <-- Multi-company startup & tally.ini sync tests
│   ├── test_interactive_ui_pipeline.py <-- Full interactive UI & multi-mode pipeline tests
│   └── test_tally_service.py        <-- Core Tally service unit tests
│
├── app.py                           <-- Streamlit Web Application (TallyFlow)
├── tally_worker.py                  <-- Continuous background file watcher daemon
├── tally_sync.py                    <-- Root CLI execution wrapper
├── requirements.txt                 <-- Python package dependencies
├── .gitignore                       <-- Excludes cache, logs, backups, and XML temp files
└── README.md                        <-- Comprehensive documentation & system guide
```

---

## 📜 7. Copyright & Attribution

Developed with ❤️ by **ThoorigAi**.
> *"Colour Your Future through Intelligent Automation"*

&copy; 2026 ThoorigAi. All rights reserved.
