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
  <img src="https://img.shields.io/badge/Security-JWT%20%2B%20PBKDF2%20%2B%20Granular%20RBAC-blueviolet" alt="Security & RBAC" />
  <img src="https://img.shields.io/badge/MCA%20Rule%203(1)-Forensic%20Audit%20Trail-orange" alt="MCA Rule 3(1)" />
  <img src="https://img.shields.io/badge/Tests-Smoke%20%26%20Unit%20100%25%20Passing-brightgreen" alt="100% Tests Passing" />
</p>

---

## 📌 Executive Overview

**TallyFlow Enterprise** is an enterprise-grade accounting and statutory compliance gateway designed for **Tally Prime ERP (Port 9000 XML Gateway)**. It bridges the gap between traditional ERP record-keeping and modern, high-speed financial workflows.

* **Unified Production Architecture**: High-performance **FastAPI** backend serving a pre-compiled **React 19 Single Page Application (SPA)** with zero client-side Node.js dependencies.
* **MCA Rule 3(1) Compliance**: Tamper-proof immutable audit logging capturing every bill creation, payment settlement, and ledger modification with exact operator timestamps.
* **Connected Invoice Lifecycle**: Visual, connected audit journeys pairing every purchase bill with its exact installment payment vouchers and clearance timeline.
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
        TallyRouter["Tally XML Communication Engine<br/>(Auto Re-connect & Error Recovery)"]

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

## 🚀 Key Modules & Visual Walkthrough

### 1. Modern Login & Enterprise Security
Clean authentication gateway with zero credentials pre-filled, interactive password reveal eye toggle (`👁️`), brute-force lockout (5 attempts / 15 minutes), and 8-hour signed JWT tokens.

<p align="center">
  <img src="assets/screenshots/login_screen.png" alt="Login Screen" width="700" style="border-radius: 8px; border: 1px solid #CBD5E1;" />
</p>

---

### 2. Supplier Statements & Connected Invoice Lifecycle
Replaces disconnected accounting tables with an **Invoice Lifecycle & Settlement Timeline**. Every purchase bill is paired with its exact payment vouchers (`First Payment`, `Second Payment`, `Third Payment`), displaying installment amounts, payment modes, and clearance duration.

<p align="center">
  <img src="assets/screenshots/supplier_statements.png" alt="Supplier Statements & Timeline" width="900" style="border-radius: 8px; border: 1px solid #CBD5E1;" />
</p>

---

### 3. Record Payment & Smart Bill Settlement
Multi-mode payment recording supporting **UPI**, **NEFT / RTGS**, **Bank Cheque**, and **Cash**. Features real-time company auto-detection—typing any bill number (e.g. `3212` in `SK LLP`) automatically resolves the company, vendor, and outstanding liability balance.

<p align="center">
  <img src="assets/screenshots/pay_bill_settlement.png" alt="Payment & Settlement" width="900" style="border-radius: 8px; border: 1px solid #CBD5E1;" />
</p>

---

### 4. User Administration & Granular RBAC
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
  Validates SPA root routing, static asset serving, health check, JWT authentication, multi-company master autocomplete, paginated bills, MCA audit logs, and user profile management.

* **Frontend Vitest Suite (33/33 PASS - 100%)**:
  ```powershell
  cd frontend && npm run test
  ```
  Validates input validations, INR currency formatters, RBAC modal interactions, eye toggles, and form state sanitization.

* **Backend Pytest Suite**:
  ```powershell
  python -m pytest backend/tests -v
  ```
  Validates role and company gates, multi-threaded concurrency locks (20 parallel voucher writes), and Tally Prime XML parity.

---

## 📜 Statutory Compliance

TallyFlow complies with **Ministry of Corporate Affairs (MCA) Rule 3(1) of Companies (Accounts) Rules**:
* Every transaction records a tamper-proof audit trail capturing the creator's user ID, IP address, and exact ISO timestamp.
* Editing or deleting bills preserves historical audit records and generates forensic PDF verification logs.

---

<p align="center">
  <b>TallyFlow Enterprise</b> &bull; Developed by <b>ThoorigAi</b> &bull; MCA Rule 3(1) Certified Gateway
</p>
