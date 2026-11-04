# TallySync PoC: Complete Workflow & Technical Architecture Guide

This document provides a comprehensive technical manual and operational guide for the **TallySync PoC** project. It details how data flows from source Excel workbooks into **Tally Prime** via native XML HTTP APIs, how accounting entries are structured and validated, and how to operate and maintain the pipeline.

---

## 1. Fast Track: Unified 1-Click Execution

The entire financial cycle can now be executed with **one single command**:
```powershell
python tally_sync.py --company "Demo"
```

*(Or to wipe and re-import freshly in 1 shot: `python tally_sync.py --company "Demo" --reimport`)*

### Unified Flowchart with Smart Owner Rule:
```mermaid
flowchart TD
    START["python tally_sync.py --company Demo"] --> CHK{"Tally Running on Port 9000?"}
    CHK -- "No" --> LAUNCH["Auto-Launch Tally Prime<br/>(Owner Rule: Will close after sync)"]
    CHK -- "Yes" --> KEEP["Use Existing Session<br/>(Owner Rule: Will keep open)"]
    
    LAUNCH --> GEN["1. Generate Payments<br/>Bill_Entry + Cheque_Issue -> Payment_Entry.xlsx"]
    KEEP --> GEN
    
    GEN --> MASTERS["2. Sync All Masters<br/>Fixed Assets, Direct/Indirect Expenses, Banks & Vendors"]
    MASTERS --> POST_BILLS["3. Post Journal Vouchers<br/>Debits Items, Credits Vendors"]
    POST_BILLS --> POST_PAYS["4. Post Payment Vouchers<br/>Debits Vendors to Rs. 0, Credits Banks with Cheques"]
    POST_PAYS --> AUDIT["5. Financial Audit Table<br/>Verifies Trial Balance & Day Book"]
    
    AUDIT --> EXIT{"Did Script Launch Tally?"}
    EXIT -- "Yes (we launched)" --> CLOSE["Gracefully Close Tally Prime (WM_CLOSE)"]
    EXIT -- "No (already open)" --> LEAVE["Leave Tally Prime Running for User"]
```

---

## 2. System Overview & The 3 Pipeline Stages

You only need **two raw input files** to operate the entire financial integration:
1. **`data/input/Bill_Entry.xlsx`**: Raw purchase bills with item descriptions, debit amounts, and vendor names.
2. **`data/input/Cheque_Issue_with_Groups.xlsx`**: Raw cheque issue register with cheque numbers, dates, banks, amounts, branches, and accounting groups.

### Step-by-Step Architecture:
```mermaid
flowchart TD
    subgraph Step1["Step 1: Raw Input Files (Only 2 Files Provided)"]
        B["data/input/Bill_Entry.xlsx<br/>(Debits: Items / Expenses<br/>Credits: Vendors)"]
        CG["data/input/Cheque_Issue_with_Groups.xlsx<br/>(Cheque No, Dates, Bank, Branch, Group)"]
    end

    subgraph Step2["Step 2: Automated Payment Generation"]
        PE["Payment_Entry.py"]
        B --> PE
        CG --> PE
        PE -->|"Generates automatically"| PEX["data/input/Payment_Entry.xlsx<br/>(Debits: Vendors<br/>Credits: Banks)"]
    end

    subgraph Step3["Step 3: Tally Prime Import Engines (src/)"]
        SYNC["tally_sync.py (Unified Orchestrator)"]
        TBI["tally_bill_import.py<br/>(Bills Engine)"]
        TPI["tally_payment_import.py<br/>(Payments Engine)"]
        
        SYNC --> TBI
        SYNC --> TPI
        
        B --> TBI
        CG -.->|"Group mapping"| TBI
        TBI -->|"1. Masters Sync<br/>2. Post Journal Vouchers"| TALLY["Tally Prime<br/>(Port 9000 XML API)"]
        
        PEX --> TPI
        CG -.->|"Cheque details & allocations"| TPI
        TPI -->|"1. Bank Masters Sync<br/>2. Post Payment Vouchers"| TALLY
    end

    subgraph Step4["Step 4: Financial Statements in Tally"]
        TALLY --> DB["Day Book<br/>(Alt + F2 Date Range: 01-Jan to 31-Mar)"]
        TALLY --> BS["Balance Sheet<br/>(Fixed Assets vs ₹0 Vendor Liability)"]
        TALLY --> PL["Profit & Loss A/c<br/>(Direct & Indirect Expenses)"]
        TALLY --> BB["Bank Book & Reconciliation<br/>(Cheque Clearances)"]
    end
```

