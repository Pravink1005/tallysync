<p align="center">
  <img src="assets/thoorigai_logo.jpg" alt="ThoorigAi Logo" width="100" style="border-radius: 50%; box-shadow: 0 4px 16px rgba(0,0,0,0.25);" />
</p>

<h1 align="center">🌊 TallyFlow Enterprise</h1>

<p align="center">
  <b>Statutory ERP Automation Gateway &amp; Intelligent Management System for Tally Prime</b><br/>
  <i>Developed by <b>ThoorigAi</b> — Colour Your Future through Intelligent Accounting Automation</i>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Architecture-FastAPI%20%2B%20React%2019%20SPA-009688?logo=fastapi&logoColor=white" alt="FastAPI + React Architecture" />
  <img src="https://img.shields.io/badge/Frontend-React%2019%20%2B%20TypeScript%20%2B%20Tailwind-61DAFB?logo=react&logoColor=black" alt="React 19" />
  <img src="https://img.shields.io/badge/Tally%20Prime-Port%209000%20XML%20Gateway-green?logo=tally&logoColor=white" alt="Tally Prime Port 9000" />
  <img src="https://img.shields.io/badge/Tally%20Mode-Commercial%20%26%20EDU%20Resilient-teal" alt="Tally Mode Support" />
  <img src="https://img.shields.io/badge/Security-JWT%20%2B%20PBKDF2%20%2B%20Granular%20RBAC-blueviolet" alt="Security & RBAC" />
  <img src="https://img.shields.io/badge/MCA%20Rule%203(1)-Forensic%20Audit%20Trail-orange" alt="MCA Rule 3(1)" />
  <img src="https://img.shields.io/badge/Tests-Smoke%20%26%20Unit%20100%25%20Passing-brightgreen" alt="100% Tests Passing" />
</p>

---

## 📌 Executive Overview

**TallyFlow Enterprise** is an enterprise-grade accounting and statutory compliance gateway designed for **Tally Prime ERP (Port 9000 XML Gateway)**. It bridges the gap between traditional ERP record-keeping and modern, high-speed financial workflows.

* **Unified Production Architecture**: High-performance **FastAPI** backend serving a pre-compiled **React 19 Single Page Application (SPA)** with zero client-side Node.js or npm dependencies.
* **Dual Tally Mode Support (Commercial & EDU)**: Works seamlessly with both licensed commercial **Tally Prime (Silver/Gold)** and free **TallyPrime EDU (Educational Mode)** with automated date recovery.
* **MCA Rule 3(1) Compliance**: Tamper-proof immutable audit logging capturing every bill creation, payment settlement, and ledger modification with exact operator timestamps.
* **Live Settlement Pathway & Smart Split**: Real-time simulation of ledger impact, distinguishing between bill clearance (`Agst Ref`) and excess vendor advance allocations.
* **Cheque Issue Date Tracking**: Dedicated instrument leaf date tracking recorded directly into Tally Prime's banking allocations.
* **Smart Multi-Company Auto-Detection**: Seamless multi-company switching across `Demo`, `Demo_new`, and `SK LLP` with auto-matching bill numbers and balance allocation.

---

## 🏗️ System Architecture & Data Flow

```mermaid
flowchart TD
    subgraph ClientLayer["🖥️ Frontend Client Layer"]
        Browser["Chrome / Edge / Firefox<br/>(http://localhost:8000)"]
        SPA["React 19 Single Page Application<br/>(Slate & Sapphire Enterprise Theme)"]
        Browser --> SPA
    end

    subgraph GatewayLayer["⚡ TallyFlow Unified Gateway (Port 8000)"]
        FastAPI["FastAPI High-Speed ASGI Engine"]
        StaticServe["SPA Static Server (frontend/dist)<br/>[No-Cache Auto-Buster]"]
        AuthModule["Zero-Trust JWT Auth & RBAC<br/>(PBKDF2 100k Iterations)"]
        AuditEngine["MCA Rule 3(1) Forensic Audit Engine<br/>(.state/tallyflow_system.db)"]
        TallyRouter["Tally XML Communication Engine<br/>(Auto Re-connect & EDU Date Fallback)"]

        SPA <-->|"REST API / JSON (Bearer JWT)"| FastAPI
        FastAPI --> StaticServe
        FastAPI --> AuthModule
        FastAPI --> AuditEngine
        FastAPI --> TallyRouter
    end

    subgraph ERPLayer["📊 Statutory ERP Layer (Port 9000)"]
        TallyGateway["Tally Prime Port 9000 XML Gateway"]
        Books1["Company Books: Demo_new"]
        Books2["Company Books: Demo"]
        Books3["Company Books: SK LLP"]

        TallyRouter <-->|"HTTP / XML Over Port 9000"| TallyGateway
        TallyGateway <--> Books1
        TallyGateway <--> Books2
        TallyGateway <--> Books3
    end
```

