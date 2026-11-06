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
    get_unsettled_vendors,
    append_bill_to_excel,
    append_payment_to_excel,
    get_excel_kpi_summary,
    is_excel_file_locked,
    save_tally_snapshot,
    get_tally_snapshot,
    capture_tally_snapshot,
    DEFAULT_BANKS,
    DEFAULT_UPI_APPS,
    STANDARD_ITEM_GROUPS,
)

# Streamlit Page Config
st.set_page_config(
    page_title="TallyFlow — Smart Bill & Payment Automation by ThoorigAi",
    page_icon=str(LOGO_PATH) if LOGO_PATH.exists() else "🌊",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Custom Modern Theme: FinTech Dark Executive (Deep Obsidian & Sapphire Dock)
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500;600&display=swap');

    /* Deep Obsidian Dark Background */
    .stApp {
        background: #0b0f19 !important;
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
        color: #f8fafc;
    }

    /* Top Accent Line */
    .spectrum-bar {
        height: 2.5px;
        background: linear-gradient(90deg, #2563eb 0%, #38bdf8 50%, #10b981 100%);
        border-radius: 2px;
        margin-bottom: 16px;
    }

    /* Status Badges */
    .status-badge-green {
        background: rgba(16, 185, 129, 0.15);
        color: #34d399;
        border: 1px solid rgba(16, 185, 129, 0.35);
        padding: 5px 14px;
        border-radius: 20px;
        font-weight: 600;
        font-size: 12px;
        display: inline-flex;
        align-items: center;
        gap: 6px;
    }
    .status-badge-red {
        background: rgba(239, 68, 68, 0.15);
        color: #f87171;
        border: 1px solid rgba(239, 68, 68, 0.35);
        padding: 5px 14px;
        border-radius: 20px;
        font-weight: 600;
        font-size: 12px;
        display: inline-flex;
        align-items: center;
        gap: 6px;
    }

    /* Command-Center KPI Cards */
    .kpi-card {
        background: #131b2e;
        border: 1px solid #1e293b;
        border-radius: 12px;
        padding: 18px 22px;
        position: relative;
        overflow: hidden;
        transition: all 0.2s ease;
        box-shadow: 0 4px 14px rgba(0, 0, 0, 0.25);
    }
    .kpi-card:hover {
        transform: translateY(-2px);
        border-color: #3b82f6;
    }
    .kpi-card-spectrum::before {
        content: "";
        position: absolute;
        top: 0; left: 0; right: 0;
        height: 3px;
        background: linear-gradient(90deg, #2563eb, #38bdf8);
    }
    .kpi-card-amber::before {
        content: "";
        position: absolute;
        top: 0; left: 0; right: 0;
        height: 3px;
        background: linear-gradient(90deg, #f59e0b, #fbbf24);
    }
    .kpi-label {
        font-size: 11px;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.6px;
        color: #94a3b8;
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
        color: #94a3b8;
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
        border-bottom: 1px solid #1e293b !important;
        box-shadow: none !important;
        width: 100% !important;
        margin-bottom: 24px !important;
    }

    /* Inactive Tabs */
    button[data-testid="stTab"],
    [data-testid="stTabs"] button[role="tab"] {
        border-radius: 0px !important;
        padding: 10px 4px 14px 4px !important;
        font-weight: 500 !important;
        font-size: 14.5px !important;
        background: transparent !important;
        color: #94a3b8 !important;
        height: auto !important;
        border: none !important;
        box-shadow: none !important;
        transition: color 0.15s ease !important;
        cursor: pointer !important;
    }
    button[data-testid="stTab"]:hover,
    [data-testid="stTabs"] button[role="tab"]:hover {
        color: #f8fafc !important;
        background: transparent !important;
    }

    /* Active Tab: Pure Bold Cyan-Blue Text (NO CLUNKY BOXES) */
    button[data-testid="stTab"][aria-selected="true"],
    button[data-testid="stTab"][data-selected],
    [data-testid="stTabs"] button[role="tab"][aria-selected="true"] {
        background: transparent !important;
        color: #38bdf8 !important;
        font-weight: 700 !important;
        border: none !important;
        box-shadow: none !important;
    }

    /* Active Underline Indicator: Smooth 2.5px Cyan-Blue Bar */
    .react-aria-SelectionIndicator,
    [data-testid="stTabs"] .react-aria-SelectionIndicator {
        display: block !important;
        background-color: #38bdf8 !important;
        height: 2.5px !important;
        border-radius: 2px 2px 0 0 !important;
        opacity: 1 !important;
        visibility: visible !important;
    }

    /* Primary Action Buttons */
    button[kind="primary"] {
        background: #2563eb !important;
        color: #ffffff !important;
        border: 1px solid #1d4ed8 !important;
        border-radius: 8px !important;
        padding: 8px 18px !important;
        font-weight: 600 !important;
        letter-spacing: 0.2px !important;
        box-shadow: 0 4px 12px rgba(37, 99, 235, 0.35) !important;
        transition: all 0.15s ease !important;
    }
    button[kind="primary"]:hover {
        background: #1d4ed8 !important;
        box-shadow: 0 6px 16px rgba(37, 99, 235, 0.45) !important;
        transform: translateY(-1px) !important;
    }

    /* Secondary Action Buttons */
    button[kind="secondary"] {
        background: #1e293b !important;
        border: 1px solid #334155 !important;
        color: #e2e8f0 !important;
        border-radius: 8px !important;
        font-weight: 500 !important;
        transition: all 0.15s ease !important;
    }
    button[kind="secondary"]:hover {
        background: #334155 !important;
        color: #ffffff !important;
    }

    /* Form Container Boxes */
    [data-testid="stVerticalBlockBorderWrapper"] {
        border: 1px solid #1e293b !important;
        border-radius: 12px !important;
        background: #131b2e !important;
        box-shadow: 0 4px 16px rgba(0, 0, 0, 0.25) !important;
    }

    /* Statement Item Cards */
    .bill-item-card {
        background: #131b2e;
        border: 1px solid #1e293b;
        border-left: 3.5px solid #2563eb;
        border-radius: 8px;
        padding: 16px 20px;
        margin-bottom: 12px;
        box-shadow: 0 2px 6px rgba(0, 0, 0, 0.2);
        transition: all 0.15s ease;
    }
    .bill-item-card:hover {
        border-color: #3b82f6;
    }

    :root {
        --canvas: #f2f5f1;
        --surface: #ffffff;
        --surface-muted: #e8eee8;
        --ink: #202b25;
        --muted: #64736a;
        --line: #d7e0d8;
        --green: #187653;
        --green-soft: #e5f2eb;
        --amber: #a96812;
        --amber-soft: #fbf0dc;
        --coral: #b94d3b;
        --teal: #246c75;
    }

    .stApp,
    [data-testid="stAppViewContainer"] {
        background: linear-gradient(180deg, #f8faf7 0%, var(--canvas) 34%, #eef3ef 100%) !important;
        color: var(--ink) !important;
        font-family: 'DM Sans', sans-serif !important;
    }

    [data-testid="stHeader"] {
        background: transparent !important;
    }

    [data-testid="stMainBlockContainer"] {
        max-width: 1440px;
        padding-top: 1.35rem;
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
        background: linear-gradient(90deg, var(--green) 0%, #64a980 55%, #e0a34a 100%);
        border-radius: 0;
        margin-bottom: 20px;
    }

    .status-badge-green {
        background: var(--green-soft) !important;
        color: var(--green) !important;
        border: 1px solid #bdd9c8 !important;
        border-radius: 6px !important;
    }

    .status-badge-red {
        background: #fbe9e5 !important;
        color: var(--coral) !important;
        border: 1px solid #ebc5bc !important;
        border-radius: 6px !important;
    }

    .kpi-card {
        min-height: 120px;
        background: var(--surface) !important;
        border: 1px solid var(--line) !important;
        border-radius: 6px !important;
        padding: 18px 20px !important;
        box-shadow: 0 2px 8px rgba(32, 43, 37, 0.045) !important;
        transition: border-color 0.18s ease, transform 0.18s ease;
    }

    .kpi-card:hover {
        transform: translateY(-1px);
        border-color: #a9c8b3 !important;
    }

    .kpi-card-spectrum::before {
        background: var(--green) !important;
        height: 3px;
    }

    .kpi-card-amber::before {
        background: #d59a3d !important;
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
        gap: clamp(14px, 3vw, 34px) !important;
        border-bottom: 1px solid var(--line) !important;
        margin-bottom: 20px !important;
        overflow-x: auto;
    }

    [data-testid="stTabs"] button[role="tab"] {
        color: var(--muted) !important;
        font-size: 14px !important;
        font-weight: 600 !important;
        white-space: nowrap;
    }

    [data-testid="stTabs"] button[role="tab"][aria-selected="true"] {
        color: var(--green) !important;
    }

    [data-testid="stTabs"] .react-aria-SelectionIndicator {
        background: var(--green) !important;
        height: 3px !important;
    }

    [data-testid="stVerticalBlockBorderWrapper"] {
        background: rgba(255, 255, 255, 0.82) !important;
        border: 1px solid var(--line) !important;
        border-radius: 6px !important;
        box-shadow: 0 2px 10px rgba(32, 43, 37, 0.035) !important;
    }

    button[kind="primary"],
    [data-testid="stBaseButton-primary"] {
        background: var(--green) !important;
        color: #ffffff !important;
        border: 1px solid var(--green) !important;
        border-radius: 6px !important;
        box-shadow: none !important;
        font-weight: 700 !important;
        transition: background 0.16s ease, transform 0.16s ease;
    }

    button[kind="primary"] p,
    [data-testid="stBaseButton-primary"] p {
        color: #ffffff !important;
    }

    button[kind="primary"]:hover,
    [data-testid="stBaseButton-primary"]:hover {
        background: #105e40 !important;
        border-color: #105e40 !important;
        transform: translateY(-1px);
    }

    button[kind="secondary"],
    [data-testid="stBaseButton-secondary"] {
        background: var(--surface) !important;
        color: var(--ink) !important;
        border: 1px solid var(--line) !important;
        border-radius: 6px !important;
        box-shadow: none !important;
    }

    button[kind="secondary"]:hover,
    [data-testid="stBaseButton-secondary"]:hover {
        background: var(--surface-muted) !important;
        border-color: #b8c8bc !important;
    }

    input, textarea,
    [data-baseweb="select"] > div,
    [data-baseweb="input"] > div {
        background: var(--surface) !important;
        color: var(--ink) !important;
        border-color: #cbd7cd !important;
        border-radius: 5px !important;
    }

    input::placeholder,
    textarea::placeholder {
        color: #738178 !important;
        opacity: 1 !important;
    }

    .stNumberInput button:disabled {
        color: #738178 !important;
        opacity: 0.8 !important;
    }

    .stNumberInput button:disabled svg {
        fill: #738178 !important;
    }

    input:focus, textarea:focus,
    [data-baseweb="select"] > div:focus-within,
    [data-baseweb="input"] > div:focus-within {
        border-color: var(--green) !important;
        box-shadow: 0 0 0 1px var(--green) !important;
    }

    [data-baseweb="select"] > div,
    [data-baseweb="input"] > div,
    [data-testid="stDateInput"] input,
    [data-testid="stNumberInput"] input {
        border: 1px solid #cbd7cd !important;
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
        border-radius: 5px !important;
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
        background: var(--green-soft) !important;
        color: var(--green) !important;
    }

    .stDateInput > div > div {
        background: var(--surface) !important;
        border: 1px solid var(--line) !important;
        border-radius: 5px !important;
        box-shadow: none !important;
    }

    .stTextInput > div > div,
    .stNumberInput > div > div {
        background: var(--surface) !important;
        border: 1px solid var(--line) !important;
        border-radius: 5px !important;
        box-shadow: none !important;
    }

    .stTextInput > div > div:focus-within,
    .stNumberInput > div > div:focus-within,
    .stDateInput > div > div:focus-within {
        border-color: var(--green) !important;
        box-shadow: 0 0 0 1px var(--green) !important;
    }

    [role="listbox"],
    [role="option"] {
        background: var(--surface) !important;
        color: var(--ink) !important;
    }

    [role="option"][aria-selected="true"],
    [role="option"]:hover {
        background: var(--green-soft) !important;
        color: var(--green) !important;
    }

    [data-testid="stAlert"] {
        border-radius: 6px !important;
        border: 1px solid var(--line) !important;
        box-shadow: none !important;
    }

    .bill-item-card {
        background: var(--surface) !important;
        border: 1px solid var(--line) !important;
        border-left: 3px solid var(--teal) !important;
        border-radius: 5px !important;
        box-shadow: none !important;
    }

    .bill-item-card:hover {
        border-color: #a9c8b3 !important;
        border-left-color: var(--teal) !important;
    }

    [style*="#131b2e"] {
        background: var(--surface) !important;
        border-color: var(--line) !important;
        box-shadow: 0 8px 24px rgba(32, 43, 37, 0.10) !important;
    }

    [style*="#f8fafc"], [style*="#e2e8f0"] {
        color: var(--ink) !important;
    }

    [style*="#94a3b8"] {
        color: var(--muted) !important;
    }

    [style*="#34d399"], [style*="#4ade80"] {
        color: var(--green) !important;
    }

    [style*="#38bdf8"] {
        color: var(--teal) !important;
    }

    [style*="#fb923c"] {
        color: var(--amber) !important;
    }

    code {
        color: var(--teal) !important;
        font-family: 'IBM Plex Mono', monospace !important;
        font-size: 0.92em;
    }

    [style*="rgba(37, 99, 235"] {
        background: var(--green-soft) !important;
        border-color: #bdd9c8 !important;
        color: var(--green) !important;
    }

    @media (max-width: 640px) {
        [data-testid="stMainBlockContainer"] {
            padding-left: 1rem;
            padding-right: 1rem;
            padding-top: 0.75rem;
        }

        .kpi-card {
            min-height: 108px;
            padding: 14px !important;
        }

        .kpi-value {
            font-size: 22px;
            overflow-wrap: anywhere;
        }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# Session State
if "company" not in st.session_state:
    st.session_state.company = "Demo"
if "host" not in st.session_state:
    st.session_state.host = "127.0.0.1"
if "port" not in st.session_state:
    st.session_state.port = 9000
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
masters = get_master_ledgers(company=st.session_state.company, host=st.session_state.host, port=st.session_state.port)
unpaid_bills = get_all_unpaid_bills(company=st.session_state.company, host=st.session_state.host, port=st.session_state.port)
unsettled_vendors = get_unsettled_vendors(company=st.session_state.company, host=st.session_state.host, port=st.session_state.port)

# Settings Dialog (Top-Right Header Modal)
@st.dialog("⚙️ System & Connection Settings")
def open_settings_dialog():
    st.markdown("#### 🌐 Tally Prime Connection")
    new_company = st.text_input("Tally Company Name", value=st.session_state.company)
    col_s1, col_s2 = st.columns(2)
    with col_s1:
        new_host = st.text_input("Tally Host Address", value=st.session_state.host)
    with col_s2:
        new_port = st.number_input("Tally Port", value=int(st.session_state.port), step=1)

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
                st.session_state.app_launched_tally = False
                st.rerun()

    st.write("")
    col_save1, col_save2 = st.columns(2)
    with col_save1:
        if st.button("💾 Save Settings", type="primary", use_container_width=True):
            st.session_state.company = new_company.strip() or "Demo"
            st.session_state.host = new_host.strip() or "127.0.0.1"
            st.session_state.port = int(new_port)
            st.session_state.auto_close_tally = auto_close_val
            st.rerun()
    with col_save2:
        if st.button("✖ Close", use_container_width=True):
            st.rerun()

    st.write("")
    st.divider()
    # About TallyFlow developer lockup card
    logo_img_tag = (
        f'<img src="data:image/jpeg;base64,{LOGO_B64}" style="width: 76px; height: 76px; border-radius: 50%; object-fit: cover; margin-bottom: 8px; box-shadow: 0 4px 12px rgba(0,0,0,0.18); border: 2px solid #3b82f6;" />'
        if LOGO_B64
        else '<div style="font-size: 36px; margin-bottom: 6px;">🌊</div>'
    )
    st.markdown(
        f"""
        <div style="text-align: center; padding: 14px 16px; border-radius: 12px; background: rgba(125, 125, 125, 0.05); border: 1px solid rgba(125, 125, 125, 0.15); margin-top: 6px;">
            {logo_img_tag}
            <div style="font-size: 18px; font-weight: 700; letter-spacing: 0.5px;">TallyFlow <span style="font-size: 11px; background: #3b82f6; color: white; padding: 2px 8px; border-radius: 10px; vertical-align: middle; margin-left: 4px;">v1.0</span></div>
            <div style="font-size: 13px; font-weight: 600; margin-top: 4px; color: #3b82f6;">Developed by ThoorigAi</div>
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

    st.markdown(
        f"""
        <div style="background: #131b2e; border: 1px solid #1e293b; border-top: 3.5px solid #10b981; border-radius: 12px; padding: 20px; margin-bottom: 16px; box-shadow: 0 10px 25px rgba(0,0,0,0.4);">
                <div style="font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.8px; color: #187653; margin-bottom: 8px;">
                ● Recorded in Tally Prime
            </div>
            <div style="font-size: 22px; font-weight: 800; letter-spacing: 0; margin-bottom: 14px; color: #202b25;">
                {v_name}
            </div>
            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px; font-size: 14px;">
                <div><span style="color: #64736a; font-size: 11px; text-transform: uppercase; letter-spacing: 0;">Bill #:</span><br><b style="color: #202b25;"><code>{b_ref}</code></b></div>
                <div><span style="color: #64736a; font-size: 11px; text-transform: uppercase; letter-spacing: 0;">Amount:</span><br><b style="color: #187653; font-size: 17px;">₹ {amt:,.2f}</b></div>
                <div><span style="color: #64736a; font-size: 11px; text-transform: uppercase; letter-spacing: 0;">Item / Expense:</span><br><b style="color: #202b25;">{i_name}</b></div>
                <div><span style="color: #64736a; font-size: 11px; text-transform: uppercase; letter-spacing: 0;">Category:</span><br><b style="color: #202b25;">{grp}</b></div>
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

    st.markdown(
        f"""
        <div style="background: #131b2e; border: 1px solid #1e293b; border-top: 3.5px solid #10b981; border-radius: 12px; padding: 20px; margin-bottom: 16px; box-shadow: 0 10px 25px rgba(0,0,0,0.4);">
            <div style="font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0; color: #187653; margin-bottom: 8px;">
                ● 100% Settled in Tally Prime
            </div>
            <div style="font-size: 22px; font-weight: 800; letter-spacing: 0; margin-bottom: 14px; color: #202b25;">
                {v_name}
            </div>
            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px; font-size: 14px;">
                <div><span style="color: #64736a; font-size: 11px; text-transform: uppercase; letter-spacing: 0;">Paid Amount:</span><br><b style="color: #187653; font-size: 17px;">₹ {amt:,.2f}</b></div>
                <div><span style="color: #64736a; font-size: 11px; text-transform: uppercase; letter-spacing: 0;">Payment Mode:</span><br><b style="color: #202b25;">{mode}</b></div>
                <div><span style="color: #64736a; font-size: 11px; text-transform: uppercase; letter-spacing: 0;">Paid From:</span><br><b style="color: #202b25;">{acct}</b></div>
                <div><span style="color: #64736a; font-size: 11px; text-transform: uppercase; letter-spacing: 0;">Bill Cleared:</span><br><b style="color: #202b25;"><code>{b_ref or 'General'}</code></b></div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if st.button("✔ Done", type="primary", use_container_width=True):
        st.session_state.target_tab = "💵 2. Pay Bill"
        st.rerun()


# Top Header
st.markdown('<div class="spectrum-bar"></div>', unsafe_allow_html=True)
col_h1, col_h2 = st.columns([6, 4])
with col_h1:
    if LOGO_B64:
        st.markdown(
            f"""
            <div style="display: flex; align-items: center; gap: 14px; margin-bottom: 8px;">
                <img src="data:image/jpeg;base64,{LOGO_B64}" style="width: 48px; height: 48px; border-radius: 50%; object-fit: cover; border: 2px solid #1e293b; box-shadow: 0 2px 8px rgba(0,0,0,0.3);" />
                <div>
                    <div style="font-size: 24px; font-weight: 800; line-height: 1.2; color: #202b25;">
                        TallyFlow <span style="font-size: 11px; font-weight: 700; text-transform: uppercase; background: rgba(37, 99, 235, 0.2); color: #93c5fd; border: 1px solid rgba(59, 130, 246, 0.4); padding: 2px 8px; border-radius: 6px; vertical-align: middle; margin-left: 6px;">by ThoorigAi</span>
                    </div>
                    <div style="font-size: 12.5px; color: #64736a; margin-top: 3px;">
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
    if is_online:
        col_c1, col_c2, col_c3 = st.columns([4, 3, 3])
        with col_c1:
            st.markdown(
                f'<div style="text-align: right; margin-top: 6px;">'
                f'<span class="status-badge-green">● Connected ({st.session_state.company})</span>'
                f'</div>',
                unsafe_allow_html=True,
            )
        with col_c2:
            if st.button("⏹️ Close Tally", help="Gracefully close Tally Prime (Owner Rule)", use_container_width=True):
                with st.spinner("Closing Tally Prime..."):
                    stop_tally_prime()
                    st.session_state.app_launched_tally = False
                    st.rerun()
        with col_c3:
            if st.button("⚙️ Settings", help="Open System & Connection Settings", use_container_width=True):
                open_settings_dialog()
    else:
        col_c1, col_c2 = st.columns([5, 3])
        with col_c1:
            st.markdown(
                f'<div style="text-align: right; margin-top: 6px;">'
                f'<span class="status-badge-red">○ Tally Offline</span>'
                f'</div>',
                unsafe_allow_html=True,
            )
        with col_c2:
            if st.button("⚙️ Settings", help="Open System & Connection Settings", use_container_width=True):
                open_settings_dialog()

# Dual-Engine KPI Summary Bar (Live Tally when Online, Tally Snapshot Cache when Offline)
if is_online:
    # Auto-update the live snapshot cache
    capture_tally_snapshot(company=st.session_state.company, host=st.session_state.host, port=st.session_state.port)
    vch_summary = get_all_vouchers_summary(company=st.session_state.company, host=st.session_state.host, port=st.session_state.port)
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
    source_badge_color = "#187653"
    settled_color = "#187653"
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
        source_badge_color = "#246c75"
        settled_color = "#187653" if tot_unpaid_val == 0 else "#a96812"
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
        source_badge_color = "#246c75"
        settled_color = "#246c75"

col_k1, col_k2, col_k3 = st.columns(3)

with col_k1:
    kpi_color = "#a96812" if unpaid_count > 0 else "#246c75"
    kpi_accent = "kpi-card-amber" if unpaid_count > 0 else "kpi-card-spectrum"
    st.markdown(
        f"""
        <div class="kpi-card {kpi_accent}">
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
    kpi_color = "#a96812" if tot_unpaid_val > 0 else "#246c75"
    kpi_accent = "kpi-card-amber" if tot_unpaid_val > 0 else "kpi-card-spectrum"
    st.markdown(
        f"""
        <div class="kpi-card {kpi_accent}">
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
        <div class="kpi-card kpi-card-spectrum">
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
TAB_OPTIONS = [
    "📥 1. Add Bill",
    "💵 2. Pay Bill",
    "📋 3. Bills & Statements",
]
default_tab = st.session_state.get("target_tab", TAB_OPTIONS[0])
if default_tab not in TAB_OPTIONS:
    default_tab = TAB_OPTIONS[0]

tab_new_bill, tab_pay_bill, tab_overview = st.tabs(
    TAB_OPTIONS,
    default=default_tab,
)


# ==============================================================================
# TAB 1: ADD BILL
# ==============================================================================
with tab_new_bill:
    st.markdown("### 📥 Add a Supplier Bill")
    st.caption("Record a purchase or expense. Everything is automatically formatted and saved directly into Tally Prime.")

    if st.session_state.get("excel_locked_warning"):
        st.warning(st.session_state.excel_locked_warning)
        st.session_state.excel_locked_warning = None

    with st.container(border=True):
        col_b1, col_b2 = st.columns(2)

        with col_b1:
            st.markdown("**1. Supplier Information**")
            vendor_list = ["-- Select Existing Supplier --"] + masters.get("vendors", []) + ["➕ Type New Supplier Name..."]
            v_choice = st.selectbox("Supplier / Vendor Name", options=vendor_list, index=0)

            if v_choice == "➕ Type New Supplier Name...":
                v_name = st.text_input("New Supplier Name", placeholder="e.g. Akta Enterprises P Ltd")
            elif v_choice != "-- Select Existing Supplier --":
                v_name = v_choice
            else:
                v_name = ""

            st.write("")
            st.markdown("**2. Product or Service**")
            item_list = ["-- Select Product / Expense --"] + masters.get("items", []) + ["➕ Type New Product / Expense..."]
            i_choice = st.selectbox("What did you buy?", options=item_list, index=0)

            if i_choice == "➕ Type New Product / Expense...":
                i_name = st.text_input("New Product / Expense Name", placeholder="e.g. Window AC 1.5 Ton")
            elif i_choice != "-- Select Product / Expense --":
                i_name = i_choice
            else:
                i_name = ""

            # Option 1: Always-Visible Accounting Group Selector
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
                "Accounting Group / Category",
                options=group_options,
                index=grp_idx,
                help="Categorize in Tally: Fixed Assets (office machines/property), Purchase Accounts (resale goods), Indirect Expenses (office overheads/running costs), or Direct Expenses (freight/production).",
            )
            if g_choice == "➕ Type Group / Category...":
                custom_grp = st.text_input("New Group / Category Name", placeholder="e.g. Administrative Expenses, Machinery, etc.")
                chosen_group = custom_grp.strip() if custom_grp.strip() else "Indirect Expenses"
            else:
                custom_grp = ""
                chosen_group = g_choice

        with col_b2:
            st.markdown("**3. Invoice & Amount**")
            bill_ref = st.text_input(
                "Bill / Invoice Number",
                value="",
                placeholder="e.g. INV-2026-111",
                help="The invoice number printed on the supplier's bill.",
            )
            bill_date = st.date_input("Bill Date", value=date.today())
            bill_amt = st.number_input(
                "Bill Amount (₹)",
                min_value=0.0,
                value=None,
                step=500.0,
                format="%.2f",
                placeholder="0.00",
            )

        st.write("")
        excel_locked_bill = is_excel_file_locked("data/input/Bill_Entry.xlsx")
        if excel_locked_bill:
            st.markdown(
                """
                <div style="background: rgba(239, 68, 68, 0.15); border: 1px solid #ef4444; border-radius: 8px; padding: 12px 16px; margin-bottom: 16px; color: #fca5a5; font-size: 13.5px; font-weight: 500;">
                    ⚠️ <b>Microsoft Excel is open on your desktop:</b> <code>data/input/Bill_Entry.xlsx</code> is currently open. Please close Excel before adding bills so data can be saved.
                </div>
                """,
                unsafe_allow_html=True,
            )

        if st.button("💾 Save Bill to Tally Prime", type="primary", use_container_width=True):
            if is_excel_file_locked("data/input/Bill_Entry.xlsx"):
                st.error("🚫 **Cannot Add Bill:** `data/input/Bill_Entry.xlsx` is currently open in Microsoft Excel on your desktop. Please close the file in Excel first, then click Save.")
            elif not v_name:
                st.error("Please enter or select a Supplier Name.")
            elif not i_name:
                st.error("Please specify what was purchased (Item/Expense).")
            elif g_choice == "➕ Type Group / Category..." and not custom_grp.strip():
                st.error("Please enter a valid Group / Category Name.")
            elif bill_amt is None or bill_amt <= 0:
                st.error("Please enter a valid Bill Amount greater than ₹0.")
            else:
                with st.spinner("Saving Bill to Tally Prime..."):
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
                        # Auto-append to Excel Bill_Entry.xlsx
                        xl_res = append_bill_to_excel(
                            date_val=bill_date,
                            item_name=i_name,
                            vendor_name=v_name,
                            amount=bill_amt,
                        )
                        xl_note = ""
                        if xl_res.get("success"):
                            sheet_note = f" (Sheet: `{xl_res.get('sheet')}`)"
                            xl_note = f"📁 Excel Auto-Save: Appended to <code>data/input/Bill_Entry.xlsx</code>{sheet_note}"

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

                        if st.session_state.get("auto_close_tally") and st.session_state.get("app_launched_tally"):
                            stop_tally_prime()
                            st.session_state.app_launched_tally = False

                        st.rerun()
                    else:
                        st.error(f"Could not save bill: {res.get('line_error') or res.get('message') or 'Check Tally connection'}")


# ==============================================================================
# TAB 2: PAY BILL
# ==============================================================================
with tab_pay_bill:
    st.markdown("### 💵 Pay a Bill")
    st.caption("Select an open bill to pay by Cash, UPI, Cheque, or Net Banking.")

    if st.session_state.get("excel_locked_warning"):
        st.warning(st.session_state.excel_locked_warning)
        st.session_state.excel_locked_warning = None

    with st.container(border=True):
        if unpaid_bills:
            unpaid_labels = [
                f"{b['vendor']} — ₹{b['amount']:,.2f} [Bill #{b['ref']}]"
                for b in unpaid_bills
            ] + ["-- Pay Other / On Account --"]

            def_idx = 0
            if st.session_state.pay_target_ref:
                for idx, b in enumerate(unpaid_bills):
                    if b["ref"] == st.session_state.pay_target_ref:
                        def_idx = idx
                        break

            chosen_bill_label = st.selectbox(
                "1. Choose the Unpaid Bill to Pay",
                options=unpaid_labels,
                index=def_idx,
            )

            col_p1, col_p2 = st.columns(2)

            if chosen_bill_label != "-- Pay Other / On Account --":
                chosen_b = unpaid_bills[unpaid_labels.index(chosen_bill_label)]
                pay_vendor = chosen_b["vendor"]
                pay_ref = chosen_b["ref"]
                pay_suggested_amt = chosen_b["amount"]
            else:
                pay_vendor = ""
                pay_ref = ""
                pay_suggested_amt = 0.0

            with col_p1:
                st.text_input("Supplier Name", value=pay_vendor, disabled=bool(pay_vendor))
                if pay_ref:
                    st.text_input("Bill Reference", value=pay_ref, disabled=True)
                p_date = st.date_input("Payment Date", value=date.today())
                p_amt = st.number_input(
                    "Payment Amount (₹)",
                    min_value=0.0,
                    value=float(pay_suggested_amt),
                    step=500.0,
                    format="%.2f",
                )

            with col_p2:
                p_mode = st.radio(
                    "2. How are you paying?",
                    options=["💵 Cash", "📱 UPI", "🏦 Bank Cheque", "💻 Net Banking (NEFT)"],
                    horizontal=True,
                )

                if "Cash" in p_mode:
                    p_account = "Cash"
                    st.info("💵 Cash payment selected. No bank cheque/reference required.")
                    p_inst_no = ""
                    p_chq_date = p_date
                    p_upi_app = ""
                elif "UPI" in p_mode:
                    bank_options = sorted(set(masters.get("banks", [])) | set(DEFAULT_BANKS))
                    p_account = st.selectbox(
                        "Pay From Bank Account",
                        options=bank_options,
                        index=0,
                        help="Select which company bank account the UPI payment was debited from in Tally.",
                    )
                    col_u1, col_u2 = st.columns(2)
                    with col_u1:
                        p_inst_no = st.text_input(
                            "UPI Transaction ID / UTR",
                            placeholder="e.g. 12-digit UTR (431289561234)",
                            help="Enter the 12-digit UPI transaction reference or UTR number from your payment receipt.",
                        )
                    with col_u2:
                        upi_app_choice = st.selectbox(
                            "UPI App (Optional)",
                            options=["(Not Specified)", "Google Pay (GPay)", "PhonePe", "Paytm", "BHIM UPI", "Cred UPI", "Amazon Pay", "➕ Other..."],
                            index=0,
                            help="Optional: Record which app was used in the payment narration note.",
                        )
                        if upi_app_choice == "➕ Other...":
                            p_upi_app = st.text_input("Enter UPI App Name", placeholder="e.g. WhatsApp Pay")
                        elif upi_app_choice != "(Not Specified)":
                            p_upi_app = upi_app_choice.split("(")[0].strip()
                        else:
                            p_upi_app = ""
                    p_chq_date = p_date
                    st.caption(f"📱 Paying from **{p_account}** via UPI [UTR: `{p_inst_no or 'Pending'}`]" + (f" using **{p_upi_app}**." if p_upi_app else "."))
                else:
                    bank_options = sorted(set(masters.get("banks", [])) | set(DEFAULT_BANKS))
                    p_account = st.selectbox("Pay From Bank Account", options=bank_options, index=0)
                    p_upi_app = ""

                    if "Cheque" in p_mode:
                        col_cq1, col_cq2 = st.columns(2)
                        with col_cq1:
                            p_inst_no = st.text_input("Cheque Number *", placeholder="e.g. 6-digit cheque number (Required)")
                        with col_cq2:
                            p_chq_date = st.date_input(
                                "Cheque Date (Date on Cheque)",
                                value=p_date,
                                help="The date written on the physical cheque leaf. Can be a future date for Post-Dated Cheques (PDC).",
                            )
                    else:
                        p_inst_no = st.text_input("UTR Reference Number", placeholder="e.g. 16-digit bank UTR")
                        p_chq_date = p_date

            st.write("")
            excel_locked_pay = is_excel_file_locked("data/input/Payment_Entry.xlsx")
            if excel_locked_pay:
                st.markdown(
                    """
                    <div style="background: rgba(239, 68, 68, 0.15); border: 1px solid #ef4444; border-radius: 8px; padding: 12px 16px; margin-bottom: 16px; color: #fca5a5; font-size: 13.5px; font-weight: 500;">
                        ⚠️ <b>Microsoft Excel is open on your desktop:</b> <code>data/input/Payment_Entry.xlsx</code> is currently open. Please close Excel before recording payments so data can be saved.
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            if st.button("✅ Record Payment in Tally", type="primary", use_container_width=True):
                if is_excel_file_locked("data/input/Payment_Entry.xlsx"):
                    st.error("🚫 **Cannot Record Payment:** `data/input/Payment_Entry.xlsx` is currently open in Microsoft Excel on your desktop. Please close the file in Excel first, then record payment.")
                elif not pay_vendor:
                    st.error("Please select a bill to pay.")
                elif p_amt is None or p_amt <= 0:
                    st.error("Please enter a payment amount greater than ₹0.")
                elif "Cheque" in p_mode and not (p_inst_no and p_inst_no.strip()):
                    st.error("⚠️ Cheque Number is mandatory! You cannot record a cheque payment without entering the cheque number.")
                else:
                    with st.spinner("Recording payment in Tally Prime..."):
                        clean_mode = "Cash" if "Cash" in p_mode else ("UPI" if "UPI" in p_mode else ("Cheque" if "Cheque" in p_mode else "Net Banking"))
                        res = post_single_payment(
                            company=st.session_state.company,
                            date_str=p_date.strftime("%Y%m%d"),
                            vendor_name=pay_vendor,
                            amount=p_amt,
                            payment_mode=clean_mode,
                            bank_or_cash_ledger=p_account,
                            cheque_no=p_inst_no,
                            cheque_date_str=p_chq_date.strftime("%Y%m%d") if "Cheque" in p_mode else p_date.strftime("%Y%m%d"),
                            linked_bill_ref=pay_ref,
                            upi_app=p_upi_app,
                            host=st.session_state.host,
                            port=st.session_state.port,
                        )
                        if res.get("success"):
                            # Auto-append to Excel Payment_Entry.xlsx
                            xl_res = append_payment_to_excel(
                                date_val=p_date,
                                vendor_name=pay_vendor,
                                bank_or_cash=p_account,
                                amount=p_amt,
                            )
                            xl_note = ""
                            if xl_res.get("success"):
                                sheet_note = f" (Sheet: `{xl_res.get('sheet')}`)"
                                xl_note = f"📁 Excel Auto-Save: Appended to <code>data/input/Payment_Entry.xlsx</code>{sheet_note}"

                            st.session_state.saved_payment_info = {
                                "vendor": pay_vendor,
                                "ref": pay_ref or "General",
                                "amount": float(p_amt),
                                "mode": clean_mode,
                                "account": p_account,
                                "xl_note": xl_note,
                            }
                            if xl_res.get("locked"):
                                st.session_state.excel_locked_warning = f"⚠️ File '{Path(xl_res.get('file', 'Payment_Entry.xlsx')).name}' is open in Excel. Please close it so future payments auto-save."

                            st.session_state.pay_target_ref = ""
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


# ==============================================================================
# TAB 3: BILLS & STATEMENTS
# ==============================================================================
with tab_overview:
    st.markdown("### 📋 Bills & Supplier Statements")
    st.caption("View open unpaid bills, or inspect past payment history for any supplier.")

    if st.session_state.get("excel_locked_warning"):
        st.warning(st.session_state.excel_locked_warning)
        st.session_state.excel_locked_warning = None

    sub_view = st.radio(
        "View Mode",
        options=["🔴 Unpaid Bills (Need Payment)", "🟢 All Supplier Statements & History"],
        horizontal=True,
        label_visibility="collapsed",
    )

    st.write("")

    if "Unpaid" in sub_view:
        if unpaid_bills:
            st.markdown(f"**Found {len(unpaid_bills)} unpaid bill(s) totaling ₹{tot_unpaid_val:,.2f}:**")
            for idx, b in enumerate(unpaid_bills):
                st.markdown(
                    f"""
                    <div class="bill-item-card">
                        <div style="display: flex; justify-content: space-between; align-items: center;">
                            <div>
                                <div style="font-size: 16px; font-weight: 700;">{b['vendor']}</div>
                                <div style="font-size: 13px; opacity: 0.75;">Bill #{b['ref']} &nbsp;|&nbsp; Date: {b['date']} &nbsp;|&nbsp; {b.get('item', 'Goods/Services')}</div>
                            </div>
                            <div style="text-align: right;">
                                <div style="font-size: 18px; font-weight: 700; color: #ef4444;">₹ {b['amount']:,.2f}</div>
                                <div style="font-size: 12px; opacity: 0.75;">Pending Payment</div>
                            </div>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

                # Toggle inline quick settlement
                is_settling = st.session_state.get(f"settle_active_{idx}", False)
                btn_label = "✖ Close Settlement Box" if is_settling else "💳 Settle This Bill Now"
                btn_type = "secondary" if is_settling else "primary"
                if st.button(btn_label, key=f"pay_btn_{idx}", type=btn_type, use_container_width=True):
                    st.session_state[f"settle_active_{idx}"] = not is_settling
                    st.rerun()

                if is_settling:
                    with st.container(border=True):
                        st.markdown(f"**⚡ Instant Settlement for Bill #{b['ref']} — {b['vendor']}**")
                        col_q1, col_q2 = st.columns(2)
                        with col_q1:
                            st.text_input("Supplier Name", value=b["vendor"], disabled=True, key=f"q_v_{idx}")
                            st.text_input("Bill Reference", value=b["ref"], disabled=True, key=f"q_r_{idx}")
                            q_amt = st.number_input("Amount to Pay (₹)", value=float(b["amount"]), min_value=0.01, step=500.0, format="%.2f", key=f"q_amt_{idx}")
                            q_date = st.date_input("Payment Date", value=date.today(), key=f"q_dt_{idx}")

                        with col_q2:
                            q_mode = st.radio(
                                "How are you paying?",
                                options=["💵 Cash", "📱 UPI App", "🏦 Bank Cheque", "💻 Net Banking (NEFT)"],
                                horizontal=True,
                                key=f"q_mod_{idx}",
                            )
                            if "Cash" in q_mode:
                                q_account = "Cash"
                                q_inst = ""
                                q_chq_date = q_date
                                q_upi_app = ""
                                st.info("💵 Cash payment. Ledger `Cash` will be credited in Tally.")
                            elif "UPI" in q_mode:
                                bank_options = sorted(set(masters.get("banks", [])) | set(DEFAULT_BANKS))
                                q_account = st.selectbox("Pay From Bank Account", options=bank_options, index=0, key=f"q_bnk_upi_{idx}", help="Bank linked to UPI that payment was debited from.")
                                col_u1, col_u2 = st.columns(2)
                                with col_u1:
                                    q_inst = st.text_input("UPI Transaction ID / UTR", placeholder="e.g. 12-digit UTR (431289561234)", key=f"q_uref_{idx}")
                                with col_u2:
                                    q_uapp_choice = st.selectbox(
                                        "UPI App (Optional)",
                                        options=["(Not Specified)", "Google Pay (GPay)", "PhonePe", "Paytm", "BHIM UPI", "Cred UPI", "Amazon Pay", "➕ Other..."],
                                        index=0,
                                        key=f"q_uapp_{idx}",
                                        help="Optional: Record which app was used in the payment narration note.",
                                    )
                                    if q_uapp_choice == "➕ Other...":
                                        q_upi_app = st.text_input("Other App Name", placeholder="e.g. WhatsApp Pay", key=f"q_cu_{idx}")
                                    elif q_uapp_choice != "(Not Specified)":
                                        q_upi_app = q_uapp_choice.split("(")[0].strip()
                                    else:
                                        q_upi_app = ""
                                q_chq_date = q_date
                                st.caption(f"📱 Paying from **{q_account}** via UPI [UTR: `{q_inst or 'Pending'}`]" + (f" using **{q_upi_app}**." if q_upi_app else "."))
                            else:
                                bank_options = sorted(set(masters.get("banks", [])) | set(DEFAULT_BANKS))
                                q_account = st.selectbox("Pay From Bank Account", options=bank_options, index=0, key=f"q_bnk_{idx}")
                                q_upi_app = ""
                                if "Cheque" in q_mode:
                                    col_cq1, col_cq2 = st.columns(2)
                                    with col_cq1:
                                        q_inst = st.text_input("Cheque Number *", placeholder="e.g. 6-digit cheque number (Required)", key=f"q_chq_{idx}")
                                    with col_cq2:
                                        q_chq_date = st.date_input(
                                            "Cheque Date (Date on Cheque)",
                                            value=q_date,
                                            key=f"q_chq_dt_{idx}",
                                            help="Date written on the physical cheque leaf. Can be a future date for Post-Dated Cheques (PDC).",
                                        )
                                else:
                                    q_inst = st.text_input("UTR Reference", placeholder="e.g. 16-digit UTR", key=f"q_utr_{idx}")
                                    q_chq_date = q_date

                        st.write("")
                        excel_locked_pay = is_excel_file_locked("data/input/Payment_Entry.xlsx")
                        if excel_locked_pay:
                            st.markdown(
                                """
                                <div style="background: rgba(239, 68, 68, 0.15); border: 1px solid #ef4444; border-radius: 8px; padding: 10px 14px; margin-bottom: 12px; color: #fca5a5; font-size: 13px; font-weight: 500;">
                                    ⚠️ <b>Microsoft Excel is open:</b> <code>data/input/Payment_Entry.xlsx</code> is open on your desktop. Close Excel to record payments.
                                </div>
                                """,
                                unsafe_allow_html=True,
                            )

                        if st.button(f"✅ Confirm & Record ₹{q_amt:,.2f} Payment in Tally", type="primary", key=f"q_sub_{idx}", use_container_width=True):
                            if is_excel_file_locked("data/input/Payment_Entry.xlsx"):
                                st.error("🚫 **Cannot Record Payment:** `data/input/Payment_Entry.xlsx` is currently open in Microsoft Excel on your desktop. Please close the file in Excel first, then record payment.")
                            elif "Cheque" in q_mode and not (q_inst and q_inst.strip()):
                                st.error("⚠️ Cheque Number is mandatory! You cannot record a cheque payment without entering the cheque number.")
                            else:
                                with st.spinner(f"Recording payment of ₹{q_amt:,.2f} for {b['vendor']} in Tally..."):
                                    clean_mode = "Cash" if "Cash" in q_mode else ("UPI" if "UPI" in q_mode else ("Cheque" if "Cheque" in q_mode else "Net Banking"))
                                    res = post_single_payment(
                                        company=st.session_state.company,
                                        date_str=q_date.strftime("%Y%m%d"),
                                        vendor_name=b["vendor"],
                                        amount=q_amt,
                                        payment_mode=clean_mode,
                                        bank_or_cash_ledger=q_account,
                                        cheque_no=q_inst,
                                        cheque_date_str=q_chq_date.strftime("%Y%m%d") if "Cheque" in q_mode else q_date.strftime("%Y%m%d"),
                                        linked_bill_ref=b["ref"],
                                        upi_app=q_upi_app,
                                        host=st.session_state.host,
                                        port=st.session_state.port,
                                    )
                                    if res.get("success"):
                                        xl_res = append_payment_to_excel(
                                            date_val=q_date,
                                            vendor_name=b["vendor"],
                                            bank_or_cash=q_account,
                                            amount=q_amt,
                                        )
                                        xl_note = ""
                                        if xl_res.get("success"):
                                            sheet_note = f" (Sheet: `{xl_res.get('sheet')}`)"
                                            xl_note = f"📁 Excel Auto-Save: Appended to <code>data/input/Payment_Entry.xlsx</code>{sheet_note}"

                                        st.session_state.saved_payment_info = {
                                            "vendor": b["vendor"],
                                            "ref": b["ref"],
                                            "amount": float(q_amt),
                                            "mode": clean_mode,
                                            "account": q_account,
                                            "xl_note": xl_note,
                                        }
                                        if xl_res.get("locked"):
                                            st.session_state.excel_locked_warning = f"⚠️ File '{Path(xl_res.get('file', 'Payment_Entry.xlsx')).name}' is open in Excel."
                                        st.session_state[f"settle_active_{idx}"] = False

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
                    <div style="font-size: 40px; margin-bottom: 8px;">✅</div>
                    <div style="font-size: 18px; font-weight: 700; margin-bottom: 6px;">Zero Outstanding Bills</div>
                    <div style="font-size: 14px; opacity: 0.75; max-width: 480px; margin: 0 auto;">
                        All supplier accounts are 100% reconciled in Tally Prime (₹0.00 liability).
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    else:
        # Supplier History
        v_inspect_list = ["-- Select Supplier to Inspect --"] + masters.get("vendors", [])
        chosen_inspect_v = st.selectbox("Select Supplier Account", options=v_inspect_list, index=0)

        if chosen_inspect_v and chosen_inspect_v != "-- Select Supplier to Inspect --":
            stmt = get_vendor_statement(st.session_state.company, chosen_inspect_v, st.session_state.host, st.session_state.port)

            col_s1, col_s2, col_s3 = st.columns(3)
            with col_s1:
                st.markdown(
                    f"""
                    <div class="kpi-card kpi-card-blue">
                        <div class="kpi-label">Total Invoiced</div>
                        <div class="kpi-value" style="color: #60a5fa;">₹ {stmt.get('total_bills', 0.0):,.2f}</div>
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
                        <div class="kpi-value" style="color: #34d399;">₹ {stmt.get('total_paid', 0.0):,.2f}</div>
                        <div class="kpi-sub">Lifetime settlements cleared</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with col_s3:
                bal = stmt.get("closing_balance", 0.0)
                bal_color = "#34d399" if abs(bal) < 0.01 else "#f87171"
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

                with st.expander("🛠️ Delete Mistaken or Duplicate Entry"):
                    del_items = [f"{t['type']} #{t['voucher_no']} | Date: {t['date']} | Amount: ₹{max(t['bill_amount'], t['paid_amount']):,.2f}" for t in txns]
                    target_del_item = st.selectbox("Choose entry to delete", options=del_items)
                    if st.button("🗑️ Delete from Tally Prime", type="secondary"):
                        t_idx = del_items.index(target_del_item)
                        target_del = txns[t_idx]
                        res = delete_single_voucher(st.session_state.company, target_del["date"], target_del["type"], target_del["voucher_no"], st.session_state.host, st.session_state.port)
                        if res.get("deleted", 0) > 0 or res.get("success"):
                            st.session_state.toast_msg = f"🗑️ Voucher #{target_del['voucher_no']} deleted successfully from Tally Prime!"
                            st.session_state.toast_icon = "🗑️"
                            st.rerun()
                        else:
                            st.error(f"Could not delete: {res.get('line_error') or 'Check Tally connection'}")
            else:
                st.info("No transaction history found for this supplier.")

# Co-branded footer
footer_logo_tag = (
    f'<img src="data:image/jpeg;base64,{LOGO_B64}" style="width: 22px; height: 22px; border-radius: 50%; object-fit: cover; vertical-align: middle; border: 1px solid #d7e0d8;" />'
    if LOGO_B64
    else '<span>🌊</span>'
)
st.markdown(
    f"""
    <div class="app-footer" style="display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; font-size: 12px; margin-top: 0; padding: 8px 0 12px 0; gap: 12px; border-top: 1px solid #d7e0d8; color: #64736a;">
        <div style="display: flex; align-items: center; gap: 10px;">
            {footer_logo_tag}
            <span><b style="color: #202b25;">TallyFlow</b> <span style="font-size: 10px; background: #e5f2eb; color: #187653; border: 1px solid #bdd9c8; padding: 1px 6px; border-radius: 5px; margin-left: 3px;">v1.0</span> &nbsp;&bull;&nbsp; Developed by <b style="color: #202b25;">ThoorigAi</b></span>
        </div>
        <div>
            <i>Colour Your Future</i> &nbsp;|&nbsp; &copy; 2026 ThoorigAi. All rights reserved.
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)




