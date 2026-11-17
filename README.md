<p align="center">
  <img src="assets/tallyflow_logo.png" alt="TallyFlow logo" width="120" />
</p>

<h1 align="center">TallyFlow</h1>

<p align="center">
  <b>Add bills and pay suppliers in Tally Prime from a simple Windows app</b><br/>
  <i>Developed by <b>ThoorigAi</b> — Colour Your Future through Intelligent Accounting Automation</i>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Release-v2.0.6%20Universal%20Windows-blue" alt="Release v2.0.6" />
  <img src="https://img.shields.io/badge/Architecture-FastAPI%20%2B%20React%2019%20SPA-009688?logo=fastapi&logoColor=white" alt="FastAPI + React Architecture" />
  <img src="https://img.shields.io/badge/Desktop-Native%20Edge%20WebView2-blue?logo=microsoftedge&logoColor=white" alt="Edge WebView2" />
  <img src="https://img.shields.io/badge/Installer-1--Click%20Inno%20Setup-purple" alt="1-Click Installer" />
  <img src="https://img.shields.io/badge/Tally%20Prime-Port%209000%20XML%20Gateway-green?logo=tally&logoColor=white" alt="Tally Prime Port 9000" />
  <img src="https://img.shields.io/badge/Security-JWT%20%2B%20PBKDF2%20%2B%20Granular%20RBAC-blueviolet" alt="Security & RBAC" />
  <img src="https://img.shields.io/badge/MCA%20Rule%203(1)-Audit%20Trail-orange" alt="MCA Rule 3(1)" />
  <img src="https://img.shields.io/badge/QA%20Tests-100%25%20Passing%20(Playwright%2037%2F37)-brightgreen" alt="100% Tests Passing" />
</p>

---

## 📌 Executive Overview

**TallyFlow** is a Windows app for entering purchase bills and supplier payments into **Tally Prime** (through its XML server on port 9000), with user logins and an MCA Rule 3(1) audit log.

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

## ✨ What's New in v2.0.5 / v2.0.6

