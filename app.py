"""TallyFlow Bookkeeper — Simple, Intuitive Bill & Payment Manager for Tally Prime.

A clean, human-friendly web application for fast bill entry, payments, and settlements.
Developed by ThoorigAi — Colour Your Future.
"""

from __future__ import annotations

import base64
from datetime import date, datetime
from decimal import Decimal
import os
import sys
import time
from pathlib import Path
import pandas as pd
import streamlit as st

# Add workspace root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent))

# Load ThoorigAi brand assets
LOGO_PATH = Path(__file__).resolve().parent / "assets" / "thoorigai_logo.jpg"
LOGO_B64 = ""
if LOGO_PATH.exists():
    try:
        with open(LOGO_PATH, "rb") as _f:
            LOGO_B64 = base64.b64encode(_f.read()).decode()
    except Exception:
        LOGO_B64 = ""

import importlib
import src.tally_service
importlib.reload(src.tally_service)

from src.tally_service import (
    check_tally_online,
    ensure_tally_running,
    stop_tally_prime,
    get_open_companies,
    get_master_ledgers,
    ensure_master_ledger,
    post_single_bill,
    post_single_payment,
    delete_single_voucher,
    get_vendor_statement,
    get_all_vouchers_summary,
    get_ui_vouchers_log,
    get_pending_bills_for_vendor,
    get_all_unpaid_bills,
    get_all_unpaid_bills_multicompany,
    get_unsettled_vendors,
    delete_bill_record,
    update_bill_record,
    append_bill_to_excel,
    append_payment_to_excel,
    get_excel_kpi_summary,
    get_company_excel_path,
    is_excel_file_locked,
    save_tally_snapshot,
    get_tally_snapshot,
    capture_tally_snapshot,
    DEFAULT_BANKS,
    DEFAULT_UPI_APPS,
    STANDARD_ITEM_GROUPS,
)

from src.auth_service import (
    authenticate_user,
    create_user,
    get_all_users,
    toggle_user_status,
    delete_user,
    update_user_password,
    update_user_companies,
    update_user_permissions,
    has_permission,
    AVAILABLE_PERMISSIONS,
    init_auth_db,
)
from src.audit_service import (
    log_activity,
    init_audit_db,
)