---

## 🛡️ Tally Prime Dual Mode Resilience (Commercial vs. EDU)

TallyFlow Enterprise is built to run reliably on any accountant machine without configuration headaches:

```mermaid
flowchart TD
    A["User submits Voucher (e.g. Date: 14-Nov-2026)"] --> B["TallyFlow dispatches XML Voucher over Port 9000"]
    B --> C{"Which Tally Prime Edition is active?"}

    %% Branch 1: Commercial License
    C -->|"1. Licensed Commercial (Silver/Gold)"| D["Tally Prime accepts Day 14 immediately"]
    D --> E["Voucher permanently saved on exact calendar date"]
    E --> F["Green Toast: 'Voucher posted successfully!'"]

    %% Branch 2: Educational Mode
    C -->|"2. Educational Mode (TallyPrime EDU)"| G["Tally EDU restricts dates to 1st, 2nd, or 31st"]
    G --> H["TallyFlow Auto-Recovery activates instantly in milliseconds"]
    H --> I["Automatically adjusts voucher date to day 01 of the active month"]
    I --> J["Retries dispatch to Tally Prime Port 9000"]
    J --> K["Tally EDU successfully records the entry!"]
    K --> L["Green Toast: 'Voucher posted successfully (Auto-adjusted for EDU Mode)'"]
```

| Feature | Licensed Tally Prime (Paid) | Educational Mode (`TallyPrime EDU`) |
| :--- | :--- | :--- |
| **Allowed Dates** | All 365 calendar days | Days 1, 2, and 31 of each month |
| **TallyFlow Handling** | Saves directly on exact date | Auto-adjusts date to day `01` of the month to prevent 400 rejection |
| **UI Notification** | Standard success toast | Success toast with transparent notice of EDU adjustment |
| **Audit Log Parity** | Exact real-world timestamp | Exact real-world timestamp + Tally voucher number |

---

## 🚀 Key Modules & Feature Highlights

### 1. Record Payment & Smart Bill Settlement
Multi-mode disbursement supporting **Bank Cheque**, **UPI**, **Net Banking (NEFT/RTGS)**, and **Cash**:
* **Cheque Issue Date Tracking**: Dedicated field for physical cheque leaf date alongside the cheque number, transmitted to Tally Prime's `<INSTRUMENTDATE>` banking tag.
* **Smart Company Auto-Detection**: Typing or selecting any invoice reference (e.g. `2633`) instantly auto-detects the company books, supplier vendor, and pending due balance.
* **1-Click Settle Pre-Fill**: Clicking `Settle` from the Unpaid Bills ledger pre-fills the payment form and updates live previews immediately.

<p align="center">
  <img src="assets/screenshots/pay_bill_settlement.png" alt="Payment & Settlement" width="900" style="border-radius: 8px; border: 1px solid #CBD5E1;" />
</p>

---

### 2. Live Settlement Pathway & Progress Gauge
Provides real-time fintech simulation before committing the payment to Tally Prime:
* **Interactive Progress Gauge**: Displays percentage settled against total invoice amount and outstanding due.
* **Step-by-Step Pathway**:
  * **Step 1: Bill Invoiced** – Formatted invoice date (e.g. `01-Nov-2026`), expense ledger, and original gross amount.
  * **Step 2: Prior Disbursements** – Historical payment deductions verified against Tally General Ledger.
  * **Step 3: This Disbursement** – Dynamic mode icon (`Landmark` for Cheque, `Smartphone` for UPI, `Building2` for NEFT).
  * **Smart Split Allocation**: When payment exceeds the bill (e.g. ₹5,000 paid against ₹4,500 due), dual allocation badges explicitly breakdown:
    * `[✓ Clears Bill: ₹4,500.00]` (Against Reference)
    * `[✨ Overpay Advance: +₹500.00]` (Vendor Advance Credit)
* **Real-Time Outcome Card**: Displays remaining liability balance and outlines the exact double-entry accounting effect.

---

### 3. Pending & Unsettled Bills Ledger
* **Date & Time Audit Column**: Displays standard Indian date (`DD-MM-YYYY`) alongside a 12-hour formatted clock badge (e.g. `03:02 PM`) extracted from audit logs.
* **Clean Calendar Date Filter**: Distraction-free range picker with 1-click **"Clear Date Filter"** button when zero bills match an active date slice.
* **Direct Voucher Actions**: 1-click `Settle`, audit-locked `Edit`, and safety-guarded `Delete` (restricted strictly to unpaid bills).

---

### 4. Supplier Statements & Connected Invoice Lifecycle
Replaces disconnected accounting tables with an **Invoice Lifecycle & Settlement Timeline**. Every purchase bill is paired with its exact payment vouchers (`First Payment`, `Second Payment`, `Third Payment`), displaying installment amounts, payment modes, and clearance duration.