---

### Excel Data Specification (Schema & Requirements)

To ensure smooth processing, Excel workbooks must follow this exact format:

#### 1. `data/input/Bill_Entry.xlsx`
Maintains purchase and expense invoices. Can contain multiple month tabs (`Jan-2026`, `Feb-2026`, etc.).
Every transaction requires a **2-row paired structure**:

| Row | Date | Particulars | Debit | Credit | Field Description |
| :---: | :--- | :--- | :--- | :--- | :--- |
| **1** | `2026-01-07` | `Split AC 2.0 Ton` | `127600.00` | *empty* | **Debit Line:** Date of invoice + Item or Expense name + Amount |
| **2** | *empty* | `To Akta Enterprises P Ltd` | *empty* | `127600.00` | **Credit Line:** Vendor ledger (must start with `To `) + matching Amount |
| **3** | `2026-01-09` | `Window AC 1.5 Ton` | `238300.00` | *empty* | Next bill debit line |
| **4** | *empty* | `To Hitachi Home & Life Solutions` | *empty* | `238300.00` | Next bill vendor credit line |
| **5** | *empty* | `Total` | `365900.00` | `365900.00` | Optional closing total row (automatically ignored by parser) |

* **Mandatory Columns:** `Date`, `Particulars`, `Debit`, `Credit`.
* **Rules:**
  * Debit row must have a valid date (`YYYY-MM-DD`, `DD-MM-YYYY`, or native Excel Date).
  * Credit row must leave Date empty and start Particulars with `To `.
  * Sum of Debit must equal Sum of Credit for each paired bill.

---

#### 2. `data/input/Cheque_Issue_with_Groups.xlsx`
Maintains cheque issuances and maps products to Tally accounting groups. Can contain matching month tabs (`Jan-2026`, `Feb-2026`, etc.).
Every cheque requires **one single row**:

| Date | Cheque date | Cheque No | Bank Name | Branch | Authorised person | Amount | Group |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `2026-01-10` | `2026-01-08` | `100006` | `TMB` | `Main` | `SelvaPrakash` | `127600.00` | `Direct Expenses` |
| `2026-01-13` | `2026-01-10` | `100007` | `ICICI Bank` | `City` | `SelvaPrakash` | `238300.00` | `Fixed Assets` |
| *empty* | *empty* | *empty* | *empty* | *empty* | `Total` | `365900.00` | *empty* |

* **Mandatory Columns:** `Date`, `Cheque date`, `Cheque No`, `Bank Name`, `Branch`, `Authorised person`, `Amount`, `Group`.
* **Rules:**
  * `Bank Name`: Name of your bank account in Tally.
  * `Group`: Primary classification for the bill's debit item (`Fixed Assets`, `Direct Expenses`, `Indirect Expenses`, or `Bank Charges`).

---

