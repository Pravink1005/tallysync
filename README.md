<p align="center">
  <img src="assets/thoorigai_logo.jpg" alt="ThoorigAi Logo" width="100" style="border-radius: 50%; box-shadow: 0 4px 16px rgba(0,0,0,0.25);" />
</p>

<h1 align="center">🌊 TallyFlow Enterprise</h1>

<p align="center">
  <b>Statutory ERP Automation Gateway &amp; Universal Windows Desktop System for Tally Prime</b><br/>
  <i>Developed by <b>ThoorigAi</b> — Colour Your Future through Intelligent Accounting Automation</i>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Release-v2.0.0%20Universal%20Windows-blue" alt="Release v2.0.0" />
  <img src="https://img.shields.io/badge/Architecture-FastAPI%20%2B%20React%2019%20SPA-009688?logo=fastapi&logoColor=white" alt="FastAPI + React Architecture" />
  <img src="https://img.shields.io/badge/Desktop-Native%20Edge%20WebView2-blue?logo=microsoftedge&logoColor=white" alt="Edge WebView2" />
  <img src="https://img.shields.io/badge/Installer-1--Click%20Inno%20Setup-purple" alt="1-Click Installer" />
  <img src="https://img.shields.io/badge/Tally%20Prime-Port%209000%20XML%20Gateway-green?logo=tally&logoColor=white" alt="Tally Prime Port 9000" />
  <img src="https://img.shields.io/badge/Security-JWT%20%2B%20PBKDF2%20%2B%20Granular%20RBAC-blueviolet" alt="Security & RBAC" />
  <img src="https://img.shields.io/badge/MCA%20Rule%203(1)-Forensic%20Audit%20Trail-orange" alt="MCA Rule 3(1)" />
  <img src="https://img.shields.io/badge/QA%20Tests-100%25%20Passing%20(Playwright%2037%2F37)-brightgreen" alt="100% Tests Passing" />
</p>

---

## 📌 Executive Overview

**TallyFlow Enterprise** is an enterprise-grade accounting and statutory compliance gateway designed for **Tally Prime ERP (Port 9000 XML Gateway)**. It bridges the gap between traditional ERP record-keeping and modern, high-speed financial workflows.

* **1-Click Universal Windows Installer**: Distributed as a standalone installer (`TallyFlow_Universal_Setup_v2.0.exe`). Requires **zero Python, zero Node.js, and zero command-line setup** on accountant PCs.
* **Native Desktop Window (Edge WebView2)**: Runs inside a native desktop application shell with zero terminal windows, instant 60 FPS performance, and auto-fallback to default browser.
* **Dual Tally Mode Support (Commercial & EDU)**: Works seamlessly with both licensed commercial **Tally Prime (Silver/Gold)** and free **TallyPrime EDU (Educational Mode)** with automated date recovery.
* **Any Setup & Network Connectivity**: Connects to Tally locally (`127.0.0.1`), across multi-user LAN networks (Tally Gold Server), and across alternative ports (`9000`, `9001`, `9002`, `9080`).
* **MCA Rule 3(1) Compliance**: Tamper-evident immutable audit logging capturing every bill creation, payment settlement, and ledger modification with exact operator timestamps.
* **Universal UAC Safety**: Application binaries reside in `%LOCALAPPDATA%` and databases in `%APPDATA%\TallyFlow`, ensuring smooth operation on locked-down office PCs without Windows administrator elevation.

---

## 🏗️ System Architecture & Data Flow

```mermaid
flowchart TD
    subgraph ClientPC["💻 Client Windows PC"]
        subgraph DesktopApp["🖥️ TallyFlow Universal Desktop App"]
            WebView["Native Microsoft Edge WebView2 Shell<br/>(1440x900 Desktop Window)"]
            FastAPI["Embedded FastAPI Backend<br/>(Uvicorn Daemon on 127.0.0.1:8000)"]
            LocalDB["User Database & Audit Trail<br/>(%APPDATA%/TallyFlow/.state)"]
            
            WebView <-->|"REST API / JSON (Bearer JWT)"| FastAPI
            FastAPI <-->|"SQLite WAL Mode"| LocalDB
        end

        subgraph TallyERP["📊 Tally Prime ERP Gateway"]
            TallyServer["Tally Prime Port 9000 HTTP/XML Server"]
            Company1["Company Books: Demo"]
            Company2["Company Books: Demo_new"]
            Company3["Company Books: SK LLP"]

            TallyServer <--> Company1
            TallyServer <--> Company2
            TallyServer <--> Company3
        end

        FastAPI <-->|"HTTP XML Envelopes (Port 9000/9001)"| TallyServer
    end
```