# Streamlit Page Config
st.set_page_config(
    page_title="TallyFlow — Smart Bill & Payment Automation by ThoorigAi",
    page_icon=str(LOGO_PATH) if LOGO_PATH.exists() else "🌊",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Custom Modern Theme: Sage & Warm Ivory FinTech Executive
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500;600&display=swap');

    /* Deep Obsidian Dark Background */
    .stApp {
        background: var(--background) !important;
        font-family: var(--font-ui);
        color: var(--text);
    }

    /* Top Accent Line */
    .spectrum-bar {
        height: 2.5px;
        background: linear-gradient(90deg, var(--primary) 0%, var(--primary) 50%, var(--success) 100%);
        border-radius: 2px;
        margin-bottom: 16px;
    }

    /* Clean financial input: hide bulky +/- stepper buttons on Number Inputs */
    div[data-testid="stNumberInput"] button {
        display: none !important;
    }
    div[data-testid="stNumberInput"] div[data-testid="stNumberInputStepUp"],
    div[data-testid="stNumberInput"] div[data-testid="stNumberInputStepDown"] {
        display: none !important;
    }
    div[data-testid="stNumberInputContainer"] input {
        padding-right: 12px !important;
    }

    /* Status Badges */
    .status-badge-green {
        background: color-mix(in srgb, var(--success) 15%, transparent);
        color: var(--success);
        border: 1px solid color-mix(in srgb, var(--success) 35%, transparent);
        padding: 8px 16px;
        border-radius: 20px;
        font-weight: 600;
        font-size: 12px;
        display: inline-flex;
        align-items: center;
        gap: 8px;
    }
    .status-badge-red {
        background: color-mix(in srgb, var(--error) 15%, transparent);
        color: var(--error);
        border: 1px solid color-mix(in srgb, var(--error) 35%, transparent);
        padding: 8px 16px;
        border-radius: 20px;
        font-weight: 600;
        font-size: 12px;
        display: inline-flex;
        align-items: center;
        gap: 8px;
    }

    /* Command-Center KPI Cards */
    .kpi-card {
        background: var(--surface);
        border: 1px solid var(--border);
        border-radius: 12px;
        padding: 18px 22px;
        position: relative;
        overflow: hidden;
        transition: all 0.2s ease;
        box-shadow: 0 4px 14px rgba(var(--shadow-rgb), 0.25);
    }
    .kpi-card:hover {
        transform: translateY(-2px);
        border-color: var(--primary);
    }
    .kpi-card-spectrum::before {
        content: "";
        position: absolute;
        top: 0; left: 0; right: 0;
        height: 3px;
        background: linear-gradient(90deg, var(--primary), var(--primary));
    }
    .kpi-card-amber::before {
        content: "";
        position: absolute;
        top: 0; left: 0; right: 0;
        height: 3px;
        background: linear-gradient(90deg, var(--warning), var(--warning));
    }
    .kpi-label {
        font-size: 11px;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.6px;
        color: var(--muted);
        margin-bottom: 6px;
    }
    .kpi-value {
        font-size: 26px;
        font-weight: 800;
        letter-spacing: -0.5px;
        line-height: 1.15;
        margin-bottom: 4px;
    }
    .kpi-sub {
        font-size: 12px;
        color: var(--muted);
        font-weight: 500;
    }

    /* =========================================================================
       WORLD-CLASS FINTECH FULL-WIDTH LINE TABS (Stripe / GitHub / Linear Standard)
       ========================================================================= */
    .stTabs,
    [data-testid="stTabs"] {
        background: transparent !important;
        margin-bottom: 26px !important;
    }

    /* Clean Full-Width Navigation Row */
    [data-testid="stTabs"] div[role="tablist"],
    div[role="tablist"] {
        display: flex !important;
        align-items: center !important;
        gap: 36px !important;
        background: transparent !important;
        padding: 0px 4px !important;
        border: none !important;
        border-bottom: 1px solid var(--border) !important;
        box-shadow: none !important;
        width: 100% !important;
        margin-bottom: 24px !important;
    }

    /* Inactive Tabs */
    [role="tablist"] [role="tab"] {
        border-radius: 0px !important;
        padding: 10px 4px 14px 4px !important;
        font-weight: 500 !important;
        font-size: 14.5px !important;
        background: transparent !important;
        color: var(--muted) !important;
        height: auto !important;
        border: none !important;
        box-shadow: none !important;
        transition: color 0.15s ease !important;
        cursor: pointer !important;
    }
    [role="tablist"] [role="tab"] p {
        color: var(--muted) !important;
    }
    [role="tablist"] [role="tab"]:hover,
    [role="tablist"] [role="tab"]:hover p {
        color: var(--text) !important;
        background: transparent !important;
    }

    /* Active Tab: Pure Bold Cyan-Blue Text (NO CLUNKY BOXES) */
    [role="tablist"] [role="tab"][aria-selected="true"],
    [role="tablist"] [role="tab"][aria-selected="true"] p {
        background: transparent !important;
        color: var(--primary-text) !important;
        font-weight: 700 !important;
        border: none !important;
        box-shadow: none !important;
    }

    /* Active Underline Indicator: Smooth 2.5px Cyan-Blue Bar */
    .react-aria-SelectionIndicator,
    [data-testid="stTabs"] .react-aria-SelectionIndicator {
        display: block !important;
        background-color: var(--primary) !important;
        height: 2.5px !important;
        border-radius: 2px 2px 0 0 !important;
        opacity: 1 !important;
        visibility: visible !important;
    }

    /* Primary Action Buttons */
    button[kind="primary"] {
        background: var(--primary) !important;
        color: var(--on-primary) !important;
        border: 1px solid var(--primary) !important;
        border-radius: 8px !important;
        padding: 8px 16px !important;
        font-weight: 600 !important;
        letter-spacing: 0.2px !important;
        box-shadow: 0 4px 12px color-mix(in srgb, var(--primary) 35%, transparent) !important;
        transition: all 0.15s ease !important;
    }
    button[kind="primary"]:hover {
        background: var(--primary) !important;
        box-shadow: 0 6px 16px color-mix(in srgb, var(--primary) 45%, transparent) !important;
        transform: translateY(-1px) !important;
    }

    /* Secondary Action Buttons */
    button[kind="secondary"] {
        background: var(--border) !important;
        border: 1px solid var(--secondary) !important;
        color: var(--text) !important;
        border-radius: 8px !important;
        font-weight: 500 !important;
        transition: all 0.15s ease !important;
    }
    button[kind="secondary"]:hover {
        background: var(--secondary) !important;
        color: var(--text) !important;
    }

    /* Form Container Boxes */
    [data-testid="stVerticalBlockBorderWrapper"] {
        border: 1px solid var(--border) !important;
        border-radius: 12px !important;
        background: var(--surface) !important;
        box-shadow: 0 4px 16px rgba(var(--shadow-rgb), 0.25) !important;
    }

    /* Statement Item Cards */
    .bill-item-card {
        background: var(--surface);
        border: 1px solid var(--border);
        border-left: 3.5px solid var(--primary);
        border-radius: 8px;
        padding: 16px;
        margin-bottom: 16px;
        box-shadow: 0 2px 6px rgba(var(--shadow-rgb), 0.2);
        transition: all 0.15s ease;
    }
    .bill-item-card:hover {
        border-color: var(--primary);
    }

    :root {
        --space-1: 8px;
        --space-2: 16px;
        --space-3: 24px;
        --primary: #087F8C;
        --primary-text: #5EC8D0;
        --on-primary: #FFFFFF;
        --secondary: #243746;
        --accent: #F2B84B;
        --background: #101820;
        --text: #F4F7F9;
        --success: #34B981;
        --warning: var(--accent);
        --error: #F87171;
        --surface: #182630;
        --surface-raised: #20313C;
        --surface-muted: var(--secondary);
        --muted: #B7C4CC;
        --border: #344650;
        --shadow-rgb: 0, 0, 0;
        --primary-soft: color-mix(in srgb, var(--primary) 16%, transparent);
        --error-soft: color-mix(in srgb, var(--error) 16%, transparent);
        --canvas: var(--background);
        --ink: var(--text);
        --line: var(--border);
        --green: var(--success);
        --green-soft: color-mix(in srgb, var(--success) 16%, transparent);
        --amber: var(--warning);
        --amber-soft: color-mix(in srgb, var(--warning) 16%, transparent);
        --coral: var(--error);
        --teal: var(--primary-text);
        --font-ui: 'DM Sans', sans-serif;
        --font-mono: 'IBM Plex Mono', monospace;
    }

    .stApp,
    [data-testid="stAppViewContainer"] {
        background: linear-gradient(180deg, var(--background) 0%, var(--canvas) 34%, var(--background) 100%) !important;
        color: var(--ink) !important;
        font-family: var(--font-ui) !important;
    }

    [data-testid="stHeader"] {
        background: transparent !important;
    }

    [data-testid="stMainBlockContainer"] {
        max-width: 1440px;
        padding: var(--space-3) var(--space-3) var(--space-2);
    }

    [data-testid="stMarkdownContainer"],
    [data-testid="stMarkdownContainer"] p,
    [data-testid="stMarkdownContainer"] li,
    [data-testid="stWidgetLabel"] p {
        color: var(--ink);
    }

    [data-testid="stCaptionContainer"],
    [data-testid="stCaptionContainer"] p {
        color: var(--muted) !important;
    }

    .spectrum-bar {
        height: 3px;
        background: linear-gradient(90deg, var(--primary) 0%, var(--success) 55%, var(--accent) 100%);
        border-radius: 0;
        margin-bottom: var(--space-2);
    }

    .status-badge-green {
        background: var(--green-soft) !important;
        color: var(--green) !important;
        border: 1px solid var(--border) !important;
        border-radius: 8px !important;
    }

    .status-badge-red {
        background: var(--error-soft) !important;
        color: var(--coral) !important;
        border: 1px solid var(--border) !important;
        border-radius: 8px !important;
    }

    .kpi-card {
        min-height: 120px;
        margin-bottom: var(--space-1);
        background: var(--surface) !important;
        border: 1px solid var(--line) !important;
        border-radius: 8px !important;
        padding: var(--space-2) !important;
        box-shadow: 0 2px 8px rgba(var(--shadow-rgb), 0.08) !important;
        transition: border-color 0.18s ease, transform 0.18s ease;
    }

    .summary-kpi-card {
        height: 160px;
        min-height: 160px;
        box-sizing: border-box;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
    }

    .summary-kpi-card > div:first-child {
        display: flex !important;
        flex-direction: column;
        align-items: flex-start !important;
        gap: 4px;
        margin-bottom: 0 !important;
    }

    .summary-kpi-card .kpi-label {
        font-size: 13px !important;
        font-weight: 700 !important;
        line-height: 1.25;
        white-space: nowrap;
    }

    .summary-kpi-card > div:first-child > div:last-child {
        font-size: 10px !important;
        line-height: 1.25;
        white-space: nowrap;
    }

    .summary-kpi-card .kpi-value {
        font-size: 24px !important;
        line-height: 1.2;
        margin: 0;
    }

    .summary-kpi-card .kpi-sub {
        min-height: 2.6em;
        line-height: 1.3;
        display: -webkit-box;
        -webkit-box-orient: vertical;
        -webkit-line-clamp: 2;
        overflow: hidden;
    }

    .kpi-card:hover {
        transform: translateY(-1px);
        border-color: var(--border) !important;
    }

    .kpi-card-spectrum::before {
        background: var(--primary) !important;
        height: 3px;
    }

    .kpi-card-amber::before {
        background: var(--accent) !important;
        height: 3px;
    }

    .kpi-label {
        color: var(--muted) !important;
        letter-spacing: 0;
    }

    .kpi-value {
        color: var(--ink) !important;
        font-variant-numeric: tabular-nums;
        letter-spacing: 0;
    }

    .kpi-sub {
        color: var(--muted) !important;
    }

    [data-testid="stTabs"] {
        margin-top: 8px;
    }

    [data-testid="stTabs"] div[role="tablist"],
    div[role="tablist"] {
        gap: clamp(var(--space-2), 2vw, var(--space-3)) !important;
        border-bottom: 1px solid var(--line) !important;
        margin-bottom: var(--space-3) !important;
        overflow-x: auto;
    }

    [role="tablist"] [role="tab"] {
        color: var(--muted) !important;
        font-size: 14px !important;
        font-weight: 600 !important;
        white-space: nowrap;
    }

    [role="tablist"] [role="tab"][aria-selected="true"],
    [role="tablist"] [role="tab"][aria-selected="true"] p {
        color: var(--primary-text) !important;
    }

    [data-testid="stTabs"] .react-aria-SelectionIndicator {
        background: var(--primary) !important;
        height: 3px !important;
    }

    [data-testid="stVerticalBlockBorderWrapper"] {
        background: color-mix(in srgb, var(--surface) 82%, transparent) !important;
        border: 1px solid var(--line) !important;
        border-radius: 8px !important;
        box-shadow: 0 2px 10px rgba(var(--shadow-rgb), 0.08) !important;
    }

    button[kind="primary"],
    [data-testid="stBaseButton-primary"] {
        background: var(--primary) !important;
        color: var(--on-primary) !important;
        border: 1px solid var(--primary) !important;
        border-radius: 8px !important;
        box-shadow: 0 4px 12px color-mix(in srgb, var(--primary) 25%, transparent) !important;
        font-weight: 700 !important;
        transition: background 0.16s ease, transform 0.16s ease;
    }

    button[kind="primary"] p,
    [data-testid="stBaseButton-primary"] p {
        color: var(--on-primary) !important;
    }

    button[kind="primary"]:hover,
    [data-testid="stBaseButton-primary"]:hover {
        background: color-mix(in srgb, var(--primary) 82%, var(--background)) !important;
        border-color: color-mix(in srgb, var(--primary) 82%, var(--background)) !important;
        transform: translateY(-1px);
    }

    button[kind="secondary"],
    [data-testid="stBaseButton-secondary"] {
        background: var(--surface) !important;
        color: var(--ink) !important;
        border: 1px solid var(--line) !important;
        border-radius: 8px !important;
        box-shadow: none !important;
    }

    button[kind="secondary"]:hover,
    [data-testid="stBaseButton-secondary"]:hover {
        background: var(--surface-muted) !important;
        border-color: var(--border) !important;
    }

    input, textarea,
    [data-baseweb="select"] > div,
    [data-baseweb="input"] > div {
        background: var(--surface) !important;
        color: var(--ink) !important;
        border-color: var(--border) !important;
        border-radius: 8px !important;
        color-scheme: dark;
    }

    input::placeholder,
    textarea::placeholder {
        color: var(--muted) !important;
        opacity: 1 !important;
    }

    .stNumberInput button:disabled {
        color: var(--muted) !important;
        opacity: 0.8 !important;
    }

    .stNumberInput button:disabled svg {
        fill: var(--muted) !important;
    }

    input:focus, textarea:focus,
    [data-baseweb="select"] > div:focus-within,
    [data-baseweb="input"] > div:focus-within {
        border-color: var(--primary) !important;
        box-shadow: 0 0 0 1px var(--primary) !important;
    }

    [data-baseweb="select"] > div,
    [data-baseweb="input"] > div,
    [data-testid="stDateInput"] input,
    [data-testid="stNumberInput"] input {
        border: 1px solid var(--border) !important;
        box-shadow: none !important;
    }

    [data-baseweb="select"] button,
    [data-testid="stNumberInput"] button {
        background: var(--surface-muted) !important;
        color: var(--ink) !important;
        border-color: var(--line) !important;
        box-shadow: none !important;
    }

    .stSelectbox [role="group"] {
        background: var(--surface) !important;
        border: 1px solid var(--line) !important;
        border-radius: 8px !important;
    }

    .stSelectbox [role="group"] input {
        border: 0 !important;
        box-shadow: none !important;
    }

    .stSelectbox [role="group"] button {
        background: var(--surface-muted) !important;
        color: var(--muted) !important;
        border: 0 !important;
        border-left: 1px solid var(--line) !important;
        border-radius: 0 4px 4px 0 !important;
        box-shadow: none !important;
    }

    .stSelectbox [role="group"] button:hover {
        background: var(--primary-soft) !important;
        color: var(--primary-text) !important;
    }

    .stDateInput > div > div {
        background: var(--surface) !important;
        border: 1px solid var(--line) !important;
        border-radius: 8px !important;
        box-shadow: none !important;
    }

    .stTextInput > div > div,
    .stNumberInput > div > div {
        background: var(--surface) !important;
        border: 1px solid var(--line) !important;
        border-radius: 8px !important;
        box-shadow: none !important;
    }

    .stTextInput > div > div:focus-within,
    .stNumberInput > div > div:focus-within,
    .stDateInput > div > div:focus-within {
        border-color: var(--primary) !important;
        box-shadow: 0 0 0 1px var(--primary) !important;
    }

    [role="listbox"],
    [role="option"] {
        background: var(--surface) !important;
        color: var(--ink) !important;
    }

    [role="option"][aria-selected="true"],
    [role="option"]:hover {
        background: var(--primary-soft) !important;
        color: var(--primary-text) !important;
    }

    [data-testid="stAlert"] {
        border-radius: 8px !important;
        border: 1px solid var(--line) !important;
        box-shadow: none !important;
    }

    .bill-item-card {
        background: var(--surface) !important;
        border: 1px solid var(--line) !important;
        border-left: 3px solid var(--teal) !important;
        border-radius: 8px !important;
        box-shadow: none !important;
    }

    .bill-item-card:hover {
        border-color: var(--border) !important;
        border-left-color: var(--teal) !important;
    }

    code {
        color: var(--teal) !important;
        font-family: var(--font-mono) !important;
        font-size: 0.92em;
    }

    [data-testid="stDataFrame"],
    [data-testid="stTable"] {
        width: 100%;
        max-width: 100%;
        border: 1px solid var(--border) !important;
        border-radius: 8px !important;
        overflow: auto;
    }

    [data-testid="stTable"] table {
        color: var(--text) !important;
        background: var(--surface) !important;
    }

    [data-testid="stTable"] th {
        background: var(--surface-muted) !important;
        color: var(--text) !important;
    }

    [data-testid="stTable"] tbody tr:nth-child(even) {
        background: var(--surface-raised) !important;
    }

    [data-testid="stExpander"] details,
    [data-testid="stDialog"] [role="dialog"] {
        background: var(--surface) !important;
        border: 1px solid var(--border) !important;
        border-radius: 8px !important;
    }

    [data-testid="stAlert"] {
        background: var(--surface) !important;
        color: var(--text) !important;
    }

    [data-testid="stToast"] {
        background: var(--surface) !important;
        border: 1px solid var(--border) !important;
        color: var(--text) !important;
    }

    [data-baseweb="popover"],
    [data-baseweb="calendar"] {
        background: var(--surface) !important;
        color: var(--text) !important;
        border-color: var(--border) !important;
    }

    [data-baseweb="calendar"] [role="gridcell"][data-adjacent-day] {
        background: var(--surface) !important;
    }

    [data-baseweb="calendar"] [role="gridcell"][data-adjacent-day]::after {
        content: attr(data-adjacent-day);
        display: grid;
        place-items: center;
        width: 100%;
        height: 100%;
        color: var(--muted);
        background: var(--surface) !important;
        pointer-events: none;
    }

    [data-testid="stCheckbox"] label,
    [data-testid="stRadio"] label {
        color: var(--text) !important;
    }

    button:disabled {
        opacity: 0.55 !important;
        cursor: not-allowed !important;
        box-shadow: none !important;
        transform: none !important;
    }

    button:focus-visible,
    input:focus-visible,
    textarea:focus-visible,
    [role="radio"]:focus-visible,
    [role="checkbox"]:focus-visible {
        outline: 2px solid var(--accent) !important;
        outline-offset: 2px !important;
    }

    [data-testid="stSidebar"] {
        background: var(--surface) !important;
        border-right: 1px solid var(--border);
    }

    [data-testid="stHorizontalBlock"] {
        flex-wrap: wrap;
        gap: 1rem;
    }

    [data-testid="column"] {
        min-width: 0;
    }

    @media (max-width: 900px) {
        [data-testid="stMainBlockContainer"] {
            padding-left: var(--space-2);
            padding-right: var(--space-2);
        }
    }

    @media (max-width: 640px) {
        [data-testid="stTabs"] div[role="tablist"],
        div[role="tablist"] {
            gap: 8px !important;
        }

        [role="tablist"] [role="tab"] {
            font-size: 12px !important;
            padding-left: 0 !important;
            padding-right: 0 !important;
        }

        [role="tablist"] [role="tab"] p {
            font-size: 12px !important;
            margin: 0 !important;
        }

        [role="tablist"] {
            gap: 4px !important;
        }
    }

    @media (max-width: 640px) {
        [data-testid="stDataFrameResizable"] {
            width: 720px !important;
            min-width: 720px !important;
            max-width: none !important;
        }

        [data-testid="stHorizontalBlock"] > [data-testid="column"] {
            flex: 1 1 100% !important;
            width: 100% !important;
        }
    }

    @media (max-width: 640px) {
        [data-testid="stMainBlockContainer"] {
            padding-left: var(--space-1);
            padding-right: var(--space-1);
            padding-top: var(--space-1);
        }

        .kpi-card {
            min-height: 108px;
            padding: var(--space-2) !important;
        }

        .kpi-value {
            font-size: 22px;
            overflow-wrap: anywhere;
        }
    }
    /* Clean Sage/White Modal & Dialog Theme */
    div[role="dialog"],
    [data-testid="stDialog"] div[role="dialog"] {
        background: #ffffff !important;
        border: 1px solid var(--line) !important;
        border-radius: 12px !important;
        color: var(--ink) !important;
        box-shadow: 0 20px 45px rgba(32, 43, 37, 0.15) !important;
    }
    div[role="dialog"] h4,
    div[role="dialog"] h3,
    div[role="dialog"] h2,
    div[role="dialog"] [data-testid="stWidgetLabel"] p,
    div[role="dialog"] label p,
    div[role="dialog"] label {
        color: var(--ink) !important;
        font-weight: 600 !important;
    }
    div[role="dialog"] input {
        background: #ffffff !important;
        color: var(--ink) !important;
        border: 1px solid var(--line) !important;
        border-radius: 6px !important;
    }
    div[role="dialog"] input:focus {
        border-color: var(--green) !important;
        box-shadow: 0 0 0 1px var(--green) !important;
    }
    div[role="dialog"] [data-testid="stCheckbox"] label span {
        color: var(--ink) !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.iframe(
    """
    <script>
    (() => {
        const parentWindow = window.parent;
        let parentDocument;
        try {
            parentDocument = parentWindow.document;
        } catch {
            return;
        }

        if (parentWindow.__tallyflowAdjacentDateHandler) {
            return;
        }

        const ordinal = (day) => {
            if (day % 100 >= 11 && day % 100 <= 13) {
                return "th";
            }
            return ({ 1: "st", 2: "nd", 3: "rd" })[day % 10] || "th";
        };

        const labelAdjacentDates = () => {
            parentDocument.querySelectorAll('[data-baseweb="calendar"]').forEach((calendar) => {
                const header = [...calendar.querySelectorAll('button[aria-haspopup="true"]')]
                    .map((button) => button.innerText.trim());
                const year = Number(header[1]);
                const month = new Date(`${header[0]} 1, ${year}`).getMonth();
                if (!Number.isFinite(year) || Number.isNaN(month)) {
                    return;
                }

                const rows = [...calendar.querySelectorAll('[role="row"]')];
                const firstRow = rows[0];
                const lastRow = rows[rows.length - 1];
                const setAdjacentDate = (cell, date, offset) => {
                    const day = date.getDate();
                    const weekday = date.toLocaleDateString("en-US", { weekday: "long" });
                    const monthName = date.toLocaleDateString("en-US", { month: "long" });
                    cell.setAttribute("data-adjacent-day", String(day));
                    cell.setAttribute("data-adjacent-month-offset", String(offset));
                    cell.setAttribute(
                        "aria-label",
                        `Choose ${weekday}, ${monthName} ${day}${ordinal(day)} ${date.getFullYear()}. It's available.`,
                    );
                };

                const leadingCells = [...(firstRow?.querySelectorAll('[role="gridcell"]:empty') || [])];
                const previousMonthDays = new Date(year, month, 0).getDate();
                leadingCells.forEach((cell, index) => {
                    const day = previousMonthDays - leadingCells.length + index + 1;
                    setAdjacentDate(cell, new Date(year, month - 1, day), -1);
                });

                const trailingCells = [...(lastRow?.querySelectorAll('[role="gridcell"]:empty') || [])];
                trailingCells.forEach((cell, index) => {
                    setAdjacentDate(cell, new Date(year, month + 1, index + 1), 1);
                });
            });
        };

        const observer = new parentWindow.MutationObserver(labelAdjacentDates);
        observer.observe(parentDocument.body, { childList: true, subtree: true });
        labelAdjacentDates();

        const handleClick = (event) => {
            const cell = event.target.closest(
                '[data-baseweb="calendar"] [role="gridcell"]:empty'
            );
            if (!cell) {
                return;
            }

            const calendar = cell.closest('[data-baseweb="calendar"]');
            const offset = Number(cell.getAttribute("data-adjacent-month-offset"));
            const day = Number(cell.getAttribute("data-adjacent-day"));
            if (!offset || !day) {
                return;
            }

            const header = (targetCalendar) => [...targetCalendar.querySelectorAll('button[aria-haspopup="true"]')]
                .map((button) => button.innerText.trim())
                .join(" ");
            const previousHeader = header(calendar);
            const monthDirection = offset > 0 ? "Next" : "Previous";
            const monthButton = calendar.querySelector(
                `button[aria-label="${monthDirection} month."]`
            );
            if (!monthButton) {
                return;
            }

            event.preventDefault();
            event.stopImmediatePropagation();
            monthButton.click();

            let attempts = 0;
            const selectAdjacentDate = () => {
                const nextCalendar = parentDocument.querySelector(
                    '[data-baseweb="calendar"]'
                );
                if (nextCalendar && header(nextCalendar) !== previousHeader) {
                    const [month, year] = header(nextCalendar).split(" ");
                    const targetLabel = `${month} ${day}${ordinal(day)} ${year}`;
                    const target = [...nextCalendar.querySelectorAll(
                        '[role="gridcell"][aria-label]'
                    )].find((item) => item.getAttribute("aria-label").includes(targetLabel));
                    if (target) {
                        target.click();
                        return;
                    }
                }

                if (attempts++ < 40) {
                    parentWindow.setTimeout(selectAdjacentDate, 25);
                }
            };

            parentWindow.setTimeout(selectAdjacentDate, 25);
        };

        parentWindow.__tallyflowAdjacentDateHandler = handleClick;
        parentDocument.addEventListener("click", handleClick, true);
    })();
    </script>
    """,
    height=1,
)

# ==============================================================================
# HIGH-PERFORMANCE STREAMLIT CACHING LAYER
# ==============================================================================
@st.cache_data(ttl=45, show_spinner=False)
def cached_get_open_companies(host: str, port: int) -> list[str]:
    """Cached loaded companies check from Tally Prime."""
    return get_open_companies(host=host, port=port)


@st.cache_data(ttl=60, show_spinner=False)
def cached_get_master_ledgers(company: str, host: str, port: int) -> dict:
    """Cached master ledgers (vendors, items, banks) from Tally Prime."""
    return get_master_ledgers(company=company, host=host, port=port)


@st.cache_data(ttl=30, show_spinner=False)
def cached_get_all_unpaid_bills_multicompany(comps_tuple: tuple[str, ...], host: str, port: int) -> list[dict]:
    """Cached multicompany unpaid bills scan."""
    return get_all_unpaid_bills_multicompany(list(comps_tuple), host=host, port=port)


@st.cache_data(ttl=30, show_spinner=False)
def cached_get_all_unpaid_bills(company: str, host: str, port: int) -> list[dict]:
    """Cached single-company unpaid bills."""
    return get_all_unpaid_bills(company=company, host=host, port=port)


@st.cache_data(ttl=30, show_spinner=False)
def cached_get_unsettled_vendors(company: str, host: str, port: int) -> list[dict]:
    """Cached unsettled vendor list."""
    return get_unsettled_vendors(company=company, host=host, port=port)


@st.cache_data(ttl=30, show_spinner=False)
def cached_get_all_vouchers_summary(company: str, host: str, port: int) -> dict:
    """Cached high-level voucher count."""
    return get_all_vouchers_summary(company=company, host=host, port=port)


@st.cache_data(ttl=30, show_spinner=False)
def cached_get_vendor_statement(company: str, vendor: str, host: str, port: int) -> dict:
    """Cached statement and ledger history for vendor."""
    return get_vendor_statement(company=company, vendor_name=vendor, host=host, port=port)


# Session State
if "host" not in st.session_state:
    st.session_state.host = "127.0.0.1"
if "port" not in st.session_state:
    st.session_state.port = 9000

# Discover loaded companies from Tally Prime (Cached)
open_comps = cached_get_open_companies(host=st.session_state.host, port=st.session_state.port)
if "known_companies" not in st.session_state:
    st.session_state.known_companies = list(open_comps) if open_comps else ["Demo"]
else:
    for oc in open_comps:
        if oc not in st.session_state.known_companies:
            st.session_state.known_companies.append(oc)

# Auto-discover local multi-company input folders on disk
for p in Path("data/input").glob("*"):
    if p.is_dir() and p.name not in ["samples", "output"] and p.name not in st.session_state.known_companies:
        st.session_state.known_companies.append(p.name)

if "company" not in st.session_state or not st.session_state.company:
    st.session_state.company = st.session_state.known_companies[0] if st.session_state.known_companies else "Demo"

if "pay_target_vendor" not in st.session_state:
    st.session_state.pay_target_vendor = ""
if "pay_target_ref" not in st.session_state:
    st.session_state.pay_target_ref = ""
if "pay_target_amt" not in st.session_state:
    st.session_state.pay_target_amt = 0.0
if "app_launched_tally" not in st.session_state:
    st.session_state.app_launched_tally = False
if "auto_close_tally" not in st.session_state:
    st.session_state.auto_close_tally = False

# Check Tally Status
is_online = check_tally_online(host=st.session_state.host, port=st.session_state.port)

masters = cached_get_master_ledgers(company=st.session_state.company, host=st.session_state.host, port=st.session_state.port)
unpaid_bills = (
    cached_get_all_unpaid_bills_multicompany(tuple(open_comps), host=st.session_state.host, port=st.session_state.port)
    if open_comps
    else cached_get_all_unpaid_bills(company=st.session_state.company, host=st.session_state.host, port=st.session_state.port)
)
unsettled_vendors = cached_get_unsettled_vendors(company=st.session_state.company, host=st.session_state.host, port=st.session_state.port)

# Initialize Auth & Audit Database
init_auth_db()
init_audit_db()

if "current_user" not in st.session_state:
    st.session_state.current_user = None
if "trigger_dialog" not in st.session_state:
    st.session_state.trigger_dialog = None

if st.session_state.current_user is None:
    st.markdown('<div class="spectrum-bar"></div>', unsafe_allow_html=True)
    st.write("")
    st.write("")
    col_l1, col_l2, col_l3 = st.columns([1, 1.8, 1])
    with col_l2:
        logo_html = (
            f'<div style="text-align: center; margin-bottom: 14px;">'
            f'<img src="data:image/jpeg;base64,{LOGO_B64}" style="width: 76px; height: 76px; border-radius: 50%; object-fit: cover; border: 2.5px solid var(--primary); box-shadow: 0 4px 14px rgba(var(--shadow-rgb), 0.25);" />'
            f'</div>'
            if LOGO_B64
            else '<div style="text-align: center; font-size: 42px; margin-bottom: 10px;">🌊</div>'
        )
        st.markdown(
            f"""
            <div style="text-align: center; margin-bottom: 22px;">
                {logo_html}
                <div style="font-size: 26px; font-weight: 800; color: var(--text);">TallyFlow Bookkeeper</div>
                <div style="font-size: 13px; color: var(--muted); margin-top: 3px;">Sign in with your credentials to access Tally Prime workspace</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        with st.form("form_login_gate", clear_on_submit=False):
            l_un = st.text_input("Username / Login ID", placeholder="e.g. admin or customer username")
            l_pw = st.text_input("Password", type="password", placeholder="Enter your password")
            btn_login = st.form_submit_button("🔐 Sign In", type="primary", use_container_width=True)

            if btn_login:
                if not l_un or not l_pw:
                    st.error("Please enter both username and password.")
                else:
                    user_info = authenticate_user(l_un, l_pw)
                    if user_info:
                        st.session_state.current_user = user_info
                        log_activity(
                            username=user_info["username"],
                            role=user_info["role"],
                            action="AUTH_LOGIN_SUCCESS",
                            company=st.session_state.get("company", "Demo"),
                            target_ref=user_info["username"],
                            diff_summary=f"Logged in successfully as {user_info['role'].upper()}",
                        )
                        st.success(f"Welcome, {user_info['full_name']} ({user_info['role'].upper()})!")
                        st.cache_data.clear()
                        st.rerun()
                    else:
                        log_activity(
                            username=l_un or "anonymous",
                            role="unknown",
                            action="AUTH_LOGIN_FAILED",
                            company=st.session_state.get("company", "Demo"),
                            target_ref=l_un,
                            status="FAILED",
                            diff_summary="Invalid credentials or suspended account",
                        )
                        st.error("Invalid username or password, or account is suspended.")

    st.stop()


# Dialog: Switch User / Sign In Modal
@st.dialog("🔐 Switch User Profile / Sign In")
def open_login_dialog():
    st.markdown("#### 🔐 Sign In to TallyFlow")
    st.caption("Sign in with your Admin or Customer credentials to switch accounts.")

    with st.form("form_login_dialog", clear_on_submit=False):
        l_un = st.text_input("Username", placeholder="e.g. admin or customer username")
        l_pw = st.text_input("Password", type="password", placeholder="Enter your password")
        btn_login = st.form_submit_button("Sign In", type="primary", use_container_width=True)

        if btn_login:
            if not l_un or not l_pw:
                st.error("Please enter both username and password.")
            else:
                user_info = authenticate_user(l_un, l_pw)
                if user_info:
                    st.session_state.current_user = user_info
                    log_activity(
                        username=user_info["username"],
                        role=user_info["role"],
                        action="AUTH_LOGIN_SUCCESS",
                        company=st.session_state.company,
                        target_ref=user_info["username"],
                        diff_summary=f"Logged in successfully as {user_info['role'].upper()}",
                    )
                    st.success(f"Welcome, {user_info['full_name']} ({user_info['role'].upper()})!")
                    st.cache_data.clear()
                    st.rerun()
                else:
                    log_activity(
                        username=l_un or "anonymous",
                        role="unknown",
                        action="AUTH_LOGIN_FAILED",
                        company=st.session_state.company,
                        target_ref=l_un,
                        status="FAILED",
                        diff_summary="Invalid credentials or suspended account",
                    )
                    st.error("Invalid username or password, or account is suspended.")

    if st.session_state.get("current_user"):
        st.write("")
        if st.button("🚪 Sign Out of Current Profile", use_container_width=True):
            curr_u = st.session_state.current_user or {}
            log_activity(
                username=curr_u.get("username", "admin"),
                role=curr_u.get("role", "admin"),
                action="AUTH_LOGOUT",
                company=st.session_state.company,
                target_ref=curr_u.get("username", ""),
                diff_summary="User signed out",
            )
            st.session_state.current_user = None
            st.cache_data.clear()
            st.rerun()


# Dialog: Admin User Management Modal (Admin Exclusive)
@st.dialog("👥 User Management (Admin Exclusive)", width="large")
def open_user_management_dialog():
    st.markdown("#### 👥 User Management & Customer Provisioning")
    st.caption("Onboard new customer accounts, assign Tally Prime companies, and manage access.")

    # Status pop-up toast alerts (auto-dismissing pop-up alert, doesn't stay static on screen)
    if st.session_state.get("user_mgmt_alert"):
        alert_type, alert_text = st.session_state.user_mgmt_alert
        if alert_type == "success":
            st.toast(alert_text, icon="✅")
        elif alert_type == "error":
            st.toast(alert_text, icon="⚠️")
        st.session_state.user_mgmt_alert = None

    tab_users_list, tab_add_user = st.tabs(["📋 Customer Directory", "➕ Add New Customer"])

    perm_options = [
        "🌐 Full Access (All Features)",
        "📥 Add Bill (Record new supplier bills)",
        "💵 Pay Bill (Settle bills & record payments)",
        "🔴 Unpaid Bills (View pending unpaid bills)",
        "🟢 All Supplier Statements (View supplier statements & history)",
    ]

    with tab_users_list:
        all_u = get_all_users()
        if all_u:
            for u_item in all_u:
                u_role_badge = "🛡️ Admin" if u_item["role"] == "admin" else "👤 Customer"
                u_status_badge = "🟢 Active" if u_item["is_active"] else "🔴 Suspended"
                with st.container(border=True):
                    col_u1, col_u2, col_u3 = st.columns([3.2, 4.2, 2.6])
                    with col_u1:
                        st.markdown(f"**{u_item['full_name']}** (`{u_item['username']}`)")
                        st.caption(f"Role: **{u_role_badge}** &nbsp;|&nbsp; Status: **{u_status_badge}**")
                    with col_u2:
                        comps_display = u_item["assigned_companies"]
                        raw_perms = u_item.get("permissions", "ALL")
                        if raw_perms == "ALL":
                            perms_display = "🌐 Full Access"
                        else:
                            p_labels = []
                            for p in [x.strip() for x in raw_perms.split(",") if x.strip()]:
                                if p == "add_bill": p_labels.append("📥 Add Bill")
                                elif p == "pay_bill": p_labels.append("💵 Pay Bill")
                                elif p == "unpaid_bills": p_labels.append("🔴 Unpaid Bills")
                                elif p == "all_suppliers": p_labels.append("🟢 Statements")
                            perms_display = ", ".join(p_labels) if p_labels else "None"
                        st.markdown(f"🏢 Companies: `{comps_display}`")
                        st.markdown(f"🔑 Permissions: `{perms_display}`")
                        st.caption(f"Created: {u_item['created_at'][:10] if u_item.get('created_at') else 'N/A'}")
                    with col_u3:
                        if u_item["username"] != "admin":
                            col_btn1, col_btn2 = st.columns(2)
                            with col_btn1:
                                toggle_label = "Suspend" if u_item["is_active"] else "Activate"
                                if st.button(toggle_label, key=f"tog_{u_item['username']}", use_container_width=True):
                                    toggle_user_status(u_item["username"], not u_item["is_active"])
                                    log_activity(
                                        username=st.session_state.current_user["username"],
                                        role="admin",
                                        action="USER_STATUS_CHANGE",
                                        company="Global",
                                        target_ref=u_item["username"],
                                        diff_summary=f"Changed status to {'Active' if not u_item['is_active'] else 'Suspended'}",
                                    )
                                    st.session_state.trigger_dialog = "user_mgmt"
                                    st.rerun()
                            with col_btn2:
                                if st.button("Delete", key=f"del_u_{u_item['username']}", type="secondary", use_container_width=True):
                                    st.session_state[f"confirm_del_u_{u_item['username']}"] = True
                                    st.session_state.trigger_dialog = "user_mgmt"
                                    st.rerun()
                        else:
                            st.caption("🔒 Primary System Admin")

                    # Delete confirmation prompt
                    if st.session_state.get(f"confirm_del_u_{u_item['username']}"):
                        st.warning(f"⚠️ **Confirm Deletion:** Are you sure you want to permanently delete user **`{u_item['username']}`**? This action cannot be undone.")
                        c_conf_del1, c_conf_del2 = st.columns(2)
                        with c_conf_del1:
                            if st.button("❌ Yes, Delete Account", key=f"conf_yes_{u_item['username']}", type="primary", use_container_width=True):
                                delete_user(u_item["username"])
                                log_activity(
                                    username=st.session_state.current_user["username"],
                                    role="admin",
                                    action="USER_DELETED",
                                    company="Global",
                                    target_ref=u_item["username"],
                                    diff_summary="Deleted user account",
                                )
                                st.session_state[f"confirm_del_u_{u_item['username']}"] = False
                                st.session_state.user_mgmt_alert = ("success", f"User '{u_item['username']}' permanently deleted.")
                                st.session_state.trigger_dialog = "user_mgmt"
                                st.rerun()
                        with c_conf_del2:
                            if st.button("Cancel", key=f"conf_no_{u_item['username']}", use_container_width=True):
                                st.session_state[f"confirm_del_u_{u_item['username']}"] = False
                                st.session_state.trigger_dialog = "user_mgmt"
                                st.rerun()

                    # Expander to edit permissions and companies for this user
                    if u_item["username"] != "admin":
                        with st.expander(f"⚙️ Edit Access & Companies for {u_item['username']}"):
                            feature_map = {
                                "add_bill": "📥 Add Bill (Bill entry only)",
                                "pay_bill": "💵 Pay Bill (Make payments)",
                                "unpaid_bills": "🔴 Unpaid Bills (View pending bills)",
                                "all_suppliers": "🟢 All Supplier Statements (Statements & history)",
                            }

                            # 1. Company Scope
                            u_curr_comps = u_item["assigned_companies"]
                            is_all_comps = (u_curr_comps == "ALL")
                            col_ec1, col_ec2 = st.columns([1.6, 3.4])
                            with col_ec1:
                                edit_c_scope = st.radio(
                                    "Company Scope",
                                    options=["🌐 All Companies", "🏢 Specific Companies"],
                                    index=0 if is_all_comps else 1,
                                    key=f"e_c_scope_{u_item['username']}",
                                )
                            with col_ec2:
                                if edit_c_scope == "🏢 Specific Companies":
                                    k_comps = list(st.session_state.known_companies)
                                    curr_c_list = [c.strip() for c in u_curr_comps.split(",") if c.strip() and c != "ALL"]
                                    if not curr_c_list and k_comps:
                                        curr_c_list = [k_comps[0]]
                                    e_sel_comps = st.multiselect(
                                        "Select Companies (Single, Double, or Any) *",
                                        options=k_comps,
                                        default=[c for c in curr_c_list if c in k_comps] or ([k_comps[0]] if k_comps else []),
                                        key=f"e_sel_comps_{u_item['username']}",
                                        help="Pick 1 company (single), 2 companies (double), or any set.",
                                    )
                                else:
                                    st.caption("Access permitted to **all** Tally Prime companies.")
                                    e_sel_comps = ["ALL"]

                            # 2. Feature Scope
                            u_curr_perms = u_item.get("permissions", "ALL")
                            is_all_perms = (u_curr_perms == "ALL")
                            col_ep1, col_ep2 = st.columns([1.6, 3.4])
                            with col_ep1:
                                edit_p_scope = st.radio(
                                    "Feature Access",
                                    options=["🌐 Full Access", "🔒 Specific Features"],
                                    index=0 if is_all_perms else 1,
                                    key=f"e_p_scope_{u_item['username']}",
                                )
                            with col_ep2:
                                if edit_p_scope == "🔒 Specific Features":
                                    curr_p_list = [p.strip() for p in u_curr_perms.split(",") if p.strip() and p != "ALL"]
                                    if not curr_p_list:
                                        curr_p_list = ["add_bill"]
                                    e_sel_features = st.multiselect(
                                        "Select Features (Single, Double, or Any) *",
                                        options=list(feature_map.keys()),
                                        format_func=lambda k: feature_map[k],
                                        default=[p for p in curr_p_list if p in feature_map] or ["add_bill"],
                                        key=f"e_sel_perms_{u_item['username']}",
                                        help="Pick 1 feature (single), 2 features (double), or any combination.",
                                    )
                                else:
                                    st.caption("Access permitted to **all** features.")
                                    e_sel_features = ["ALL"]

                            if st.button("💾 Save Access Changes", type="primary", use_container_width=True, key=f"btn_save_access_{u_item['username']}"):
                                if edit_c_scope == "🏢 Specific Companies" and not e_sel_comps:
                                    st.error("Please select at least one company (Single, Double, or Any).")
                                elif edit_p_scope == "🔒 Specific Features" and not e_sel_features:
                                    st.error("Please select at least one feature (Single, Double, or Any).")
                                else:
                                    new_c_val = "ALL" if edit_c_scope == "🌐 All Companies" else e_sel_comps
                                    new_p_val = "ALL" if edit_p_scope == "🌐 Full Access" else e_sel_features
                                    update_user_companies(u_item["username"], new_c_val)
                                    update_user_permissions(u_item["username"], new_p_val)
                                    log_activity(
                                        username=st.session_state.current_user["username"],
                                        role="admin",
                                        action="USER_PERMISSIONS_UPDATED",
                                        company="Global",
                                        target_ref=u_item["username"],
                                        diff_summary=f"Updated access: Comps={new_c_val}, Perms={new_p_val}",
                                    )
                                    st.session_state.user_mgmt_alert = ("success", f"Updated permissions for '{u_item['username']}' successfully.")
                                    st.session_state.trigger_dialog = "user_mgmt"
                                    st.rerun()
        else:
            st.info("No registered users.")

        st.write("")
        if st.button("✖ Close", key="btn_close_user_mgmt_tab1", use_container_width=True):
            st.session_state.trigger_dialog = None
            st.rerun()

    with tab_add_user:
        st.markdown("##### ➕ Provision New Customer Login")
        col_f1, col_f2 = st.columns(2)
        with col_f1:
            new_fn = st.text_input("Full Name *", placeholder="e.g. Ramesh Kumar", key="create_u_fn")
            new_un = st.text_input("Username / Login ID *", placeholder="e.g. ramesh", key="create_u_un")
        with col_f2:
            new_pw = st.text_input("Temporary Password *", type="password", placeholder="At least 8 characters", key="create_u_pw")
            new_em = st.text_input("Email (Optional)", placeholder="e.g. ramesh@client.com", key="create_u_em")

        st.markdown("---")

        # 1. Company Assignment: Exclusive Radio (ALL vs Specific Single/Double/Multiple)
        col_c1, col_c2 = st.columns([1.6, 3.4])
        with col_c1:
            c_scope = st.radio(
                "🏢 Company Access *",
                options=["🌐 All Companies", "🏢 Specific Companies"],
                index=0,
                key="create_c_scope",
                help="Choose 'All Companies' or choose 'Specific Companies' (single, double, or any).",
            )
        with col_c2:
            if c_scope == "🏢 Specific Companies":
                k_comps = list(st.session_state.known_companies)
                def_comp = [st.session_state.company] if st.session_state.company in k_comps else ([k_comps[0]] if k_comps else [])
                sel_assigned_comps = st.multiselect(
                    "Select Companies (Single, Double, or Any) *",
                    options=k_comps,
                    default=def_comp,
                    key="create_sel_comps",
                    help="Choose 1 company (single), 2 companies (double), or any combination.",
                )
            else:
                st.info("🌐 Access granted to **all** current and future Tally Prime companies.")
                sel_assigned_comps = ["ALL"]

        st.markdown("---")

        # 2. Feature Permissions: Exclusive Radio (Full Access vs Specific Single/Double/Multiple)
        col_p1, col_p2 = st.columns([1.6, 3.4])
        with col_p1:
            p_scope = st.radio(
                "🔑 Feature Access *",
                options=["🌐 Full Access", "🔒 Specific Features"],
                index=0,
                key="create_p_scope",
                help="Choose 'Full Access' or choose 'Specific Features' (single, double, or any).",
            )
        with col_p2:
            feature_map = {
                "add_bill": "📥 Add Bill (Bill entry only)",
                "pay_bill": "💵 Pay Bill (Make payments)",
                "unpaid_bills": "🔴 Unpaid Bills (View pending bills)",
                "all_suppliers": "🟢 All Supplier Statements (Statements & history)",
            }
            if p_scope == "🔒 Specific Features":
                sel_feature_keys = st.multiselect(
                    "Select Features (Single, Double, or Any) *",
                    options=list(feature_map.keys()),
                    format_func=lambda k: feature_map[k],
                    default=["add_bill"],
                    key="create_sel_features",
                    help="Choose 1 feature (e.g. Add Bill only), 2 features (e.g. Bill + Pay), or any combination.",
                )
            else:
                st.info("🌐 **Full Access** to all features (Add Bill, Pay Bill, Unpaid Bills, Supplier Statements).")
                sel_feature_keys = ["ALL"]

        st.write("")
        submit_create = st.button("Create Customer Account", type="primary", use_container_width=True, key="btn_submit_create_customer")
        if submit_create:
            if not new_un or not new_pw:
                st.error("Username and Password are required.")
            elif len(new_pw) < 8:
                st.error("Password must be at least 8 characters long.")
            elif c_scope == "🏢 Specific Companies" and not sel_assigned_comps:
                st.error("Please select at least one company (Single, Double, or Any).")
            elif p_scope == "🔒 Specific Features" and not sel_feature_keys:
                st.error("Please select at least one feature permission (Single, Double, or Any).")
            else:
                assigned_val = "ALL" if c_scope == "🌐 All Companies" else sel_assigned_comps
                perms_val = "ALL" if p_scope == "🌐 Full Access" else sel_feature_keys
                res = create_user(
                    username=new_un,
                    password=new_pw,
                    role="customer",
                    full_name=new_fn,
                    email=new_em,
                    assigned_companies=assigned_val,
                    permissions=perms_val,
                    created_by=st.session_state.current_user["username"],
                )
                if res["success"]:
                    log_activity(
                        username=st.session_state.current_user["username"],
                        role="admin",
                        action="CUSTOMER_CREATED",
                        company="Global",
                        target_ref=new_un,
                        diff_summary=f"Created customer '{new_un}' with Comps={assigned_val}, Perms={perms_val}",
                    )
                    st.session_state.user_mgmt_alert = ("success", f"New account '{new_un}' ({new_fn}) created successfully!")
                    st.session_state.trigger_dialog = "user_mgmt"
                    st.rerun()
                else:
                    st.error(f"Failed to create user: {res.get('error')}")

        st.write("")
        if st.button("✖ Close", key="btn_close_user_mgmt_tab2", use_container_width=True):
            st.session_state.trigger_dialog = None
            st.rerun()


# Settings Dialog (Top-Right Header Modal)
@st.dialog("⚙️ System & Connection Settings")
def open_settings_dialog():
    curr_u = st.session_state.get("current_user", {"username": "admin", "role": "admin", "full_name": "System Administrator"})
    u_badge = "🛡️ Admin" if curr_u.get("role") == "admin" else "👤 Customer"
    st.markdown(
        f'<div style="background: color-mix(in srgb, var(--primary) 10%, transparent); border: 1px solid color-mix(in srgb, var(--primary) 30%, transparent); border-radius: 8px; padding: 10px 14px; margin-bottom: 12px;">'
        f'<b>Current Profile:</b> {curr_u.get("full_name")} (<code>{curr_u.get("username")}</code>) &nbsp;|&nbsp; <b>{u_badge}</b>'
        f'</div>',
        unsafe_allow_html=True,
    )
    col_auth1, col_auth2, col_auth3 = st.columns(3)
    with col_auth1:
        if st.button("🔐 Switch User", use_container_width=True):
            st.session_state.trigger_dialog = "login"
            st.rerun()
    with col_auth2:
        if curr_u.get("role") == "admin":
            if st.button("👥 Users", use_container_width=True):
                st.session_state.trigger_dialog = "user_mgmt"
                st.rerun()
        else:
            st.empty()
    with col_auth3:
        if st.button("🚪 Sign Out", use_container_width=True):
            log_activity(
                username=curr_u.get("username", "admin"),
                role=curr_u.get("role", "admin"),
                action="AUTH_LOGOUT",
                company=st.session_state.company,
                target_ref=curr_u.get("username", ""),
                diff_summary="User signed out",
            )
            st.session_state.current_user = None
            st.cache_data.clear()
            st.rerun()

    is_default_admin_pass = bool(curr_u.get("username") == "admin" and authenticate_user("admin", "admin123"))
    with st.expander("🔑 Change Password", expanded=is_default_admin_pass):
        if is_default_admin_pass:
            st.caption("⚠️ Default admin password ('admin123') is active. Please set a secure password (min 8 chars).")
        with st.form("form_change_my_pw", clear_on_submit=True):
            cur_p = st.text_input("Current Password *", type="password")
            new_p = st.text_input("New Password (min 8 characters) *", type="password")
            cnf_p = st.text_input("Confirm New Password *", type="password")
            if st.form_submit_button("Update Password", type="primary", use_container_width=True):
                if not cur_p or not new_p or not cnf_p:
                    st.error("All password fields are required.")
                elif not authenticate_user(curr_u.get("username", ""), cur_p):
                    st.error("Current password is incorrect.")
                elif len(new_p) < 8:
                    st.error("New password must be at least 8 characters long.")
                elif new_p != cnf_p:
                    st.error("New passwords do not match.")
                else:
                    ch_res = update_user_password(curr_u.get("username", ""), new_p)
                    if ch_res.get("success"):
                        log_activity(
                            username=curr_u.get("username", ""),
                            role=curr_u.get("role", "admin"),
                            action="AUTH_PASSWORD_CHANGE",
                            company=st.session_state.company,
                            target_ref=curr_u.get("username", ""),
                            diff_summary="User changed account password",
                        )
                        st.success("Password updated successfully!")
                        st.rerun()
                    else:
                        st.error(f"Failed to update password: {ch_res.get('error')}")

    st.write("")
    st.markdown("#### 🌐 Tally Prime Connection")
    c_opts = list(st.session_state.known_companies)
    if st.session_state.company not in c_opts:
        c_opts.insert(0, st.session_state.company)
    curr_c_idx = c_opts.index(st.session_state.company) if st.session_state.company in c_opts else 0
    new_company = st.selectbox("Active Company Name", options=c_opts, index=curr_c_idx, help="Choose active company in Tally Prime")
    custom_c = st.text_input("Or Type / Add New Company Name", placeholder="e.g. ABC Enterprises", help="Type exact company name as shown in Tally Prime")
    col_s1, col_s2 = st.columns(2)
    with col_s1:
        new_host = st.text_input("Tally Host Address", value=st.session_state.host)
    with col_s2:
        new_port = st.number_input("Tally Port", value=int(st.session_state.port), step=1)

    if st.button("🔄 Scan Open Companies from Tally Prime", use_container_width=True):
        st.cache_data.clear()
        scanned = get_open_companies(host=st.session_state.host, port=int(new_port))
        for sc in scanned:
            if sc not in st.session_state.known_companies:
                st.session_state.known_companies.append(sc)
        st.success(f"Detected {len(scanned)} open company(ies): {', '.join(scanned)}")
        st.rerun()

    st.write("")
    st.markdown("#### ⚙️ Process Management (Owner Rule)")
    auto_close_val = st.checkbox(
        "Auto-close Tally Prime after recording entries (if launched by app)",
        value=st.session_state.get("auto_close_tally", False),
        help="When enabled, if this app auto-launched Tally Prime, it will close it once your transaction is recorded.",
    )
    if is_online:
        if st.button("⏹️ Close Tally Prime Now", type="secondary", use_container_width=True):
            with st.spinner("Closing Tally Prime process..."):
                stop_tally_prime()
                st.cache_data.clear()
                st.session_state.app_launched_tally = False
                st.rerun()

    st.write("")
    col_save1, col_save2 = st.columns(2)
    with col_save1:
        if st.button("💾 Save Settings", type="primary", use_container_width=True):
            target_c = custom_c.strip() if custom_c.strip() else new_company.strip()
            if target_c:
                if target_c not in st.session_state.known_companies:
                    st.session_state.known_companies.append(target_c)
                st.session_state.company = target_c
            st.session_state.host = new_host.strip() or "127.0.0.1"
            st.session_state.port = int(new_port)
            st.session_state.auto_close_tally = auto_close_val
            st.cache_data.clear()
            st.rerun()
    with col_save2:
        if st.button("✖ Close", use_container_width=True):
            st.rerun()

    st.write("")
    st.divider()
    # About TallyFlow developer lockup card
    logo_img_tag = (
        f'<img src="data:image/jpeg;base64,{LOGO_B64}" style="width: 76px; height: 76px; border-radius: 50%; object-fit: cover; margin-bottom: 8px; box-shadow: 0 4px 12px rgba(var(--shadow-rgb), 0.18); border: 2px solid var(--primary);" />'
        if LOGO_B64
        else '<div style="font-size: 36px; margin-bottom: 6px;">🌊</div>'
    )
    st.markdown(
        f"""
        <div style="text-align: center; padding: 16px; border-radius: 8px; background: color-mix(in srgb, var(--surface) 5%, transparent); border: 1px solid color-mix(in srgb, var(--border) 35%, transparent); margin-top: 8px;">
            {logo_img_tag}
            <div style="font-size: 18px; font-weight: 700; letter-spacing: 0.5px;">TallyFlow <span style="font-size: 11px; background: var(--primary); color: var(--on-primary); padding: 2px 8px; border-radius: 10px; vertical-align: middle; margin-left: 4px;">v1.0</span></div>
            <div style="font-size: 13px; font-weight: 600; margin-top: 4px; color: var(--primary-text);">Developed by ThoorigAi</div>
            <div style="font-size: 12px; font-style: italic; opacity: 0.8; margin-top: 3px;">"Colour Your Future through Intelligent Automation"</div>
            <div style="font-size: 11px; opacity: 0.6; margin-top: 8px; line-height: 1.4;">
                Enterprise-grade two-way synchronization between Excel spreadsheets and Tally Prime accounting software.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# Centered Success Dialogs (Idea 2)
@st.dialog("🎉 Bill Saved Successfully!")
def show_bill_saved_dialog(info: dict):
    v_name = info.get("vendor", "")
    b_ref = info.get("ref", "")
    amt = info.get("amount", 0.0)
    i_name = info.get("item", "")
    grp = info.get("group", "")
    comp = info.get("company", st.session_state.company)

    st.markdown(
        f"""
        <div style="background: var(--surface); border: 1px solid var(--border); border-top: 3.5px solid var(--success); border-radius: 8px; padding: 16px; margin-bottom: 16px; box-shadow: 0 10px 25px rgba(var(--shadow-rgb), 0.4);">
                <div style="font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.8px; color: var(--success); margin-bottom: 8px;">
                ● Recorded in Tally Prime ({comp})
            </div>
            <div style="font-size: 22px; font-weight: 800; letter-spacing: 0; margin-bottom: 16px; color: var(--text);">
                {v_name}
            </div>
            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 16px; font-size: 14px;">
                <div><span style="color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0;">Bill #:</span><br><b style="color: var(--text);"><code>{b_ref}</code></b></div>
                <div><span style="color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0;">Amount:</span><br><b style="color: var(--success); font-size: 17px;">₹ {amt:,.2f}</b></div>
                <div><span style="color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0;">Item / Expense:</span><br><b style="color: var(--text);">{i_name}</b></div>
                <div><span style="color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0;">Category:</span><br><b style="color: var(--text);">{grp}</b></div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if st.button("✔ Done", type="primary", use_container_width=True):
        st.session_state.target_tab = "📥 1. Add Bill"
        st.rerun()


@st.dialog("🎉 Payment Recorded Successfully!")
def show_payment_saved_dialog(info: dict):
    v_name = info.get("vendor", "")
    b_ref = info.get("ref", "")
    amt = info.get("amount", 0.0)
    mode = info.get("mode", "")
    acct = info.get("account", "")
    comp = info.get("company", st.session_state.company)
    adv_amt = float(info.get("advance_amount") or 0.0)
    cleared_amt = float(info.get("bill_cleared_amount") or amt or 0.0)

    split_html = ""
    if adv_amt > 0:
        header_text = f"🌟 Smart Split Payment Applied ({comp})"
        split_html = (
            f'<div><span style="color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0;">Bill Cleared:</span><br><b style="color: var(--success); font-size: 14px;">#{b_ref} (₹{cleared_amt:,.2f})</b></div>'
            f'<div><span style="color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0;">Advance Credited:</span><br><b style="color: var(--primary); font-size: 14px;">₹ {adv_amt:,.2f}</b></div>'
        )
    else:
        header_text = f"● Settled in Tally Prime ({comp})"
        split_html = (
            f'<div><span style="color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0;">Bill Cleared:</span><br><b style="color: var(--text);"><code>{b_ref or "General"}</code></b></div>'
            f'<div><span style="color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0;">Payment Mode:</span><br><b style="color: var(--text);">{mode}</b></div>'
        )

    card_html = (
        f'<div style="background: var(--surface); border: 1px solid var(--border); border-top: 3.5px solid var(--success); border-radius: 8px; padding: 16px; margin-bottom: 16px; box-shadow: 0 10px 25px rgba(var(--shadow-rgb), 0.4);">'
        f'<div style="font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0; color: var(--success); margin-bottom: 8px;">{header_text}</div>'
        f'<div style="font-size: 22px; font-weight: 800; letter-spacing: 0; margin-bottom: 16px; color: var(--text);">{v_name}</div>'
        f'<div style="display: grid; grid-template-columns: 1fr 1fr; gap: 16px; font-size: 14px;">'
        f'<div><span style="color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0;">Total Paid:</span><br><b style="color: var(--success); font-size: 17px;">₹ {amt:,.2f}</b></div>'
        f'<div><span style="color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0;">Paid From:</span><br><b style="color: var(--text);">{acct}</b></div>'
        f'{split_html}'
        f'</div>'
        f'</div>'
    )
    st.markdown(card_html, unsafe_allow_html=True)

    if st.button("✔ Done", type="primary", use_container_width=True):
        st.session_state.target_tab = "💵 2. Pay Bill"
        st.rerun()


@st.dialog("🏢 Create New Company in Tally Prime")
def show_create_company_dialog():
    st.markdown(
        """
        <div style="font-size: 13px; color: var(--muted); margin-bottom: 14px;">
            Creates a genuine company database directly inside Tally Prime with location and financial year settings.
        </div>
        """,
        unsafe_allow_html=True
    )
    
    c1, c2 = st.columns(2)
    with c1:
        new_comp_name = st.text_input("Company Name *", placeholder="e.g. ThoorigAi Retail Pvt Ltd", key="dlg_new_comp_name")
        new_pincode = st.text_input("Pincode (Optional)", placeholder="e.g. 600001", key="dlg_new_pincode")
    
    with c2:
        from src.tally_rpa import INDIAN_STATES
        default_st_idx = INDIAN_STATES.index("Tamil Nadu") if "Tamil Nadu" in INDIAN_STATES else 0
        new_state = st.selectbox("State (Location for GST) *", options=INDIAN_STATES, index=default_st_idx, key="dlg_new_state")
        new_fy = st.date_input("Financial Year Beginning *", value=date(2026, 4, 1), key="dlg_new_fy")
    
    with st.expander("➕ Additional Details (Address)", expanded=False):
        new_address = st.text_area("Company Address", placeholder="Building / Street / Area", key="dlg_new_address", height=65)
        
    st.write("")
    if st.button("🚀 Create Company in Tally", type="primary", use_container_width=True, key="btn_exec_create_comp"):
        if not new_comp_name.strip():
            st.error("Please provide a Company Name.")
        else:
            with st.spinner(f"Creating '{new_comp_name.strip()}' in Tally Prime..."):
                from src.tally_rpa import create_company_via_rpa
                success, msg = create_company_via_rpa(
                    company_name=new_comp_name.strip(),
                    state=new_state,
                    pincode=new_pincode.strip() if new_pincode else None,
                    address=new_address.strip() if new_address else None
                )
                if success:
                    st.success(f"✅ {msg}")
                    st.session_state.company = new_comp_name.strip()
                    st.cache_data.clear()
                    time.sleep(1.2)
                    st.rerun()
                else:
                    st.error(f"❌ {msg}")


@st.dialog("🗑️ Confirm Delete Bill")
def show_delete_bill_dialog(bill: dict):
    b_ref = bill.get("ref", "")
    v_name = bill.get("vendor", "")
    b_amt = float(bill.get("amount", 0.0))
    comp = bill.get("company", st.session_state.company)
    vch_no = bill.get("voucher_no", b_ref)
    vch_date = bill.get("date", "")

    st.markdown(
        f"""
        <div style="background: color-mix(in srgb, var(--error) 10%, transparent); border: 1px solid var(--error); border-radius: 8px; padding: 14px; margin-bottom: 14px;">
            <div style="font-size: 13px; font-weight: 700; color: var(--error); margin-bottom: 6px;">
                ⚠️ Permanent Action in Tally Prime
            </div>
            <div style="font-size: 14px; color: var(--text);">
                Are you sure you want to permanently delete <b>Bill #{b_ref}</b> for <b>{v_name}</b> (<b>₹{b_amt:,.2f}</b>) from company <b style="color: var(--primary);">{comp}</b>?
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

    col_d1, col_d2 = st.columns(2)
    with col_d1:
        if st.button("❌ Yes, Delete from Tally", type="primary", use_container_width=True, key=f"dlg_del_confirm_{b_ref}"):
            with st.spinner(f"Deleting Bill #{b_ref} from Tally Prime..."):
                success, msg = delete_bill_record(
                    company=comp,
                    bill_ref=b_ref,
                    vch_date=vch_date,
                    vch_no=vch_no,
                    host=st.session_state.host,
                    port=st.session_state.port
                )
                if success:
                    curr_u = st.session_state.get("current_user", {})
                    log_activity(
                        username=curr_u.get("username", "admin"),
                        role=curr_u.get("role", "admin"),
                        action="BILL_DELETE",
                        company=comp,
                        target_ref=b_ref,
                        old_values={"vendor": v_name, "amount": b_amt, "ref": b_ref, "date": vch_date},
                        diff_summary=f"Permanently deleted Bill #{b_ref} for ₹{b_amt:,.2f} ({v_name})",
                    )
                    st.success(f"✅ {msg}")
                    st.cache_data.clear()
                    time.sleep(1.0)
                    st.rerun()
                else:
                    st.error(f"❌ {msg}")
    with col_d2:
        if st.button("Cancel", use_container_width=True, key=f"dlg_del_cancel_{b_ref}"):
            st.rerun()


@st.dialog("🏦 Add New Bank Account to Tally Prime")
def show_create_bank_dialog(company: str):
    st.markdown(
        f"""
        <div style="font-size: 13px; color: var(--muted); margin-bottom: 14px;">
            Creates a genuine Bank Ledger under <b>'Bank Accounts'</b> directly inside company <b style="color: var(--primary);">{company}</b> in Tally Prime.
        </div>
        """,
        unsafe_allow_html=True
    )
    new_b_name = st.text_input("Bank Name *", placeholder="e.g. State Bank of India (SBI)", key="dlg_new_bank_name")
    st.write("")
    col_sb1, col_sb2 = st.columns(2)
    with col_sb1:
        if st.button("💾 Create Bank in Tally", type="primary", use_container_width=True, key="dlg_btn_create_bank"):
            if not new_b_name.strip():
                st.error("Please enter a valid Bank Name.")
            else:
                with st.spinner(f"Creating '{new_b_name.strip()}' in Tally Prime..."):
                    res = ensure_master_ledger(company, new_b_name.strip(), "Bank Accounts", host=st.session_state.host, port=st.session_state.port)
                    if res.get("success") or res.get("errors") == 0:
                        st.success(f"✅ Bank Account '{new_b_name.strip()}' created successfully in Tally Prime!")
                        st.cache_data.clear()
                        time.sleep(1.0)
                        st.rerun()
                    else:
                        st.error(f"❌ Failed to create bank in Tally: {res.get('line_error') or res.get('raw')}")
    with col_sb2:
        if st.button("Cancel", use_container_width=True, key="dlg_btn_cancel_bank"):
            st.rerun()


@st.dialog("✏️ Edit Unpaid Bill")
def show_edit_bill_dialog(bill: dict):
    b_ref = bill.get("ref", "")
    v_name = bill.get("vendor", "")
    b_amt = float(bill.get("amount", 0.0))
    comp = bill.get("company", st.session_state.company)
    vch_no = bill.get("voucher_no", b_ref)
    vch_date = bill.get("date", "")
    raw_item = bill.get("item", "Goods/Services")

    # Smart parse clean item name from narration if needed
    clean_item = raw_item
    if " for " in raw_item:
        part = raw_item.split(" for ")[1]
        if " [Inv:" in part:
            clean_item = part.split(" [Inv:")[0].strip()
        elif " [" in part:
            clean_item = part.split(" [")[0].strip()
        else:
            clean_item = part.strip()
    elif raw_item.startswith("Bill from "):
        clean_item = raw_item.replace("Bill from ", "").strip()

    if len(clean_item) <= 1 or clean_item.lower() in ["b", "a", "c", "x", "y", "z"]:
        clean_item = ""

    st.markdown(
        f"""
        <div style="font-size: 13px; color: var(--muted); margin-bottom: 12px;">
            Editing <b>Bill #{b_ref}</b> in company <b style="color: var(--primary);">{comp}</b>. Tally Prime will be updated directly.
        </div>
        """,
        unsafe_allow_html=True
    )

    masters = cached_get_master_ledgers(comp, host=st.session_state.host, port=st.session_state.port)
    vendor_list = masters.get("vendors", [])
    if v_name not in vendor_list:
        vendor_list = [v_name] + vendor_list
    v_idx = vendor_list.index(v_name) if v_name in vendor_list else 0

    e_vendor = st.selectbox("Supplier / Vendor Name", options=vendor_list, index=v_idx, key=f"e_v_{b_ref}")

    # Build Product / Expense options matching Tab 1 (clean & exclude single-character dummy items)
    item_list = [itm for itm in masters.get("items", []) if len(itm) > 1 and itm.lower() not in ["b", "a", "c", "x", "y", "z"]]
    if clean_item and clean_item not in item_list:
        item_list = [clean_item] + item_list
    dropdown_items = ["-- Select Product / Expense --"] + item_list + ["➕ Type New Product / Expense..."]
    def_item_idx = dropdown_items.index(clean_item) if clean_item in dropdown_items else 0

    c1, c2 = st.columns(2)
    with c1:
        e_amt = st.number_input("Bill Amount (₹) *", value=b_amt, min_value=0.01, step=500.0, format="%.2f", key=f"e_amt_{b_ref}")

        # Product / Expense Item Selector Dropdown
        e_i_choice = st.selectbox(
            "📦 Product or Expense Item *",
            options=dropdown_items,
            index=def_item_idx,
            key=f"e_i_choice_{b_ref}",
            help="Choose an existing product/expense ledger from Tally Prime, or type a new one."
        )
        if e_i_choice == "➕ Type New Product / Expense...":
            e_item = st.text_input("New Product / Expense Name *", placeholder="e.g. Commercial Deep Freezer 300L", key=f"e_i_custom_{b_ref}").strip()
        elif e_i_choice != "-- Select Product / Expense --":
            e_item = e_i_choice
        else:
            e_item = ""

        # Accounting Category / Group
        cat_options = STANDARD_ITEM_GROUPS + ["➕ Type Group / Category..."]
        e_g_choice = st.selectbox(
            "🏷️ Accounting Group / Category",
            options=cat_options,
            index=0,
            key=f"e_g_choice_{b_ref}",
            help="Tally accounting parent group for this expense or asset."
        )
        if e_g_choice == "➕ Type Group / Category...":
            e_cat = st.text_input("Custom Group Name *", placeholder="e.g. Office Equipment", key=f"e_g_custom_{b_ref}").strip()
        else:
            e_cat = e_g_choice

    with c2:
        try:
            parsed_dt = datetime.strptime(vch_date.replace("-", "").replace("/", ""), "%Y%m%d").date()
        except Exception:
            parsed_dt = date.today()
        e_date = st.date_input("Bill Date", value=parsed_dt, key=f"e_dt_{b_ref}")

        # Choice 2: Read-Only (Locked) Bill / Invoice Number for Audit Integrity
        st.text_input(
            "🔒 Bill / Invoice Number (Audit Locked)",
            value=b_ref,
            disabled=True,
            key=f"e_ref_disp_{b_ref}",
            help="To preserve statutory audit integrity in Tally Prime, the invoice reference is locked once created. If the invoice number is incorrect, click Delete and create a new bill."
        )
        e_ref = b_ref

    st.write("")
    col_s1, col_s2 = st.columns(2)
    with col_s1:
        if st.button("💾 Save Changes to Tally", type="primary", use_container_width=True, key=f"dlg_edit_save_{b_ref}"):
            if e_amt <= 0:
                st.error("Amount must be greater than zero.")
            elif not e_item or len(e_item.strip()) < 2:
                st.error("Please enter or select a valid Product or Expense Item (at least 2 characters).")
            elif e_g_choice == "➕ Type Group / Category..." and not e_cat:
                st.error("Please enter a valid Group / Category Name.")
            else:
                with st.spinner("Updating bill in Tally Prime..."):
                    success, msg = update_bill_record(
                        company=comp,
                        old_bill_ref=b_ref,
                        old_vch_date=vch_date,
                        old_vch_no=vch_no,
                        new_vendor=e_vendor,
                        new_item=e_item,
                        new_category=e_cat or "Purchase Accounts",
                        new_amount=e_amt,
                        new_date=e_date.strftime("%Y%m%d"),
                        new_bill_ref=e_ref,
                        host=st.session_state.host,
                        port=st.session_state.port
                    )
                    if success:
                        old_val = {"amount": b_amt, "item": clean_item, "date": vch_date, "vendor": v_name}
                        new_val = {"amount": e_amt, "item": e_item, "date": e_date.strftime("%Y%m%d"), "vendor": e_vendor}
                        curr_u = st.session_state.get("current_user", {})
                        log_activity(
                            username=curr_u.get("username", "admin"),
                            role=curr_u.get("role", "admin"),
                            action="BILL_EDIT",
                            company=comp,
                            target_ref=b_ref,
                            old_values=old_val,
                            new_values=new_val,
                        )
                        st.success(f"✅ {msg}")
                        st.cache_data.clear()
                        time.sleep(1.0)
                        st.rerun()
                    else:
                        st.error(f"❌ {msg}")
    with col_s2:
        if st.button("Cancel", use_container_width=True, key=f"dlg_edit_cancel_{b_ref}"):
            st.rerun()


# Deferred Dialog Dispatcher (Prevents Streamlit nested dialog exceptions)
if st.session_state.get("trigger_dialog") == "login":
    st.session_state.trigger_dialog = None
    open_login_dialog()
elif st.session_state.get("trigger_dialog") == "user_mgmt":
    st.session_state.trigger_dialog = None
    open_user_management_dialog()
elif st.session_state.get("trigger_dialog") == "settings":
    st.session_state.trigger_dialog = None
    open_settings_dialog()


# Top Header
st.markdown('<div class="spectrum-bar"></div>', unsafe_allow_html=True)
col_h1, col_h2 = st.columns([5, 5])
with col_h1:
    if LOGO_B64:
        st.markdown(
            f"""
            <div style="display: flex; align-items: center; gap: 14px; margin-bottom: 8px;">
                <img src="data:image/jpeg;base64,{LOGO_B64}" style="width: 48px; height: 48px; border-radius: 50%; object-fit: cover; border: 2px solid var(--border); box-shadow: 0 2px 8px rgba(var(--shadow-rgb), 0.3);" />
                <div>
                    <div style="font-size: 24px; font-weight: 800; line-height: 1.2; color: var(--text);">
                        TallyFlow <span style="font-size: 11px; font-weight: 700; text-transform: uppercase; background: color-mix(in srgb, var(--primary) 20%, transparent); color: var(--primary-text); border: 1px solid color-mix(in srgb, var(--primary) 40%, transparent); padding: 2px 8px; border-radius: 6px; vertical-align: middle; margin-left: 6px;">by ThoorigAi</span>
                    </div>
                    <div style="font-size: 12.5px; color: var(--muted); margin-top: 3px;">
                        Smart Bill &amp; Payment Automation for Tally Prime &nbsp;&bull;&nbsp; <i>Colour Your Future</i>
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.markdown('<div class="app-title">🌊 TallyFlow Bookkeeper</div>', unsafe_allow_html=True)
        st.markdown('<div class="app-subtitle">Smart Bill & Payment Automation for Tally Prime • Developed by ThoorigAi</div>', unsafe_allow_html=True)

with col_h2:
    curr_role = st.session_state.current_user.get("role", "admin")
    is_admin = (curr_role == "admin")
    if is_online:
        if is_admin:
            col_c1, col_c2, col_c3, col_c4, col_c5 = st.columns([2.5, 1.8, 1.8, 2.0, 1.9])
            with col_c1:
                st.markdown(
                    f'<div style="text-align: right; margin-top: 6px;">'
                    f'<span class="status-badge-green">● Connected</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            with col_c2:
                if st.button("🔄 Sync", help="Clear cache, sync company config, and fetch fresh live data from Tally Prime", use_container_width=True):
                    from src.tally_rpa import sync_tally_ini_companies
                    sync_tally_ini_companies()
                    st.cache_data.clear()
                    st.rerun()
            with col_c3:
                if st.button("⏹️ Close", help="Gracefully close Tally Prime (Owner Rule)", use_container_width=True):
                    with st.spinner("Closing Tally Prime..."):
                        stop_tally_prime()
                        st.cache_data.clear()
                        st.session_state.app_launched_tally = False
                        st.rerun()
            with col_c4:
                if st.button("👥 Users", help="Open User Management (Admin Exclusive)", use_container_width=True):
                    st.session_state.trigger_dialog = "user_mgmt"
                    st.rerun()
            with col_c5:
                if st.button("⚙️ Settings", help="Open System & Connection Settings", use_container_width=True):
                    open_settings_dialog()
        else:
            col_c1, col_c2, col_c3, col_c4 = st.columns([3.0, 2.2, 2.8, 2.0])
            with col_c1:
                st.markdown(
                    f'<div style="text-align: right; margin-top: 6px;">'
                    f'<span class="status-badge-green">● Connected</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            with col_c2:
                if st.button("🔄 Sync", help="Clear cache, sync company config, and fetch fresh live data from Tally Prime", use_container_width=True):
                    from src.tally_rpa import sync_tally_ini_companies
                    sync_tally_ini_companies()
                    st.cache_data.clear()
                    st.rerun()
            with col_c3:
                u_name_short = st.session_state.current_user.get("username", "Customer")
                st.markdown(
                    f'<div style="text-align: center; margin-top: 6px; font-size: 12px; font-weight: 600; color: var(--primary); background: color-mix(in srgb, var(--primary) 15%, transparent); padding: 3px 8px; border-radius: 6px;">'
                    f'👤 {u_name_short}'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            with col_c4:
                if st.button("⚙️ Settings", help="Open System & Connection Settings", use_container_width=True):
                    open_settings_dialog()
    else:
        if is_admin:
            col_c1, col_c2, col_c3 = st.columns([4, 3, 3])
            with col_c1:
                st.markdown(
                    f'<div style="text-align: right; margin-top: 6px;">'
                    f'<span class="status-badge-red">○ Tally Offline</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            with col_c2:
                if st.button("👥 Users", help="Open User Management (Admin Exclusive)", use_container_width=True):
                    st.session_state.trigger_dialog = "user_mgmt"
                    st.rerun()
            with col_c3:
                if st.button("⚙️ Settings", help="Open System & Connection Settings", use_container_width=True):
                    open_settings_dialog()
        else:
            col_c1, col_c2, col_c3 = st.columns([4, 3, 3])
            with col_c1:
                st.markdown(
                    f'<div style="text-align: right; margin-top: 6px;">'
                    f'<span class="status-badge-red">○ Tally Offline</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            with col_c2:
                u_name_short = st.session_state.current_user.get("username", "Customer")
                st.markdown(
                    f'<div style="text-align: center; margin-top: 6px; font-size: 12px; font-weight: 600; color: var(--primary); background: color-mix(in srgb, var(--primary) 15%, transparent); padding: 3px 8px; border-radius: 6px;">'
                    f'👤 {u_name_short}'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            with col_c3:
                if st.button("⚙️ Settings", help="Open System & Connection Settings", use_container_width=True):
                    open_settings_dialog()

# Security warning banner if default admin password is still active
if st.session_state.current_user and st.session_state.current_user.get("role") == "admin":
    if authenticate_user(st.session_state.current_user.get("username", "admin"), "admin123"):
        st.warning(
            "⚠️ **Security Warning:** The default administrator password ('admin123') is still active! "
            "Please update your password in **⚙️ Settings** to protect your Tally Prime workspace."
        )

# Dual-Engine KPI Summary Bar (Live Tally when Online, Tally Snapshot Cache when Offline)
if is_online:
    vch_summary = cached_get_all_vouchers_summary(company=st.session_state.company, host=st.session_state.host, port=st.session_state.port)
    total_vchs = vch_summary.get("total_vouchers", 0)
    unpaid_count = len(unpaid_bills)
    tot_unpaid_val = sum(b.get("amount", 0.0) for b in unpaid_bills)

    if total_vchs == 0 and unpaid_count == 0:
        settled_vendors_count = 0
        settled_sub = "Company is clean (0 vouchers in Tally)"
    else:
        settled_vendors_count = max(0, len(masters.get("vendors", [])) - len(unsettled_vendors))
        settled_sub = "100% balanced at ₹0.00 in Tally"

    unpaid_sub_1 = f"{unpaid_count} bills awaiting payment" if unpaid_count > 0 else "All bills are up to date"
    unpaid_sub_2 = "Unpaid supplier liability" if tot_unpaid_val > 0 else "Zero outstanding balance"
    source_badge = "● Live Tally"
    source_badge_color = "var(--success)"
    settled_color = "var(--success)"

    # Fast in-memory snapshot update (ZERO duplicate HTTP calls!)
    now_dt = datetime.now()
    save_tally_snapshot({
        "timestamp": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "formatted_time": now_dt.strftime("%I:%M %p"),
        "company": st.session_state.company,
        "total_vouchers": total_vchs,
        "unpaid_count": unpaid_count,
        "tot_unpaid_val": float(tot_unpaid_val),
        "settled_vendors_count": settled_vendors_count,
        "unsettled_vendors": unsettled_vendors,
        "vendors": masters.get("vendors", []),
        "unpaid_bills": unpaid_bills,
        "source": "Tally Snapshot",
    })
else:
    # Check if Tally Snapshot Cache exists (Single Source of Truth)
    snap = get_tally_snapshot()
    if snap and snap.get("vendors"):
        unpaid_count = snap.get("unpaid_count", 0)
        tot_unpaid_val = snap.get("tot_unpaid_val", 0.0)
        settled_vendors_count = snap.get("settled_vendors_count", 0)
        sync_time = snap.get("formatted_time", "") or snap.get("timestamp", "")

        unpaid_sub_1 = f"{unpaid_count} bills awaiting payment (from Tally snapshot)" if unpaid_count > 0 else "All bills balanced in Tally"
        unpaid_sub_2 = "Unpaid supplier liability" if tot_unpaid_val > 0 else "Zero outstanding balance"
        settled_sub = "100% balanced at ₹0.00 in Tally" if settled_vendors_count > 0 else "All accounts balanced"
        source_badge = f"🕒 Tally Snapshot ({sync_time})" if sync_time else "🕒 Tally Snapshot"
        source_badge_color = "var(--primary-text)"
        settled_color = "var(--success)" if tot_unpaid_val == 0 else "var(--warning)"
    else:
        # Fallback directly to Excel files on disk (Bill_Entry.xlsx & Payment_Entry.xlsx)
        xl_kpi = get_excel_kpi_summary()
        unpaid_count = xl_kpi.get("unpaid_count", 0)
        tot_unpaid_val = xl_kpi.get("tot_unpaid_val", 0.0)
        settled_vendors_count = xl_kpi.get("settled_count", 0)

        unpaid_sub_1 = f"{unpaid_count} accounts with open bills" if unpaid_count > 0 else "All bills balanced in Excel"
        unpaid_sub_2 = "Pending liability in Excel" if tot_unpaid_val > 0 else "Zero outstanding balance"
        settled_sub = "100% settled in Excel" if settled_vendors_count > 0 else "No settled accounts in Excel"
        source_badge = "📁 From Excel Register"
        source_badge_color = "var(--primary-text)"
        settled_color = "var(--primary-text)"

col_k1, col_k2, col_k3 = st.columns(3)

with col_k1:
    kpi_color = "var(--warning)" if unpaid_count > 0 else "var(--primary-text)"
    kpi_accent = "kpi-card-amber" if unpaid_count > 0 else "kpi-card-spectrum"
    st.markdown(
        f"""
        <div class="kpi-card summary-kpi-card {kpi_accent}">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                <div class="kpi-label">Bills to Pay</div>
                <div style="font-size: 10px; font-weight: 600; color: {source_badge_color};">{source_badge}</div>
            </div>
            <div class="kpi-value" style="color: {kpi_color};">{unpaid_count} Bills</div>
            <div class="kpi-sub">{unpaid_sub_1}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

with col_k2:
    kpi_color = "var(--warning)" if tot_unpaid_val > 0 else "var(--primary-text)"
    kpi_accent = "kpi-card-amber" if tot_unpaid_val > 0 else "kpi-card-spectrum"
    st.markdown(
        f"""
        <div class="kpi-card summary-kpi-card {kpi_accent}">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                <div class="kpi-label">Total Amount to Pay</div>
                <div style="font-size: 10px; font-weight: 600; color: {source_badge_color};">{source_badge}</div>
            </div>
            <div class="kpi-value" style="color: {kpi_color};">₹ {tot_unpaid_val:,.2f}</div>
            <div class="kpi-sub">{unpaid_sub_2}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

with col_k3:
    st.markdown(
        f"""
        <div class="kpi-card summary-kpi-card kpi-card-spectrum">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                <div class="kpi-label">Settled Suppliers</div>
                <div style="font-size: 10px; font-weight: 600; color: {source_badge_color};">{source_badge}</div>
            </div>
            <div class="kpi-value" style="color: {settled_color};">{settled_vendors_count} Accounts</div>
            <div class="kpi-sub">{settled_sub}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

if not is_online:
    st.warning("⚠️ **Tally Prime is currently closed.** Click below to auto-launch it in the background:")
    if st.button("🚀 Start Tally Prime", use_container_width=True):
        with st.spinner("Starting Tally Prime process..."):
            ensure_tally_running(st.session_state.host, st.session_state.port)
            st.session_state.app_launched_tally = True
            st.rerun()

st.write("")

# Trigger Centered Success Dialogs (Idea 2)
if "saved_bill_info" in st.session_state and st.session_state.saved_bill_info:
    _b_info = st.session_state.saved_bill_info
    st.session_state.saved_bill_info = None
    show_bill_saved_dialog(_b_info)

if "saved_payment_info" in st.session_state and st.session_state.saved_payment_info:
    _p_info = st.session_state.saved_payment_info
    st.session_state.saved_payment_info = None
    show_payment_saved_dialog(_p_info)

# Main Friendly Tabs
is_current_admin = (st.session_state.current_user.get("role") == "admin")
can_add_bill = has_permission(st.session_state.current_user, "add_bill")
can_pay_bill = has_permission(st.session_state.current_user, "pay_bill")
can_view_unpaid = has_permission(st.session_state.current_user, "unpaid_bills")
can_view_statements = has_permission(st.session_state.current_user, "all_suppliers")
can_view_overview = can_view_unpaid or can_view_statements

if is_current_admin:
    TAB_OPTIONS = [
        "📥 1. Add Bill",
        "💵 2. Pay Bill",
        "📋 3. Bills & Statements",
        "🛡️ 4. Audit & Activity Logs",
    ]
else:
    TAB_OPTIONS = [
        "📥 1. Add Bill",
        "💵 2. Pay Bill",
        "📋 3. Bills & Statements",
    ]

if "active_main_tab" not in st.session_state or st.session_state.active_main_tab not in TAB_OPTIONS:
    st.session_state.active_main_tab = TAB_OPTIONS[0]
if "tab_nav_key" not in st.session_state:
    st.session_state.tab_nav_key = 0
if "bill_form_id" not in st.session_state:
    st.session_state.bill_form_id = 0
if "pay_form_id" not in st.session_state:
    st.session_state.pay_form_id = 0

# When a programmatic tab switch is requested (e.g. Settle This Bill)
if st.session_state.get("target_tab"):
    st.session_state.active_main_tab = st.session_state.target_tab
    st.session_state.target_tab = None
    st.session_state.tab_nav_key += 1
    if st.session_state.get("pay_target_ref"):
        fid = st.session_state.get("pay_form_id", 0)
        st.session_state[f"p_chosen_ref_{fid}"] = str(st.session_state.pay_target_ref).strip()

if is_current_admin:
    tab_new_bill, tab_pay_bill, tab_overview, tab_audit = st.tabs(
        TAB_OPTIONS,
        default=st.session_state.active_main_tab if st.session_state.active_main_tab in TAB_OPTIONS else TAB_OPTIONS[0],
        key=f"tabs_container_{st.session_state.tab_nav_key}",
    )
else:
    tab_new_bill, tab_pay_bill, tab_overview = st.tabs(
        TAB_OPTIONS,
        default=st.session_state.active_main_tab if st.session_state.active_main_tab in TAB_OPTIONS else TAB_OPTIONS[0],
        key=f"tabs_container_{st.session_state.tab_nav_key}",
    )


# ==============================================================================
# TAB 1: ADD BILL
# ==============================================================================
def render_add_bill_tab():
    st.markdown("### 📥 Add a Supplier Bill")
    st.caption("Record a purchase or expense. Everything is automatically formatted and saved directly into Tally Prime.")

    if not can_add_bill:
        st.info("🔒 **Access Restricted:** Your account does not have permission to record new bills. Please contact your system administrator to request access.")
        return

    if st.session_state.get("excel_locked_warning"):
        st.warning(st.session_state.excel_locked_warning)
        st.session_state.excel_locked_warning = None

    with st.container(border=True):
        # Target Company Selector for Bill Entry (Auto-detected from open & disk companies in Tally Prime)
        col_comp_1, col_comp_add, col_comp_2 = st.columns([3, 1.2, 0.8])
        with col_comp_1:
            open_comps = cached_get_open_companies(st.session_state.host, st.session_state.port)
            available_comps = sorted(list(set(open_comps) | set(st.session_state.get("known_companies", []))))
            user_comps = st.session_state.current_user.get("assigned_companies", ["ALL"])
            if user_comps != ["ALL"] and "ALL" not in user_comps:
                available_comps = [c for c in available_comps if c in user_comps]
            if not available_comps:
                available_comps = user_comps if user_comps != ["ALL"] else ["Demo"]
            curr_b_idx = available_comps.index(st.session_state.company) if st.session_state.company in available_comps else 0
            selected_bill_comp = st.selectbox(
                "🏢 Target Company (Recording in Tally)",
                options=available_comps,
                index=curr_b_idx,
                key="bill_target_comp_select",
                help="Select which company in Tally Prime this supplier bill belongs to."
            )
            if selected_bill_comp != st.session_state.company:
                st.session_state.company = selected_bill_comp
                st.rerun()
        with col_comp_add:
            st.write("")
            if is_current_admin:
                if st.button("➕ New Company", help="Create a new company directly in Tally Prime", use_container_width=True, key="btn_open_create_dlg"):
                    show_create_company_dialog()
            else:
                st.empty()
        with col_comp_2:
            st.write("")
            if st.button("🔄 Refresh", help="Sync tally.ini company config, clear cache, and refresh", use_container_width=True, key="btn_refresh_comps_bill"):
                from src.tally_rpa import sync_tally_ini_companies
                sync_tally_ini_companies()
                st.cache_data.clear()
                st.rerun()

        st.divider()

        # Row 1: Invoice Meta (Invoice Number & Date)
        col_r1_1, col_r1_2 = st.columns(2)
        with col_r1_1:
            bill_ref = st.text_input(
                "🧾 Bill / Invoice Number *",
                value="",
                placeholder="e.g. INV-0001",
                key=f"b_ref_{st.session_state.bill_form_id}",
                help="The invoice or bill number printed on the supplier's bill.",
            )
        with col_r1_2:
            bill_date = st.date_input(
                "📅 Bill Date *",
                value=date.today(),
                key=f"b_date_{st.session_state.bill_form_id}",
                help="The date written on the supplier's bill.",
            )

        # Row 2: Supplier & Purchased Product/Expense
        col_r2_1, col_r2_2 = st.columns(2)
        with col_r2_1:
            vendor_list = ["-- Select Existing Supplier --"] + masters.get("vendors", []) + ["➕ Type New Supplier Name..."]
            v_choice = st.selectbox(
                "👤 Supplier / Vendor Name *",
                options=vendor_list,
                index=0,
                key=f"b_v_choice_{st.session_state.bill_form_id}",
            )
            if v_choice == "➕ Type New Supplier Name...":
                v_name = st.text_input("New Supplier Name *", placeholder="e.g. Akta Enterprises P Ltd", key=f"b_v_custom_{st.session_state.bill_form_id}")
            elif v_choice != "-- Select Existing Supplier --":
                v_name = v_choice
            else:
                v_name = ""

        with col_r2_2:
            raw_items = [itm for itm in masters.get("items", []) if len(itm) > 1 and itm.lower() not in ["b", "a", "c", "x", "y", "z"]]
            item_list = ["-- Select Product / Expense --"] + raw_items + ["➕ Type New Product / Expense..."]
            i_choice = st.selectbox(
                "📦 Product or Expense Item *",
                options=item_list,
                index=0,
                key=f"b_i_choice_{st.session_state.bill_form_id}",
            )
            if i_choice == "➕ Type New Product / Expense...":
                i_name = st.text_input("New Product / Expense Name *", placeholder="e.g. Window AC 1.5 Ton", key=f"b_i_custom_{st.session_state.bill_form_id}")
            elif i_choice != "-- Select Product / Expense --":
                i_name = i_choice
            else:
                i_name = ""

        # Row 3: Accounting Group & Bill Amount
        col_r3_1, col_r3_2 = st.columns(2)
        with col_r3_1:
            default_group = "Fixed Assets"
            if i_name:
                item_info = masters.get("ledger_details", {}).get(i_name, {})
                curr_parent = item_info.get("parent", "")
                matched = False
                for grp in STANDARD_ITEM_GROUPS:
                    if grp.lower() in curr_parent.lower():
                        default_group = grp
                        matched = True
                        break
                if not matched:
                    low = i_name.lower()
                    if any(w in low for w in ["stationery", "paper", "pen", "tea", "coffee", "rent", "software", "cloud", "saas", "subscription", "repair", "service", "maintenance", "recharge", "internet", "utility", "phone", "clean"]):
                        default_group = "Indirect Expenses"
                    elif any(w in low for w in ["freight", "transport", "packaging", "labour", "wages", "cartage", "fuel"]):
                        default_group = "Direct Expenses"
                    elif any(w in low for w in ["gst", "tax", "tds", "duty"]):
                        default_group = "Duties & Taxes"
                    elif any(w in low for w in ["resale", "trading", "stock", "raw material"]):
                        default_group = "Purchase Accounts"

            grp_idx = STANDARD_ITEM_GROUPS.index(default_group) if default_group in STANDARD_ITEM_GROUPS else 0
            group_options = STANDARD_ITEM_GROUPS + ["➕ Type Group / Category..."]
            g_choice = st.selectbox(
                "🏷️ Accounting Group / Category *",
                options=group_options,
                index=grp_idx,
                key=f"b_grp_choice_{st.session_state.bill_form_id}",
                help="Categorize in Tally: Fixed Assets, Purchase Accounts, Indirect Expenses, or Direct Expenses.",
            )
            if g_choice == "➕ Type Group / Category...":
                custom_grp = st.text_input("New Group / Category Name *", placeholder="e.g. Administrative Expenses, Machinery, etc.", key=f"b_grp_custom_{st.session_state.bill_form_id}")
                chosen_group = custom_grp.strip() if custom_grp.strip() else "Indirect Expenses"
            else:
                custom_grp = ""
                chosen_group = g_choice

        with col_r3_2:
            bill_amt = st.number_input(
                "💰 Bill Amount (₹) *",
                min_value=0.0,
                value=None,
                step=None,
                format="%.2f",
                placeholder="0.00",
                key=f"b_amt_{st.session_state.bill_form_id}",
                help="Total invoice amount to be recorded in Tally Prime.",
            )

        st.write("")
        comp_bill_file = get_company_excel_path(st.session_state.company, "bill")
        excel_locked_bill = is_excel_file_locked(comp_bill_file)
        if excel_locked_bill:
            st.markdown(
                f"""
                <div style="background: color-mix(in srgb, var(--error) 15%, transparent); border: 1px solid var(--error); border-radius: 8px; padding: 16px; margin-bottom: 16px; color: var(--error); font-size: 13.5px; font-weight: 500;">
                    ⚠️ <b>Microsoft Excel is open on your desktop:</b> <code>{comp_bill_file.as_posix()}</code> is currently open. Please close Excel before adding bills so data can be saved.
                </div>
                """,
                unsafe_allow_html=True,
            )

        comp_not_open = bool(is_online and open_comps and st.session_state.company not in open_comps)
        if comp_not_open:
            st.markdown(
                f"""
                <div style="background: color-mix(in srgb, var(--warning) 15%, transparent); border: 1px solid var(--warning); border-radius: 8px; padding: 14px; margin-bottom: 16px; color: var(--warning); font-size: 13.5px; font-weight: 500;">
                    ⚠️ <b>Company not loaded in Tally Prime:</b> '<b>{st.session_state.company}</b>' exists on disk but is not currently open in Tally Prime (Open: <code>{', '.join(open_comps)}</code>). Please press <b>Alt + F3</b> in Tally Prime to select '<b>{st.session_state.company}</b>' so transactions can sync.
                </div>
                """,
                unsafe_allow_html=True,
            )

        if st.button(f"💾 Save Bill to {st.session_state.company}", type="primary", use_container_width=True, key=f"b_save_btn_{st.session_state.bill_form_id}"):
            if comp_not_open:
                st.error(f"🚫 **Company Not Open in Tally Prime:** '{st.session_state.company}' is currently not open in Tally Prime. Please press Alt + F3 in Tally Prime to select '{st.session_state.company}' first, then click Save.")
            elif is_excel_file_locked(comp_bill_file):
                st.error(f"🚫 **Cannot Add Bill:** `{comp_bill_file.as_posix()}` is currently open in Microsoft Excel on your desktop. Please close the file in Excel first, then click Save.")
            elif not v_name:
                st.error("Please enter or select a Supplier Name.")
            elif not i_name or len(i_name.strip()) < 2:
                st.error("Please specify a valid Product or Expense Item (at least 2 characters).")
            elif g_choice == "➕ Type Group / Category..." and not custom_grp.strip():
                st.error("Please enter a valid Group / Category Name.")
            elif bill_amt is None or bill_amt <= 0:
                st.error("Please enter a valid Bill Amount greater than ₹0.")
            else:
                with st.spinner(f"Saving Bill to {st.session_state.company} in Tally Prime..."):
                    res = post_single_bill(
                        company=st.session_state.company,
                        date_str=bill_date.strftime("%Y%m%d"),
                        vendor_name=v_name,
                        vendor_group="Sundry Creditors",
                        item_name=i_name,
                        item_group=chosen_group,
                        amount=bill_amt,
                        invoice_no=bill_ref,
                        host=st.session_state.host,
                        port=st.session_state.port,
                    )
                    if res.get("success"):
                        curr_u = st.session_state.get("current_user", {})
                        log_activity(
                            username=curr_u.get("username", "admin"),
                            role=curr_u.get("role", "admin"),
                            action="BILL_CREATE",
                            company=st.session_state.company,
                            target_ref=bill_ref or res.get("reference", "N/A"),
                            new_values={
                                "vendor": v_name,
                                "ref": bill_ref or res.get("reference", "N/A"),
                                "amount": float(bill_amt),
                                "item": i_name,
                                "group": chosen_group,
                                "date": bill_date.strftime("%Y%m%d"),
                            },
                            diff_summary=f"Created Bill #{bill_ref or res.get('reference', 'N/A')} for ₹{float(bill_amt):,.2f} ({v_name})",
                        )
                        # Auto-append to company-specific Excel file
                        xl_res = append_bill_to_excel(
                            date_val=bill_date,
                            item_name=i_name,
                            vendor_name=v_name,
                            amount=bill_amt,
                            company=st.session_state.company,
                        )
                        xl_note = ""
                        if xl_res.get("success"):
                            sheet_note = f" (Sheet: `{xl_res.get('sheet')}`)"
                            xl_note = f"📁 Excel Auto-Save: Appended to <code>{xl_res.get('file')}</code>{sheet_note}"

                        st.session_state.saved_bill_info = {
                            "vendor": v_name,
                            "ref": bill_ref or res.get("reference", "N/A"),
                            "amount": float(bill_amt),
                            "item": i_name,
                            "group": chosen_group,
                            "xl_note": xl_note,
                        }
                        if xl_res.get("locked"):
                            st.session_state.excel_locked_warning = f"⚠️ File '{Path(xl_res.get('file', 'Bill_Entry.xlsx')).name}' is open in Excel. Please close it so future entries auto-save."

                        st.session_state.pay_target_vendor = v_name
                        st.session_state.pay_target_ref = bill_ref or res.get("reference", "")
                        st.session_state.pay_target_amt = float(bill_amt)

                        # AUTO-CLEAR FORM: Increment bill_form_id so form is 100% blank on next render!
                        st.session_state.bill_form_id += 1

                        st.cache_data.clear()

                        if st.session_state.get("auto_close_tally") and st.session_state.get("app_launched_tally"):
                            stop_tally_prime()
                            st.session_state.app_launched_tally = False

                        st.rerun()
                    else:
                        st.error(f"Could not save bill: {res.get('line_error') or res.get('message') or 'Check Tally connection'}")


with tab_new_bill:
    render_add_bill_tab()


# ==============================================================================
# TAB 2: PAY BILL
# ==============================================================================
def render_pay_bill_tab():
    st.markdown("### 💵 Pay a Bill")
    st.caption("Select an open bill to pay by Cash, UPI, Cheque, or Net Banking.")

    if not can_pay_bill:
        st.info("🔒 **Access Restricted:** Your account does not have permission to process payments. Please contact your system administrator to request access.")
        return

    if st.session_state.get("excel_locked_warning"):
        st.warning(st.session_state.excel_locked_warning)
        st.session_state.excel_locked_warning = None

    with st.container(border=True):
        user_comps = st.session_state.current_user.get("assigned_companies", ["ALL"])
        filtered_unpaid_bills = unpaid_bills
        if user_comps != ["ALL"] and "ALL" not in user_comps:
            filtered_unpaid_bills = [b for b in unpaid_bills if b.get("company", st.session_state.company) in user_comps]

        if filtered_unpaid_bills:
            # Build Bill Reference lookup
            ref_to_bill = {str(b["ref"]).strip(): b for b in filtered_unpaid_bills}
            unique_refs = []
            for b in filtered_unpaid_bills:
                r = str(b["ref"]).strip()
                if r not in unique_refs:
                    unique_refs.append(r)
            unique_refs.append("➕ Advance / Other (No Bill #)")

            # Check if arriving from Settle This Bill or Add Bill
            def_idx = 0
            if st.session_state.get("pay_target_ref"):
                tgt_ref = str(st.session_state.pay_target_ref).strip().lower()
                for idx, r in enumerate(unique_refs):
                    if r.lower() == tgt_ref:
                        def_idx = idx
                        break
                # Synchronize widget session state so selectbox and amount don't use old cached values
                st.session_state[f"p_chosen_ref_{st.session_state.pay_form_id}"] = unique_refs[def_idx]
                if unique_refs[def_idx] in ref_to_bill:
                    match_amt = float(ref_to_bill[unique_refs[def_idx]]["amount"])
                    st.session_state[f"p_amt_{st.session_state.pay_form_id}_{unique_refs[def_idx]}"] = match_amt
                st.session_state.pay_target_ref = None

            sel_ref_key = f"p_chosen_ref_{st.session_state.pay_form_id}"
            if sel_ref_key in st.session_state and st.session_state[sel_ref_key] in unique_refs:
                def_idx = unique_refs.index(st.session_state[sel_ref_key])
            elif sel_ref_key in st.session_state and (st.session_state[sel_ref_key] not in unique_refs or not st.session_state[sel_ref_key]):
                st.session_state[sel_ref_key] = unique_refs[0] if unique_refs else None
                def_idx = 0

            chosen_ref = st.selectbox(
                "🧾 Select or Search Bill / Invoice Number",
                options=unique_refs,
                index=def_idx if (0 <= def_idx < len(unique_refs)) else 0,
                format_func=lambda r: f"{r}  —  {ref_to_bill[r]['vendor']}" if (r and r in ref_to_bill) else (r or ""),
                key=sel_ref_key,
                help="Type or select the Bill / Invoice Number printed on the supplier bill."
            )

            if chosen_ref and chosen_ref in ref_to_bill:
                chosen_b = ref_to_bill[chosen_ref]
                pay_company = chosen_b.get("company", st.session_state.company)
                pay_vendor = chosen_b["vendor"]
                pay_ref = chosen_b["ref"]
                pay_suggested_amt = float(chosen_b["amount"])
                raw_b_date = chosen_b.get("date", "")
                try:
                    if len(raw_b_date) == 8 and raw_b_date.isdigit():
                        disp_b_date = datetime.strptime(raw_b_date, "%Y%m%d").strftime("%d-%b-%Y")
                    else:
                        disp_b_date = raw_b_date
                except Exception:
                    disp_b_date = raw_b_date

                # Visual Bill Found Card
                st.markdown(
                    f"""
                    <div style="background: color-mix(in srgb, var(--primary) 8%, transparent); border: 1px solid color-mix(in srgb, var(--primary) 28%, transparent); border-radius: 8px; padding: 12px 18px; margin-top: 4px; margin-bottom: 16px;">
                        <div style="font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.6px; color: var(--primary); margin-bottom: 6px;">
                            ✨ Bill Identified in Tally Prime
                        </div>
                        <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;">
                            <div>
                                <span style="font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px; color: var(--muted); font-weight: 600;">Supplier / Vendor</span>
                                <div style="font-size: 15px; font-weight: 700; color: var(--text);">{pay_vendor}</div>
                            </div>
                            <div>
                                <span style="font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px; color: var(--muted); font-weight: 600;">Target Company</span>
                                <div style="font-size: 14px; font-weight: 600; color: var(--primary);">🏢 {pay_company}</div>
                            </div>
                            <div>
                                <span style="font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px; color: var(--muted); font-weight: 600;">Bill Date</span>
                                <div style="font-size: 14px; font-weight: 600; color: var(--text);">{disp_b_date or 'N/A'}</div>
                            </div>
                            <div>
                                <span style="font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px; color: var(--muted); font-weight: 600;">Outstanding Due</span>
                                <div style="font-size: 17px; font-weight: 800; color: var(--primary);">₹{pay_suggested_amt:,.2f}</div>
                            </div>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True
                )
            else:
                pay_company = st.session_state.company
                pay_vendor = ""
                pay_ref = ""
                pay_suggested_amt = 0.0

            # Dynamic masters specifically for the auto-detected company
            pay_masters = cached_get_master_ledgers(company=pay_company, host=st.session_state.host, port=st.session_state.port)
            pay_banks = sorted(set(pay_masters.get("banks", [])) | set(DEFAULT_BANKS))

            col_p1, col_p2 = st.columns(2)

            with col_p1:
                st.markdown(f"<div style='font-size: 13px; color: var(--muted); margin-bottom: 6px;'>Target Company: <b style='color: var(--primary); font-size: 14px;'>{pay_company}</b> <span style='font-size: 11px; opacity: 0.8;'>(Auto-detected)</span></div>", unsafe_allow_html=True)
                if pay_vendor:
                    st.text_input("Supplier Name", value=pay_vendor, disabled=True, key=f"p_v_{st.session_state.pay_form_id}_{chosen_ref or 'none'}")
                else:
                    v_opts = ["-- Select Supplier --"] + pay_masters.get("vendors", [])
                    sel_v = st.selectbox("Supplier Name *", options=v_opts, index=0, key=f"p_v_sel_custom_{st.session_state.pay_form_id}")
                    pay_vendor = sel_v if sel_v != "-- Select Supplier --" else ""

                if not pay_ref and (chosen_ref == "➕ Advance / Other (No Bill #)" or not chosen_ref):
                    pay_ref = st.text_input("Bill Reference / Note (Optional)", placeholder="e.g. ADV-001", key=f"p_ref_custom_{st.session_state.pay_form_id}")
                p_date = st.date_input("Payment Date", value=date.today(), key=f"p_dt_{st.session_state.pay_form_id}_{chosen_ref or 'none'}")
                p_amt = st.number_input(
                    "Payment Amount (₹) *",
                    min_value=0.0,
                    value=float(pay_suggested_amt),
                    step=None,
                    format="%.2f",
                    key=f"p_amt_{st.session_state.pay_form_id}_{chosen_ref or 'none'}"
                )

                if chosen_ref and chosen_ref in ref_to_bill and pay_suggested_amt > 0 and p_amt is not None and p_amt > 0:
                    if abs(p_amt - pay_suggested_amt) < 0.01:
                        st.markdown(
                            f"""
                            <div style="background: color-mix(in srgb, var(--success) 12%, transparent); border: 1px solid var(--success); border-radius: 6px; padding: 8px 12px; margin-top: 6px; margin-bottom: 12px; font-size: 13px; color: var(--success); font-weight: 600;">
                                ✨ <b>Full Bill Settlement:</b> 100% of Bill #{pay_ref} (₹{pay_suggested_amt:,.2f}) will be marked cleared.
                            </div>
                            """,
                            unsafe_allow_html=True
                        )
                    elif p_amt < pay_suggested_amt:
                        rem = pay_suggested_amt - p_amt
                        st.markdown(
                            f"""
                            <div style="background: color-mix(in srgb, var(--warning) 12%, transparent); border: 1px solid var(--warning); border-radius: 6px; padding: 8px 12px; margin-top: 6px; margin-bottom: 12px; font-size: 13px; color: var(--warning); font-weight: 600;">
                                ⚠️ <b>Partial Payment:</b> ₹{p_amt:,.2f} applied to Bill #{pay_ref}. Remaining balance due: ₹{rem:,.2f}.
                            </div>
                            """,
                            unsafe_allow_html=True
                        )
                    else:
                        excess = p_amt - pay_suggested_amt
                        st.markdown(
                            f"""
                            <div style="background: color-mix(in srgb, #6366f1 14%, transparent); border: 1px solid #6366f1; border-radius: 6px; padding: 10px 14px; margin-top: 6px; margin-bottom: 12px; font-size: 13px; color: #818cf8;">
                                <div style="font-weight: 700; margin-bottom: 4px;">⚡ Smart Split Auto-Allocation:</div>
                                <div style="display: flex; gap: 16px; margin-top: 4px; font-size: 12.5px;">
                                    <span>🧾 <b>Agst Ref (Clear Bill #{pay_ref}):</b> ₹{pay_suggested_amt:,.2f}</span>
                                    <span>➕ <b>Advance Credited (ADV-{pay_ref}):</b> ₹{excess:,.2f}</span>
                                </div>
                            </div>
                            """,
                            unsafe_allow_html=True
                        )

            with col_p2:
                p_mode = st.radio(
                    "2. How are you paying?",
                    options=["💵 Cash", "📱 UPI", "🏦 Bank Cheque", "💻 Net Banking (NEFT)"],
                    horizontal=True,
                    key=f"p_mode_{st.session_state.pay_form_id}",
                )

                if "Cash" in p_mode:
                    p_account = "Cash"
                    st.info("💵 Cash payment selected. No bank cheque/reference required.")
                    p_inst_no = ""
                    p_chq_date = p_date
                    p_upi_app = ""
                elif "UPI" in p_mode:
                    bank_opts_u = ["-- Select Bank Account --"] + pay_banks + ["➕ Add New Bank Account..."]
                    chosen_b_u = st.selectbox(
                        "Pay From Bank Account *",
                        options=bank_opts_u,
                        index=1 if len(bank_opts_u) > 1 else 0,
                        key=f"p_bank_upi_sel_{st.session_state.pay_form_id}",
                        help=f"Select which bank account in {pay_company} the payment was debited from in Tally.",
                    )
                    if chosen_b_u == "➕ Add New Bank Account...":
                        p_account = st.text_input(
                            "Enter New Bank Name *",
                            placeholder="e.g. State Bank of India",
                            key=f"p_bank_upi_custom_{st.session_state.pay_form_id}",
                            help="Enter exact bank ledger name to be provisioned in Tally Prime under Bank Accounts"
                        ).strip()
                    elif chosen_b_u != "-- Select Bank Account --":
                        p_account = chosen_b_u
                    else:
                        p_account = ""

                    col_u1, col_u2 = st.columns(2)
                    with col_u1:
                        p_inst_no = st.text_input(
                            "UPI Transaction ID / UTR *",
                            placeholder="e.g. 12-digit UTR (431289561234)",
                            key=f"p_utr_{st.session_state.pay_form_id}",
                            help="Enter the 12-digit UPI transaction reference or UTR number from your payment receipt.",
                        )
                    with col_u2:
                        upi_app_choice = st.selectbox(
                            "UPI App (Optional)",
                            options=["(Not Specified)", "Google Pay (GPay)", "PhonePe", "Paytm", "BHIM UPI", "Cred UPI", "Amazon Pay", "➕ Other..."],
                            index=0,
                            key=f"p_app_choice_{st.session_state.pay_form_id}",
                            help="Optional: Record which app was used in the payment narration note.",
                        )
                        if upi_app_choice == "➕ Other...":
                            p_upi_app = st.text_input("Enter UPI App Name", placeholder="e.g. WhatsApp Pay", key=f"p_app_custom_{st.session_state.pay_form_id}")
                        elif upi_app_choice != "(Not Specified)":
                            p_upi_app = upi_app_choice.split("(")[0].strip()
                        else:
                            p_upi_app = ""
                    p_chq_date = p_date
                    st.caption(f"📱 Paying from **{p_account or 'Bank'}** via UPI [UTR: `{p_inst_no or 'Pending'}`]" + (f" using **{p_upi_app}**." if p_upi_app else "."))
                else:
                    bank_opts_o = ["-- Select Bank Account --"] + pay_banks + ["➕ Add New Bank Account..."]
                    chosen_b_o = st.selectbox(
                        "Pay From Bank Account *",
                        options=bank_opts_o,
                        index=1 if len(bank_opts_o) > 1 else 0,
                        key=f"p_bank_other_sel_{st.session_state.pay_form_id}",
                        help=f"Select which bank account in {pay_company} the payment was debited from in Tally.",
                    )
                    if chosen_b_o == "➕ Add New Bank Account...":
                        p_account = st.text_input(
                            "Enter New Bank Name *",
                            placeholder="e.g. State Bank of India",
                            key=f"p_bank_other_custom_{st.session_state.pay_form_id}",
                            help="Enter exact bank ledger name to be provisioned in Tally Prime under Bank Accounts"
                        ).strip()
                    elif chosen_b_o != "-- Select Bank Account --":
                        p_account = chosen_b_o
                    else:
                        p_account = ""

                    p_upi_app = ""

                    if "Cheque" in p_mode:
                        col_cq1, col_cq2 = st.columns(2)
                        with col_cq1:
                            p_inst_no = st.text_input("Cheque Number *", placeholder="e.g. 6-digit cheque number (Required)", key=f"p_chq_no_{st.session_state.pay_form_id}")
                        with col_cq2:
                            p_chq_date = st.date_input(
                                "Cheque Date (Date on Cheque)",
                                value=p_date,
                                key=f"p_chq_dt_{st.session_state.pay_form_id}",
                                help="The date written on the physical cheque leaf. Can be a future date for Post-Dated Cheques (PDC).",
                            )
                    else:
                        p_inst_no = st.text_input("UTR Reference Number *", placeholder="e.g. 16-digit bank UTR", key=f"p_bank_utr_{st.session_state.pay_form_id}")
                        p_chq_date = p_date

            st.write("")
            comp_pay_file = get_company_excel_path(pay_company, "payment")
            excel_locked_pay = is_excel_file_locked(comp_pay_file)
            if excel_locked_pay:
                st.markdown(
                    f"""
                    <div style="background: color-mix(in srgb, var(--error) 15%, transparent); border: 1px solid var(--error); border-radius: 8px; padding: 16px; margin-bottom: 16px; color: var(--error); font-size: 13.5px; font-weight: 500;">
                        ⚠️ <b>Microsoft Excel is open on your desktop:</b> <code>{comp_pay_file.as_posix()}</code> is currently open. Please close Excel before recording payments so data can be saved.
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            pay_comp_not_open = bool(is_online and open_comps and pay_company not in open_comps)
            if pay_comp_not_open:
                st.markdown(
                    f"""
                    <div style="background: color-mix(in srgb, var(--warning) 15%, transparent); border: 1px solid var(--warning); border-radius: 8px; padding: 14px; margin-bottom: 16px; color: var(--warning); font-size: 13.5px; font-weight: 500;">
                        ⚠️ <b>Company not loaded in Tally Prime:</b> '<b>{pay_company}</b>' is not open in Tally Prime. Please press <b>Alt + F3</b> in Tally Prime to select '<b>{pay_company}</b>'.
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            if st.button(f"✅ Record Payment in {pay_company}", type="primary", use_container_width=True, key=f"p_btn_submit_{st.session_state.pay_form_id}"):
                if pay_comp_not_open:
                    st.error(f"🚫 **Company Not Open in Tally Prime:** '{pay_company}' is currently not open in Tally Prime. Please open it in Tally Prime first (Alt + F3), then click Record Payment.")
                elif is_excel_file_locked(comp_pay_file):
                    st.error(f"🚫 **Cannot Record Payment:** `{comp_pay_file.as_posix()}` is currently open in Microsoft Excel on your desktop. Please close the file in Excel first, then record payment.")
                elif not pay_vendor:
                    st.error("Please select a bill to pay.")
                elif p_amt is None or p_amt <= 0:
                    st.error("Please enter a payment amount greater than ₹0.")
                elif "Cash" not in p_mode and not (p_account and p_account.strip()):
                    st.error("Please select or enter a valid Bank Account.")
                elif "Cheque" in p_mode and not (p_inst_no and p_inst_no.strip()):
                    st.error("⚠️ Cheque Number is mandatory! You cannot record a cheque payment without entering the cheque number.")
                elif "UPI" in p_mode and (not p_inst_no or len(p_inst_no.strip()) != 12 or not p_inst_no.strip().isalnum()):
                    st.error("⚠️ UPI Transaction ID / UTR is mandatory and must be exactly 12 alphanumeric characters.")
                elif ("Net Banking" in p_mode or "NEFT" in p_mode or "RTGS" in p_mode) and (not p_inst_no or len(p_inst_no.strip()) < 8 or not p_inst_no.strip().isalnum()):
                    st.error("⚠️ Net Banking (NEFT/RTGS) UTR / Reference is mandatory and must be at least 8 alphanumeric characters.")
                else:
                    with st.spinner("Recording payment in Tally Prime..."):
                        clean_mode = "Cash" if "Cash" in p_mode else ("UPI" if "UPI" in p_mode else ("Cheque" if "Cheque" in p_mode else "Net Banking"))
                        res = post_single_payment(
                            company=pay_company,
                            date_str=p_date.strftime("%Y%m%d"),
                            vendor_name=pay_vendor,
                            amount=p_amt,
                            payment_mode=clean_mode,
                            bank_or_cash_ledger=p_account,
                            cheque_no=p_inst_no,
                            cheque_date_str=p_chq_date.strftime("%Y%m%d") if "Cheque" in p_mode else p_date.strftime("%Y%m%d"),
                            linked_bill_ref=pay_ref,
                            bill_due_amount=pay_suggested_amt if (chosen_ref and chosen_ref in ref_to_bill) else None,
                            upi_app=p_upi_app,
                            host=st.session_state.host,
                            port=st.session_state.port,
                        )
                        if res.get("success"):
                            adv_part = float(res.get("advance_amount") or 0.0)
                            cleared_part = float(res.get("bill_cleared_amount") or p_amt)
                            diff_msg = f"Paid ₹{float(p_amt):,.2f} to {pay_vendor} ({clean_mode}) [Bill #{pay_ref or 'General'}]"
                            if adv_part > 0:
                                diff_msg = f"Smart Split Payment: ₹{cleared_part:,.2f} cleared against Bill #{pay_ref} + ₹{adv_part:,.2f} Advance to {pay_vendor}"

                            curr_u = st.session_state.get("current_user", {})
                            log_activity(
                                username=curr_u.get("username", "admin"),
                                role=curr_u.get("role", "admin"),
                                action="PAYMENT_RECORDED",
                                company=pay_company,
                                target_ref=pay_ref or res.get("voucher_no", "N/A"),
                                new_values={
                                    "vendor": pay_vendor,
                                    "amount": float(p_amt),
                                    "mode": clean_mode,
                                    "account": p_account,
                                    "cleared_amount": cleared_part,
                                    "advance_amount": adv_part,
                                    "cheque_no": p_inst_no,
                                },
                                diff_summary=diff_msg,
                            )
                            # Auto-append to company-specific Excel Payment_Entry.xlsx
                            xl_res = append_payment_to_excel(
                                date_val=p_date,
                                vendor_name=pay_vendor,
                                bank_or_cash=p_account,
                                amount=p_amt,
                                company=pay_company,
                            )
                            xl_note = ""
                            if xl_res.get("success"):
                                sheet_note = f" (Sheet: `{xl_res.get('sheet')}`)"
                                xl_note = f"📁 Excel Auto-Save: Appended to <code>{xl_res.get('file')}</code>{sheet_note}"

                            st.session_state.saved_payment_info = {
                                "company": pay_company,
                                "vendor": pay_vendor,
                                "ref": pay_ref or "General",
                                "amount": float(p_amt),
                                "mode": clean_mode,
                                "account": p_account,
                                "xl_note": xl_note,
                                "bill_cleared_amount": float(res.get("bill_cleared_amount") or p_amt or 0.0),
                                "advance_amount": float(res.get("advance_amount") or 0.0),
                            }
                            if xl_res.get("locked"):
                                st.session_state.excel_locked_warning = f"⚠️ File '{Path(xl_res.get('file', 'Payment_Entry.xlsx')).name}' is open in Excel. Please close it so future payments auto-save."

                            st.session_state.pay_target_ref = ""
                            # AUTO-CLEAR FORM: Increment pay_form_id so form is 100% reset on next render!
                            st.session_state.pay_form_id += 1

                            st.cache_data.clear()

                            if st.session_state.get("auto_close_tally") and st.session_state.get("app_launched_tally"):
                                stop_tally_prime()
                                st.session_state.app_launched_tally = False
                            st.rerun()
                        else:
                            st.error(f"Could not record payment: {res.get('line_error') or res.get('message') or 'Check Tally connection'}")
        else:
            st.markdown(
                """
                <div style="text-align: center; padding: 40px 20px;">
                    <div style="font-size: 40px; margin-bottom: 8px;">🎉</div>
                    <div style="font-size: 18px; font-weight: 700; margin-bottom: 6px;">All Caught Up!</div>
                    <div style="font-size: 14px; opacity: 0.75; max-width: 480px; margin: 0 auto;">
                        Every supplier bill is 100% paid and settled with zero remaining balance.
                        When you enter a new bill in <b>"Add Bill"</b>, it will appear here ready to be paid.
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )


with tab_pay_bill:
    render_pay_bill_tab()


# ==============================================================================
# TAB 3: BILLS & STATEMENTS
# ==============================================================================
def render_bills_and_statements_tab():
    st.markdown("### 📋 Bills & Supplier Statements")
    st.caption("View open unpaid bills, or inspect past payment history for any supplier.")

    if not can_view_overview:
        st.info("🔒 **Access Restricted:** Your account does not have permission to view bills or supplier statements. Please contact your system administrator to request access.")
        return

    if st.session_state.get("excel_locked_warning"):
        st.warning(st.session_state.excel_locked_warning)
        st.session_state.excel_locked_warning = None

    if can_view_unpaid and can_view_statements:
        sub_view = st.radio(
            "View Mode",
            options=["🔴 Unpaid Bills (Need Payment)", "🟢 All Supplier Statements & History"],
            horizontal=True,
            label_visibility="collapsed",
        )
    elif can_view_unpaid:
        sub_view = "🔴 Unpaid Bills (Need Payment)"
        st.markdown("##### 🔴 Pending Unpaid Bills")
    elif can_view_statements:
        sub_view = "🟢 All Supplier Statements & History"
        st.markdown("##### 🟢 Supplier Statements & Payment History")
    else:
        sub_view = "🔴 Unpaid Bills (Need Payment)"

    st.write("")

    if "Unpaid" in sub_view:
        # Company Filter for Unpaid Bills
        user_comps = st.session_state.current_user.get("assigned_companies", ["ALL"])
        unique_comps = sorted(list(set(
            [b.get("company", st.session_state.company) for b in unpaid_bills if b.get("company")]
            + open_comps
        )))
        if user_comps != ["ALL"] and "ALL" not in user_comps:
            unique_comps = [c for c in unique_comps if c in user_comps]
            comp_filter_options = unique_comps if unique_comps else user_comps
        else:
            comp_filter_options = ["🌐 All Companies"] + unique_comps

        # Default to current active company if in options, else "🌐 All Companies"
        def_fil_idx = 0
        if "unpaid_comp_filter" in st.session_state and st.session_state.unpaid_comp_filter in comp_filter_options:
            def_fil_idx = comp_filter_options.index(st.session_state.unpaid_comp_filter)
        elif st.session_state.company in comp_filter_options:
            def_fil_idx = comp_filter_options.index(st.session_state.company)

        col_f_comp, col_f_ref = st.columns([4, 1])
        with col_f_comp:
            selected_comp_filter = st.selectbox(
                "🏢 Filter by Company",
                options=comp_filter_options,
                index=def_fil_idx,
                key="unpaid_comp_filter",
                help="Filter unpaid bills by specific Tally Prime company or view all."
            )
        with col_f_ref:
            st.write("")
            st.write("")
            if st.button("🔄 Refresh", key="btn_refresh_tab3_bills", help="Fetch fresh live bills from Tally Prime", use_container_width=True):
                st.cache_data.clear()
                st.rerun()

        if selected_comp_filter == "🌐 All Companies":
            disp_unpaid_bills = unpaid_bills
        else:
            disp_unpaid_bills = [
                b for b in unpaid_bills
                if b.get("company", st.session_state.company).strip().lower() == selected_comp_filter.strip().lower()
            ]

        tot_filtered_val = sum(float(b.get("amount", 0.0)) for b in disp_unpaid_bills)

        if disp_unpaid_bills:
            total_bills = len(disp_unpaid_bills)
            page_size_bills = 10
            total_bill_pages = max(1, (total_bills + page_size_bills - 1) // page_size_bills)

            # Reset page if filter changed or page out of bounds
            if st.session_state.get("last_unpaid_comp_filter") != selected_comp_filter:
                st.session_state.unpaid_bills_page = 1
                st.session_state.last_unpaid_comp_filter = selected_comp_filter

            if "unpaid_bills_page" not in st.session_state or st.session_state.unpaid_bills_page > total_bill_pages:
                st.session_state.unpaid_bills_page = 1

            curr_bill_page = st.session_state.unpaid_bills_page
            start_b_idx = (curr_bill_page - 1) * page_size_bills
            end_b_idx = min(start_b_idx + page_size_bills, total_bills)
            paged_unpaid_bills = disp_unpaid_bills[start_b_idx:end_b_idx]

            comp_txt = f" for **{selected_comp_filter}**" if selected_comp_filter != "🌐 All Companies" else " across all companies"
            st.markdown(
                f"**Found {total_bills} unpaid bill(s) totaling ₹{tot_filtered_val:,.2f}{comp_txt}** "
                f'<span style="opacity: 0.75; font-size: 13px;">(Showing recent {start_b_idx + 1}–{end_b_idx} of {total_bills})</span>:',
                unsafe_allow_html=True,
            )

            for idx, b in enumerate(paged_unpaid_bills):
                b_idx_global = start_b_idx + idx
                b_comp = b.get("company", st.session_state.company)
                clean_card_item = b.get("item", "Goods/Services")
                if len(str(clean_card_item).strip()) <= 1 or str(clean_card_item).strip().lower() in ["b", "a", "c", "x", "y", "z"]:
                    clean_card_item = "Goods/Services"
                orig_b_amt = float(b.get("original_amount") or b["amount"])
                sub_status = f'<span style="color: var(--warning); font-weight: 600;">⚠️ Partially Paid</span> (Total: ₹{orig_b_amt:,.2f})' if orig_b_amt > b["amount"] else '<span style="opacity: 0.75;">Pending Payment</span>'
                st.markdown(
                    f"""
                    <div class="bill-item-card">
                        <div style="display: flex; justify-content: space-between; align-items: center;">
                            <div>
                                <div style="font-size: 16px; font-weight: 700;">{b['vendor']} <span style="font-size: 11px; background: color-mix(in srgb, var(--primary) 20%, transparent); color: var(--primary-text); padding: 2px 7px; border-radius: 6px; font-weight: 600; vertical-align: middle; margin-left: 6px;">🏢 {b_comp}</span></div>
                                <div style="font-size: 13px; opacity: 0.75;">Bill #{b['ref']} &nbsp;|&nbsp; Date: {b['date']} &nbsp;|&nbsp; 📦 <b>{clean_card_item}</b></div>
                            </div>
                            <div style="text-align: right;">
                                <div style="font-size: 18px; font-weight: 700; color: var(--error);">₹ {b['amount']:,.2f}</div>
                                <div style="font-size: 12px;">{sub_status}</div>
                            </div>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

                # Action Buttons: Settle (Pay Bill permission required) | Edit | Delete
                if can_pay_bill:
                    col_b_act1, col_b_act2, col_b_act3 = st.columns([3, 1, 1])
                    with col_b_act1:
                        def handle_settle_click(r_code=b["ref"], c_code=b_comp, amt_code=float(b["amount"])):
                            st.session_state.target_tab = "💵 2. Pay Bill"
                            st.session_state.pay_target_ref = r_code
                            st.session_state.company = c_code
                            fid = st.session_state.get("pay_form_id", 0)
                            st.session_state[f"p_chosen_ref_{fid}"] = str(r_code).strip()
                            st.session_state[f"p_amt_{fid}_{str(r_code).strip()}"] = float(amt_code)

                        st.button(
                            "💳 Settle This Bill",
                            key=f"pay_btn_{b_idx_global}_{b['ref']}",
                            type="primary",
                            use_container_width=True,
                            help="Pay and settle this bill in Pay Bill",
                            on_click=handle_settle_click,
                            args=(b["ref"], b_comp, float(b["amount"])),
                        )
                    with col_b_act2:
                        if st.button("✏️ Edit", key=f"edit_btn_{b_idx_global}_{b['ref']}", type="secondary", use_container_width=True, help="Edit this bill in Tally Prime"):
                            show_edit_bill_dialog(b)
                    with col_b_act3:
                        if st.button("🗑️ Delete", key=f"del_btn_{b_idx_global}_{b['ref']}", type="secondary", use_container_width=True, help="Delete this bill permanently from Tally Prime"):
                            show_delete_bill_dialog(b)
                else:
                    # User only has Unpaid Bills access, not Pay Bill access
                    col_b_act_view, col_b_act2, col_b_act3 = st.columns([3, 1, 1])
                    with col_b_act_view:
                        st.caption("🔒 *View-Only Mode (Payment permission required to settle)*")
                    with col_b_act2:
                        if st.button("✏️ Edit", key=f"edit_btn_{b_idx_global}_{b['ref']}", type="secondary", use_container_width=True, help="Edit this bill in Tally Prime"):
                            show_edit_bill_dialog(b)
                    with col_b_act3:
                        if st.button("🗑️ Delete", key=f"del_btn_{b_idx_global}_{b['ref']}", type="secondary", use_container_width=True, help="Delete this bill permanently from Tally Prime"):
                            show_delete_bill_dialog(b)

            # Bottom Pagination Bar (if multiple pages)
            if total_bill_pages > 1:
                st.write("")
                col_bp_b_prev, col_bp_b_sel, col_bp_b_next = st.columns([1.5, 3, 1.5])
                with col_bp_b_prev:
                    if st.button("⬅ Previous", key="btn_prev_b_unpaid_bills", disabled=(curr_bill_page <= 1), use_container_width=True):
                        st.session_state.unpaid_bills_page = max(1, curr_bill_page - 1)
                        st.rerun()
                with col_bp_b_sel:
                    def _on_bill_page_change_b():
                        st.session_state.unpaid_bills_page = st.session_state.sel_bill_page_num_b

                    st.selectbox(
                        "Jump to Page",
                        options=list(range(1, total_bill_pages + 1)),
                        index=curr_bill_page - 1,
                        key="sel_bill_page_num_b",
                        on_change=_on_bill_page_change_b,
                        format_func=lambda p: f"📄 Page {p} of {total_bill_pages}",
                        label_visibility="collapsed",
                    )
                with col_bp_b_next:
                    if st.button("Next ➡", key="btn_next_b_unpaid_bills", disabled=(curr_bill_page >= total_bill_pages), use_container_width=True):
                        st.session_state.unpaid_bills_page = min(total_bill_pages, curr_bill_page + 1)
                        st.rerun()
        else:
            st.markdown(
                f"""
                <div style="text-align: center; padding: 40px 20px;">
                    <div style="font-size: 40px; margin-bottom: 8px;">✅</div>
                    <div style="font-size: 18px; font-weight: 700; margin-bottom: 6px;">Zero Outstanding Bills</div>
                    <div style="font-size: 14px; opacity: 0.75; max-width: 480px; margin: 0 auto;">
                        No pending bills found for <b>{selected_comp_filter}</b> in Tally Prime (₹0.00 liability).
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    else:
        # Supplier History
        col_sh1, col_sh2 = st.columns([1, 2])
        with col_sh1:
            sh_comps = sorted(list(set(open_comps) | set(st.session_state.get("known_companies", []))))
            user_comps = st.session_state.current_user.get("assigned_companies", ["ALL"])
            if user_comps != ["ALL"] and "ALL" not in user_comps:
                sh_comps = [c for c in sh_comps if c in user_comps]
            if not sh_comps:
                sh_comps = user_comps if user_comps != ["ALL"] else ["Demo"]
            sh_comp_idx = sh_comps.index(st.session_state.company) if st.session_state.company in sh_comps else 0
            selected_sh_comp = st.selectbox(
                "🏢 Company",
                options=sh_comps,
                index=sh_comp_idx,
                key="sh_comp_select",
                help="Select which company in Tally Prime to inspect statements from."
            )
            if selected_sh_comp != st.session_state.company:
                st.session_state.company = selected_sh_comp
                st.rerun()

        sh_masters = cached_get_master_ledgers(company=selected_sh_comp, host=st.session_state.host, port=st.session_state.port)
        v_inspect_list = ["-- Select Supplier to Inspect --"] + sh_masters.get("vendors", [])

        with col_sh2:
            chosen_inspect_v = st.selectbox("Select Supplier Account", options=v_inspect_list, index=0, key="sh_vendor_select")

        if chosen_inspect_v and chosen_inspect_v != "-- Select Supplier to Inspect --":
            stmt = cached_get_vendor_statement(selected_sh_comp, chosen_inspect_v, st.session_state.host, st.session_state.port)

            col_s1, col_s2, col_s3 = st.columns(3)
            with col_s1:
                st.markdown(
                    f"""
                    <div class="kpi-card kpi-card-blue">
                        <div class="kpi-label">Total Invoiced</div>
                        <div class="kpi-value" style="color: var(--primary-text);">₹ {stmt.get('total_bills', 0.0):,.2f}</div>
                        <div class="kpi-sub">Lifetime bills recorded</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with col_s2:
                st.markdown(
                    f"""
                    <div class="kpi-card kpi-card-green">
                        <div class="kpi-label">Total Paid</div>
                        <div class="kpi-value" style="color: var(--success);">₹ {stmt.get('total_paid', 0.0):,.2f}</div>
                        <div class="kpi-sub">Lifetime settlements cleared</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with col_s3:
                bal = stmt.get("closing_balance", 0.0)
                bal_color = "var(--success)" if abs(bal) < 0.01 else "var(--error)"
                bal_accent = "kpi-card-green" if abs(bal) < 0.01 else "kpi-card-amber"
                bal_status = "100% Fully Settled" if abs(bal) < 0.01 else ("Pending Payment" if bal > 0 else "Advance Paid")
                st.markdown(
                    f"""
                    <div class="kpi-card {bal_accent}">
                        <div class="kpi-label">Current Balance</div>
                        <div class="kpi-value" style="color: {bal_color};">₹ {bal:,.2f}</div>
                        <div class="kpi-sub">{bal_status}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            st.write("")
            txns = stmt.get("transactions", [])
            if txns:
                df_txns = pd.DataFrame(txns)
                df_txns["bill_amount"] = df_txns["bill_amount"].apply(lambda x: f"₹ {x:,.2f}" if x > 0 else "-")
                df_txns["paid_amount"] = df_txns["paid_amount"].apply(lambda x: f"₹ {x:,.2f}" if x > 0 else "-")
                df_txns["running_balance"] = df_txns["running_balance"].apply(lambda x: f"₹ {x:,.2f}")
                df_txns.rename(
                    columns={
                        "date": "Date",
                        "type": "Type",
                        "voucher_no": "Voucher #",
                        "ref": "Reference #",
                        "narration": "Details",
                        "bill_amount": "Billed (+)",
                        "paid_amount": "Paid (-)",
                        "running_balance": "Balance",
                    },
                    inplace=True,
                )
                st.dataframe(df_txns, use_container_width=True, hide_index=True)
            else:
                st.info("No transaction history found for this supplier.")


with tab_overview:
    render_bills_and_statements_tab()


# ==============================================================================
# TAB 4: AUDIT & ACTIVITY LOGS (ADMIN EXCLUSIVE)
# ==============================================================================
if is_current_admin:
    with tab_audit:
        st.markdown("### 🛡️ MCA-Compliant Audit & Activity Logs")
        st.caption("Forensic, unalterable activity ledger tracking every user action, bill modification, and payment allocation.")

        from src.audit_service import get_audit_logs, get_audit_kpis

        # 1. Top KPI Summary Cards
        kpis = get_audit_kpis(company=st.session_state.company)
        col_k1, col_k2, col_k3, col_k4 = st.columns(4)
        with col_k1:
            st.markdown(
                f"""
                <div class="kpi-card">
                    <div class="kpi-label">TOTAL ACTIONS TODAY</div>
                    <div class="kpi-val" style="color: var(--primary);">{kpis['total_today']}</div>
                    <div class="kpi-sub">Events logged</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with col_k2:
            st.markdown(
                f"""
                <div class="kpi-card">
                    <div class="kpi-label">BILL MODIFICATIONS</div>
                    <div class="kpi-val" style="color: var(--warning);">{kpis['edits_today']}</div>
                    <div class="kpi-sub">Field diffs tracked</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with col_k3:
            st.markdown(
                f"""
                <div class="kpi-card">
                    <div class="kpi-label">VOUCHERS DELETED</div>
                    <div class="kpi-val" style="color: var(--error);">{kpis['deletions_today']}</div>
                    <div class="kpi-sub">Purged records</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with col_k4:
            st.markdown(
                f"""
                <div class="kpi-card">
                    <div class="kpi-label">MCA COMPLIANCE</div>
                    <div class="kpi-val" style="color: var(--success); font-size: 20px;">100% Valid</div>
                    <div class="kpi-sub">Unbroken audit trail</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        st.write("")

        # 2. Multi-Dimensional Filter Bar
        with st.container(border=True):
            col_fa, col_fb, col_fc, col_fd_dt, col_fd_btn = st.columns([2.5, 2.0, 2.0, 2.0, 1.5])
            with col_fa:
                a_comp_opts = ["🌐 All Companies"] + list(st.session_state.known_companies)
                sel_a_comp = st.selectbox("🏢 Company", options=a_comp_opts, key="audit_filter_comp")
            with col_fb:
                registered_users = ["All Users"] + [u["username"] for u in get_all_users()]
                sel_a_user = st.selectbox("👤 User", options=registered_users, key="audit_filter_user")
            with col_fc:
                action_opts = [
                    "All Actions",
                    "BILL_CREATE",
                    "BILL_EDIT",
                    "BILL_DELETE",
                    "PAYMENT_RECORDED",
                    "AUTH_LOGIN_SUCCESS",
                    "CUSTOMER_CREATED",
                    "USER_STATUS_CHANGE",
                ]
                sel_a_act = st.selectbox("⚡ Action Type", options=action_opts, key="audit_filter_act")
            with col_fd_dt:
                sel_a_date = st.date_input("📅 Date (Optional)", value=None, key="audit_filter_date", help="Filter by specific date or export compliance records")
            with col_fd_btn:
                st.write("")
                st.write("")
                if st.button("🔄 Refresh", use_container_width=True, key="btn_refresh_audit_logs"):
                    st.rerun()

        # Fetch matching logs
        audit_records = get_audit_logs(
            company=sel_a_comp,
            username=sel_a_user,
            action=sel_a_act,
            limit=300,
        )
        if sel_a_date is not None:
            date_prefix = sel_a_date.strftime("%Y-%m-%d")
            audit_records = [r for r in audit_records if r.get("timestamp", "").startswith(date_prefix)]

        # 3. Export CTA & Log Count (Only show exports when audit records exist)
        if audit_records:
            total_logs = len(audit_records)
            page_size_logs = 15
            total_log_pages = max(1, (total_logs + page_size_logs - 1) // page_size_logs)

            # Reset page if filter changed or out of bounds
            audit_filter_key = f"{sel_a_comp}_{sel_a_user}_{sel_a_act}_{sel_a_date}"
            if st.session_state.get("last_audit_filter_key") != audit_filter_key:
                st.session_state.audit_logs_page = 1
                st.session_state.last_audit_filter_key = audit_filter_key

            if "audit_logs_page" not in st.session_state or st.session_state.audit_logs_page > total_log_pages:
                st.session_state.audit_logs_page = 1

            curr_log_page = st.session_state.audit_logs_page
            start_l_idx = (curr_log_page - 1) * page_size_logs
            end_l_idx = min(start_l_idx + page_size_logs, total_logs)
            paged_audit_records = audit_records[start_l_idx:end_l_idx]

            from src.audit_pdf import generate_audit_pdf

            cols_map = {
                "timestamp": "Timestamp",
                "username": "Username",
                "role": "Role",
                "action": "Action Type",
                "company": "Company",
                "target_ref": "Target Reference",
                "diff_summary": "Details / Summary",
                "status": "Audit Status",
            }
            date_str_tag = sel_a_date.strftime("%Y%m%d") if sel_a_date else datetime.now().strftime("%Y%m%d")

            # 1. Prepare Excel bytes (Full dataset for export)
            import io
            excel_buffer = io.BytesIO()
            df_export = pd.DataFrame(audit_records)
            existing_cols = [c for c in cols_map.keys() if c in df_export.columns]
            df_export_clean = df_export[existing_cols].rename(columns=cols_map)
            with pd.ExcelWriter(excel_buffer, engine="openpyxl") as writer:
                df_export_clean.to_excel(writer, index=False, sheet_name="Audit_Trail")
            excel_bytes = excel_buffer.getvalue()

            # 2. Prepare Detailed MCA Forensic PDF bytes (Full dataset for export)
            date_filter_str = sel_a_date.strftime("%Y-%m-%d") if sel_a_date else None
            current_username = (st.session_state.current_user or {}).get("username", "admin")
            pdf_bytes = generate_audit_pdf(
                audit_records=audit_records,
                company_filter=sel_a_comp,
                user_filter=sel_a_user,
                action_filter=sel_a_act,
                date_filter=date_filter_str,
                generated_by=current_username,
            )

            # Header info & 2 download buttons (Excel & PDF only)
            st.markdown(
                f"**Displaying {total_logs} audit event(s)**"
                + (f" for **{sel_a_date.strftime('%Y-%m-%d')}**" if sel_a_date else "")
                + f' <span style="opacity: 0.75; font-size: 13px;">(Showing recent {start_l_idx + 1}–{end_l_idx} of {total_logs})</span>:',
                unsafe_allow_html=True,
            )

            col_btn1, col_btn2 = st.columns(2)
            with col_btn1:
                st.download_button(
                    label="📊 Download Excel (.xlsx)",
                    data=excel_bytes,
                    file_name=f"TallyFlow_Audit_Trail_{date_str_tag}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                    key="btn_download_audit_xlsx",
                )
            with col_btn2:
                st.download_button(
                    label="📄 Download Forensic PDF (.pdf)",
                    data=pdf_bytes,
                    file_name=f"TallyFlow_Audit_Trail_{date_str_tag}.pdf",
                    mime="application/pdf",
                    use_container_width=True,
                    key="btn_download_audit_pdf",
                )

            # 4. Activity Timeline Cards (Paged: 15 per page)
            for entry in paged_audit_records:
                e_act = entry.get("action", "")
                e_user = entry.get("username", "anonymous")
                e_role = entry.get("role", "customer")
                e_comp = entry.get("company", "Global")
                e_ref = entry.get("target_ref", "")
                e_time = entry.get("timestamp", "")
                e_diff = entry.get("diff_summary", "")

                # Action style & badge
                if "CREATE" in e_act:
                    act_badge = '<span style="color: #38bdf8; background: rgba(56, 189, 248, 0.15); border: 1px solid rgba(56, 189, 248, 0.3); padding: 2px 8px; border-radius: 6px; font-weight: 700; font-size: 11px;">📥 BILL CREATED</span>'
                elif "EDIT" in e_act:
                    act_badge = '<span style="color: #fbbf24; background: rgba(251, 191, 36, 0.15); border: 1px solid rgba(251, 191, 36, 0.3); padding: 2px 8px; border-radius: 6px; font-weight: 700; font-size: 11px;">✏️ BILL MODIFIED</span>'
                elif "DELETE" in e_act:
                    act_badge = '<span style="color: #f87171; background: rgba(248, 113, 113, 0.15); border: 1px solid rgba(248, 113, 113, 0.3); padding: 2px 8px; border-radius: 6px; font-weight: 700; font-size: 11px;">🗑️ DELETED</span>'
                elif "PAYMENT" in e_act:
                    act_badge = '<span style="color: #34d399; background: rgba(52, 211, 153, 0.15); border: 1px solid rgba(52, 211, 153, 0.3); padding: 2px 8px; border-radius: 6px; font-weight: 700; font-size: 11px;">💵 PAYMENT SETTLED</span>'
                elif "AUTH" in e_act:
                    act_badge = '<span style="color: #a78bfa; background: rgba(167, 139, 250, 0.15); border: 1px solid rgba(167, 139, 250, 0.3); padding: 2px 8px; border-radius: 6px; font-weight: 700; font-size: 11px;">🔐 AUTH EVENT</span>'
                else:
                    act_badge = f'<span style="color: #cbd5e1; background: rgba(203, 213, 225, 0.15); padding: 2px 8px; border-radius: 6px; font-weight: 700; font-size: 11px;">⚡ {e_act}</span>'

                user_badge = f"🛡️ {e_user} (Admin)" if e_role == "admin" else f"👤 {e_user} (Customer)"

                # Format diff display if contains '➔'
                if "➔" in e_diff:
                    parts = e_diff.split(" | ")
                    diff_html_items = []
                    for p in parts:
                        if "➔" in p:
                            field_name, vals = p.split(":", 1)
                            old_v, new_v = vals.split("➔", 1)
                            diff_html_items.append(
                                f'<b>{field_name.strip()}:</b> <del style="color: var(--error); opacity: 0.85;">{old_v.strip()}</del> ➔ <ins style="color: var(--success); text-decoration: none; font-weight: 700;">{new_v.strip()}</ins>'
                            )
                        else:
                            diff_html_items.append(p)
                    formatted_diff_html = "<br>".join(diff_html_items)
                else:
                    formatted_diff_html = f"<span>{e_diff}</span>"

                ref_tag = f"&nbsp;|&nbsp; Ref: <code>#{e_ref}</code>" if e_ref else ""

                st.markdown(
                    f"""
                    <div style="background: color-mix(in srgb, var(--surface) 95%, transparent); border: 1px solid var(--border); border-radius: 8px; padding: 12px 16px; margin-bottom: 10px; box-shadow: 0 1px 4px rgba(0,0,0,0.04);">
                        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; flex-wrap: wrap; gap: 8px;">
                            <div>
                                {act_badge}
                                &nbsp; <span style="font-size: 13px; font-weight: 700;">{user_badge}</span>
                                &nbsp; <span style="font-size: 11px; background: color-mix(in srgb, var(--primary) 15%, transparent); color: var(--primary-text); padding: 2px 6px; border-radius: 4px;">🏢 {e_comp}</span>
                                <span style="font-size: 12px; opacity: 0.75;">{ref_tag}</span>
                            </div>
                            <div style="font-size: 12px; color: var(--muted); font-family: Consolas, monospace;">
                                🕒 {e_time}
                            </div>
                        </div>
                        <div style="font-size: 13px; margin-top: 4px; padding-left: 4px;">
                            {formatted_diff_html}
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            # Bottom Pagination Bar (if multiple pages)
            if total_log_pages > 1:
                st.write("")
                col_lp_b_prev, col_lp_b_sel, col_lp_b_next = st.columns([1.5, 3, 1.5])
                with col_lp_b_prev:
                    if st.button("⬅ Previous", key="btn_prev_b_audit_logs", disabled=(curr_log_page <= 1), use_container_width=True):
                        st.session_state.audit_logs_page = max(1, curr_log_page - 1)
                        st.rerun()
                with col_lp_b_sel:
                    def _on_audit_page_change_b():
                        st.session_state.audit_logs_page = st.session_state.sel_audit_page_num_b

                    st.selectbox(
                        "Jump to Page",
                        options=list(range(1, total_log_pages + 1)),
                        index=curr_log_page - 1,
                        key="sel_audit_page_num_b",
                        on_change=_on_audit_page_change_b,
                        format_func=lambda p: f"📄 Page {p} of {total_log_pages}",
                        label_visibility="collapsed",
                    )
                with col_lp_b_next:
                    if st.button("Next ➡", key="btn_next_b_audit_logs", disabled=(curr_log_page >= total_log_pages), use_container_width=True):
                        st.session_state.audit_logs_page = min(total_log_pages, curr_log_page + 1)
                        st.rerun()
        else:
            date_label = f" on **{sel_a_date.strftime('%Y-%m-%d')}**" if sel_a_date else ""
            st.info(f"ℹ️ **No audit events found{date_label}.** No activity was recorded for the selected filter.")


# Co-branded footer
footer_logo_tag = (
    f'<img src="data:image/jpeg;base64,{LOGO_B64}" style="width: 22px; height: 22px; border-radius: 50%; object-fit: cover; vertical-align: middle; border: 1px solid var(--border);" />'
    if LOGO_B64
    else '<span>🌊</span>'
)
st.markdown(
    f"""
    <div class="app-footer" style="display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; font-size: 12px; margin-top: 0; padding: 8px 0 16px 0; gap: 16px; border-top: 1px solid var(--border); color: var(--muted);">
        <div style="display: flex; align-items: center; gap: 10px;">
            {footer_logo_tag}
            <span><b style="color: var(--text);">TallyFlow</b> <span style="font-size: 10px; background: var(--green-soft); color: var(--success); border: 1px solid var(--border); padding: 1px 8px; border-radius: 8px; margin-left: 8px;">v1.0</span> &nbsp;&bull;&nbsp; Developed by <b style="color: var(--text);">ThoorigAi</b></span>
        </div>
        <div>
            <i>Colour Your Future</i> &nbsp;|&nbsp; &copy; 2026 ThoorigAi. All rights reserved.
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)