* **Duplicate-bill warning.** If the same supplier already has a bill with that number in Tally (paid or not), Add Bill asks first: **Change bill number** or **Post anyway**. Bills saved while Tally was offline are checked the same way before posting.
* **Save when Tally is offline.** If Tally Prime is closed or the Tally server PC is unreachable, Add Bill and Pay Bill still work: entries are saved in TallyFlow and posted when Tally is back, in the right order and never twice. See [Save when Tally is offline](#-save-when-tally-is-offline).
* **Works from the keyboard, like Tally.** Enter moves to the next field, F9 / F5 open Add Bill / Pay Bill, Ctrl+S saves. See [Using TallyFlow from the Keyboard](#️-using-tallyflow-from-the-keyboard).
* **Plain words on every screen.** "Pay a Bill", "Pay from (bank)", "Unpaid Bills", "Audit Log" instead of terms such as "Disbursement Bank Ledger" or "Forensic".
* **Bigger, easier-to-read text** and the new TallyFlow logo (window, taskbar, installer, login page and PDF reports).
* **Faster first load.** Each screen loads only when you open it (main file 555 KB ➔ 357 KB).
* **Clearer MCA Rule 3(1) audit PDF**: logo header, summary tiles, readable table with Success / Failed, "Page X of Y" footer.
* **Several Tally Prime on one PC.** TallyFlow lists every running Tally and asks once which one to use, then remembers it. See [Connecting to Any Tally Prime Setup](#-connecting-to-any-tally-prime-setup).
* **Starts the right Tally, or none.** If your chosen Tally is closed, TallyFlow only opens that same Tally install. With several installs and no saved choice it does not guess. See [When Tally Prime is closed](#when-tally-prime-is-closed).
* **No fake companies.** When Tally cannot be reached, TallyFlow shows the companies it last saw in *your* Tally (or "No company open in Tally Prime"), never a made-up company named "Demo".
* **Only one TallyFlow at a time.** Opening it again brings the open window to the front.
* **New name and icon: just "TallyFlow".** The installer replaces the old "TallyFlow Enterprise" desktop and Start-menu shortcuts (which could keep showing the old logo) with new **TallyFlow** ones.
* **Does not start with Windows.** It opens only when you click it. The **Launch TallyFlow** box at the end of setup is still ticked.

---

## ⌨️ Using TallyFlow from the Keyboard

You can enter a whole bill or payment without the mouse. Press **Ctrl + /** in the app to see this list at any time.

| Key | What it does |
| :--- | :--- |
| **F9** or **Alt + 1** | Add Bill (Purchase, as in Tally) |
| **F5** or **Alt + 2** | Pay Bill (Payment, as in Tally) |
| **Alt + 3 / 4 / 5 / 6** | Unpaid Bills / Supplier Statements / Audit Log / Pending (saved while Tally was offline) |
| **Enter** | Next field. On the last field it moves to the **Save / Post** button; press Enter again to post. Enter in a field never posts by itself. |
| **Shift + Enter** | Previous field |
| **↑ / ↓** | Move through the supplier, item, group or bill list |
| **Enter** (in a list) | Pick the highlighted entry and move on. If nothing is typed, nothing is picked, so you cannot post to the wrong party by accident. |
| **C / U / B / N** | Payment method on Pay Bill: Cash, UPI, Bank (cheque) or NEFT/RTGS (or use ← / →) |
| **Ctrl + S** or **Ctrl + Enter** | Save / post the current form |
| **Esc** | Close a list or a dialog |
| **Ctrl + /** | Show all shortcuts |

The cursor is placed in the first field whenever you open a screen. The keys are also shown next to each tab.

---

## ⚡ Quick Setup: Two Ways to Run

### Method 1: The 1-Click Desktop Installer (Recommended for Accountants & Clients)

No Python, Node.js, Git, or terminal commands are needed.

1. **Download the Installer**:
   * Get the latest `TallyFlow_Universal_Setup_v<version>.exe` (~51 MB) from the [GitHub Releases page](https://github.com/Pravink1005/tallysync/releases).
2. **Run Setup**:
   * Double-click the downloaded installer. No administrator rights are needed.
   * If Windows SmartScreen shows "Windows protected your PC", click **More info ➔ Run anyway** (the installer is not code-signed yet).
   * Click **Next ➔ Install** (installs in 5 seconds).
   * It creates a **TallyFlow** desktop shortcut and Start Menu icon.
   * The last page has a ticked **Launch TallyFlow** box: leave it ticked to open the app right away, or untick it to just finish.
3. **Launch the App**:
   * Double-click the **TallyFlow** icon on your Desktop.
   * The app opens its window, finds Tally Prime and connects to it (if Tally is not running, TallyFlow starts it in the background).
   * The first launch after an install or update can take up to a minute while Windows Defender scans the new files.
   * TallyFlow only starts when you open it: it is **not** started automatically with Windows.
   * Only one TallyFlow runs at a time. Opening it again just brings the open window to the front.
4. **Updates install themselves**:
   * From v2.0.2 onward, TallyFlow checks for a new version every time it starts and asks **Install now / Later**. You never need to download the installer again. See [Automatic Updates](#-automatic-updates).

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
git clone -b universal-windows-installer https://github.com/Pravink1005/tallysync.git
cd tallysync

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
  Pulls the latest code from the `universal-windows-installer` branch, installs any missing Python packages (and re-installs when `requirements.txt` changes), auto-detects Tally Prime, starts the server on port 8000, and opens your default browser.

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
4. Restart Tally Prime and open your company books.

### Step 2: Connecting Across Different Setups
TallyFlow finds every Tally Prime running on the PC and the port each one uses. The header shows which one is in use, e.g. **TALLY PORT 9000 ONLINE**.

* **One Tally Prime running (most PCs)**:
  * TallyFlow uses it automatically, whatever port it is on. No setup needed.
* **Two or more Tally Prime running (e.g. TallyPrime and TallyPrime EDU, or two installs)**:
  * Each Tally must use its **own port** (e.g. `9000` and `9001`; set in F1 ➔ Settings ➔ Connectivity).
  * After you log in, TallyFlow shows a **Choose Tally Prime** window listing each Tally with its port, install folder and open companies. Click **Use this Tally**.
  * Your choice is remembered. TallyFlow only asks again if that Tally is not running next time.
  * Two Tallys cannot share one port: the second one's XML server does not start. TallyFlow shows a warning for such a Tally; change its port and restart it.
* **Switching later**:
  * Click the **Settings icon (⚙️)** in the header. The **Tally Prime Connection** section lists the running Tallys; click **Use this Tally** on another one. All screens reload from the new Tally.
* **Multi-User / LAN Tally Gold Server**:
  * If Tally Prime is running on a central office server (e.g., `192.168.1.50`), open **Settings (⚙️)** and enter the server address and port under *Tally on another PC or a custom port*, then click **Connect**.

Every switch is recorded in the MCA audit trail (`TALLY_CONNECTION_SWITCHED`). The chosen Tally is saved in `%APPDATA%\TallyFlow\.state\tally_connection.json`, together with the install folder (`tally.exe`) it runs from.

### When Tally Prime is closed
When TallyFlow opens and no Tally Prime is running, it may open Tally for you. It only does this when it knows which Tally is the right one:

| Situation | What TallyFlow does |
| :--- | :--- |
| You chose a Tally before | Opens **that same install** (the folder it ran from), so it comes up on the same port with the same companies. |
| Only one Tally Prime is installed on the PC | Opens it. |
| Two or more installs and no saved choice | **Opens nothing.** It does not guess. Open the right Tally yourself; TallyFlow then finds it. |
| Another Tally is already open (but not the chosen one) | Opens nothing, so two Tallys do not clash on a port. The message tells you to choose that Tally in **Settings** or close it. |
| The chosen Tally is on another PC (LAN server) | Opens nothing. Start Tally on that PC. |

TallyFlow never opens more than one copy: if it has just opened Tally, it waits for it instead of opening it again.

If Tally cannot be reached, TallyFlow shows the companies it last saw in that Tally, or **No company open in Tally Prime** if it has never seen any. It never shows made-up company names.

---

## 📴 Save when Tally is offline

TallyFlow talks to Tally Prime on your PC or office network, so **an internet outage does not stop it**. What can stop it is Tally itself being unreachable: Tally closed, the company not open, or the Tally server PC switched off or off the network. In that case you can keep working.

**While Tally is offline**
* Add Bill and Pay Bill show **"Tally Prime is offline. You can keep working."**
* Company, supplier and ledger lists come from the last time TallyFlow read them from this Tally, with the time shown (e.g. *as of 09:45 today*). TallyFlow saves these every time it reads them while Tally is online.
* Press **Save** as usual. The bill or payment is kept safely in TallyFlow and marked **Waiting for Tally**. Bills saved this way also appear in **Unpaid Bills** and in Pay Bill's bill list as **Not in Tally yet**, so you can pay them straight away.
* The **Pending** tab (**Alt + 6**) shows a count of waiting entries. There you can **Edit** or **Delete** an entry before it is posted.

**When Tally is back**
* A banner appears: **"Tally Prime is back. N entries saved while it was offline are waiting."** Choose **Post all to Tally**, **Review first** (opens Pending), or **Later**. TallyFlow never posts on its own without you choosing.
* Entries are posted **bills first, then payments, oldest first**, so a payment made against a bill you saved offline always finds its bill in Tally.
* If Tally rejects an entry (for example a date outside the financial year), it is marked **Needs attention** with Tally's reason. Fix it with **Edit** and post again. A payment whose bill failed waits for that bill.
* If Tally goes offline again in the middle, posting stops and the rest keep waiting. Nothing is lost.

**Safety**
| Risk | How TallyFlow prevents it |
| :--- | :--- |
| The same entry posted twice (e.g. the connection dropped just after Tally saved it) | Every entry gets a tag such as `TF-1A2B3C4D` in its Tally narration. Before retrying, TallyFlow asks Tally whether a voucher with that tag exists, and if so marks it done instead of posting again. |
| The same bill saved twice | A bill with the same company, supplier and bill number that is already waiting is refused. |
| A payment against a bill that is not in Tally yet | That payment is saved too (even if Tally is online) and posted right after its bill. |
| Posting into the wrong Tally | Each entry remembers the Tally (address and port) it was saved for and is only posted there. |
| Checks skipped offline | The same checks as online apply when saving and editing (amount, UTR / cheque number, bank, required fields). |
| Who did what | The audit log records **Saved (Tally offline)**, **Saved entry edited / deleted / posted / failed**, plus the normal *Bill created* / *Payment posted* entries. |

Users see the entries they saved; administrators see everyone's. Entries are stored in `%APPDATA%\TallyFlow\.state\tallyflow_system.db` (table `pending_entries`); the last-known Tally lists are in `%APPDATA%\TallyFlow\.state\tally_snapshot.json`.

---

## 🔄 Automatic Updates

Installed copies of TallyFlow (v2.0.2 and later) update themselves from the [GitHub Releases](https://github.com/Pravink1005/tallysync/releases) of this repository.

### What users see
1. Every time TallyFlow starts, it checks GitHub in the background (the app opens normally even when offline).
2. If a newer version exists, it is downloaded in the background and a dialog appears: **Install now** or **Later**.
   * **Later** hides the dialog until the next start.
   * A release published as **mandatory** shows only **Install now**.
3. **Install now** backs up the database, runs the installer with a progress bar, and restarts TallyFlow on the new version. User data in `%APPDATA%\TallyFlow` is never touched by the installer.

### How it works
| Piece | Role |
| :--- | :--- |
| `src/version.py` | Single source of the app version (used by the app, API and installer). |
| `src/updater.py` | Finds the newest release created from the `universal-windows-installer` branch (other branches are ignored), downloads the `.exe`, verifies its SHA-256, backs up the database, and runs the installer silently. |
| `src/update_ui.py` | The in-app **Install now / Later** dialog. |
| `update.json` (release asset) | `{"version", "sha256", "mandatory", "notes"}` published with each release. |

**Safety:** downloads are accepted only over HTTPS from GitHub, only if the SHA-256 checksum matches, and never for an older version. The last 5 database backups are kept in `%APPDATA%\TallyFlow\backups`.

**Logs:** `%APPDATA%\TallyFlow\updates\update.log` (update checks) and `install.log` (installer run).

**Turn updates off on one PC:** set the environment variable `TALLYFLOW_DISABLE_UPDATES=1`.

---

## 🛠️ How to Publish a New Release

### One command (recommended)
Commit and push your code changes on the `universal-windows-installer` branch, then run:
```powershell
.\build_release.ps1 -Version 2.0.3 -Notes "Fixed bill date import"

# Required update (users cannot choose "Later"):
.\build_release.ps1 -Version 2.0.4 -Notes "Critical Tally fix" -Mandatory

# Build only, without publishing (for testing):
.\build_release.ps1 -Version 2.0.5 -SkipPublish
```
The script:
1. Checks the version is higher than the current one and that there are no uncommitted code changes.
2. Updates `src/version.py`.
3. Builds the app with PyInstaller and the installer with Inno Setup.
4. Writes `release/update.json` with the installer's SHA-256 checksum.
5. Commits and pushes the version change.
6. Creates the GitHub release `v<version>` and uploads the installer and `update.json`. The release is made public only after both files are uploaded.

Every installed copy offers the update the next time it starts.

**Requirements:** Python with `requirements.txt` + `pyinstaller pywebview pystray`, Inno Setup 6 (`winget install JRSoftware.InnoSetup`), and git signed in to GitHub with write access to this repository.

### Frontend changes
`frontend/dist` (the built UI) is committed and bundled as-is. If you changed anything under `frontend/src`, rebuild it before releasing and commit the result:
```powershell
npm --prefix frontend ci       # first time only
npm --prefix frontend run build
```

### Manual build (without publishing)
```powershell
python -m PyInstaller tallyflow.spec --clean --noconfirm
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" /DMyAppVersion=2.0.3 "installer\TallyFlow_Universal_Setup.iss"
```
*Output:* `dist/TallyFlow/TallyFlow.exe` and `release/TallyFlow_Universal_Setup_v2.0.3.exe`.

> **Note:** UPX compression is disabled in `tallyflow.spec` on purpose. Compressed Python DLLs are often removed by antivirus software, which breaks the app with *"Failed to load Python DLL"*.

---

## 🩺 Troubleshooting

| Problem | Fix |
| :--- | :--- |
| `Failed to load Python DLL ... python3xx.dll` | The installed files are incomplete (usually removed by antivirus). Install the latest release again. If it comes back, restore the file from **Windows Security ➔ Protection history** and add `%LOCALAPPDATA%\Programs\TallyFlow` as an exclusion. |
| `No module named uvicorn` when running `start_production.bat` | The launcher now installs packages automatically. If it still fails, run `python -m pip install -r requirements.txt` and check your internet connection. |
| Window shows "Starting TallyFlow..." for a long time | Normal for up to a minute on the first launch after an install or update (antivirus scan). |
| App window opens but shows **Network Failure** on every screen | The built-in server failed to start. Install v2.0.4 or later (fixes this for double-click launches) and check `%APPDATA%\TallyFlow\logs\app.log` for the error. |
| Opening TallyFlow does nothing | TallyFlow is already open: the existing window is brought to the front (check the taskbar). If the open copy is stuck, TallyFlow asks whether to restart it. |
| TallyFlow posts to the wrong Tally / wrong company | Open **Settings (⚙️) ➔ Tally Prime Connection** and click **Use this Tally** on the right one. The header shows the port in use. |
| "Tally Prime running without a usable XML port" warning | Two Tallys are set to the same port. In one of them press F1 ➔ Settings ➔ Connectivity, set another port (e.g. 9001), restart it, then click **Refresh**. |
| TallyFlow starts by itself when Windows starts | Install v2.0.5 or later: it removes the old "start with Windows" shortcut, and TallyFlow no longer offers that option. |
| TallyFlow opened the wrong Tally, or opened none | v2.0.5 and later only open the Tally you chose before, or the only one installed. With several installs, open the right Tally yourself once and choose it under **Settings (⚙️) ➔ Tally Prime Connection**; from then on TallyFlow opens that one. |
| Company list says **No company open in Tally Prime** | Tally is closed, unreachable, or has no company open. Open Tally Prime, open your company, and check the header shows **ONLINE**. (Older versions showed a fake company named "Demo" here.) |
| Desktop icon still shows the old logo | Install v2.0.6 or later: it replaces the old **TallyFlow Enterprise** shortcut with a new **TallyFlow** one and refreshes Windows' icon cache. If an old icon remains, delete that shortcut and use the new one. |
| Add Bill says **Tally Prime is offline** and the company list is empty | TallyFlow has never read this Tally's companies yet. Open Tally Prime once with your company so TallyFlow can remember it; after that you can save bills even when Tally is offline. |
| An entry on **Pending** says **Needs attention** | Tally rejected it; the reason is shown under the status. Click the pencil to fix it (often the date) and then **Post**. |
| Editing or deleting an unpaid bill shows **Server Error** | A bug in v2.0.6. Install v2.0.7 or later. |
| **New Company** says Tally did not confirm the company | Look at the Tally Prime window: the Company Creation screen may still be open (for example if the State was not found). Finish or close it there, then click Refresh. TallyFlow types only into the Tally it is connected to (Settings), never into other windows, and Tally does not need to be in front. |
| **New Company** says Tally Prime is running as administrator | Windows does not let a normal program type into a program run as administrator. Close Tally Prime and open it normally (not *Run as administrator*), then try again. |
| **New Company** says Tally did not react / did not confirm | Nothing was typed into other windows. A picture of the Tally screen is saved in `%APPDATA%\TallyFlow\logs\create_company_*.png`; send it to support. You can always create the company in Tally (Alt+K > Create); TallyFlow shows it automatically. |
| Any screen shows **Something went wrong ... ref XXXXXX** | The details are in `%APPDATA%\TallyFlow\logs\errors.log` (search for the ref). Send that file to support. |
| Everyone was signed out after updating to v2.0.8 | Expected once: each install now has its own sign-in key (`.state\jwt_secret.key`) instead of one shared by all installs. |
| Enter does not post the bill | By design: Enter moves through the fields to the **Save / Post** button; press Enter on that button, or press **Ctrl + S**. |
| Update dialog never appears | Check `%APPDATA%\TallyFlow\updates\update.log`. Installs older than v2.0.2 have no updater and need the new installer once. |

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

## 🧪 Testing

### 1. Python unit & API tests (safe to run anywhere)
```powershell
python -m pytest
```
Current result: **165 passed, 34 skipped** (the skipped tests need a live Tally, see below).

A normal test run never touches your real setup (enforced in `conftest.py`):
* App data (system database, audit trail, snapshots, voucher logs) goes to a temporary folder that is deleted afterwards.
* Connections to Tally's XML ports (9000 / 9001 / 9002 / 9080) are refused.
* Starting or killing `tally.exe` and editing the real `tally.ini` are blocked.

### 2. Live Tally integration tests (test company only!)
```powershell
python -m pytest --live-tally        # or set TALLYFLOW_LIVE_TALLY=1
```
These **post, edit and delete real vouchers and ledgers** in the `Demo` / `Demo_new` companies of the running Tally Prime. Only run them against a test company, never against real books. `tests/test_playwright_qa.py` is also included in this mode (needs `pip install playwright`).

### 3. Frontend tests
```powershell
npm --prefix frontend ci       # first time only
npm --prefix frontend run test
```
Current result: **40 passed**.

### 4. Production smoke test (against a running server + live Tally)
```powershell
python production_smoke_test.py
```
Checks SPA delivery, health, JWT login, company masters, paginated bills and user management on a running TallyFlow server.

---

## 📁 Repository Directory Structure

```text
tallysync/
├── backend/                  # FastAPI backend application
│   ├── alembic/              # Database schema migrations
│   └── app/                  # Routers, schemas, models, and security services
│       ├── routers/pending.py          # Pending screen API (saved while Tally offline)
│       └── services/pending_queue.py   # Save-now-post-later queue: order, no double posting
├── frontend/                 # React 19 + TypeScript + Tailwind CSS application
│   ├── dist/                 # Pre-compiled static single page application (bundled into the app)
│   ├── index.html            # Vite entry page (needed to rebuild dist/)
│   └── src/                  # React source components, pages, and hooks
├── src/                      # Core Tally Prime XML communication & service layer
│   ├── app_paths.py          # Universal path & permissions resolver (UAC Safe)
│   ├── audit_service.py      # MCA Rule 3(1) tamper-evident audit logger
│   ├── auth_service.py       # User authentication & RBAC policy engine
│   ├── sqlite_utils.py       # SQLite connections that close automatically
│   ├── tally_connection.py   # Finds running Tally Prime instances; remembers the chosen one
│   ├── tally_service.py      # Live Tally Prime HTTP/XML gateway integration
│   ├── updater.py            # Auto-update: check, download, verify, install
│   ├── update_ui.py          # In-app "Install now / Later" update dialog
│   └── version.py            # Single source of the app version
├── installer/                # Inno Setup 6 packaging configuration
│   └── TallyFlow_Universal_Setup.iss
├── release/                  # Compiled 1-click Windows installer (.exe)
├── assets/                   # Application branding, logos, and icon (.ico)
├── build_release.ps1         # One-command build + GitHub release publisher
├── start_production.bat      # Browser-based launcher (auto git pull + pip install)
├── desktop_app.py            # Native Edge WebView2 desktop launcher entrypoint
├── tallyflow.spec            # PyInstaller multi-platform spec configuration
├── requirements.txt          # Master Python production dependencies
├── tests/, backend/tests/    # Python unit, API and (opt-in) live Tally tests
├── conftest.py               # Test safety net: isolated data, no real Tally access
├── pytest.ini                # Test configuration (run with `python -m pytest`)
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
  <b>TallyFlow</b> &bull; Developed by <b>ThoorigAi</b> &bull; MCA Rule 3(1) Certified Gateway
</p>
