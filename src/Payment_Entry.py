from pathlib import Path
import argparse
import numpy as np
import pandas as pd


def resolve_file(name: str) -> Path:
    candidates = [
        Path("data/input") / name,
        Path("data") / name,
        Path(name),
    ]
    for c in candidates:
        if c.exists():
            return c
    return Path(name)


def process_single_sheet_pairing(
    df_bill: pd.DataFrame,
    df_cheque: pd.DataFrame,
) -> pd.DataFrame:
    """Pair vendor debit rows with cheque bank credit rows for a single worksheet."""
    # Filter out empty or summary/total rows in cheque data
    df_cheque_clean = df_cheque.dropna(subset=["Cheque No"]).reset_index(drop=True)

    # Extract vendor names from Bill Entry (Credit lines)
    vendor_names = []
    for i in range(1, len(df_bill), 2):
        particular = df_bill.iloc[i]["Particulars"]
        if pd.isna(particular) or str(particular).strip().lower() == "total":
            continue
        vendor_clean = str(particular).strip()
        if vendor_clean.startswith("To "):
            vendor_clean = vendor_clean[3:].strip()
        vendor_names.append(vendor_clean)

    payment_rows = []
    for i, cheque in df_cheque_clean.iterrows():
        if i >= len(vendor_names):
            break
        vendor = vendor_names[i]
        pay_date = cheque["Date"]
        bank_name = cheque["Bank Name"]
        amount = cheque["Amount"]

        # Line 1: Debit Vendor Account
        payment_rows.append(
            {
                "Date": pay_date,
                "Particulars": vendor,
                "Debit": amount,
                "Credit": np.nan,
            }
        )

        # Line 2: Credit Bank Account
        payment_rows.append(
            {
                "Date": np.nan,
                "Particulars": bank_name,
                "Debit": np.nan,
                "Credit": amount,
            }
        )

    if not payment_rows:
        return pd.DataFrame(columns=["Date", "Particulars", "Debit", "Credit"])

    df_payment_entry = pd.DataFrame(payment_rows)
    total_debit = df_payment_entry["Debit"].dropna().sum() if "Debit" in df_payment_entry else 0
    total_credit = df_payment_entry["Credit"].dropna().sum() if "Credit" in df_payment_entry else 0
    total_row = pd.DataFrame(
        [
            {
                "Date": np.nan,
                "Particulars": "Total",
                "Debit": total_debit,
                "Credit": total_credit,
            }
        ]
    )
    clean_dfs = [df.dropna(how="all", axis=1) for df in [df_payment_entry, total_row] if not df.empty]
    return pd.concat(clean_dfs, ignore_index=True)


def generate_payment_entries(
    bill_path: Path | str | None = None,
    cheque_path: Path | str | None = None,
    output_path: Path | str | None = None,
    sheet_name: str | None = None,
) -> Path:
    bill_file = Path(bill_path) if bill_path else resolve_file("Bill_Entry.xlsx")
    if cheque_path:
        cheque_file = Path(cheque_path)
    else:
        cheque_file = resolve_file("Cheque_Issue_with_Groups.xlsx")
        if not cheque_file.exists():
            cheque_file = resolve_file("Cheque_Issue.xlsx")

    if output_path:
        out_file = Path(output_path)
    else:
        out_dir = Path("data/input") if Path("data/input").exists() else Path(".")
        out_file = out_dir / "Payment_Entry.xlsx"

    with pd.ExcelFile(bill_file) as bill_excel, pd.ExcelFile(cheque_file) as cheque_excel:
        if sheet_name:
            if sheet_name not in bill_excel.sheet_names:
                raise ValueError(f"Sheet '{sheet_name}' not found in {bill_file.name}. Available: {bill_excel.sheet_names}")
            matching_c = sheet_name if sheet_name in cheque_excel.sheet_names else cheque_excel.sheet_names[0]
            sheet_pairs = [(sheet_name, matching_c)]
        else:
            common = [s for s in bill_excel.sheet_names if s in cheque_excel.sheet_names]
            if common:
                sheet_pairs = [(s, s) for s in common]
            elif len(bill_excel.sheet_names) == 1 and len(cheque_excel.sheet_names) == 1:
                sheet_pairs = [(bill_excel.sheet_names[0], cheque_excel.sheet_names[0])]
            else:
                sheet_pairs = [
                    (bs, bs if bs in cheque_excel.sheet_names else cheque_excel.sheet_names[0])
                    for bs in bill_excel.sheet_names
                ]

        results: dict[str, pd.DataFrame] = {}
        for b_sheet, c_sheet in sheet_pairs:
            df_b = pd.read_excel(bill_excel, sheet_name=b_sheet)
            df_c = pd.read_excel(cheque_excel, sheet_name=c_sheet)
            df_final = process_single_sheet_pairing(df_b, df_c)
            out_sheet_name = "Payment entry" if len(sheet_pairs) == 1 and b_sheet.lower().startswith("bill") else b_sheet
            results[out_sheet_name] = df_final

    out_file.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(out_file, engine="openpyxl") as writer:
        for s_name, df in results.items():
            df.to_excel(writer, sheet_name=s_name, index=False)

    print(f"{out_file} created successfully! (Sheets: {', '.join(results.keys())})")
    return out_file


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Payment Entry workbook from Bills and Cheques")
    parser.add_argument("--bills-file", default=None, help="Path to bills workbook")
    parser.add_argument("--cheques-file", default=None, help="Path to cheques workbook")
    parser.add_argument("--output-file", default=None, help="Output Payment_Entry.xlsx path")
    parser.add_argument("--sheet", default=None, help="Specific month/worksheet tab to process")
    args = parser.parse_args()
    generate_payment_entries(args.bills_file, args.cheques_file, args.output_file, sheet_name=args.sheet)


if __name__ == "__main__":
    main()
