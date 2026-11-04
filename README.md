# TallySync PoC: Excel to Tally Prime Automation Pipeline

Automate accounting workflows from raw input workbooks (`Bill_Entry.xlsx` and `Cheque_Issue_with_Groups.xlsx`) into **Tally Prime** via Tally's local XML HTTP API on port 9000.

---

## 1. Fast Track: 1-Click Unified Execution

You only need **two raw input files** in `data/input/`:
* `Bill_Entry.xlsx` (Purchase bills)
* `Cheque_Issue_with_Groups.xlsx` (Cheque register)

Run **one single command** to perform the entire end-to-end sync:
```powershell
python tally_sync.py --company "Demo"
```
*(Or wipe and re-import everything fresh in one command: `python tally_sync.py --company "Demo" --reimport`)*

### What the Unified Command Does Automatically:
1. **Smart Auto-Launch & Owner Rule:** If Tally Prime is closed, the script automatically launches `tally.exe`, waits for port 9000 to be ready, syncs everything, and **gracefully closes Tally** upon completion. If Tally was *already open*, it leaves it open so user sessions are not disturbed!
2. **Generates Payments:** Pairs bills with cheques across all worksheets to build `data/input/Payment_Entry.xlsx`.
3. **Syncs Master Ledgers:** Creates product ledgers under `Fixed Assets`, `Direct Expenses`, `Indirect Expenses`, `Bank Charges`, and banks under `Bank Accounts`.
4. **Posts 50 Journal Vouchers:** Records purchase bills (₹71,16,600.00).
5. **Posts 50 Payment Vouchers:** Records cheque payments with bank allocations and clears vendor liabilities to **₹0.00**.
6. **Financial Health Audit:** Validates Trial Balance equilibrium.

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

## 2. Project Directory Layout

```text
tallysync_poc/
│
├── data/                         # All spreadsheets and input files
│   ├── input/                    # Active workbooks
│   │   ├── Bill_Entry.xlsx                  <-- [RAW INPUT 1]
│   │   ├── Cheque_Issue_with_Groups.xlsx    <-- [RAW INPUT 2]
│   │   └── Payment_Entry.xlsx               <-- [AUTO-GENERATED]
│   ├── samples/                  # Templates & reference sheets
│   │   └── Sample.xlsx
│   └── processed/                # Archive for processed files
│
├── src/                          # Core Python engine implementations
│   ├── __init__.py
│   ├── tally_sync.py             # Unified 1-click orchestrator
│   ├── Payment_Entry.py          # Cheque-to-Vendor pairing script
│   ├── tally_bill_import.py      # Bills / Journal vouchers engine
│   └── tally_payment_import.py   # Cheque payments & bank allocations engine
│
├── tests/                        # Automated unit and regression test suite
│   ├── __init__.py
│   ├── test_tally_sync.py        # Orchestrator test suite
│   ├── test_tally_bill_import.py # Bills test suite
│   └── test_tally_payment_import.py # Payments test suite
│
├── docs/                         # Technical documentation & architecture guides
│   ├── CA_CLIENT_AUDIT_REPORT.md <-- [EXECUTIVE & CA AUDIT REPORT WITH DIAGRAMS]
│   └── TALLY_INTEGRATION_MANUAL.md
│
├── .state/                       # Idempotent voucher tracking & cache (git-ignored)
│   ├── .tally_bill_import_state.json
│   └── .tally_payment_import_state.json
│
├── .gitignore                    # Excludes state files, cache, and temp XMLs
├── requirements.txt              # Project dependencies (openpyxl, pandas, numpy)
├── tally_sync.py                 # Root CLI entry point
└── README.md                     # Quickstart documentation
```

---

## 3. Excel Data Format & Specifications (How Your Sheets Must Look)

The system requires two workbooks in `data/input/`. Both workbooks can have multiple month tabs (e.g. `Jan-2026`, `Feb-2026`):

### A. `Bill_Entry.xlsx` (Purchase & Expense Bills)
Each purchase bill is entered as a **2-row double-entry pair**:

| Date | Particulars | Debit | Credit | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| `2026-01-07` | `Split AC 2.0 Ton` | `127600` | *empty* | **Line 1 (Dr):** Transaction date + Item/Expense name + Debit amount |
| *empty* | `To Akta Enterprises P Ltd` | *empty* | `127600` | **Line 2 (Cr):** Vendor ledger name (must start with `To `) + Credit amount |
| `2026-01-09` | `Window AC 1.5 Ton` | `238300` | *empty* | Line 1 of next bill (Debit) |
| *empty* | `To Hitachi Home & Life Solutions` | *empty* | `238300` | Line 2 of next bill (Credit) |
| *empty* | `Total` | `365900` | `365900` | Optional closing total row |

> [!TIP]
> **Bill Rules:**
> 1. Debit and Credit amounts for the pair **must match exactly**.
> 2. The vendor line must start with `To ` (e.g., `To Akta Enterprises P Ltd`).
> 3. Date format can be `YYYY-MM-DD`, `DD-MM-YYYY`, or Excel Date.

---

### B. `Cheque_Issue_with_Groups.xlsx` (Cheque Issue Register)
Each payment cheque is recorded in **one single row**:

| Date | Cheque date | Cheque No | Bank Name | Branch | Authorised person | Amount | Group |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `2026-01-10` | `2026-01-08` | `100006` | `TMB` | `Main` | `SelvaPrakash` | `127600` | `Direct Expenses` |
| `2026-01-13` | `2026-01-10` | `100007` | `ICICI Bank` | `City` | `SelvaPrakash` | `238300` | `Fixed Assets` |

> [!TIP]
> **Cheque Rules:**
> 1. **`Bank Name`**: Account name (e.g., `TMB`, `SBI`, `HDFC Bank`, `Axis Bank`, `ICICI Bank`).
> 2. **`Group`**: The Tally Prime parent group for the item:
>    * `Fixed Assets` ➔ Equipment & long-term assets.
>    * `Direct Expenses` ➔ Direct operating costs.
>    * `Indirect Expenses` ➔ Administrative overheads.
>    * `Bank Charges` ➔ Subgroup under Indirect Expenses.

---

## 4. Prerequisites & Setup

### 1. Install Dependencies
```powershell
python -m pip install -r requirements.txt
```

### 2. Tally Prime Configuration
1. Open company **`Demo`** in Tally Prime.
2. Enable XML Server on port **9000**:
   * **F1 (Help) > Settings > Connectivity > Client/Server configuration**
   * Set *TallyPrime acts as:* **Both** | *Port:* **9000**.
3. Set Company Period:
   * Press **Alt + K > Alter**, verify **Financial year beginning from:** `1-Apr-2025`.

---

---

## 5. Operational Commands

### 1-Click Recommended Run (All Sheets / Months):
```powershell
python tally_sync.py --company "Demo"
```

### Sync a Specific Month Tab Only:
```powershell
python tally_sync.py --company "Demo" --sheet "Jan-2026"
```
*(Processes only the specified worksheet tab, ignoring other months).*

### Dry Run (Preview & Validate without touching Tally):
```powershell
python tally_sync.py --dry-run
# Or dry-run a specific sheet:
python tally_sync.py --dry-run --sheet "Jan-2026"
```

### Wipe & Re-Import Fresh (1 Command):
```powershell
python tally_sync.py --company "Demo" --reimport
```

### Auto-Launch & Smart Owner Rule Options:
By default, `tally_sync.py` implements the **Smart Owner Rule**:
* If Tally Prime is closed: auto-launches `tally.exe`, waits for port 9000, performs sync, and closes it gracefully.
* If Tally Prime was already open: uses it and keeps it open when done.

You can override this behavior using the following flags:
* **Keep Tally Open after Auto-Launch:**
  ```powershell
  python tally_sync.py --company "Demo" --keep-open
  ```
  *(Launches Tally if closed, but does not shut it down afterwards).*

* **Disable Auto-Launch (Fail if Tally is not running):**
  ```powershell
  python tally_sync.py --company "Demo" --no-auto-launch
  ```

* **Specify Custom Tally Executable Path:**
  ```powershell
  python tally_sync.py --company "Demo" --tally-path "C:\Program Files\TallyPrime\tally.exe"
  ```