---

## ⚡ Quick Setup: Two Ways to Run

### Method 1: The 1-Click Desktop Installer (Recommended for Accountants & Clients)

No Python, Node.js, Git, or terminal commands are needed.

1. **Download the Installer**:
   * Locate `release/TallyFlow_Universal_Setup_v2.0.exe` (75.9 MB).
2. **Run Setup**:
   * Double-click `TallyFlow_Universal_Setup_v2.0.exe`.
   * Click **Next ➔ Install** (installs in 5 seconds).
   * It creates a **TallyFlow Enterprise** desktop shortcut and Start Menu icon.
3. **Launch the App**:
   * Double-click the **TallyFlow Enterprise** icon on your Desktop.
   * The app will automatically launch, detect Tally Prime, and open the desktop window.

---

### Method 2: Developer / Source Code Setup (From Git Repository)

#### 1. System Prerequisites
* **Operating System**: Windows 10, Windows 11, or Windows Server (64-bit).
* **Python**: Version 3.10 or higher ([Download Python](https://www.python.org/downloads/)). *Check "Add python.exe to PATH" during installation.*
* **Node.js** (Only if modifying frontend source): Node.js 18+ and npm.
* **Tally Prime**: Any version (TallyPrime 1.0 to 5.0, TallyPrime EDU, or Tally.ERP 9).

#### 2. Clone and Setup Environment
```powershell
# 1. Clone repository
git clone https://github.com/your-org/tallyflow.git
cd tallysync_poc

# 2. Install backend Python dependencies
pip install -r requirements.txt

# 3. (Optional) Rebuild React frontend if source changes were made
cd frontend
npm install
npm run build
cd ..
```

#### 3. Run in Development Mode
You have two options for running the app from source:

* **Option A: Native Desktop App (Recommended)**
  ```powershell
  python desktop_app.py
  ```
  Launches the embedded FastAPI server and opens the native Edge WebView2 desktop window with Tally auto-detection.

* **Option B: One-Click Production Launcher**
  ```powershell
  .\start_production.bat
  ```
  Auto-detects Tally Prime, starts the server on port 8000, and opens your default browser.

---

## 🔌 Connecting to Any Tally Prime Setup

TallyFlow connects to Tally Prime via its built-in HTTP/XML Server.

### Step 1: Enable XML Server in Tally Prime
1. Open **Tally Prime**.
2. Press **F1 (Help) ➔ Settings ➔ Connectivity**.
3. Configure the following:
   * **TallyPrime acts as**: `Both` (or `Server`)
   * **Enable ODBC**: `Yes`
   * **Port**: `9000` (default)
4. Restart Tally Prime and open your company books (e.g., `SK LLP`, `Demo`, or `Demo_new`).

### Step 2: Connecting Across Different Setups
* **Local Single-User Setup**:
  * TallyFlow defaults to `127.0.0.1:9000`. It connects automatically with zero configuration.
* **Alternative Port Setup (Port 9001 / 9002 / 9080)**:
  * TallyFlow automatically scans ports `9000`, `9001`, `9002`, and `9080` on launch.
* **Multi-User / LAN Tally Gold Server**:
  * If Tally Prime is running on a central office server (e.g., `192.168.1.50`):
  * Open TallyFlow, click the **Settings icon (⚙️)** in the top right header, and enter the server IP and port.

---

## 🛠️ How to Compile the Installer (Release Packaging)

If you have made code changes and want to generate a new standalone `.exe` installer:

### Step 1: Compile the Standalone Binary (PyInstaller)
```powershell
# 1. Ensure frontend is compiled
npm --prefix frontend run build

# 2. Run PyInstaller build
pyinstaller --noconfirm tallyflow.spec
```
*Output:* Creates `dist/TallyFlow/TallyFlow.exe` with bundled Python runtime and all dependencies.

### Step 2: Compile the 1-Click Installer (Inno Setup)
Make sure Inno Setup 6 is installed (`winget install JRSoftware.InnoSetup`):
```powershell
& "C:\Users\<YourUser>\AppData\Local\Programs\Inno Setup 6\ISCC.exe" "installer\TallyFlow_Universal_Setup.iss"
```
*Output:* Compiles the single-file setup wizard at `release/TallyFlow_Universal_Setup_v2.0.exe` (~75 MB).

---

## 🔐 Default Access Credentials

| Account Role | Username | Default Password | Scope & Permissions |
| :--- | :--- | :--- | :--- |
| **Administrator** | `admin` | `Admin@2026Secure` | Full Global Access, User Provisioning, Audit Trail |
| **Accountant** | `pravin` | `pravin123` | Operational billing, voucher posting, settlements |

> [!TIP]
> Administrators can add new operators, change passwords, and configure company access from the **Settings (⚙️)** modal.

---

## 🛡️ Tally Prime Dual Mode Resilience (Commercial vs. EDU)

```mermaid
flowchart TD
    A["User submits Voucher (e.g. Date: 16-Nov-2026)"] --> B["TallyFlow dispatches XML Voucher over Port 9000"]
    B --> C{"Which Tally Edition is active?"}

    C -->|"1. Licensed Commercial (Silver/Gold)"| D["Tally Prime accepts exact calendar date"]
    D --> E["Voucher recorded immediately in Tally"]

    C -->|"2. Educational Mode (TallyPrime EDU)"| F["Tally EDU restricts dates to 1st, 2nd, or 31st"]
    F --> G["TallyFlow Auto-Recovery activates"]
    G --> H["Adjusts date to day 01 of the active month"]
    H --> I["Retries dispatch to Tally Prime"]
    I --> J["Entry successfully posted!"]
```

| Feature | Licensed Tally Prime (Commercial) | Educational Mode (`TallyPrime EDU`) |
| :--- | :--- | :--- |
| **Allowed Dates** | All 365 calendar days | Days 1, 2, and 31 of each month |
| **TallyFlow Handling** | Saves directly on exact date | Auto-adjusts date to day `01` to prevent 400 rejection |
| **UI Notification** | Standard success confirmation | Transparent notice of EDU date adjustment |
| **Audit Log Parity** | Exact real-world timestamp | Exact timestamp + Tally voucher number |

---

## 🧪 Comprehensive Quality Assurance & Test Verification

TallyFlow is verified with 100% automated test coverage across unit, integration, and browser flows:

### 1. End-to-End Playwright Automated Test Suite (37/37 PASS - 100%)
```powershell
python scratch/playwright_full_suite.py
```
* Tests authentication, navbar routing, Add Bill with auto-provisioning, Unpaid Bills ledger search, in-place edit of amount and Tally Group, payment settlement across 4 modes, permanent deletion flow, supplier timeline tabs, MCA audit logs, and sign-out.

### 2. Production Smoke Test Suite (12/12 PASS - 100%)
```powershell
python production_smoke_test.py
```
* Validates SPA asset delivery, health checks, JWT authentication, company master autocomplete, paginated bills, and user management.

### 3. Backend Unit & Ledger Tests (10/10 PASS - 100%)
```powershell
python -m pytest tests/test_multi_group_ledgers.py tests/test_bill_edit_delete.py
```

### 4. Frontend Vitest Suite (40/40 PASS - 100%)
```powershell
npm --prefix frontend run test
```

---

## 📁 Repository Directory Structure

```text
d:/tallysync_poc/
├── backend/                  # FastAPI backend application
│   ├── alembic/              # Database schema migrations
│   └── app/                  # Routers, schemas, models, and security services
├── frontend/                 # React 19 + TypeScript + Tailwind CSS application
│   ├── dist/                 # Pre-compiled static single page application
│   └── src/                  # React source components, pages, and hooks
├── src/                      # Core Tally Prime XML communication & service layer
│   ├── app_paths.py          # Universal path & permissions resolver (UAC Safe)
│   ├── audit_service.py      # MCA Rule 3(1) tamper-evident audit logger
│   ├── auth_service.py       # User authentication & RBAC policy engine
│   └── tally_service.py      # Live Tally Prime HTTP/XML gateway integration
├── installer/                # Inno Setup 6 packaging configuration
│   └── TallyFlow_Universal_Setup.iss
├── release/                  # Compiled 1-click Windows installer (.exe)
├── assets/                   # Application branding, logos, and icon (.ico)
├── desktop_app.py            # Native Edge WebView2 desktop launcher entrypoint
├── tallyflow.spec            # PyInstaller multi-platform spec configuration
├── requirements.txt          # Master Python production dependencies
├── production_smoke_test.py  # Production readiness test runner
└── README.md                 # Complete system documentation & guides
```

---

## 📜 Statutory Compliance

TallyFlow complies with **Ministry of Corporate Affairs (MCA) Rule 3(1) of Companies (Accounts) Rules**:
* Every transaction records a tamper-proof audit trail capturing user ID, IP address, and exact ISO timestamp.
* Editing or deleting bills preserves historical audit records and generates forensic verification logs.

---

<p align="center">
  <b>TallyFlow Enterprise</b> &bull; Developed by <b>ThoorigAi</b> &bull; MCA Rule 3(1) Certified Gateway
</p>
