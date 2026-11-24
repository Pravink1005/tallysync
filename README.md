<p align="center">
  <img src="assets/tallyflow_logo.png" alt="TallyFlow logo" width="120" />
</p>

<h1 align="center">TallyFlow</h1>

<p align="center">
  <b>Add bills and pay suppliers in Tally Prime from a simple Windows app</b><br/>
  <i>Developed by <b>ThoorigAi</b> — Colour Your Future through Intelligent Accounting Automation</i>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Release-v2.0.11%20Universal%20Windows-blue" alt="Release v2.0.11" />
  <img src="https://img.shields.io/badge/Architecture-FastAPI%20%2B%20React%2019%20SPA-009688?logo=fastapi&logoColor=white" alt="FastAPI + React Architecture" />
  <img src="https://img.shields.io/badge/Desktop-Native%20Edge%20WebView2-blue?logo=microsoftedge&logoColor=white" alt="Edge WebView2" />
  <img src="https://img.shields.io/badge/Installer-1--Click%20Inno%20Setup-purple" alt="1-Click Installer" />
  <img src="https://img.shields.io/badge/Tally%20Prime-XML%20Server%20(port%209000)-green" alt="Tally Prime XML server" />
  <img src="https://img.shields.io/badge/Security-JWT%20%2B%20PBKDF2%20%2B%20Roles-blueviolet" alt="Security & roles" />
  <img src="https://img.shields.io/badge/MCA%20Rule%203(1)-Audit%20Log-orange" alt="MCA Rule 3(1)" />
  <img src="https://img.shields.io/badge/Tests-202%20Python%20%2B%2040%20frontend%20passing-brightgreen" alt="Tests passing" />
</p>

---

## 📌 Overview