### Reset & Cleanup Options: Vouchers vs. Ledgers
In Tally Prime, **Vouchers** (Day Book transactions) and **Ledgers/Groups** (Chart of Accounts masters) are distinct entities:

* **Option A: Delete Only Vouchers (Keep Ledgers in Chart of Accounts):**
  ```powershell
  python tally_sync.py --company "Demo" --delete-vouchers
  ```
  *Clears all 100 Journal and Payment vouchers from Day Book and resets `.state/` files. Ledgers remain intact so you can enter future transactions under them.*

* **Option B: Delete Both Vouchers AND Custom Ledgers/Groups (Full Programmatic Wipe):**
  ```powershell
  python tally_sync.py --company "Demo" --delete-ledgers
  # Or alias:
  python tally_sync.py --company "Demo" --wipe-all
  ```
  *Clears all vouchers, programmatically removes all 65 custom ledgers and the custom `Bank Charges` subgroup from Tally via XML, and resets `.state/` files.*

---

## 6. Programmatic Master Deletion Architecture

Tally Prime allows deleting ledgers and groups via XML using `ACTION="Delete"`:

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
    </DATA>
  </BODY>
</ENVELOPE>
```

> [!IMPORTANT]
> **Tally Prime Master Deletion Rules:**
> 1. **Vouchers must be deleted first:** Tally strictly rejects deleting any ledger (`Cannot be deleted!`) if any voucher references it. The pipeline automatically wipes vouchers before deleting ledgers.
> 2. **Child ledgers must be deleted before Groups:** The custom `Bank Charges` subgroup is deleted only after all child ledgers under it have been removed.
> 3. **System ledgers are protected:** Built-in permanent accounts (`Cash` and `Profit & Loss A/c`) are never deleted.

---

## 7. How to Find & Verify All Data in Tally Prime (Screen-by-Screen)

After running the sync, here is exactly how to verify all entered data inside Tally Prime:

### Screen 1: Day Book (All 100 Transactions)
1. In Tally Prime, go to **Gateway of Tally > Day Book**.
2. Press **`Alt + F2`** (Change Period).
3. Set **From:** `01-01-2026` | **To:** `31-03-2026`.
4. **Expected:** Exactly **100 vouchers** (50 Journal + 50 Payment).
5. Press **`Alt + F1`** for detailed view showing individual debit and credit accounts.

---

### Screen 2: Balance Sheet (Vendor Liability = ₹0.00)
1. Go to **Gateway of Tally > Balance Sheet**.
2. Press **`Alt + F2`** and enter `31-03-2026`.
3. Press **`Alt + F1`** for Detailed View.
4. **Expected:**
   * **Current Liabilities ➔ Sundry Creditors:** Shows **₹0.00** (All bills are fully paid and settled by cheques).
   * **Fixed Assets:** Shows **₹9,52,400.00 Dr** (Equipment purchased).

---

### Screen 3: Profit & Loss Account (Expense Categorization)
1. Go to **Gateway of Tally > Profit & Loss A/c**.
2. Press **`Alt + F1`** for Detailed View.
3. **Expected:**
   * **Direct Expenses:** **₹9,71,800.00**
   * **Indirect Expenses:** **₹23,69,800.00** (includes items categorized under `Bank Charges`).

---

### Screen 4: Bank Book & Cheque Register
1. Go to **Gateway of Tally > Display More Reports > Account Books > Cash/Bank Book(s)**.
2. Select any bank (e.g., `TMB`, `SBI`, `HDFC Bank`, `Axis Bank`, `ICICI Bank`).
3. Press **Enter** to open the monthly ledger.
4. **Expected:** Every payment voucher displays its exact **Cheque Number**, **Cheque Date**, **Branch**, and **Authorised Person**!

---

### Screen 5: Instant Live Audit via Command Line
You can also verify everything directly from your terminal by running:
```powershell
python tally_sync.py --company "Demo"
```
The program queries Tally Prime's XML database and outputs the live financial audit table:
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

## 8. Running Automated Tests

Run the full regression test suite across all 26 test cases:
```powershell
python -m unittest discover
```