## 3. End-to-End Execution Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    actor User as User / Accountant
    participant Sync as tally_sync.py
    participant Gen as Payment_Entry.py
    participant BillImp as tally_bill_import.py
    participant PayImp as tally_payment_import.py
    participant State as Local State (.state/*.json)
    participant Tally as Tally Prime (127.0.0.1:9000)

    User->>Sync: python tally_sync.py --company Demo --reimport
    Sync->>Tally: Pre-flight Socket Ping (Port 9000)
    alt Wipe requested (--reimport / --delete-vouchers / --delete-ledgers)
        Sync->>Tally: Delete existing Journal & Payment vouchers
        Sync->>State: Reset local state cache files
        opt Master Deletion requested (--delete-ledgers / --wipe-all)
            Sync->>Tally: Query all Ledgers (LColl)
            Sync->>Tally: Delete Custom Ledgers (ACTION="Delete")
            Sync->>Tally: Delete Custom Groups (Bank Charges)
        end
    end

    Note over Sync,Gen: 1. Payment Generation
    Sync->>Gen: generate_payment_entries(Bill_Entry, Cheque_Issue)
    Gen-->>Sync: data/input/Payment_Entry.xlsx created

    Note over Sync,BillImp: 2. Bills Processing
    Sync->>BillImp: read_bills() & sync_ledgers()
    BillImp->>Tally: POST Master Ledgers (Fixed Assets, Direct/Indirect Expenses)
    BillImp->>Tally: POST 50 Journal Vouchers
    BillImp->>State: Update .tally_bill_import_state.json

    Note over Sync,PayImp: 3. Payments Processing
    Sync->>PayImp: read_payments() & sync_payment_masters()
    PayImp->>Tally: POST Bank Masters (Bank Accounts)
    PayImp->>Tally: POST 50 Payment Vouchers (with Bank Allocations)
    PayImp->>State: Update .tally_payment_import_state.json

    Note over Sync,Tally: 4. Audit & Verification
    Sync->>Tally: Query Day Book & Balance
    Sync-->>User: TALLY SYNC COMPLETE Summary Table
```

---

## 4. How Excel Data is Transformed into Tally Prime

### A. Step 1: Payment Entry Generation (`Payment_Entry.py`)
1. Reads `data/input/Bill_Entry.xlsx` to extract each vendor name (from the credit lines).
2. Reads `data/input/Cheque_Issue_with_Groups.xlsx` to extract payment dates, cheque numbers, amounts, and bank names.
3. Automatically pairs them to build `data/input/Payment_Entry.xlsx`:
   * **Line 1:** Debit: Vendor (`Akta Enterprises P Ltd`)
   * **Line 2:** Credit: Bank (`TMB`)

---

### B. Step 2: Bill Ingestion (`tally_bill_import.py` ➔ Journal Vouchers)

#### 1. Group Mapping Logic
The script correlates each bill row with `data/input/Cheque_Issue_with_Groups.xlsx`:
* If marked `Fixed Assets` ➔ Creates ledger `Split AC 1.0 Ton (Fixed Assets)` under parent group **`Fixed Assets`**.
* If marked `Direct Expenses` ➔ Creates ledger under parent group **`Direct Expenses`**.
* If marked `Indirect Expenses` ➔ Creates ledger under parent group **`Indirect Expenses`**.
* If marked `Bank Charges` ➔ First creates subgroup **`Bank Charges`** under **`Indirect Expenses`**, and places the ledger under it.
* The vendor is created under parent group **`Sundry Creditors`**.

#### 2. Tally XML Journal Envelope
```xml
<VOUCHER VCHTYPE="Journal" ACTION="Create" OBJVIEW="Accounting Voucher View">
  <DATE>20260107</DATE>
  <VOUCHERTYPENAME>Journal</VOUCHERTYPENAME>
  <PERSISTEDVIEW>Accounting Voucher View</PERSISTEDVIEW>
  <ISINVOICE>No</ISINVOICE>
  <NARRATION>Bill_Entry.xlsx rows 2-3 [import ref: a8f3...]</NARRATION>
  <ALLLEDGERENTRIES.LIST>
    <LEDGERNAME>Split AC 2.0 Ton (Direct Expenses)</LEDGERNAME>
    <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
    <AMOUNT>-127600.00</AMOUNT>
  </ALLLEDGERENTRIES.LIST>
  <ALLLEDGERENTRIES.LIST>
    <LEDGERNAME>Akta Enterprises P Ltd</LEDGERNAME>
    <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
    <AMOUNT>127600.00</AMOUNT>
  </ALLLEDGERENTRIES.LIST>
</VOUCHER>
```

---

### C. Step 3: Payment Ingestion (`tally_payment_import.py` ➔ Payment Vouchers)

#### 1. Bank Master Creation
The script ensures all 7 bank ledgers exist under the **`Bank Accounts`** group in Tally:
* `TMB`, `ICICI Bank`, `Indian Bank`, `Axis Bank`, `SBI`, `HDFC Bank`, `Canara Bank`.

#### 2. Tally XML Payment Envelope (with Bank Allocation)
```xml
<VOUCHER VCHTYPE="Payment" ACTION="Create" OBJVIEW="Accounting Voucher View">
  <DATE>20260110</DATE>
  <VOUCHERTYPENAME>Payment</VOUCHERTYPENAME>
  <PERSISTEDVIEW>Accounting Voucher View</PERSISTEDVIEW>
  <ISINVOICE>No</ISINVOICE>
  <VOUCHERNUMBER>PAY-100006</VOUCHERNUMBER>
  <REFERENCE>100006</REFERENCE>
  <NARRATION>Payment to Akta Enterprises P Ltd via Cheque No: 100006 dated 08-Jan-2026 drawn on TMB (Main) [Auth: SelvaPrakash]</NARRATION>
  <ALLLEDGERENTRIES.LIST>
    <LEDGERNAME>Akta Enterprises P Ltd</LEDGERNAME>
    <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
    <AMOUNT>-127600.00</AMOUNT>
  </ALLLEDGERENTRIES.LIST>
  <ALLLEDGERENTRIES.LIST>
    <LEDGERNAME>TMB</LEDGERNAME>
    <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
    <AMOUNT>127600.00</AMOUNT>
    <BANKALLOCATIONS.LIST>
      <DATE>20260110</DATE>
      <INSTRUMENTDATE>20260108</INSTRUMENTDATE>
      <INSTRUMENTNUMBER>100006</INSTRUMENTNUMBER>
      <TRANSACTIONTYPE>Cheque</TRANSACTIONTYPE>
      <PAYMENTMODE>Transacted</PAYMENTMODE>
      <AMOUNT>127600.00</AMOUNT>
      <BANKNAME>TMB</BANKNAME>
    </BANKALLOCATIONS.LIST>
  </ALLLEDGERENTRIES.LIST>
</VOUCHER>
```

---

### D. Step 4: Programmatic Master & Ledger Deletion (`tally_sync.py`)

In Tally Prime, **Vouchers** (transactions in Day Book) and **Masters** (accounts in Chart of Accounts) have distinct lifecycles and strict relational dependencies.

#### 1. Transaction Deletion vs. Master Account Deletion:
* **`--delete-vouchers` (Clear Transactions Only):**
  Deletes all Journal and Payment vouchers from Tally and clears local state files (`.state/*.json`). Ledger accounts remain intact in Tally's Chart of Accounts, allowing future transactions to be recorded under the same accounts.
* **`--delete-ledgers` / `--wipe-all` (Full Master Cleanup):**
  Deletes all vouchers first, then programmatically queries and removes all custom ledgers (vendors, products, banks) and the custom `Bank Charges` subgroup, resetting Tally back to its clean default state.

#### 2. Tally Deletion Dependency Hierarchy:
Tally Prime strictly enforces relational integrity:
1. **Rule 1: Vouchers must be deleted before Ledgers.**
   If any voucher references a ledger, Tally rejects the deletion with `<LINEERROR>Cannot be deleted!</LINEERROR>`.
2. **Rule 2: Ledgers must be deleted before Groups.**
   A parent group cannot be deleted if child ledgers exist under it.
3. **Rule 3: Built-in system ledgers are protected.**
   `Cash` and `Profit & Loss A/c` are permanent accounts that cannot be deleted.

```mermaid
flowchart TD
    V["1. Delete Vouchers<br/>(Journal & Payment)"] --> L["2. Delete Custom Ledgers<br/>(Products, Vendors, Banks)"]
    L --> G["3. Delete Custom Subgroups<br/>(Bank Charges)"]
    G --> DONE["Tally Master & State Reset Complete"]
```

#### 3. XML Master Deletion Payload:
Masters are deleted via XML by setting the `ACTION="Delete"` attribute on the entity node:
```xml
<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Import</TALLYREQUEST>
    <TYPE>Data</TYPE>
    <ID>All Masters</ID>
  </HEADER>
  <BODY>
    <DESC><STATICVARIABLES><SVCURRENTCOMPANY>Demo</SVCURRENTCOMPANY></STATICVARIABLES></DESC>
    <DATA>
      <TALLYMESSAGE>
        <LEDGER NAME="Axis Bank" ACTION="Delete">
          <NAME>Axis Bank</NAME>
        </LEDGER>
      </TALLYMESSAGE>
      <TALLYMESSAGE>
        <GROUP NAME="Bank Charges" ACTION="Delete">
          <NAME>Bank Charges</NAME>
        </GROUP>
      </TALLYMESSAGE>
    </DATA>
  </BODY>
</ENVELOPE>
```

---

### E. Step 5: Month-Wise Multi-Worksheet Tabs Support

Instead of creating separate Excel files for each month or having one giant sheet, the pipeline natively supports **month-based worksheet tabs** within single workbooks (e.g. `Jan-2026`, `Feb-2026`, `Mar-2026`):

#### 1. Multi-Tab Architecture:
* **Workbooks:** `data/input/Bill_Entry.xlsx` and `data/input/Cheque_Issue_with_Groups.xlsx` can contain multiple month tabs.
* **Backward Compatibility:** Single-sheet workbooks (such as `Bill entry` / `Cheque issue` or `Sheet1`) continue to work seamlessly.
* **Month Pairing (`Payment_Entry.py`):** Automatically pairs matching tabs (e.g. `Jan-2026` bills with `Jan-2026` cheques) and outputs matching tabs into `data/input/Payment_Entry.xlsx`.

#### 2. Sheet-Aware State Tracking:
To prevent row collisions between months (e.g. Row 2 in January vs Row 2 in February), the unique voucher hash incorporates the sheet name:
```python
reference = hashlib.sha256(f"{sheet_name}|{identity}|{occurrence}".encode("utf-8")).hexdigest()[:16]
```
This ensures that idempotent state files (`.state/*.json`) independently track each month's vouchers without interference.

---

## 5. Step-by-Step Instructions: How to Run the Project

### Prerequisites
1. Open company **`Demo`** in Tally Prime.
2. Verify XML Server is active on port **9000** (**F1 > Settings > Connectivity > Client/Server configuration**).
3. Verify Company Period covers Jan–Mar 2026 (**Alt + K > Alter** ➔ `1-Apr-2025`).

---

### Operational Commands

#### Method A: 1-Click Execution (All Sheets / Months)
Syncs all month tabs across raw workbooks, provisions masters, and posts vouchers:
```powershell
python tally_sync.py --company "Demo"
```

#### Method B: Sync a Specific Month Tab Only
Focuses sync strictly on a single month tab (e.g., `Jan-2026`), skipping all others:
```powershell
python tally_sync.py --company "Demo" --sheet "Jan-2026"
```

#### Method C: Wipe & Re-Import Cleanly (1 Command)
Deletes existing vouchers, resets state, and re-imports freshly:
```powershell
python tally_sync.py --company "Demo" --reimport
```

#### Method D: Delete Only Vouchers (Keep Accounts in Chart of Accounts)
Clears Day Book transactions to zero out balances while keeping ledger names:
```powershell
python tally_sync.py --company "Demo" --delete-vouchers
```

#### Method E: Full Reset (Delete Vouchers AND Custom Ledgers/Groups)
Completely wipes all imported transactions, ledgers, and subgroups from Tally:
```powershell
python tally_sync.py --company "Demo" --delete-ledgers
# Or alias:
python tally_sync.py --company "Demo" --wipe-all
```

#### Method F: Dry-Run (Preview only)
Validates workbooks and parses records without communicating with Tally:
```powershell
python tally_sync.py --dry-run
# Or dry-run a specific sheet:
python tally_sync.py --dry-run --sheet "Jan-2026"
```

---

## 6. Verification & Financial Reconciliation in Tally (Step-by-Step Guide)

After running the sync pipeline, follow these screen-by-screen steps in Tally Prime to verify that all data has entered correctly:

### Step 1: Day Book (Transaction Count & Integrity)
* **How to open:** In Tally Prime, go to **Gateway of Tally > Day Book**.
* **Critical Step:** Day Book defaults to a single date. Press **`Alt + F2`** (Change Period) and enter:
  * **From:** `01-01-2026`
  * **To:** `31-03-2026`
* **What you should see:** Exactly **100 vouchers** (50 Journal vouchers + 50 Payment vouchers).
* **Shortcut:** Press **`Alt + F1`** for Detailed View to expand debit/credit breakdowns for every voucher.

---

### Step 2: Balance Sheet (The Liability Clearance Test)
* **How to open:** Go to **Gateway of Tally > Balance Sheet**.
* Press **`Alt + F2`** and enter `31-03-2026`.
* Press **`Alt + F1`** for Detailed View.
* **What you should see:**
  * **Current Liabilities ➔ Sundry Creditors:** Shows **₹0.00** (Every single vendor bill was cleared down to ₹0.00 by cheque payments).
  * **Fixed Assets:** Shows **₹9,52,400.00 Dr** (Equipment purchases).

---

### Step 3: Profit & Loss Account (Expense Classification)
* **How to open:** Go to **Gateway of Tally > Profit & Loss A/c**.
* Press **`Alt + F1`** for Detailed View.
* **What you should see:**
  * **Direct Expenses:** **₹9,71,800.00**
  * **Indirect Expenses:** **₹23,69,800.00** (includes items mapped under the `Bank Charges` subgroup).

---

### Step 4: Bank Book & Cheque Register
* **How to open:** Go to **Gateway of Tally > Display More Reports > Account Books > Cash/Bank Book(s)**.
* **What you should see:** All 7 business bank accounts (`TMB`, `SBI`, `HDFC Bank`, `Axis Bank`, `ICICI Bank`, `Indian Bank`, `Canara Bank`).
* Press **Enter** on any bank to drill down into the monthly ledger.
* Every payment voucher displays its exact **Cheque Number**, **Cheque Date**, **Branch**, and **Authorised Person** under Bank Allocations!

---

### Step 5: Chart of Accounts (Ledgers & Hierarchy)
* **How to open:** Go to **Gateway of Tally > Chart of Accounts > Ledgers** (or press **`F10`**).
* **What you should see:**
  * All 65 custom items categorized under their designated groups (`Fixed Assets`, `Direct Expenses`, `Indirect Expenses`, `Bank Charges`, `Bank Accounts`, `Sundry Creditors`).

---

### Step 6: Command Line Live Audit
You can verify Tally's state at any time from PowerShell without opening menus:
```powershell
python tally_sync.py --company "Demo"
```
The program queries Tally's XML database and outputs the live audit summary:
```text
==============================================================
             TALLY SYNC COMPLETE (Company: Demo)
==============================================================
  Worksheets Synced:            Jan-2026, Feb-2026
  Journal Vouchers (Bills):       50 vouchers  (Rs. 7,116,600.00)
  Payment Vouchers (Cheques):     50 vouchers  (Rs. 7,116,600.00)
  ------------------------------------------------------------
  Vendor Liability:             Rs. 0.00 (All bills fully settled)
  Financial Reconciliation:     BALANCED (Rs. 7,116,600.00 Dr == Cr)
==============================================================
```

---

## 7. Auto-Launch & The Smart "Owner Rule" Architecture

### Why Does Tally Prime Need to Be Running?
Tally Prime is not a flat file or relational database like SQLite; it is a proprietary, in-memory client-server database engine. When Tally is running, it exposes an embedded XML HTTP server on port 9000 that listens for requests, verifies double-entry balance constraints, generates voucher numbers, and flushes data to `.tsf` files. If the Tally process is not active, network calls to port 9000 will be refused.

### The Problem with Blind Auto-Closing
If an automation script blindly launches Tally and shuts it down at the end:
* What if an accountant is already working in Tally Prime preparing GST returns? The script would forcefully kill their session and discard unsaved work!
* What if the script uses `taskkill /F`? Force-killing Tally corrupts internal database index buffers (`Company.tsf`), requiring manual database rewrite or restoration from backup.

### The Solution: The Smart "Owner Rule"
The pipeline implements the **Owner Rule** pattern wrapped in a deterministic Python `try...finally` block:

```text
               +--------------------------------------+
               |    python tally_sync.py --company Demo|
               +-------------------+------------------+
                                   |
                     Is port 9000 already open?
                                  / \
                                 /   \
                             YES/     \NO
                               /       \
      +------------------------+       +-------------------------+
      | we_launched_tally=FALSE|       | we_launched_tally=TRUE  |
      | Use existing instance  |       | Launch tally.exe (subpr)|
      | Wait for port 9000     |       | Wait for port 9000      |
      +------------+-----------+       +------------+------------+
                   \                               /
                    \                             /
                     +-------------+-------------+
                                   |
                      Perform Sync & Validations
                                   |
                     +-------------+-------------+
                     |       finally: block      |
                     +-------------+-------------+
                                  / \
                                 /   \
           we_launched_tally == TRUE? \we_launched_tally == FALSE?
                               /       \
      +------------------------+       +-------------------------+
      |  Graceful Shutdown:    |       | Leave Tally Open:       |
      |  Send WM_CLOSE signal  |       | User's work session is  |
      |  Flush .tsf buffers    |       | completely untouched!   |
      +------------------------+       +-------------------------+
```

### Graceful Close Implementation
To prevent data corruption, the script **never** issues a forceful `taskkill /F`. Instead, it uses Windows `CloseMainWindow()` via PowerShell:

```python
cmd = f"(Get-Process -Id {proc.pid} -ErrorAction SilentlyContinue).CloseMainWindow()"
subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, timeout=4)
proc.wait(timeout=6.0)
```
This sends a standard Windows `WM_CLOSE` message to Tally Prime. Tally detects the close event, writes all pending in-memory buffers to disk, releases file locks on `Company.tsf`, and shuts down cleanly.

### CLI Control Flags
| Flag | Description | Default |
| :--- | :--- | :--- |
| *(None)* | Smart Owner Rule active. Launches if closed, leaves open if already running. | Enabled |
| `--keep-open` / `--no-auto-close` | Keeps Tally open even if this script launched it (ideal for inspecting results in UI). | `False` |
| `--no-auto-launch` | Disables auto-launching. Fails immediately if Tally is not running. | `False` |
| `--tally-path <PATH>` | Specifies an explicit path to `tally.exe` if installed outside standard paths. | Auto-detected |

---

## 8. Running Automated Tests

Run the full regression test suite across all 26 test cases:
```powershell
python -m unittest discover
```