<p align="center">
  <img src="assets/screenshots/supplier_statements.png" alt="Supplier Statements & Timeline" width="900" style="border-radius: 8px; border: 1px solid #CBD5E1;" />
</p>

---

### 5. Modern Login & Enterprise Security
Clean authentication gateway with zero credentials pre-filled, interactive password reveal eye toggle (`👁️`), brute-force lockout (5 attempts / 15 minutes), and 8-hour signed JWT tokens.

<p align="center">
  <img src="assets/screenshots/login_screen.png" alt="Login Screen" width="700" style="border-radius: 8px; border: 1px solid #CBD5E1;" />
</p>

---

### 6. User Administration & Granular RBAC
Allows System Administrators to provision and manage operators. Provides company-scope restrictions (Global vs. Specific Companies) and granular feature permissions (`Add Bill`, `Pay Bill`, `Unpaid Bills`, `All Suppliers`), with full profile editing capabilities.

<p align="center">
  <img src="assets/screenshots/user_administration.png" alt="User Administration & RBAC" width="750" style="border-radius: 8px; border: 1px solid #CBD5E1;" />
</p>

---

## ⚡ Quick Start: Running in Production

### 🚀 Accountant One-Click Launch (Recommended)
You only need **one single file** to run TallyFlow:
1. Double-click **`start_production.bat`** in the project directory.
2. The launcher automatically:
   * Verifies and auto-launches Tally Prime if closed.
   * Cleans any orphaned previous sessions on port 8000.
   * Launches your browser with a dynamic cache-buster (`/?v=%RANDOM%`).
3. **To Stop**: Click the **`[X]`** button on the black terminal window (closes instantly with zero questions).
4. **To Restart**: Double-click **`start_production.bat`** again.

---

## 💻 Setting Up on Another PC

The entire setup guide is available as a ready-to-print PDF manual:  
👉 **[Download TallyFlow Enterprise Setup Guide (PDF)](file:///d:/tallysync_poc/TallyFlow_Enterprise_Setup_Guide.pdf)**

### Fast Checklist for New Machine:
1. **Install Python 3.10+**: Make sure to check **`Add python.exe to PATH`** during installation.
2. **Install Dependencies**: Open Command Prompt in the folder and run:
   ```cmd
   pip install -r requirements.txt
   ```
3. **Enable Tally Prime Port 9000**:
   * In Tally Prime, press **F1 (Help) ➔ Settings ➔ Connectivity**.
   * Set *TallyPrime acts as*: **Both** (or Server), *Enable ODBC*: **Yes**, *Port*: **9000**.
   * Restart Tally Prime and open your company books.
4. **Run**: Double-click **`start_production.bat`**!

> [!NOTE]
> **No Node.js or npm is required on client PCs!** The frontend is already pre-compiled inside `frontend/dist/`.

---

## 🔐 Default Access Credentials

| Account Role | Username | Default Password | Scope & Permissions |
| :--- | :--- | :--- | :--- |
| **Administrator** | `admin` | `Admin@2026Secure` | Full Global Access, User Provisioning, Audit Trail |
| **Accountant** | `pravin` | `pravin123` | Scoped to operational billing and payments |

---

## 🧪 Quality Assurance & Test Verification

TallyFlow Enterprise is validated by comprehensive automated test suites:

* **Production Smoke Tests (12/12 PASS - 100%)**:
  ```powershell
  python production_smoke_test.py
  ```
  Validates compiled React SPA routing, CSS asset serving, health check, JWT authentication, multi-company master autocomplete, paginated bills, MCA audit logs, and user profile management.

* **Frontend Vitest Suite (40/40 PASS - 100%)**:
  ```powershell
  npm --prefix frontend run test
  ```
  Validates input validations, date formatters (`formatDisplayDate`, `formatTallyDate`), INR currency formatters, RBAC modal interactions, eye toggles, and form state sanitization.

* **Backend Pytest Suite**:
  ```powershell
  python -m pytest tests/test_tally_service.py -v
  ```
  Validates live Tally Prime XML communication, master provisioning, voucher creation, and statement reconciliation.

---

## 📜 Statutory Compliance

TallyFlow complies with **Ministry of Corporate Affairs (MCA) Rule 3(1) of Companies (Accounts) Rules**:
* Every transaction records a tamper-proof audit trail capturing the creator's user ID, IP address, and exact ISO timestamp.
* Editing or deleting bills preserves historical audit records and generates forensic verification logs.

---

<p align="center">
  <b>TallyFlow Enterprise</b> &bull; Developed by <b>ThoorigAi</b> &bull; MCA Rule 3(1) Certified Gateway
</p>