**TallyFlow** is a Windows app for entering purchase bills and supplier payments into **Tally Prime** (through Tally's XML server, port 9000 by default), with user logins, an MCA Rule 3(1) audit log, and keyboard use like Tally.

* **1-click Windows installer** (`TallyFlow_Universal_Setup_v<version>.exe`). No Python, Node.js or command line needed on accountant PCs, and no administrator rights.
* **Native desktop window** (Microsoft Edge WebView2), with a fallback to the default browser.
* **Updates itself** from GitHub Releases: it asks **Install now / Later** at start-up (required updates show only **Install now**).
* **Works with licensed Tally Prime and TallyPrime EDU** (EDU date limits are handled automatically).
* **Any setup:** Tally on the same PC, on an office server (LAN), on any port, or several Tallys on one PC.
* **Keeps working when Tally is offline:** bills and payments are saved and posted when Tally is back.
* **Bill images and payment proofs:** attach the supplier's invoice (photo or PDF) to a bill, and a UTR screenshot / cheque photo / bank advice to a non-cash payment.
* **Cash rules:** one cash payment above ₹10,000 is always refused; when a supplier's cash for the day goes above ₹10,000 (Income Tax s.40A(3)) the user must confirm a notice, and a **Cash report** lists those days for the CA.
* **Safe by design:** warns before posting the same supplier bill twice, never posts an offline entry twice, and never types into the wrong window.
* **Program files** in `%LOCALAPPDATA%\Programs\TallyFlow`, **your data** in `%APPDATA%\TallyFlow` (see [Data and log files](#-data-and-log-files)).

---

## 🏗️ How It Fits Together

```mermaid
flowchart TD
    subgraph ClientPC["💻 Windows PC"]
        subgraph DesktopApp["🖥️ TallyFlow"]
            WebView["Edge WebView2 window"]
            FastAPI["Built-in API server<br/>(127.0.0.1:8000)"]
            LocalDB["Users, audit log, saved-offline entries<br/>(%APPDATA%/TallyFlow/.state)"]

            WebView <-->|"REST / JSON (signed-in token)"| FastAPI
            FastAPI <-->|"SQLite"| LocalDB
        end

        subgraph TallyERP["📊 Tally Prime"]
            TallyServer["Tally XML server (port 9000, or the one you chose)"]
            Company1["Company books"]
            Company2["Company books"]

            TallyServer <--> Company1
            TallyServer <--> Company2
        end

        FastAPI <-->|"XML over HTTP"| TallyServer
    end
```

---

## ✨ What's New

### v2.0.13 (next release)
* **Customers (debtors).** A **Suppliers | Customers** switch at the top. On the Customers side: **Receive Payment** (F6, as in Tally), **Unpaid Invoices** and **Customer Statements**. Sales invoices stay in Tally (GST, e-invoice); TallyFlow reads them and records the money received as a Tally **Receipt** set against the invoice. See [Customers](#-customers-money-to-collect).
  * **TDS deducted by the customer** is posted to the TDS Receivable ledger, so the invoice is fully settled.
  * **Cash of ₹2,00,000 or more** from one customer in a day is blocked (Income Tax s.269ST), also counting cash already received that day in Tally.
  * A **small difference** (up to ₹100, set in Settings) can be written off as discount to close an invoice.
  * Customers have their own **credit days** (Settings → Rules); unpaid invoices show *Due* or *Late N days*.
* **Dashboard removed.** Reports shows the same totals. Instead, **Unpaid Bills** shows *Due 01-12-2026* or *Late 8 days* on every bill and has **All · Late · Due this week** buttons.
* **Important fix: Edit / Delete could remove the wrong voucher.** Tally deletes by date + voucher number and ignores the voucher type, so deleting a bill could remove a *payment or receipt with the same number on the same date*. TallyFlow now deletes only by Tally's unique voucher id (MasterID), and refuses if it cannot identify the voucher exactly.

### v2.0.12 (required update)
* **One company on every tab.** The company you choose on any screen (Dashboard, Reports, Supplier Statements, Unpaid Bills, Add Bill, Pay Bill) stays chosen when you move to another tab. *All Companies* on Unpaid Bills stays on that screen only.
* **Simpler Reports.** Choose **From** and **To** dates (no more *This month / Last month* buttons) and what to **Show** from one list (*All bills, Still to pay, Not paid, Partly paid, Fully paid*). Three plain numbers: **Bills**, **Paid**, **Still to pay** (with how much is late), a short *By supplier* table and the bills with *Not paid / Partly paid / Paid*, the due date or *Late by N days*, and how each bill was paid. The *Ledger view* is gone; PDF and Excel follow the same simple layout.
* **Simpler Dashboard.** **To pay**, **Late**, **Due in the next 7 days**, **Cash paid this month**, a *Who you owe most* table and a *Pay soon* list with a **Pay** button on each bill.
* **New Settings design.** A wider window with four sections: **Tally connection**, **Rules** (cash payments and credit days, with the current values in plain words), **Data & folders** (refresh Vch numbers, where your data is saved) and **My password**. The TallyFlow version is shown at the top.
* **Never another company's data.** When the chosen company is not open in Tally, Supplier Statements, ledgers and Unpaid Bills now say *Company '…' is not open in Tally Prime* instead of quietly showing the first open company. A bill is never posted into a company with a similar name (e.g. *TF Test Co 3* when *TF Test Co* is closed).
* **Faster Unpaid Bills and Pay Bill.** The unpaid list now comes from one read of the company in Tally (before: two requests per supplier), using the same matching as Supplier Statements, Reports and the Dashboard, so all screens agree. Posting a bill or payment no longer re-reads every supplier afterwards.
* **Paid bills are protected by Tally itself.** Edit and Delete check Tally just before changing anything: if any payment is set against the bill, also one entered in Tally by hand, they are refused with the reason (e.g. *₹100.00 of ₹300.00 paid: Payment 7*). Edit / Delete only ever remove the bill's own voucher.
* **Offline copy kept.** The last-known companies and ledgers used while Tally is offline are no longer overwritten or deleted when a bill is posted, edited or deleted.

### v2.0.11
* **New Dashboard (Alt + 0).** Four numbers for the chosen company: **total unpaid**, **due this week**, **overdue** and **cash paid this month** (with a s.40A(3) warning), plus the **top 5 suppliers** by unpaid amount and the **bills due next**. Click a tile or supplier to open the matching report, or a due bill to pay it. See [Dashboard](#-dashboard).
* **Due dates (credit days).** A bill's due date is its **Credit Period in Tally** when it has one, otherwise **bill date + credit days**. Set the days per company (a default and per supplier) in **Settings ⚙️ → Credit days**; Add Bill shows the due date and lets you change the days for one bill. TallyFlow now writes the credit period into Tally with every bill, so Tally's own *Bills Payable* shows the same due dates. Reports show each bill's due date and how many days late it is. See [Credit days](#-credit-days-and-due-dates).
* **New Reports tab (Alt + 7): Bills & Payments Report.** Pick a period (this month, last month, quarter, financial year or any dates) and one supplier or all: every bill with what is **paid** and what is **remaining**, who paid it (Tally Payment Vch, date, UPI / NEFT / cheque, UTR), a summary per supplier, and a **Ledger view** (due at start, billed, paid, due at end, exactly as in Tally). **PDF** and **Excel** download. See [Reports](#-reports-bills--payments).
* **After posting, only the Tally Vch No. is shown.** The folder path and **Open folder** button are gone from the Add Bill / Pay Bill success message. All the places TallyFlow saves to (voucher folders, attached files, database, backups, logs) are now in **Settings ⚙️ → Data & folders → Where your data is saved** (administrators), each with its size and an **Open** button.
* **New permission: Reports.** Given once, on the first start of v2.0.11, to every user who can see Supplier Statements.

### v2.0.10
* **Tally voucher numbers in TallyFlow.** After posting, TallyFlow reads the real **Vch No.** from Tally and shows it in the success message (e.g. *Tally Vch No.: Payment 12*), in Pay Bill's bill list and *Matched Unpaid Bill* line, and on Unpaid Bills. Find the same entry in Tally's Day Book by that number.
* **One folder per voucher.** Every bill and payment gets a folder **Company → Date → VoucherType_Vch-No** (e.g. `PK\2026-11-23\Payment_Vch-12`) with a one-page **details PDF** and the attached invoice / payment proof. See [Voucher folders](#-voucher-folders-tally-vch-no).
* **Downloads work in the desktop app.** *PDF* and *Excel* on the Audit Log (and the Cash report, files in the viewer) now open Windows' **Save As** window. Before, the desktop window silently dropped them.
* **Supplier Statements: part payments and proofs.** A part payment is now shown under its own bill (it was sometimes shown under a bill with a similar number, e.g. `QV-3` vs `QV-33585`). The *Payment Settlement* box has a 📎 to view or add the payment proof, and a part-paid bill has a **Pay balance ₹…** button that opens Pay Bill with the bill and the balance filled in.
* **New permission: Pending.** **Users → Feature Access Permissions** now has **Pending (saved while Tally offline)**. Without it a user does not see the Pending tab. On the first start of v2.0.10 it is given once to every user who can add or pay bills, so nobody loses access; after that administrators decide.
* **New companies appear by themselves.** The company list is re-read from Tally every ~15 seconds, so a company you create or open in Tally appears in TallyFlow without refreshing (it must be open in Tally).

### v2.0.9
* **Attach the bill and the payment proof.** Add Bill takes the supplier's invoice (JPG, PNG or PDF, up to 10 MB each, optional). Pay Bill takes a UTR screenshot, cheque photo or bank advice for **non-cash** payments (optional). Files open inside TallyFlow from the 📎 icon. See [Bill images and payment proofs](#-bill-images-and-payment-proofs).
* **Cash rules.** One cash payment above ₹10,000 is refused for everyone (no exceptions; several payments of up to ₹10,000 are fine). When a supplier's cash for the day goes above ₹10,000, the user sees an Income Tax s.40A(3) notice and must confirm (recorded in the audit log). **Audit Log ➔ Cash report** lists those supplier-days for the CA, with Excel export. See [Cash rules](#-cash-rules).

### v2.0.8 (required update)
* **Duplicate-bill warning.** If the same supplier already has a bill with that number in Tally (paid or not; case and spaces ignored), Add Bill asks: **Change bill number** or **Post anyway**. Bills saved while Tally was offline are checked the same way before posting.
* **New Company explains problems.** It stops at once if Tally is running *as administrator* (Windows blocks typing into it), checks that Tally reacts before typing anything, waits up to 60 seconds for Tally, and if it fails saves a **picture of the Tally screen** (see [Creating a company](#-creating-a-company-from-tallyflow)).
* **Errors are logged.** An unexpected error now shows *"Something went wrong … ref XXXXXX"*; the full details are in `logs\errors.log`.
* **Safer sign-in.** Each install has its own sign-in key (`.state\jwt_secret.key`) instead of one shared by every install. Everyone signs in again **once** after this update.
* **Opening screens never starts Tally.** Only an actual posting may open Tally (see [When Tally Prime is closed](#when-tally-prime-is-closed)).
* **No made-up values.** Unpaid Bills no longer shows invented entry times or dates for bills entered directly in Tally.
* **Safer releases.** The release script runs all tests (including a check for undefined names, the cause of the v2.0.6 bug) and refuses to build if any fail.

### v2.0.7 (required update)
* **Fixed:** editing or deleting an unpaid bill showed **Server Error** (bug in v2.0.6).
* **New Company works reliably.** Keys are sent **only to the Tally window** TallyFlow is connected to (never to whatever window is in front), Tally does not need to be in front, and success is confirmed by asking Tally.
* An error message no longer pops up twice with different titles.

### v2.0.6 (required update)
* **Save when Tally is offline:** see [Save when Tally is offline](#-save-when-tally-is-offline).
* **New name and icon: just "TallyFlow".** Old "TallyFlow Enterprise" shortcuts are replaced; shortcuts use a separate `TallyFlow.ico`, so Windows cannot keep showing the old cached logo.

### v2.0.5 (required update)
* **Works from the keyboard, like Tally.** See [Using TallyFlow from the Keyboard](#️-using-tallyflow-from-the-keyboard).
* **Plain words on every screen** ("Pay a Bill", "Pay from (bank)", "Unpaid Bills", "Audit Log"), **bigger text**, new logo, faster first load (each screen loads when opened).
* **Clearer MCA Rule 3(1) audit PDF** (logo header, summary tiles, Success / Failed, "Page X of Y").
* **Several Tally Prime on one PC:** TallyFlow asks once which one to use and remembers it.
* **Starts the right Tally, or none:** see [When Tally Prime is closed](#when-tally-prime-is-closed).
* **No fake companies:** when Tally cannot be reached, TallyFlow shows the companies it last saw in *your* Tally, never a made-up "Demo".
* **Only one TallyFlow at a time;** **does not start with Windows** (the **Launch TallyFlow** box at the end of setup is still ticked).

---

## ⌨️ Using TallyFlow from the Keyboard

You can enter a whole bill or payment without the mouse. Press **Ctrl + /** in the app to see this list at any time.

| Key | What it does |
| :--- | :--- |
| **F9** or **Alt + 1** | Add Bill (Purchase, as in Tally) |
| **F5** or **Alt + 2** | Pay Bill (Payment, as in Tally) |
| **Alt + 3 / 4 / 5 / 6 / 7** | Unpaid Bills / Supplier Statements / Audit Log / Pending (saved while Tally was offline) / Reports |
| **F6** or **Alt + 8** | Receive Payment (Receipt, as in Tally) |
| **Alt + 9 / 0** | Unpaid Invoices / Customer Statements |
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

### Method 1: The 1-Click Desktop Installer (recommended)

No Python, Node.js, Git, or terminal commands are needed.

1. **Download the installer**
   * Get the latest `TallyFlow_Universal_Setup_v<version>.exe` (~52 MB) from the [GitHub Releases page](https://github.com/Pravink1005/tallysync/releases).
2. **Run setup**
   * Double-click the installer. No administrator rights are needed.
   * If Windows SmartScreen shows "Windows protected your PC", click **More info ➔ Run anyway** (the installer is not code-signed yet).
   * Click **Next ➔ Install**. It creates a **TallyFlow** desktop shortcut and Start-menu entry.
   * The last page has a ticked **Launch TallyFlow** box: leave it ticked to open the app right away, or untick it to just finish.
3. **Open the app**
   * Double-click **TallyFlow** on the desktop.
   * The first start after an install or update can take up to a minute while Windows Defender scans the new files.
   * TallyFlow finds Tally Prime and connects to it. If Tally is closed, see [When Tally Prime is closed](#when-tally-prime-is-closed).
   * TallyFlow starts only when you open it (not with Windows), and only one copy runs at a time: opening it again brings the open window to the front.
   * **First sign-in:** user `admin`, password `Admin@2026Secure`. You must change it before you can work (see [Sign-in](#-sign-in)).
4. **Updates install themselves.** See [Automatic Updates](#-automatic-updates).

> **Tip:** start Tally Prime normally, **not** with *Run as administrator*. Windows does not let TallyFlow create companies in a Tally that runs as administrator.

---

### Method 2: From the source code (developers)

#### 1. Prerequisites
* **Windows** 10 / 11 / Server (64-bit).
* **Python** 3.10 or newer ([download](https://www.python.org/downloads/); tick "Add python.exe to PATH").
* **Node.js** 18+ and npm (only to change the frontend).
* **Tally Prime** (any version, including TallyPrime EDU) with its XML server enabled.

#### 2. Get the code
```powershell
git clone -b universal-windows-installer https://github.com/Pravink1005/tallysync.git
cd tallysync
pip install -r requirements.txt

# Only if you change files under frontend/src:
cd frontend
npm install
npm run build
cd ..
```

#### 3. Run
* **Desktop app (recommended):**
  ```powershell
  python desktop_app.py
  ```
  Starts the built-in server and opens the TallyFlow window.
* **Browser launcher:**
  ```powershell
  .\start_production.bat
  ```
  Pulls the latest code from `universal-windows-installer`, installs missing Python packages (again whenever `requirements.txt` changes), finds Tally Prime, starts the server on port 8000 and opens your default browser.

---

## 🔌 Connecting to Any Tally Prime Setup

TallyFlow connects to Tally Prime through Tally's built-in XML server.

### Step 1: Enable the XML server in Tally Prime
1. Open **Tally Prime**.
2. Press **F1 (Help) ➔ Settings ➔ Connectivity**.
3. Set:
   * **TallyPrime acts as**: `Both` (or `Server`)
   * **Enable ODBC**: `Yes`
   * **Port**: `9000` (default)
4. Restart Tally Prime and open your company.

### Step 2: Connecting across different setups
TallyFlow finds every Tally Prime running on the PC and the port each one uses. The header shows which one is in use, e.g. **TALLY PORT 9000 ONLINE**.

* **One Tally Prime running (most PCs):** used automatically, whatever its port. No setup needed.
* **Two or more Tally Prime running** (e.g. TallyPrime and TallyPrime EDU):
  * Each Tally must use its **own port** (e.g. `9000` and `9001`; F1 ➔ Settings ➔ Connectivity).
  * After you sign in, a **Choose Tally Prime** window lists each Tally with its port, install folder and open companies. Click **Use this Tally**.
  * Your choice is remembered; TallyFlow asks again only if that Tally is not running next time.
  * Two Tallys cannot share one port (the second one's XML server does not start). TallyFlow warns about such a Tally; give it another port and restart it.
* **Switching later:** **Settings (⚙️) ➔ Tally Prime Connection ➔ Use this Tally** on another one. All screens reload from the new Tally.
* **Tally on an office server (LAN):** in **Settings (⚙️)**, enter the server address and port under *Tally on another PC or a custom port*, then click **Connect**.

Every switch is recorded in the audit log (`TALLY_CONNECTION_SWITCHED`). The chosen Tally is saved in `%APPDATA%\TallyFlow\.state\tally_connection.json`, together with the install folder (`tally.exe`) it runs from.

### When Tally Prime is closed
Opening TallyFlow's screens **never starts Tally**. When TallyFlow opens and no Tally Prime is running, it may open Tally once for you, and only when it knows which Tally is the right one:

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

## 🧾 Adding, Editing and Paying Bills

* **Add Bill (F9):** company, supplier, bill number, date, item / expense, Tally group and amount. The right-hand panel shows exactly what will be posted.
* **Duplicate-bill warning:** if this supplier already has a bill with the same number in Tally (paid or unpaid; case and spaces ignored), TallyFlow shows **"This bill is already in Tally"** with its date and amount:
  * **Change bill number** (default) returns to the bill number field; nothing is posted.
  * **Post anyway** posts it (for the rare supplier who really reuses a number).
  * If Tally cannot be asked at that moment, the bill is posted normally (the check never blocks your work).
* **Unpaid Bills (Alt+3):** every open bill. **Settle** opens Pay Bill for it; the pencil **edits** and the bin **deletes** the bill in Tally. Paid or part-paid bills cannot be edited or deleted. Bills entered directly in Tally show no entry time (TallyFlow does not invent one).
* **Pay Bill (F5):** pick the bill (or leave it empty for an advance), method (Cash / UPI / Cheque / NEFT-RTGS), bank and reference. Paying more than the bill is split automatically into *bill cleared + advance*.
* **Supplier Statements (Alt+4):** every bill and payment of a supplier with running balance.
* **Audit Log (Alt+5, admins):** every action, with **Download PDF** and **Export Excel**.

---

## 📎 Bill Images and Payment Proofs

* **Add Bill:** *Bill image or PDF* (optional) under the amount. **Pay Bill:** *Payment proof* (optional), shown only for UPI, cheque and NEFT/RTGS (not for Cash).
* **Files:** JPG, PNG or PDF, **up to 10 MB each**, up to 10 per entry. The real content is checked, so a renamed `.exe` is refused. Big phone photos are made smaller automatically; PDFs are kept exactly as uploaded.
* **Viewing:** the 📎 icon (with the number of files) on **Unpaid Bills**, **Supplier Statements**, **Pending** and the **Audit Log** opens the file inside TallyFlow, with **Download**. From Unpaid Bills you can also **Add file** or **Replace** a file later.
* **In Tally:** the voucher narration gets a reference such as `[Doc: TF-ATT-1A2B3C4D]`, so a voucher seen in Tally can be matched to its file.
* **Proof it was not changed:** every file gets a SHA-256 fingerprint, shown under the file and written to the audit log (**File attached / replaced / viewed**).
* **Never deleted:** a replaced file is kept as a previous version; when a bill is deleted, its files are kept and marked *bill deleted*.
* **Who can see them:** only users with access to that company, after signing in.
* **Saved while Tally is offline:** the files are stored at once and the reference is added when the entry is posted.

Files are stored on the TallyFlow PC (not in Tally):

```
%APPDATA%\TallyFlow\attachments\<Company>\<year>\<month>\BILL_<bill no>_TF-ATT-xxxxxxxx.pdf
%APPDATA%\TallyFlow\attachments\<Company>\<year>\<month>\PAY_<bill no>_TF-ATT-xxxxxxxx.jpg
```

Each update backs up new files to `%APPDATA%\TallyFlow\backups\attachments\`. **Settings (⚙️)** shows how many files and MB are stored (administrators).

---

## 💵 Cash Rules

**1. Single cash payment limit (always enforced)**
* One cash payment **above ₹10,000 is refused for every user, administrators included**, for every supplier. There are no exceptions and no override.
* Exactly ₹10,000 is allowed, and several payments of up to ₹10,000 are allowed (e.g. ₹10,000 three times on the same day).
* Applies everywhere: Pay Bill, payments saved while Tally is offline, and editing a waiting payment on **Pending**.
* Message: *"A single cash payment cannot be more than Rs. 10,000. Pay this amount by UPI / NEFT / cheque, or split it into separate payments."*

**2. Day notice (Income Tax section 40A(3))**
* Section 40A(3) counts the **total cash paid to one person in one day**: cash above ₹10,000 in a day may be disallowed as an expense, even when each payment is ₹10,000 or less.
* When a cash payment would take a supplier's cash for that day above ₹10,000, Pay Bill shows **"Cash above the day limit"** with the total (e.g. *₹30,000 = this payment ₹10,000 + ₹20,000 earlier*). The user ticks **"I understand — post in cash anyway"** and clicks **Post in cash**, or **Change the payment**.
* Each confirmation is written to the audit log (*Cash above day limit (confirmed)*, with the user, supplier, date and total).
* The day's total counts cash already **in Tally** (any Cash-in-Hand ledger, also entries made in Tally by hand) and cash payments **waiting offline**.
* On **Pay Bill** with **Cash**, a box always shows the single limit and the cash paid to the supplier on that date so far.

**3. Cash report for your CA (Audit Log ➔ Cash report, administrators)**
* Lists every supplier paid **more than ₹10,000 in cash on one day** in the chosen period: date, supplier, number of cash payments, total cash, and who confirmed the notice in TallyFlow (*"entered in Tally"* if it was not paid through TallyFlow).
* Read directly from Tally, so payments entered in Tally by hand are included. **Export Excel** for the CA.

**Settings (administrators: Settings ⚙️ ➔ Rules ➔ Cash payments ➔ Change)**
| Setting | Default |
| :--- | :--- |
| Single cash payment limit | ₹10,000 (refused above this, no exceptions) |
| Day notice | On, above ₹10,000 per supplier per day |

Every change is written to the audit log (*Cash rules changed*, with old and new values). The rules apply only to **Cash**; UPI, cheque and NEFT/RTGS are never limited.

---

## 🗂️ Voucher Folders (Tally Vch No.)

Every bill and payment posted through TallyFlow gets its own folder named after Tally's voucher number:

```
%APPDATA%\TallyFlow\vouchers\
   └── <Company>\
        └── 2026-11-23\
             ├── Payment_Vch-12\
             │     ├── payment_details.pdf    supplier, bill paid, method, bank, UTR / cheque, amount, cleared / advance, user, time
             │     ├── UTR_screenshot_TF-ATT-....png   (the proof you attached, if any)
             │     └── tallyflow.json
             └── Journal_Vch-1\
                   ├── bill_details.pdf       supplier, bill no., item, group, amount, user, time
                   ├── invoice_TF-ATT-....pdf (the bill you attached, if any)
                   └── tallyflow.json
```

**How the number is found:** every voucher TallyFlow posts carries a tag such as `[TF-1A2B3C4D]` in its Tally narration. Right after posting, TallyFlow asks Tally for the voucher with that tag and reads its **type, Vch No. and date** as Tally has them.

**Where you see it**
* **Add Bill / Pay Bill** success message: *Tally Vch No.: Journal 4* / *Payment 3*.
* **Reports:** the *Tally Vch* column for every bill and payment.

**Opening the folders:** **Settings ⚙️ → Data & folders → Where your data is saved → Voucher folders → Open** (administrators), or **Win + R ➔ `%APPDATA%\TallyFlow\vouchers` ➔ Enter**.
* **Pay Bill:** each bill in the list (*#6489 · Vch 1 · Blue Star*), the *Unpaid bills* card and the *Matched Unpaid Bill* line.
* **Unpaid Bills:** under the bill number. These numbers come straight from Tally, so they are always current.

**Special cases**
| Situation | Folder |
| :--- | :--- |
| Saved while Tally is offline | `Pending_TF-xxxxxxxx`, renamed to `<Type>_Vch-<No>` when it is posted |
| Vch No. could not be read | `Unnumbered_TF-xxxxxxxx` (fixed by **Refresh Vch numbers**) |
| Bill edited | Tally re-posts it (it may get a new number); the folder is renamed and the PDF updated |
| Bill deleted | Folder kept, renamed `... (deleted)` |
| Files added later (📎 Add / Replace) | Copied into the voucher's folder too |
| Tally renumbered vouchers (e.g. after deleting one with automatic numbering) | **Settings ⚙️ → Data & folders → Tally voucher numbers → Refresh** (administrators) re-reads the numbers and renames changed folders; each rename is in the audit log (*Tally voucher renumbered*) |

The `tallyflow.json` file in each folder keeps the TallyFlow id, so the link to Tally is never lost, even if numbers change. Nothing in these folders is ever deleted by TallyFlow.

---

## 👥 Customers (money to collect)

Switch to **Customers** at the top left (**Suppliers | Customers**). Sales invoices are made in Tally as usual (GST, e-invoice, printing); TallyFlow reads them from Tally.

| Screen | What it does | Permission |
| :--- | :--- | :--- |
| **Receive Payment** (**F6**) | Record money received: customer → invoice (or *no invoice* = advance) → UPI / NEFT / cheque / cash, bank, UTR or cheque no., amount, optional TDS and proof. Posted to Tally as a **Receipt** set against the invoice (*Agst Ref*). | Receive Payment |
| **Unpaid Invoices** (**Alt + 9**) | What customers still owe: amount, received, to collect, *Due* or *Late N days*; **All · Late · Due this week**; a **Receive** button on each invoice. | Customers |
| **Customer Statements** (**Alt + 0**) | One customer: every invoice with the receipts against it (*Received / Partly received / Not received*), and receipts without an invoice. | Customers |

**Rules when receiving money**
* **Cash:** ₹2,00,000 or more from one customer in a day is **blocked** (Income Tax s.269ST; the penalty is equal to the amount). Cash already received that day in Tally counts too.
* **TDS:** tick *The customer deducted TDS* and enter the amount (quick 1% / 2% / 10% buttons). It is posted to your *TDS Receivable* ledger (created under Current Assets if you have none), so the invoice is settled in full.
* **Small difference:** if a customer pays a little less, the difference up to the **write-off limit** (₹100 to start with, **Settings ⚙️ → Rules**) can be written off as *Discount Allowed* to close the invoice. More than that stays as balance due.
* Received + TDS + write-off cannot be more than the invoice balance; record the extra as an advance (no invoice).
* Only **bank ledgers that exist in Tally** are offered.
* **Due dates:** the invoice's Credit Period in Tally if it has one, otherwise invoice date + the **customer credit days** (**Settings ⚙️ → Rules → Customer credit days**).
* Each receipt gets a voucher folder (*Receipt_Vch-N*, with a details PDF and the proof) and an audit log entry (*Payment received (Receipt)*).
* Receipts need Tally to be open (they are not saved offline).

---

## 📅 Credit days and due dates

**Due date of a bill** = the bill's **Credit Period in Tally** (if it has one), otherwise **bill date + credit days**.

* **Settings ⚙️ → Rules → Credit days → Change** (administrators, per company): a **default** (30 days to start with) and **suppliers with their own days** (e.g. Blue Star 45). Changes are in the audit log (*Credit days changed*).
* **Add Bill** has a **Credit days** box next to the amount. Left empty, it uses the supplier's days (shown as the hint, e.g. *Due 11-12-2026 (default)*); type a number to change it for this bill only.
* **In Tally:** TallyFlow writes the credit period into the bill (bill-wise details), so Tally's *Bills Payable* / *Ledger Outstandings* show the same due date. Bills entered in Tally with a credit period keep Tally's date; older bills without one use the credit days.
* Bills saved while Tally was offline get their credit days when they are posted.

---

## 📊 Reports: Bills & Payments

**Reports** tab (**Alt + 7**). Needs the **Reports** permission (Users → Feature Access Permissions).

**Choose:** Company · Supplier (**All suppliers** or one) · **From** and **To** dates · **Show**: *All bills*, *Still to pay* (not paid + partly paid), *Not paid*, *Partly paid* or *Fully paid*.

The report lists the bills **dated between the two dates**, and for each one how much is paid **up to today** (so a November bill paid in December shows as paid).

| Shown | |
| :--- | :--- |
| Three numbers | **Bills** (amount, how many), **Paid**, **Still to pay** (and how much of it is late) |
| By supplier | Bills, bill amount, paid, still to pay, late. Click a supplier to see only their bills. |
| Bills | Bill date, supplier, bill no. (with its Tally voucher), amount, paid, still to pay, status (*Not paid / Partly paid / Paid*) with the **due date** or **Late by N days**, and **how it was paid**: date, amount, UPI / NEFT / cheque / cash and UTR or cheque number |
| Payments not against a bill | Advances / on-account payments between the dates |
| Not in Tally yet | Bills and payments saved while Tally was offline (not in the totals) |

**PDF / Excel:** the same report with totals, ready for your CA or the supplier.

**How it is read:** all bills and payments of the company come from Tally in **one** request, and each payment is matched to its bill by Tally's bill-wise allocation (*Agst Ref*), the same way as Supplier Statements, so both always agree. The company must be **open in Tally Prime**. Each user sees only their own companies.

---

## 🏢 Creating a Company from TallyFlow

Tally's XML interface cannot create companies, so **New Company** (on Add Bill) fills Tally's own *Company Creation* screen for you:

**Alt+K (Company) ➔ C (Create) ➔ name ➔ address ➔ State ➔ Pincode ➔ Ctrl+A (save)**, then it closes the *Company Features* screen that follows (defaults kept) and switches TallyFlow to the new company.

**Safety**
* Keys are sent **only to the Tally window TallyFlow is connected to** (Settings), never to whatever window is in front. Tally does not need to be in front or even visible; you can keep working in other programs.
* It works only with a Tally on **this PC**, refuses a name that is already open, and confirms the company really exists by asking Tally.
* Before typing anything it checks that Tally **reacts** (the Company menu opens, then the Creation screen). If not, it stops and nothing is typed.
* If Tally runs **as administrator** and TallyFlow does not, Windows blocks the keys; TallyFlow says so immediately instead of trying.
* It waits up to **60 seconds** for Tally to confirm (slow PCs).

**If it fails** the message says why, and TallyFlow saves a **picture of the Tally screen** here:

```
C:\Users\<your Windows user name>\AppData\Roaming\TallyFlow\logs\create_company_<name>_<date>_<time>.png
```

Open the folder with **Win + R ➔ `%APPDATA%\TallyFlow\logs` ➔ Enter** and send the picture to support. You can always create the company in Tally yourself (**Alt+K ➔ Create**); TallyFlow shows it automatically.

New companies are added to Tally's `tally.ini` *Load* list so Tally opens them at start-up.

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
* If Tally rejects an entry (for example a date outside the financial year, or the same bill was entered in Tally meanwhile), it is marked **Needs attention** with the reason. Fix it with **Edit** and post again. A payment whose bill failed waits for that bill.
* If Tally goes offline again in the middle, posting stops and the rest keep waiting. Nothing is lost.

**Safety**
| Risk | How TallyFlow prevents it |
| :--- | :--- |
| The same entry posted twice (e.g. the connection dropped just after Tally saved it) | Every entry gets a tag such as `TF-1A2B3C4D` in its Tally narration. Before retrying, TallyFlow asks Tally whether a voucher with that tag exists, and if so marks it done instead of posting again. |
| The same bill saved twice | A bill with the same company, supplier and bill number that is already waiting is refused. |
| The bill was entered in Tally by hand while it waited | Before posting, TallyFlow checks Tally for the same supplier + bill number and marks the entry **Needs attention** instead of posting a duplicate. |
| A payment against a bill that is not in Tally yet | That payment is saved too (even if Tally is online) and posted right after its bill. |
| Posting into the wrong Tally | Each entry remembers the Tally (address and port) it was saved for and is only posted there. |
| Checks skipped offline | The same checks as online apply when saving and editing (amount, UTR / cheque number, bank, required fields). |
| Who did what | The audit log records **Saved (Tally offline)**, **Saved entry edited / deleted / posted / failed**, plus the normal *Bill created* / *Payment posted* entries. |

Users see the entries they saved; administrators see everyone's. The Pending tab needs the **Pending** permission (Users → Feature Access Permissions).

---

## 🔐 Sign-in

| Account | Username | First password | Access |
| :--- | :--- | :--- | :--- |
| **Administrator** | `admin` | `Admin@2026Secure` | Everything, including users and the audit log |

* The administrator **must change this password at first sign-in**; TallyFlow's screens stay locked until it is changed.
* Administrators add users (**Users** in the header) and choose, per user, which companies and screens (Add Bill, Pay Bill, Unpaid Bills, Supplier Statements) they can use.
* After 5 wrong passwords an account is locked for 15 minutes.
* Each install signs its sign-in tokens with its own random key (`.state\jwt_secret.key`, created automatically). A token from one PC is not accepted by another.

---

## 📂 Data and Log Files

Everything TallyFlow stores is in **`%APPDATA%\TallyFlow`** (`C:\Users\<your Windows user name>\AppData\Roaming\TallyFlow`). Open it with **Win + R ➔ `%APPDATA%\TallyFlow` ➔ Enter**, or (administrators) **Settings ⚙️ → Data & folders → Where your data is saved**, which lists every folder below with its size and an **Open** button. The installer and updates never delete it.

| File / folder | What it is |
| :--- | :--- |
| `.state\tallyflow_system.db` | Users, audit log, bills/payments saved while Tally was offline, attachment records, cash rules |
| `.state\audit_trail.jsonl` | Append-only copy of the audit log |
| `.state\tally_connection.json` | The Tally TallyFlow is connected to (address, port, install folder) |
| `.state\tally_snapshot.json` | Last-known companies, ledgers and unpaid bills (used while Tally is offline) |
| `.state\jwt_secret.key` | This install's sign-in key |
| `logs\errors.log` | Details of unexpected errors (search for the *ref* shown on screen) |
| `logs\app.log` | Start-up messages and server problems |
| `logs\create_company_*.png` | Picture of the Tally screen when **New Company** failed |
| `attachments\<company>\<year>\<month>\` | Bill images / PDFs and payment proofs (never deleted by TallyFlow) |
| `vouchers\<company>\<YYYY-MM-DD>\<Type>_Vch-<No>\` | One folder per bill / payment: details PDF, attached files, `tallyflow.json` |
| `updates\update.log`, `updates\install.log` | Update checks and installer runs |
| `backups\` | Database backup taken before each update (last 5 kept), and `backups\attachments\` (copy of every attached file) |
| `data\input\<company>\*.xlsx` | Excel copy of bills and payments, per company |

---

## 🔄 Automatic Updates

Installed copies of TallyFlow (v2.0.2 and later) update themselves from the [GitHub Releases](https://github.com/Pravink1005/tallysync/releases) of this repository.

### What users see
1. Every time TallyFlow starts, it checks GitHub in the background (the app opens normally even without internet).
2. If a newer version exists, it is downloaded in the background and a dialog appears: **Install now** or **Later**.
   * **Later** hides the dialog until the next start.
   * A release published as **mandatory** shows only **Install now**.
3. **Install now** backs up the database, runs the installer with a progress bar, and restarts TallyFlow on the new version. Your data in `%APPDATA%\TallyFlow` is never touched by the installer.

### How it works
| Piece | Role |
| :--- | :--- |
| `src/version.py` | Single source of the app version (used by the app, API and installer). |
| `src/updater.py` | Finds the newest release created from the `universal-windows-installer` branch (other branches are ignored), downloads the `.exe`, verifies its SHA-256, backs up the database, and runs the installer silently. |
| `src/update_ui.py` | The in-app **Install now / Later** dialog. |
| `update.json` (release asset) | `{"version", "sha256", "mandatory", "notes"}` published with each release. |

**Safety:** downloads are accepted only over HTTPS from GitHub, only if the SHA-256 checksum matches, and never for an older version. The repository must be **public** for installed copies to see new releases.

**Turn updates off on one PC:** set the environment variable `TALLYFLOW_DISABLE_UPDATES=1`.

---

## 🛠️ How to Publish a New Release

### One command (recommended)
Commit and push your code changes on the `universal-windows-installer` branch, then run:
```powershell
.\build_release.ps1 -Version 2.0.9 -Notes "What changed, in plain words"

# Required update (users cannot choose "Later"):
.\build_release.ps1 -Version 2.0.9 -Notes "Critical fix" -Mandatory

# Build only, without publishing (for testing):
.\build_release.ps1 -Version 2.0.9 -SkipPublish

# Publish an installer already built with -SkipPublish:
.\build_release.ps1 -Version 2.0.9 -PublishOnly
```
The script:
1. Checks the version is higher than the current one and that there are no uncommitted code changes.
2. **Runs all Python tests** (including the check for undefined names and syntax errors). If any fail, it stops: nothing is built or published.
3. Updates `src/version.py`.
4. Builds the app with PyInstaller and the installer with Inno Setup.
5. Writes `release/update.json` with the installer's SHA-256 checksum.
6. Commits and pushes the version change.
7. Creates the GitHub release `v<version>` and uploads the installer and `update.json`. The release is made public only after both files are uploaded.

Every installed copy offers the update the next time it starts.

**Requirements:** Python with `requirements.txt` (includes `pytest` and `pyflakes`) + `pyinstaller pywebview pystray`, Inno Setup 6 (`winget install JRSoftware.InnoSetup`), and git signed in to GitHub with write access to this repository.

### Frontend changes
`frontend/dist` (the built UI) is committed and bundled as-is. If you changed anything under `frontend/src`, rebuild it before releasing and commit the result:
```powershell
npm --prefix frontend ci       # first time only
npm --prefix frontend run build
```

### Manual build (without publishing)
```powershell
python -m PyInstaller tallyflow.spec --clean --noconfirm
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" /DMyAppVersion=2.0.9 "installer\TallyFlow_Universal_Setup.iss"
```
*Output:* `dist/TallyFlow/TallyFlow.exe` and `release/TallyFlow_Universal_Setup_v2.0.9.exe`.

> **Note:** UPX compression is disabled in `tallyflow.spec` on purpose. Compressed Python DLLs are often removed by antivirus software, which breaks the app with *"Failed to load Python DLL"*.

---

## 🩺 Troubleshooting

| Problem | Fix |
| :--- | :--- |
| `Failed to load Python DLL ... python3xx.dll` | The installed files are incomplete (usually removed by antivirus). Install the latest release again. If it comes back, restore the file from **Windows Security ➔ Protection history** and add `%LOCALAPPDATA%\Programs\TallyFlow` as an exclusion. |
| `No module named uvicorn` when running `start_production.bat` | The launcher installs packages automatically. If it still fails, run `python -m pip install -r requirements.txt` and check your internet connection. |
| Window shows "Starting TallyFlow..." for a long time | Normal for up to a minute on the first start after an install or update (antivirus scan). |
| Every screen shows **Network Failure** | The built-in server did not start. Install the latest version and check `%APPDATA%\TallyFlow\logs\app.log`. |
| Any screen shows **Something went wrong ... ref XXXXXX** | Details are in `%APPDATA%\TallyFlow\logs\errors.log` (search for the ref). Send that file to support. |
| Opening TallyFlow does nothing | TallyFlow is already open: the existing window is brought to the front (check the taskbar). If the open copy is stuck, TallyFlow asks whether to restart it. |
| Everyone was signed out after updating to v2.0.8 | Expected once: each install now has its own sign-in key. Sign in again. |
| TallyFlow posts to the wrong Tally / wrong company | **Settings (⚙️) ➔ Tally Prime Connection ➔ Use this Tally** on the right one. The header shows the port in use. |
| "Tally Prime running without a usable XML port" warning | Two Tallys are set to the same port. In one of them press F1 ➔ Settings ➔ Connectivity, set another port (e.g. 9001), restart it, then click **Refresh**. |
| TallyFlow opened the wrong Tally, or opened none | TallyFlow only opens the Tally you chose before, or the only one installed. With several installs, open the right Tally yourself once and choose it under **Settings (⚙️) ➔ Tally Prime Connection**. |
| Company list says **No company open in Tally Prime** | Tally is closed, unreachable, or has no company open. Open Tally Prime and your company, and check the header shows **ONLINE**. |
| Add Bill says **Tally Prime is offline** and the company list is empty | TallyFlow has never read this Tally's companies yet. Open Tally Prime once with your company so TallyFlow can remember it; after that you can save bills even when Tally is offline. |
| Add Bill says **This bill is already in Tally** | The supplier already has a bill with that number (paid or unpaid). Check the bill number; choose **Post anyway** only if it really is a different bill. |
| An entry on **Pending** says **Needs attention** | The reason is shown under the status. Click the pencil to fix it (often the date or bill number) and then **Post**, or delete the entry. |
| Editing or deleting an unpaid bill shows **Server Error** | A bug in v2.0.6. Install v2.0.7 or later. |
| **New Company** says Tally Prime is running as administrator | Close Tally Prime and open it normally (not *Run as administrator*). If the Tally shortcut always runs as administrator, untick it under right-click ➔ **Properties ➔ Compatibility**. |
| **New Company** says Tally did not react / did not open the Creation screen / did not confirm | Close any message or half-filled screen in Tally and try again. Send the picture saved in `%APPDATA%\TallyFlow\logs\create_company_*.png` to support. You can always create the company in Tally (Alt+K ➔ Create); TallyFlow shows it automatically. |
| Desktop icon still shows the old logo | Install v2.0.6 or later (shortcuts then use a separate `TallyFlow.ico`). If an old icon remains, delete that shortcut and use the new one. |
| TallyFlow starts by itself when Windows starts | Install v2.0.5 or later: it removes the old "start with Windows" shortcut. |
| Enter does not post the bill | By design: Enter moves through the fields to the **Save / Post** button; press Enter on that button, or press **Ctrl + S**. |
| Pay Bill says **Cash payment not allowed** | One cash payment cannot be more than ₹10,000 (no exceptions). Pay by UPI / NEFT / cheque, or split it into payments of up to ₹10,000. |
| Pay Bill says **Cash above the day limit** | The supplier's cash for that day goes above ₹10,000 (Income Tax s.40A(3)). Tick *I understand* and **Post in cash**, or pay by UPI / NEFT / cheque. Your CA can see these days in **Audit Log ➔ Cash report**. |
| A file is refused when attaching | Only JPG, PNG or PDF up to 10 MB are accepted (checked by content). Save the photo as JPG, or the document as PDF. |
| **PDF** / **Excel** download does nothing in the desktop app | Install v2.0.10 or later: downloads now open the **Save As** window. |
| A user does not see the **Pending** tab | Give them **Pending** under **Users → Feature Access Permissions**. |
| A company created in Tally is not in the list | Open that company in Tally Prime; TallyFlow picks it up within about 15 seconds. |
| The 📎 icon is grey | No file is attached yet. Click it to **Add file** (Unpaid Bills). |
| A voucher folder is named `Unnumbered_TF-...` or the message says *Vch No. not read yet* | TallyFlow could not read the number from Tally right after posting. Open **Settings ⚙️ → Data & folders → Tally voucher numbers → Refresh** (administrators). |
| Folder Vch No. differs from Tally's Day Book | Tally renumbered vouchers (automatic numbering after a delete / insert). Click **Settings ⚙️ → Data & folders → Tally voucher numbers → Refresh**. |
| Where is the voucher folder / **Open folder** button? | Since v2.0.11 it is not shown after posting. Use **Settings ⚙️ → Data & folders → Where your data is saved → Voucher folders → Open** (administrators). It opens on the PC where TallyFlow runs. |
| **Reports** says the company is not open in Tally Prime | Open that company in Tally (F3: Company) and click **Refresh**. |
| A user does not see the **Reports** tab | Give them **Reports** under **Users → Feature Access Permissions**. |
| A user does not see **Customers** | Give them **Receive Payment** and / or **Customers** under **Users → Feature Access Permissions**. |
| A customer is not in the list | Only ledgers under **Sundry Debtors** in Tally are customers. Check the ledger's group in Tally. |
| Receive Payment says *Rs. 2,00,000 or more in cash … s.269ST* | The law does not allow it. Take UPI, NEFT or cheque. |
| Receive Payment says *… is not a bank ledger* | Create the bank ledger in Tally (under Bank Accounts) or choose another bank. |
| A tab shows a different company than I chose | Since v2.0.12 every tab uses the company you chose last. Update TallyFlow. |
| *Company '…' is not open in Tally Prime* | Open that company in Tally (F3: Company), then refresh. TallyFlow never shows or posts to another company instead. |
| Edit / Delete says *Tally has payments against it* | A payment in Tally (also one entered by hand) is set against that bill. Delete or change that payment in Tally first, then edit the bill. |
| A due date looks wrong | If the bill has a Credit Period in Tally, that date is used. Otherwise check **Settings ⚙️ → Rules → Credit days** for that supplier (and the default). |
| The dashboard does not show a bill I just entered | It keeps Tally's figures for one minute. Click **Refresh**. |
| A bill in Reports shows as unpaid although it was paid | The payment in Tally is not against that bill (*On Account* or another bill). It is listed under *Advance / on-account*. Correct the bill-wise details in Tally if needed. |
| Update dialog never appears | Check `%APPDATA%\TallyFlow\updates\update.log`. Installs older than v2.0.2 have no updater and need the new installer once. The GitHub repository must be public. |

---

## 🛡️ Licensed Tally Prime vs. TallyPrime EDU

```mermaid
flowchart TD
    A["User posts a voucher (e.g. date 16-Nov-2026)"] --> B["TallyFlow sends it to Tally"]
    B --> C{"Which Tally edition?"}

    C -->|"Licensed (Silver/Gold)"| D["Tally accepts the exact date"]
    D --> E["Voucher recorded"]

    C -->|"TallyPrime EDU"| F["EDU allows only the 1st, 2nd and 31st of a month"]
    F --> G["TallyFlow moves the date to day 01 of that month"]
    G --> H["Posts again"]
    H --> I["Voucher recorded; the message says the date was adjusted"]
```

| | Licensed Tally Prime | TallyPrime EDU |
| :--- | :--- | :--- |
| **Allowed dates** | Any day | Days 1, 2 and 31 of each month |
| **TallyFlow** | Posts on the exact date | Moves the date to day `01` and says so |

---

## 🧪 Testing

### 1. Python unit & API tests (safe to run anywhere)
```powershell
python -m pytest
```
Current result: **271 passed, 34 skipped** (the skipped tests need a live Tally, see below). They include:
* `tests/test_code_health.py`: finds undefined names and syntax errors without running the code (would have caught the v2.0.6 Edit/Delete bug).
* `backend/tests/test_voucher_folders.py`: Vch No. read from Tally, folder naming, details PDF, attachments copied, offline Pending folders, renumbering, edit, delete.
* `backend/tests/test_cash_limit.py`, `test_attachments.py`: cash rules (single payment limit for everyone, day notice and confirmation, offline, CA report and Excel) and attachments (file checks, links, permissions, replace, delete, offline).
* `backend/tests/test_bill_edit_delete.py`, `test_duplicate_bill.py`, `test_pending_queue.py`, `test_tally_connection.py`, `tests/test_tally_rpa.py`: edit/delete, duplicate warning, offline queue, Tally connection and Create Company rules.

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
Checks SPA delivery, health, sign-in, company masters, paginated bills and user management on a running TallyFlow server.

**Checked for v2.0.13 against a real TallyPrime EDU (test company):** sales invoices entered in Tally are read with Tally's due dates (late 8 days shown); UPI 10,600 + TDS 1,180 + write-off 20 posted one Receipt that settles INV-QA-1 (Tally: customer credited 11,800 against the invoice; bank, TDS and discount debited); part receipt by NEFT; more than the balance refused; cash ₹2,00,000 refused and a second cash receipt the same day refused when the day total reaches ₹2,00,000; a receipt from the Receive Payment form (27,000 UPI + TDS 2,990 + write-off 10) settled INV-QA-2 as Receipt 5; Customer Statements, Unpaid Invoices with *Late*, Unpaid Bills with *Due / Late*; a bill deleted by its Tally MasterID with every payment kept; only real bank ledgers offered.

**Checked for v2.0.12 against a real TallyPrime EDU (test company):** a company that is not open gives a clear message on Statements, ledgers and Unpaid Bills (no other company's data); the new unpaid list equals the old one bill for bill (TF QA Co 8 bills, PK 3); a part payment entered by hand in Tally (Payment 7) blocks Edit and Delete with the reason while an unpaid bill still edits; the company chosen on Dashboard, Statements, Unpaid Bills or Reports stays on every tab; Reports with From / To and *Still to pay* match the Dashboard (₹3,960 in 9 bills); the new Settings sections show the current cash rule and credit days.

**Checked for v2.0.11 against a real TallyPrime EDU (test company):** credit days written to Tally and read back (45 days typed → due 16-12-2026; supplier's 10 days → 11-11-2026; a bill from the Add Bill form with 25 days → 26-11-2026); Dashboard totals equal to Reports (₹3,750 unpaid in 8 bills, ₹150 due this week, ₹3,350 overdue, ₹5,000 cash in November); clicking a supplier, a due bill (→ Pay Bill) and Settings → Credit days; Reports for November, all suppliers and one supplier: every bill, paid and remaining, matched the Supplier Statement and Tally's closing balance; *Not fully paid* filter, Ledger view (due at end = Tally), PDF and Excel downloads, a company that is not open (clear message), a user without access to a company (refused); a bill posted from Add Bill showed *Tally Vch No.: Journal 8* with no folder path and appeared in the report; Settings listed all data folders.

**Checked for v2.0.10 against a real TallyPrime EDU (test company):** bill → Journal Vch 1, UPI payment → Payment Vch 1, cash advance → Payment Vch 2, folders and details PDFs match Tally's Day Book exactly; delete and refresh behave as described. Also: a part payment shows under its own bill with its 📎 proof and **Pay balance ₹600**, the *Pending* permission is listed under Users, and the company list refreshes on its own.

**Checked for v2.0.8 against a real TallyPrime EDU (in a test company):** sign-in, add bill, duplicate warning, unpaid list, edit, delete, pay bill, supplier statement, audit log with PDF and Excel export, Pending, Settings, Users, theme, keyboard shortcuts, sign-out and New Company: all passed, with no server errors.

---

## 📁 Repository Directory Structure

```text
tallysync/
├── backend/                       # FastAPI backend
│   ├── alembic/                   # Database schema migrations
│   ├── app/
│   │   ├── main.py                # App, error handler (logs\errors.log with ref)
│   │   ├── config.py              # Settings, per-install sign-in key
│   │   ├── routers/               # API: bills, payments, companies, pending, tally, audit, users...
│   │   └── services/
│   │       ├── tally_gateway.py   # Tally access, last-known data, duplicate-bill check
│   │       ├── cash_limit.py      # Cash rules: single payment limit, day notice, CA cash report
│   │       ├── attachments.py     # Bill images / payment proofs: checks, storage, fingerprints
│   │       ├── voucher_folders.py # Company/Date/Type_Vch-No folders, details PDF, Vch No. refresh
│   │       └── pending_queue.py   # Save-now-post-later queue: order, no double posting
│   └── tests/                     # API tests
├── frontend/                      # React 19 + TypeScript + Tailwind CSS
│   ├── dist/                      # Built UI (bundled into the app)
│   ├── index.html                 # Vite entry page (needed to rebuild dist/)
│   └── src/                       # Pages, components, keyboard shortcuts
├── src/                           # Tally and system services
│   ├── app_paths.py               # Where program files and data live
│   ├── audit_service.py           # MCA Rule 3(1) audit log
│   ├── audit_pdf.py               # Audit log PDF report
│   ├── auth_service.py            # Users, passwords, roles
│   ├── sqlite_utils.py            # SQLite connections that close automatically
│   ├── tally_connection.py        # Finds running Tallys; remembers the chosen one; safe start
│   ├── tally_rpa.py               # New Company: input sent only to the Tally window, with checks
│   ├── tally_service.py           # Tally XML: bills, payments, ledgers, statements
│   ├── updater.py                 # Auto-update: check, download, verify, install
│   ├── update_ui.py               # In-app "Install now / Later" dialog
│   └── version.py                 # Single source of the app version
├── installer/
│   └── TallyFlow_Universal_Setup.iss   # Inno Setup 6 installer
├── release/                       # Built installers (.exe) and update.json
├── assets/                        # Logo and app icon (.ico)
├── tests/                         # Python tests (incl. code-health check)
├── build_release.ps1              # Test + build + GitHub release in one command
├── start_production.bat           # Browser-based launcher (auto git pull + pip install)
├── desktop_app.py                 # Desktop app entry point (window, single copy, updates)
├── tallyflow.spec                 # PyInstaller build configuration
├── requirements.txt               # Python dependencies
├── conftest.py                    # Test safety net: isolated data, no real Tally access
├── pytest.ini                     # Test configuration
├── production_smoke_test.py       # Production readiness check
└── README.md                      # This guide
```

---

## 📜 MCA Rule 3(1) Audit Log

TallyFlow keeps an audit log as required by **Rule 3(1) of the Companies (Accounts) Rules, 2014**:
* Every bill, payment, edit, delete, company creation, Tally switch, sign-in and saved-offline step is recorded with the user, date and time, and the old and new values.
* Entries are only ever added, never changed or removed by TallyFlow; a second append-only copy is kept in `.state\audit_trail.jsonl`.
* Administrators can view the log and download it as PDF or Excel (**Audit Log**, Alt+5).

---

<p align="center">
  <b>TallyFlow</b> &bull; Developed by <b>ThoorigAi</b> &bull; Audit log as per MCA Rule 3(1)
</p>
