"""
Subscription & Recurring Bill Optimizer (v2 Enhanced UI)
5th Semester FinTech & Machine Learning Mini Project
Built with Streamlit, SQLite, Scikit-Learn (Random Forest + Isolation Forest), and Plotly.
"""

import hashlib
import io
import os
import sqlite3
import zipfile
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from auth import validate_credentials_format
from auto_usage_tracker import (
    SERVICE_CATALOG,
    compute_sync_preview_and_apply,
    discover_installed_browser_history_paths,
    ensure_extension_receiver,
    parse_ott_watch_history_csv,
    scan_local_browsers_30d,
    scan_running_desktop_apps,
)
from database import (
    add_bill_history_entry,
    add_subscription,
    authenticate_user,
    bulk_sync_subscription_usage,
    delete_subscription,
    get_bill_history,
    get_connection,
    get_ignored_free_apps,
    get_logged_usage_sessions,
    get_user_by_id,
    get_user_subscriptions,
    ignore_free_tier_app,
    init_db,
    record_detected_usage_sessions,
    register_user,
    reset_demo_data,
    unignore_free_tier_app,
    update_subscription_item,
    update_user_financials,
)
try:
    import email_utils
    auto_dispatch_alert_email = email_utils.auto_dispatch_alert_email
    SYSTEM_SENDER_EMAIL = getattr(email_utils, "SYSTEM_SENDER_EMAIL", "")
except ModuleNotFoundError:
    email_utils = None
    SYSTEM_SENDER_EMAIL = ""

    def auto_dispatch_alert_email(recipient_email: str, alert_lines: list):
        return False, "Email alerts disabled (email_utils not configured)."
auto_dispatch_alert_email = email_utils.auto_dispatch_alert_email
SYSTEM_SENDER_EMAIL = getattr(email_utils, 'SYSTEM_SENDER_EMAIL', '')
from ml_utils import (
    analyze_subscriptions_df,
    load_model_metrics,
    load_models,
    normalize_monthly_cost,
    scan_bank_statement_csv,
)
from train_model import train_and_save_models

# Safe fallback helpers in case database.py does not yet define get_user_email / save_user_email
try:
    from database import get_user_email, save_user_email
except ImportError:
    def save_user_email(user_id: int, email: str) -> None:
        conn = get_connection()
        cur = conn.cursor()
        try:
            cur.execute("ALTER TABLE users ADD COLUMN email TEXT DEFAULT ''")
        except sqlite3.OperationalError:
            pass
        cur.execute("UPDATE users SET email = ? WHERE id = ?", (email.strip(), int(user_id)))
        conn.commit()
        conn.close()

    def get_user_email(user_id: int) -> str:
        conn = get_connection()
        cur = conn.cursor()
        try:
            cur.execute("ALTER TABLE users ADD COLUMN email TEXT DEFAULT ''")
        except sqlite3.OperationalError:
            pass
        row = cur.execute("SELECT email FROM users WHERE id = ?", (int(user_id),)).fetchone()
        conn.close()
        return (row["email"] or "").strip() if row and row["email"] else ""


st.set_page_config(
    page_title="Subscription & Recurring Bill Optimizer",
    page_icon="💳",
    layout="wide",
    initial_sidebar_state="expanded",
)

init_db()
EXT_ONLINE, EXT_PORT = ensure_extension_receiver()

CATEGORY_ICONS = {
    "OTT": "🎬",
    "SaaS/Cloud": "☁️",
    "Utility": "⚡",
    "Telecom": "📡",
    "Fitness": "🏋️",
    "Food/Lifestyle": "🍔",
}

ACTION_COLORS = {
    "Keep": ("#DCFCE7", "#15803D", "Keep"),
    "Downgrade": ("#FEF3C7", "#B45309", "Downgrade"),
    "Cancel": ("#FEE2E2", "#B91C1C", "Cancel"),
}

# --- Modern SaaS FinTech Design System CSS ---
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    }

    .block-container {
        padding-top: 1.4rem;
        padding-bottom: 2.5rem;
        max-width: 1380px;
    }

    /* Hero Header Banner */
    .hero-banner {
        background: linear-gradient(135deg, #0F172A 0%, #1E3A8A 58%, #2563EB 100%);
        border-radius: 16px;
        padding: 24px 28px;
        color: #FFFFFF;
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 16px;
        box-shadow: 0 10px 25px -5px rgba(30, 58, 138, 0.28);
        margin-bottom: 1.25rem;
    }
    .hero-title {
        font-size: 1.65rem;
        font-weight: 800;
        letter-spacing: -0.02em;
        margin: 0;
        color: #FFFFFF;
    }
    .hero-subtitle {
        font-size: 0.92rem;
        color: #CBD5E1;
        margin-top: 5px;
    }
    .hero-pill-group {
        display: flex;
        gap: 10px;
        flex-wrap: wrap;
    }
    .hero-pill {
        background: rgba(255, 255, 255, 0.14);
        backdrop-filter: blur(8px);
        border: 1px solid rgba(255, 255, 255, 0.22);
        border-radius: 999px;
        padding: 7px 15px;
        font-size: 0.82rem;
        font-weight: 600;
        color: #F8FAFC;
    }

    /* Elevated KPI Metric Cards */
    .kpi-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-top: 4px solid #2563EB;
        border-radius: 14px;
        padding: 18px 20px;
        box-shadow: 0 4px 12px rgba(15, 23, 42, 0.04);
        transition: transform 0.18s ease, box-shadow 0.18s ease;
        height: 100%;
    }
    .kpi-card:hover {
        transform: translateY(-2px);
        box-shadow: 0 8px 18px rgba(15, 23, 42, 0.08);
    }
    .kpi-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 8px;
    }
    .kpi-title {
        font-size: 0.82rem;
        color: #64748B;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.03em;
    }
    .kpi-icon {
        font-size: 1.2rem;
        background: #EFF6FF;
        padding: 5px 9px;
        border-radius: 9px;
    }
    .kpi-value {
        font-size: 1.7rem;
        color: #0F172A;
        font-weight: 800;
        letter-spacing: -0.02em;
    }
    .kpi-sub {
        font-size: 0.80rem;
        color: #475569;
        margin-top: 6px;
        font-weight: 500;
    }

    /* Upcoming Renewal Mini Cards */
    .renewal-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 14px 16px;
        box-shadow: 0 2px 6px rgba(15, 23, 42, 0.03);
        margin-bottom: 8px;
    }
    .renewal-top {
        display: flex;
        justify-content: space-between;
        align-items: center;
        font-weight: 700;
        color: #0F172A;
        font-size: 0.92rem;
    }
    .renewal-meta {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-top: 8px;
        font-size: 0.80rem;
        color: #64748B;
    }
    .badge-urgent {
        background: #FEF2F2;
        color: #DC2626;
        border: 1px solid #FECACA;
        padding: 2px 9px;
        border-radius: 999px;
        font-size: 0.74rem;
        font-weight: 700;
    }
    .badge-soon {
        background: #FFFBEB;
        color: #D97706;
        border: 1px solid #FDE68A;
        padding: 2px 9px;
        border-radius: 999px;
        font-size: 0.74rem;
        font-weight: 700;
    }

    /* Section Card Wrapper */
    .section-header {
        font-size: 1.08rem;
        font-weight: 700;
        color: #0F172A;
        margin-bottom: 0.25rem;
    }

    /* Styled Streamlit Tabs */
    .stTabs [data-baseweb="tab-list"] {
        gap: 8px;
        background-color: #FFFFFF;
        padding: 6px 8px;
        border-radius: 12px;
        border: 1px solid #E2E8F0;
    }
    .stTabs [data-baseweb="tab"] {
        border-radius: 8px;
        padding: 8px 16px;
        font-weight: 600;
        font-size: 0.88rem;
    }
    .stTabs [aria-selected="true"] {
        background-color: #EFF6FF !important;
        color: #1D4ED8 !important;
    }

    /* Sidebar Budget Progress Bar */
    .budget-bar-track {
        width: 100%;
        height: 10px;
        background: #E2E8F0;
        border-radius: 999px;
        overflow: hidden;
        margin: 8px 0 4px 0;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def compute_health_score(analyzed_df: pd.DataFrame, budget_cap: float) -> int:
    """Calculates a 0-100 Subscription Financial Health Score based on waste, spikes, and budget cap."""
    if analyzed_df.empty:
        return 100
    total_burn = analyzed_df["normalized_monthly_inr"].sum()
    keep_ratio = (analyzed_df["ml_recommendation"] == "Keep").mean()
    spike_penalty = int(analyzed_df["is_bill_spike"].sum()) * 10
    over_budget_ratio = max(0.0, (total_burn - budget_cap) / max(budget_cap, 1.0))
    budget_penalty = min(30.0, over_budget_ratio * 35.0)
    raw_score = (keep_ratio * 70.0) + 30.0 - spike_penalty - budget_penalty
    return int(np.clip(round(raw_score), 15, 100))


def style_plotly_fig(fig, height: int = 350):
    fig.update_layout(
        template="plotly_white",
        height=height,
        margin=dict(t=48, b=24, l=20, r=20),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, sans-serif", color="#0F172A"),
        title_font=dict(size=15, color="#0F172A"),
    )
    return fig


def render_login_page() -> None:
    st.markdown(
        """
        <style>
        /* Front-page only styling */
        .auth-header-wrap {
            text-align: center;
            margin: 24px auto 18px auto;
            max-width: 540px;
        }
        .auth-pill {
            display: inline-block;
            background: #EFF6FF;
            color: #1D4ED8;
            border: 1px solid #BFDBFE;
            font-size: 0.75rem;
            font-weight: 700;
            letter-spacing: 0.05em;
            padding: 4px 14px;
            border-radius: 999px;
            margin-bottom: 12px;
        }
        .auth-main-title {
            font-size: 1.85rem;
            font-weight: 800;
            color: #0F172A;
            line-height: 1.25;
            margin: 0 0 6px 0;
        }
        .auth-sub-title {
            font-size: 0.92rem;
            color: #64748B;
            margin: 0;
        }
        div[data-testid="stVerticalBlockBorderWrapper"] {
            border-radius: 16px !important;
            box-shadow: 0 10px 28px rgba(15, 23, 42, 0.07) !important;
            border: 1px solid #E2E8F0 !important;
            background: #FFFFFF !important;
            padding: 6px !important;
        }
        </style>
        <div class="auth-header-wrap">
            <div class="auth-pill">AI &amp; ML FINANCIAL AUDITOR</div>
            <h1 class="auth-main-title">Subscription &amp; Recurring Bill Optimizer</h1>
            <p class="auth-sub-title">Automated Usage Tracking, Mandate Analysis &amp; Bill Anomaly Detection</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    _, col_right, _ = st.columns([1.1, 1.25, 1.1])

    with col_right:
        with st.container(border=True):
            st.markdown("### 👋 Welcome Back")
            st.caption("Sign in to your personal recurring finance workspace or launch the instant viva demo.")

            tab_login, tab_signup = st.tabs(["🔐 Sign In", "📝 Create New Account"])

            with tab_login:
                login_email = st.text_input(
                    "Email for Automatic Alerts",
                    placeholder="you@gmail.com (saved to your account after first login)",
                    key="login_alert_email",
                )

                with st.form("login_form"):
                    username = st.text_input("Username", placeholder="e.g., demo_user")
                    password = st.text_input("Password", type="password", placeholder="Enter your password")
                    submitted = st.form_submit_button("Sign In to Dashboard", type="primary", use_container_width=True)
                    if submitted:
                        user = authenticate_user(username, password)
                        if user:
                            st.session_state["user_id"] = user["id"]
                            clean_em = login_email.strip()
                            if "@" in clean_em:
                                save_user_email(user["id"], clean_em)
                                st.session_state["user_email"] = clean_em
                            else:
                                st.session_state["user_email"] = get_user_email(user["id"])
                            st.session_state.pop("last_auto_mail_sig", None)
                            st.rerun()
                        else:
                            st.error("Invalid username or password.")

                st.divider()
                if st.button("⚡ 1-Click Instant Viva Demo Login", use_container_width=True):
                    demo_user = authenticate_user("demo_user", "demo123")
                    if demo_user:
                        st.session_state["user_id"] = demo_user["id"]
                        clean_em = login_email.strip()
                        if "@" in clean_em:
                            save_user_email(demo_user["id"], clean_em)
                            st.session_state["user_email"] = clean_em
                        else:
                            saved_demo_em = get_user_email(demo_user["id"])
                            fallback_em = SYSTEM_SENDER_EMAIL if "@" in SYSTEM_SENDER_EMAIL and "your_gmail" not in SYSTEM_SENDER_EMAIL else ""
                            st.session_state["user_email"] = saved_demo_em or fallback_em
                        st.session_state.pop("last_auto_mail_sig", None)
                        st.rerun()
                st.caption("Demo Credentials: `demo_user` / `demo123` (11 pre-loaded services + utility spike alert)")

            with tab_signup:
                with st.form("signup_form"):
                    new_fullname = st.text_input("Full Name", placeholder="e.g., Priya Nair")
                    new_username = st.text_input("Username", placeholder="e.g., priya_nair")
                    new_password = st.text_input("Password (min 6 characters)", type="password")
                    reg_email = st.text_input("Email for Automatic Alerts", placeholder="you@gmail.com")
                    c1, c2 = st.columns(2)
                    with c1:
                        inc = st.number_input("Monthly Income (₹)", min_value=5000.0, value=35000.0, step=1000.0)
                    with c2:
                        cap = st.number_input("Recurring Cap (₹)", min_value=500.0, value=4500.0, step=250.0)
                    if st.form_submit_button("Create Free Account", type="primary", use_container_width=True):
                        valid, msg = validate_credentials_format(new_username, new_password)
                        if not valid:
                            st.warning(msg)
                        elif "@" not in reg_email.strip():
                            st.warning("Please enter a valid email address for automatic renewal alerts.")
                        else:
                            ok, res_msg = register_user(new_username, new_fullname, new_password, inc, cap)
                            if ok:
                                created_u = authenticate_user(new_username, new_password)
                                if created_u:
                                    save_user_email(created_u["id"], reg_email.strip())
                                st.success(res_msg)
                            else:
                                st.error(res_msg)


def render_dashboard(user: dict) -> None:
    user_id = user["id"]
    monthly_income = float(user["monthly_income"])
    budget_cap = float(user["monthly_budget_cap"])

    all_subs_df = get_user_subscriptions(user_id, active_only=False)
    active_subs_df = all_subs_df[all_subs_df["status"] == "Active"].copy() if not all_subs_df.empty else pd.DataFrame()
    analyzed_df = (
        analyze_subscriptions_df(active_subs_df, monthly_income)
        if not active_subs_df.empty
        else pd.DataFrame()
    )

    total_monthly_burn = float(analyzed_df["normalized_monthly_inr"].sum()) if not analyzed_df.empty else 0.0
    cap_pct = (total_monthly_burn / max(budget_cap, 1.0)) * 100.0
    health_score = compute_health_score(analyzed_df, budget_cap)

    # --- Sidebar Control Center ---
    with st.sidebar:
        st.markdown(
            f"""
            <div style="background:#0F172A;color:#FFFFFF;padding:16px;border-radius:14px;margin-bottom:14px;">
                <div style="font-size:0.75rem;color:#93C5FD;font-weight:700;text-transform:uppercase;">Active Workspace</div>
                <div style="font-size:1.1rem;font-weight:700;margin-top:2px;">👤 {user['full_name']}</div>
                <div style="font-size:0.80rem;color:#94A3B8;">@{user['username']}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        with st.container(border=True):
            st.markdown("**📺 Automatic OTT & App Usage**")
            auto_boot_scan = st.toggle(
                "Auto-sync my local Browsers & Desktop Apps",
                value=st.session_state.get("auto_ott_boot_toggle", False),
                key="auto_ott_boot_toggle",
                help="Automatically reads local Chrome/Edge/Brave/Firefox 30-day OTT history & open Desktop Apps (Spotify, Netflix, Adobe) with zero APIs!",
            )
            if auto_boot_scan and not st.session_state.get("did_boot_ott_scan", False):
                b_sess, _ = scan_local_browsers_30d(30)
                d_sess = scan_running_desktop_apps()
                record_detected_usage_sessions(user_id, b_sess + d_sess)
                compute_sync_preview_and_apply(user_id, monthly_income, auto_apply=True)
                st.session_state["did_boot_ott_scan"] = True
                st.rerun()
            elif not auto_boot_scan:
                st.session_state["did_boot_ott_scan"] = False

            st.caption(f"Chrome Extension Listener: `127.0.0.1:{EXT_PORT}`")

        bar_color = "#16A34A" if cap_pct <= 80 else ("#F59E0B" if cap_pct <= 100 else "#DC2626")
        bar_width = min(cap_pct, 100.0)
        st.markdown(
            f"""
            <div style="background:#FFFFFF;border:1px solid #E2E8F0;padding:13px 14px;border-radius:12px;margin-bottom:14px;">
                <div style="display:flex;justify-content:space-between;font-size:0.80rem;font-weight:600;color:#475569;">
                    <span>Monthly Cap Usage</span>
                    <span style="color:{bar_color};font-weight:700;">{cap_pct:.0f}%</span>
                </div>
                <div class="budget-bar-track">
                    <div style="width:{bar_width:.1f}%;height:100%;background:{bar_color};border-radius:999px;"></div>
                </div>
                <div style="font-size:0.76rem;color:#64748B;">₹{total_monthly_burn:,.0f} of ₹{budget_cap:,.0f} cap</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        with st.expander("⚙️ Edit Income & Budget Cap", expanded=False):
            new_inc = st.number_input("Monthly Income / Stipend (₹)", min_value=5000.0, value=monthly_income, step=1000.0)
            new_cap = st.number_input("Monthly Recurring Cap (₹)", min_value=500.0, value=budget_cap, step=250.0)
            if st.button("Save Profile", use_container_width=True, type="primary"):
                update_user_financials(user_id, new_inc, new_cap)
                st.toast("Financial profile saved!")
                st.rerun()

        if not analyzed_df.empty:
            csv_report = analyzed_df.to_csv(index=False).encode("utf-8")
            st.download_button(
                "📥 Export AI Audit Report (.csv)",
                data=csv_report,
                file_name=f"subscription_audit_{user['username']}.csv",
                mime="text/csv",
                use_container_width=True,
            )

        st.divider()
        if user["username"] == "demo_user":
            if st.button("🔄 Reset Demo Dataset", use_container_width=True):
                reset_demo_data(user_id)
                st.session_state.pop("last_auto_mail_sig", None)
                st.toast("Demo subscriptions restored!")
                st.rerun()

        if st.button("🚪 Sign Out", use_container_width=True):
            st.session_state.pop("user_id", None)
            st.session_state.pop("user_email", None)
            st.session_state.pop("last_auto_mail_sig", None)
            st.rerun()

    # --- Top Hero Banner ---
    health_badge_text = "Excellent" if health_score >= 75 else ("Needs Review" if health_score >= 50 else "High Leak Risk")
    income_pct_total = (total_monthly_burn / max(monthly_income, 1.0)) * 100.0
    st.markdown(
        f"""
        <div class="hero-banner">
            <div>
                <h1 class="hero-title">💳 Subscription &amp; Recurring Bill Optimizer</h1>
                <div class="hero-subtitle">
                    Real-time Cost-Per-Use classification, UPI AutoPay tracking, and Isolation Forest utility bill anomaly detection
                </div>
            </div>
            <div class="hero-pill-group">
                <div class="hero-pill">🛡️ Health Score: {health_score}/100 ({health_badge_text})</div>
                <div class="hero-pill">💼 Income Share: {income_pct_total:.1f}% of ₹{monthly_income:,.0f}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab1, tab_ott, tab2, tab3, tab4, tab5 = st.tabs(
        [
            "📊 Executive Overview",
            "📺 Auto OTT & App Usage",
            "📋 Subscription Ledger",
            "📂 Optional Bank CSV Import",
            "🤖 AI Optimizer",
            "🧠 ML Lab & Viva Sandbox",
        ]
    )

    # =========================================================================
    # TAB 1: EXECUTIVE OVERVIEW
    # =========================================================================
    with tab1:
        if not analyzed_df.empty:
            tmp_ap = analyzed_df.copy()
            tmp_ap["days_left"] = (
                pd.to_datetime(tmp_ap["next_renewal_date"], errors="coerce").dt.date - date.today()
            ).apply(lambda d: d.days if pd.notna(d) else 999)

            upcoming_df = tmp_ap[tmp_ap["days_left"].between(0, 7)].sort_values("days_left")
            alert_lines = []

            for _, u_row in upcoming_df.iterrows():
                d_left = int(u_row["days_left"])
                when_txt = "TODAY" if d_left == 0 else f"in {d_left} day(s)"
                pay_mode = "UPI AutoPay" if int(u_row.get("auto_pay_enabled", 1)) == 1 else "Renewal Due"
                verdict = u_row["ml_recommendation"]
                msg_line = (
                    f"{u_row['service_name']} (₹{u_row['amount_inr']:.0f}) — {pay_mode} {when_txt} "
                    f"| AI Verdict: {verdict} ({u_row['insight_reason']})"
                )
                alert_lines.append(f"• {msg_line}")
                if verdict in ["Cancel", "Downgrade"]:
                    st.error(f"🚨 **Urgent {pay_mode} Stop Alert:** {msg_line}")
                else:
                    st.warning(f"⏳ **Upcoming {pay_mode} Reminder:** {msg_line}")

            for _, s_row in tmp_ap[tmp_ap["is_bill_spike"]].iterrows():
                spike_msg = f"{s_row['service_name']} jumped +{s_row['price_hike_pct']:.1f}% to ₹{s_row['amount_inr']:.0f}"
                alert_lines.append(f"• Utility Bill Spike: {spike_msg}")

            # Automatic background email using ONLY the email saved during Login / Account Creation
            user_email = (st.session_state.get("user_email") or get_user_email(user_id)).strip()
            if "@" in user_email:
                st.session_state["user_email"] = user_email

            mail_lines = list(alert_lines)
            if not mail_lines:
                for _, r_row in tmp_ap.sort_values("days_left").head(3).iterrows():
                    mail_lines.append(
                        f"• {r_row['service_name']} (₹{r_row['amount_inr']:.0f}) — Renews in {int(r_row['days_left'])} day(s) | AI Verdict: {r_row['ml_recommendation']}"
                    )

            if "@" in user_email and mail_lines:
                mail_sig = hashlib.md5((f"{user_id}:{user_email}:" + "\n".join(mail_lines)).encode()).hexdigest()
                if st.session_state.get("last_auto_mail_sig") != mail_sig:
                    sent_ok, mail_msg = auto_dispatch_alert_email(user_email, mail_lines)
                    if sent_ok:
                        st.session_state["last_auto_mail_sig"] = mail_sig
                        st.session_state["last_auto_mail_notice"] = mail_msg
                    elif mail_msg:
                        st.error(mail_msg)
                if st.session_state.get("last_auto_mail_sig") == mail_sig:
                    st.success(st.session_state["last_auto_mail_notice"])

        if analyzed_df.empty:
            st.info("Your recurring ledger is empty! Add subscriptions in **Subscription Ledger** or scan a statement in **Optional Bank CSV Import**.")
        else:
            annual_commitment = total_monthly_burn * 12.0
            autopay_count = int(analyzed_df["auto_pay_enabled"].sum())
            potential_savings = float(analyzed_df["potential_annual_savings_inr"].sum())
            cancel_or_down_cnt = int(analyzed_df["ml_recommendation"].isin(["Cancel", "Downgrade"]).sum())

            k1, k2, k3, k4 = st.columns(4)
            with k1:
                border_c = "#2563EB" if cap_pct <= 100 else "#DC2626"
                st.markdown(
                    f"""<div class="kpi-card" style="border-top-color:{border_c};">
                        <div class="kpi-header"><span class="kpi-title">Monthly Fixed Burn</span><span class="kpi-icon">💸</span></div>
                        <div class="kpi-value">₹{total_monthly_burn:,.0f}</div>
                        <div class="kpi-sub">{cap_pct:.0f}% of ₹{budget_cap:,.0f} monthly budget cap</div>
                    </div>""",
                    unsafe_allow_html=True,
                )
            with k2:
                st.markdown(
                    f"""<div class="kpi-card" style="border-top-color:#7C3AED;">
                        <div class="kpi-header"><span class="kpi-title">Annualized Outflow</span><span class="kpi-icon">📅</span></div>
                        <div class="kpi-value">₹{annual_commitment:,.0f}</div>
                        <div class="kpi-sub">Across {len(analyzed_df)} active recurring plans</div>
                    </div>""",
                    unsafe_allow_html=True,
                )
            with k3:
                st.markdown(
                    f"""<div class="kpi-card" style="border-top-color:#F59E0B;">
                        <div class="kpi-header"><span class="kpi-title">Auto-Pay Mandates</span><span class="kpi-icon">🔁</span></div>
                        <div class="kpi-value">{autopay_count} Active</div>
                        <div class="kpi-sub">{len(analyzed_df) - autopay_count} manual bill payments</div>
                    </div>""",
                    unsafe_allow_html=True,
                )
            with k4:
                st.markdown(
                    f"""<div class="kpi-card" style="border-top-color:#16A34A;">
                        <div class="kpi-header"><span class="kpi-title">AI Unlockable Savings</span><span class="kpi-icon">✨</span></div>
                        <div class="kpi-value" style="color:#15803D;">₹{potential_savings:,.0f}/yr</div>
                        <div class="kpi-sub">{cancel_or_down_cnt} plans flagged to optimize</div>
                    </div>""",
                    unsafe_allow_html=True,
                )

            st.write("")

            today = date.today()
            analyzed_df["days_until_renewal"] = pd.to_datetime(analyzed_df["next_renewal_date"]).dt.date.apply(
                lambda d: (d - today).days
            )
            spikes = analyzed_df[analyzed_df["is_bill_spike"]]
            if not spikes.empty:
                for _, sp in spikes.iterrows():
                    st.error(
                        f"🚨 **Isolation Forest Utility Spike Detected — {sp['service_name']}:** "
                        f"Current bill **₹{sp['amount_inr']:,.0f}** is **+{sp['price_hike_pct']:.0f}%** above your 3-month average (₹{sp['avg_past_3m_amount']:,.0f})."
                    )

            upcoming_14 = analyzed_df[
                (analyzed_df["days_until_renewal"] >= 0) & (analyzed_df["days_until_renewal"] <= 14)
            ].sort_values("days_until_renewal")

            if not upcoming_14.empty:
                st.markdown('<div class="section-header">⏰ Upcoming Renewals & Auto-Debits (Next 14 Days)</div>', unsafe_allow_html=True)
                rc_cols = st.columns(min(4, len(upcoming_14)))
                for idx, (_, r_item) in enumerate(upcoming_14.head(4).iterrows()):
                    icon = CATEGORY_ICONS.get(r_item["category"], "💳")
                    d_left = int(r_item["days_until_renewal"])
                    badge_cls = "badge-urgent" if d_left <= 5 else "badge-soon"
                    due_txt = "Due Today" if d_left == 0 else f"In {d_left} days"
                    ap_txt = "🔁 AutoPay ON" if r_item["auto_pay_enabled"] else "🖐️ Manual Due"
                    with rc_cols[idx]:
                        st.markdown(
                            f"""
                            <div class="renewal-card">
                                <div class="renewal-top">
                                    <span>{icon} {r_item['service_name']}</span>
                                    <span class="{badge_cls}">{due_txt}</span>
                                </div>
                                <div class="renewal-meta">
                                    <span style="font-weight:700;color:#0F172A;font-size:0.95rem;">₹{r_item['amount_inr']:,.0f}</span>
                                    <span>{ap_txt}</span>
                                </div>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )

            st.write("")

            g_col, c1, c2 = st.columns([0.9, 1.15, 1.35])
            with g_col:
                with st.container(border=True):
                    gauge_color = "#16A34A" if health_score >= 75 else ("#F59E0B" if health_score >= 50 else "#DC2626")
                    fig_gauge = go.Figure(
                        go.Indicator(
                            mode="gauge+number",
                            value=health_score,
                            number={"suffix": "/100", "font": {"size": 34, "color": "#0F172A"}},
                            title={"text": "Subscription Health Score", "font": {"size": 15, "color": "#0F172A"}},
                            gauge={
                                "axis": {"range": [0, 100], "tickwidth": 1},
                                "bar": {"color": gauge_color, "thickness": 0.32},
                                "bgcolor": "#F1F5F9",
                                "steps": [
                                    {"range": [0, 50], "color": "#FEE2E2"},
                                    {"range": [50, 75], "color": "#FEF3C7"},
                                    {"range": [75, 100], "color": "#DCFCE7"},
                                ],
                            },
                        )
                    )
                    fig_gauge = style_plotly_fig(fig_gauge, height=340)
                    st.plotly_chart(fig_gauge, use_container_width=True)

            with c1:
                with st.container(border=True):
                    cat_grp = analyzed_df.groupby("category", as_index=False)["normalized_monthly_inr"].sum()
                    fig_pie = px.pie(
                        cat_grp,
                        names="category",
                        values="normalized_monthly_inr",
                        hole=0.55,
                        title="Monthly Burn by Category (₹)",
                        color_discrete_sequence=["#2563EB", "#7C3AED", "#0D9488", "#F59E0B", "#EC4899", "#64748B"],
                    )
                    fig_pie.update_traces(textposition="inside", textinfo="percent+label")
                    fig_pie = style_plotly_fig(fig_pie, height=340)
                    fig_pie.update_layout(showlegend=False)
                    st.plotly_chart(fig_pie, use_container_width=True)

            with c2:
                with st.container(border=True):
                    fig_bar = px.bar(
                        analyzed_df.sort_values("cost_per_use_inr", ascending=False).head(8),
                        x="cost_per_use_inr",
                        y="service_name",
                        color="ml_recommendation",
                        orientation="h",
                        title="Highest Cost-Per-Use Services (₹ / Session)",
                        labels={"cost_per_use_inr": "Cost Per Use (₹)", "service_name": "", "ml_recommendation": "AI Action"},
                        color_discrete_map={"Keep": "#16A34A", "Downgrade": "#F59E0B", "Cancel": "#DC2626"},
                    )
                    fig_bar = style_plotly_fig(fig_bar, height=340)
                    fig_bar.update_layout(yaxis={"categoryorder": "total ascending"}, legend=dict(orientation="h", y=-0.18))
                    st.plotly_chart(fig_bar, use_container_width=True)

            hist_df = get_bill_history(user_id)
            if not hist_df.empty:
                with st.container(border=True):
                    fig_line = px.line(
                        hist_df,
                        x="billing_month",
                        y="amount_inr",
                        color="service_name",
                        markers=True,
                        line_shape="spline",
                        title="⚡ 6-Month Utility & Telecom Bill Trajectory (Historical Baseline vs. Spikes)",
                        labels={"billing_month": "Billing Month", "amount_inr": "Bill Amount (₹)", "service_name": "Service"},
                        color_discrete_sequence=["#DC2626", "#2563EB", "#0D9488", "#7C3AED"],
                    )
                    fig_line.update_traces(line=dict(width=3), marker=dict(size=8))
                    fig_line = style_plotly_fig(fig_line, height=320)
                    st.plotly_chart(fig_line, use_container_width=True)

    # =========================================================================
    # TAB 1B: ZERO-API AUTOMATIC OTT & APP USAGE TRACKER (FREE-TIER AWARE)
    # =========================================================================
    with tab_ott:
        ch1, ch2, ch3 = st.columns(3, gap="medium")

        with ch1:
            with st.container(border=True):
                st.markdown("##### 💻 1. Auto-Scan This Laptop Now")
                installed_browsers = discover_installed_browser_history_paths()
                if installed_browsers:
                    b_names = ", ".join(b[0] for b in installed_browsers[:3])
                    st.caption(f"Detected local profiles: **{b_names}** + live OS Desktop Apps (`Spotify`, `Netflix`, `Adobe`).")
                else:
                    st.caption("Scans installed **Chrome, Edge, Brave & Firefox** SQLite history + running Desktop Apps (`Spotify.exe`, `Netflix`, `Photoshop`).")

                st.caption("🔒 **Smart Free-Tier Protection:** Only updates subscriptions you actually pay for. Freemium apps stay excluded from billing unless you confirm you pay for Pro.")

                if st.button("🔍 Scan My Local Browsers & Desktop Apps (30d)", type="primary", use_container_width=True):
                    b_sessions, b_list = scan_local_browsers_30d(30)
                    d_sessions = scan_running_desktop_apps()
                    combined = b_sessions + d_sessions
                    if not combined:
                        st.warning(
                            f"Scanned {len(b_list)} local browser profile(s) & active OS processes, but found 0 OTT/SaaS sessions in the last 30 days on this machine. "
                            "Try the Chrome Extension or load a Watch-History log on the right!"
                        )
                    else:
                        new_n = record_detected_usage_sessions(user_id, combined)
                        _, _, upd_map = compute_sync_preview_and_apply(
                            user_id, monthly_income, auto_apply=True
                        )
                        st.success(
                            f"✅ Scanned **{len(combined)} local sessions** ({new_n} new) and synced **{len(upd_map)} paid subscription(s)** in your ledger!"
                        )
                        st.rerun()

        with ch2:
            with st.container(border=True):
                st.markdown("##### 🧩 2. Real-Time Browser Extension")
                ext_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chrome_ott_tracker_extension")
                st.caption(f"Tracks active & audio OTT tabs (`>= 2 mins`) and syncs live to `127.0.0.1:{EXT_PORT}`.")

                if os.path.isdir(ext_dir):
                    zip_buf = io.BytesIO()
                    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
                        for fname in os.listdir(ext_dir):
                            fpath = os.path.join(ext_dir, fname)
                            if os.path.isfile(fpath):
                                zf.write(fpath, os.path.join("chrome_ott_tracker_extension", fname))

                    st.download_button(
                        "⬇️ Download Chrome Extension (.zip)",
                        data=zip_buf.getvalue(),
                        file_name="chrome_ott_tracker_extension.zip",
                        mime="application/zip",
                        use_container_width=True,
                        type="primary",
                    )
                    if os.name == "nt" and st.button("📂 Open Extension Folder on PC", use_container_width=True):
                        os.startfile(ext_dir)
                else:
                    st.warning("`chrome_ott_tracker_extension` folder not found next to `app.py`.")

        with ch3:
            with st.container(border=True):
                st.markdown("##### 📱 3. Smart TV & Mobile OTT Sync")
                st.caption(
                    "Watch OTTs on your TV or Phone? Drop Netflix's official `NetflixViewingHistory.csv` (`netflix.com/viewingactivity` -> *Download All*) or test a built-in 30-day OTT profile:"
                )
                ott_file_up = st.file_uploader(
                    "Upload `NetflixViewingHistory.csv` or Browser CSV",
                    type=["csv"],
                    key="ott_watch_csv_up",
                    label_visibility="collapsed",
                )
                demo_ott_preset = st.selectbox(
                    "Or test with built-in 30-day OTT Watch Log:",
                    [
                        "Select a sample watch log...",
                        "🎬 Official Netflix ViewingActivity (16 TV/Phone episodes -> 14 watch days)",
                        "🌐 Multi-OTT 30-Day Laptop Profile (Netflix 15x, Spotify 26x, ChatGPT 25x, Cult 1x)",
                    ],
                )

                if st.button("📥 Import & Auto-Sync OTT Watch Log", use_container_width=True):
                    base_d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
                    src_df = None
                    if ott_file_up is not None:
                        src_df = pd.read_csv(ott_file_up)
                    elif demo_ott_preset.startswith("🎬"):
                        src_df = pd.read_csv(os.path.join(base_d, "sample_netflix_viewing_history.csv"))
                    elif demo_ott_preset.startswith("🌐"):
                        src_df = pd.read_csv(os.path.join(base_d, "sample_browser_ott_history.csv"))

                    if src_df is None:
                        st.warning("Upload a CSV or choose one of the two sample watch logs above first.")
                    else:
                        parsed_sess = parse_ott_watch_history_csv(src_df, default_ott_key="NETFLIX", lookback_days=30)
                        added_s = record_detected_usage_sessions(user_id, parsed_sess)
                        _, _, upd_map = compute_sync_preview_and_apply(
                            user_id, monthly_income, auto_apply=True
                        )
                        st.success(
                            f"✅ Extracted **{len(parsed_sess)} deduplicated watch sessions** ({added_s} newly logged) and updated **{len(upd_map)} paid subscription(s)**!"
                        )
                        st.rerun()

        summary_ott_df, comp_ott_df, pending_updates = compute_sync_preview_and_apply(
            user_id, monthly_income, auto_apply=True
        )
        logged_sessions_df = get_logged_usage_sessions(user_id, days=30)

        if logged_sessions_df.empty:
            st.info(
                "👆 Click **Scan My Local Browsers & Desktop Apps (30d)** on the left to read your real laptop OTT usage right now, "
                "or select a **built-in 30-day OTT Watch Log** on the right to see live automatic usage syncing!"
            )
        else:
            paid_summary_df = summary_ott_df[summary_ott_df["in_paid_ledger"] == True] if not summary_ott_df.empty else pd.DataFrame()
            free_summary_df = summary_ott_df[summary_ott_df["in_paid_ledger"] == False] if not summary_ott_df.empty else pd.DataFrame()

            m_a, m_b, m_c, m_d = st.columns(4)
            m_a.metric("Paid Subscriptions Synced", f"{len(comp_ott_df)} plans")
            m_b.metric("Paid-Plan 30d Sessions", f"{int(paid_summary_df['sessions_30d'].sum()) if not paid_summary_df.empty else 0} uses")
            m_c.metric("Paid-Plan Active Watch/Use Time", f"{paid_summary_df['total_hours_30d'].sum() if not paid_summary_df.empty else 0.0:.1f} hrs")
            m_d.metric("Free-Tier Apps Excluded (₹0)", f"{len(free_summary_df)} apps")

            c_chart, c_tbl = st.columns([1.05, 1.25], gap="medium")
            with c_chart:
                with st.container(border=True):
                    show_free_in_chart = st.toggle(
                        "Include Free-Tier / Unsubscribed apps in chart",
                        value=paid_summary_df.empty,
                        key="show_free_chart_toggle",
                    )
                    chart_src_df = summary_ott_df if show_free_in_chart else paid_summary_df
                    if chart_src_df.empty:
                        st.info("No paid subscriptions in your ledger match your browser history yet. Add the OTTs you pay for below or toggle Free-Tier apps ON above.")
                    else:
                        fig_ott = px.bar(
                            chart_src_df,
                            x="sessions_30d",
                            y="service_label",
                            orientation="h",
                            color="tier_status",
                            color_discrete_map={"Paid Ledger": "#2563EB", "Free Tier / Unlinked": "#94A3B8"},
                            text="sessions_30d",
                            title="30-Day Real Usage Sessions (Paid Plans vs. Free Tier)",
                            labels={"service_label": "", "sessions_30d": "30-Day Real Sessions", "tier_status": "Plan Status"},
                        )
                        fig_ott = style_plotly_fig(fig_ott, height=330)
                        fig_ott.update_layout(yaxis={"categoryorder": "total ascending"}, legend=dict(orientation="h", y=-0.22))
                        st.plotly_chart(fig_ott, use_container_width=True)

            with c_tbl:
                with st.container(border=True):
                    st.markdown("##### 🎯 Matched Paid Subscriptions (Auto-Synced Usage & AI Verdict)")
                    if comp_ott_df.empty:
                        st.caption(
                            "None of the websites detected on your laptop are currently in your **Paid Subscription Ledger**. "
                            "If you actually pay for any detected app listed below, click **➕ I Pay for Pro/Premium** to link it!"
                        )
                    else:
                        b_icons = {"Keep": "🟢 Keep", "Downgrade": "🟡 Downgrade", "Cancel": "🔴 Cancel"}
                        d_comp = comp_ott_df.copy()
                        d_comp["verdict_badge"] = d_comp["new_verdict"].map(b_icons)
                        st.dataframe(
                            d_comp[
                                [
                                    "service_name",
                                    "auto_detected_usage",
                                    "total_hours_30d",
                                    "new_cost_per_use",
                                    "verdict_badge",
                                    "detection_source",
                                ]
                            ],
                            use_container_width=True,
                            hide_index=True,
                            column_config={
                                "service_name": st.column_config.TextColumn("Paid Subscription"),
                                "auto_detected_usage": st.column_config.NumberColumn("30d Uses", format="%d uses"),
                                "total_hours_30d": st.column_config.NumberColumn("Est. Hours", format="%.1f h"),
                                "new_cost_per_use": st.column_config.NumberColumn("Cost / Use", format="₹%.0f"),
                                "verdict_badge": st.column_config.TextColumn("AI Verdict"),
                                "detection_source": st.column_config.TextColumn("Auto-Detection Source"),
                            },
                        )

                        with st.expander("🆓 Don't actually pay for one of these? Switch it to Free Tier (₹0)"):
                            rm_col1, rm_col2 = st.columns([2, 1])
                            rm_choice = rm_col1.selectbox(
                                "Select app you use on Free Tier:",
                                options=d_comp["sub_id"].tolist(),
                                format_func=lambda sid: d_comp.loc[d_comp["sub_id"] == sid, "service_name"].iloc[0],
                                key="demote_free_tier_sel",
                                label_visibility="collapsed",
                            )
                            if rm_col2.button("🗑️ Switch to Free Tier", use_container_width=True):
                                chosen_row = d_comp[d_comp["sub_id"] == rm_choice].iloc[0]
                                delete_subscription(int(rm_choice), user_id)
                                ignore_free_tier_app(user_id, str(chosen_row["canonical_key"]))
                                st.success(f"Removed **{chosen_row['service_name']}** from your Paid Ledger and marked it as Free Tier!")
                                st.rerun()

            if not free_summary_df.empty:
                with st.container(border=True):
                    st.markdown("##### 🆓 Free-Tier / Unsubscribed Activity Detected on This Laptop (Excluded from Billing — ₹0)")
                    st.caption(
                        "Browser URLs like `canva.com`, `youtube.com`, or `chatgpt.com` look identical for **Free** and **Pro/Plus** accounts. "
                        "We assume **Free Tier (₹0)** unless you confirm below that you actually pay for a subscription:"
                    )
                    for _, frow in free_summary_df.iterrows():
                        fc1, fc2, fc3, fc4 = st.columns([2.2, 1.4, 1.5, 1.1])
                        fc1.markdown(
                            f"**{frow['neutral_name']}** · `{frow['sessions_30d']} sessions ({frow['total_hours_30d']} hrs)`"
                        )
                        fc2.caption("Status: **Free Tier (₹0)**")
                        paid_lbl = frow["paid_plan_name"]
                        def_amt = frow["default_price"]
                        def_cyc = frow["default_cycle"]
                        if fc3.button(
                            f"➕ I Pay for {paid_lbl} (₹{def_amt:.0f})",
                            key=f"add_paid_{frow['canonical_key']}",
                            use_container_width=True,
                        ):
                            add_subscription(
                                user_id=user_id,
                                service_name=paid_lbl,
                                category=frow["category"],
                                billing_cycle=def_cyc,
                                amount_inr=def_amt,
                                avg_past_3m_amount=def_amt,
                                monthly_usage_count=int(frow["sessions_30d"]),
                                auto_pay_enabled=1,
                                next_renewal_date=(datetime.now().date() + timedelta(days=3)).isoformat(),
                            )
                            st.session_state.pop("last_auto_mail_sig", None)
                            st.success(f"Added **{paid_lbl}** to your Paid Ledger with {frow['sessions_30d']} auto-tracked sessions!")
                            st.rerun()
                        if fc4.button(
                            "🚫 Hide Free App",
                            key=f"hide_free_{frow['canonical_key']}",
                            use_container_width=True,
                        ):
                            ignore_free_tier_app(user_id, str(frow["canonical_key"]))
                            st.rerun()

            ignored_list = get_ignored_free_apps(user_id)
            if ignored_list:
                with st.expander(f"👁️ Hidden Free-Tier Apps ({len(ignored_list)}) — Click to Restore"):
                    ig_cols = st.columns(min(len(ignored_list), 4))
                    for idx_ig, ig_key in enumerate(ignored_list):
                        ig_name = SERVICE_CATALOG.get(ig_key, {}).get("display_name", ig_key)
                        if ig_cols[idx_ig % len(ig_cols)].button(f"↩️ Unhide {ig_name}", key=f"unhide_{ig_key}"):
                            unignore_free_tier_app(user_id, ig_key)
                            st.rerun()

            with st.expander("🕒 View Timestamped 30-Day OTT Shows, Episodes & App Sessions Log", expanded=False):
                st.dataframe(
                    logged_sessions_df,
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "service_label": st.column_config.TextColumn("Platform (Neutral)"),
                        "source_channel": st.column_config.TextColumn("Source"),
                        "session_timestamp": st.column_config.TextColumn("Session Start"),
                        "duration_minutes": st.column_config.NumberColumn("Duration", format="%.1f mins"),
                        "activity_title": st.column_config.TextColumn("Detected Show / Page / Process Title", width="large"),
                    },
                )

    # =========================================================================
    # TAB 2: SUBSCRIPTION LEDGER & CRUD
    # =========================================================================
    with tab2:
        col_add, col_bill = st.columns([1.35, 1], gap="medium")
        with col_add:
            with st.container(border=True):
                st.markdown("#### ➕ Add New Subscription or Recurring Mandate")
                with st.form("add_sub_form", clear_on_submit=True):
                    s_name = st.text_input("Service / Merchant Name", placeholder="e.g., Netflix Standard, BESCOM Electricity")
                    f1, f2 = st.columns(2)
                    with f1:
                        s_cat = st.selectbox("Category", list(CATEGORY_ICONS.keys()))
                        s_amt = st.number_input("Current Bill Amount (₹)", min_value=10.0, value=499.0, step=50.0)
                        s_usage = st.number_input("Monthly Usage (Sessions / Days)", min_value=0, max_value=100, value=8)
                    with f2:
                        s_cycle = st.selectbox("Billing Cycle", ["Monthly", "Quarterly", "Yearly"])
                        s_past = st.number_input("Past 3-Month Avg Bill (₹)", min_value=10.0, value=499.0, step=50.0)
                        s_due = st.date_input("Next Renewal Date", value=date.today() + timedelta(days=5))
                    s_auto = st.checkbox("Auto-Pay Mandate Enabled (UPI AutoPay / Standing Instruction)", value=True)
                    if st.form_submit_button("Add to Recurring Ledger", type="primary", use_container_width=True):
                        if not s_name.strip():
                            st.warning("Please enter a service name.")
                        else:
                            add_subscription(
                                user_id, s_name, s_cat, s_cycle, s_amt, s_past, int(s_usage), 1 if s_auto else 0, s_due.isoformat()
                            )
                            st.session_state.pop("last_auto_mail_sig", None)
                            st.toast(f"Added {s_name}!")
                            st.rerun()

        with col_bill:
            with st.container(border=True):
                st.markdown("#### 🧾 Log Monthly Utility Bill")
                st.caption("Append monthly electricity, water, or broadband bills to track seasonal fluctuations.")
                with st.form("log_bill_form", clear_on_submit=True):
                    b_name = st.text_input("Utility Service Name", value="BESCOM Electricity")
                    b_cat = st.selectbox("Utility Category", ["Utility", "Telecom"])
                    b_month = st.text_input("Billing Month (YYYY-MM)", value=datetime.now().strftime("%Y-%m"))
                    b_amt = st.number_input("Billed Amount (₹)", min_value=50.0, value=1450.0, step=50.0)
                    if st.form_submit_button("Save Monthly Utility Log", use_container_width=True):
                        add_bill_history_entry(user_id, b_name, b_cat, b_month, b_amt)
                        st.toast(f"Logged ₹{b_amt:,.0f} for {b_name}!")
                        st.rerun()

        with st.container(border=True):
            st.markdown("#### 📋 Active & Historical Subscriptions Ledger")
            if all_subs_df.empty:
                st.info("No subscriptions recorded yet.")
            else:
                flt1, flt2, flt3 = st.columns([1.6, 1.2, 1.2])
                with flt1:
                    search_q = st.text_input("🔍 Search Service Name", placeholder="Type Netflix, BESCOM, Cloud...")
                with flt2:
                    cat_filter = st.multiselect("Filter Category", options=sorted(all_subs_df["category"].unique()), default=[])
                with flt3:
                    stat_filter = st.selectbox("Status Filter", ["All", "Active", "Paused", "Cancelled"])

                view_df = all_subs_df.copy()
                if search_q.strip():
                    view_df = view_df[view_df["service_name"].str.contains(search_q.strip(), case=False, na=False)]
                if cat_filter:
                    view_df = view_df[view_df["category"].isin(cat_filter)]
                if stat_filter != "All":
                    view_df = view_df[view_df["status"] == stat_filter]

                view_df["auto_pay_bool"] = view_df["auto_pay_enabled"].astype(bool)

                st.dataframe(
                    view_df[
                        [
                            "id",
                            "service_name",
                            "category",
                            "billing_cycle",
                            "amount_inr",
                            "monthly_usage_count",
                            "auto_pay_bool",
                            "next_renewal_date",
                            "status",
                        ]
                    ],
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "id": st.column_config.NumberColumn("ID", width="small"),
                        "service_name": st.column_config.TextColumn("Service / Mandate", width="medium"),
                        "category": st.column_config.TextColumn("Category"),
                        "billing_cycle": st.column_config.TextColumn("Cycle"),
                        "amount_inr": st.column_config.NumberColumn("Billed Amount", format="₹%.0f"),
                        "monthly_usage_count": st.column_config.ProgressColumn(
                            "Monthly Usage", min_value=0, max_value=30, format="%d uses"
                        ),
                        "auto_pay_bool": st.column_config.CheckboxColumn("AutoPay"),
                        "next_renewal_date": st.column_config.TextColumn("Next Due Date"),
                        "status": st.column_config.TextColumn("Status"),
                    },
                )

                st.divider()

            edit_src_df = get_user_subscriptions(user_id, active_only=False)
            if not edit_src_df.empty:
                st.markdown("##### ✏️ Quick Edit Subscription")
                qe1, qe2, qe3, qe4 = st.columns([2.1, 1.2, 1.3, 1.1])
                sel_id = qe1.selectbox(
                    "Select Subscription",
                    options=edit_src_df["id"].tolist(),
                    format_func=lambda sid: f"{edit_src_df.loc[edit_src_df['id'] == sid, 'service_name'].iloc[0]} (₹{edit_src_df.loc[edit_src_df['id'] == sid, 'amount_inr'].iloc[0]:.0f})",
                    key="qe_sub_sel",
                )
                sel_row = edit_src_df[edit_src_df["id"] == sel_id].iloc[0]
                new_amt = qe2.number_input(
                    "Amount (₹)", min_value=0.0, value=float(sel_row["amount_inr"]), step=10.0, key=f"qe_amt_{sel_id}"
                )
                cur_dt = pd.to_datetime(sel_row["next_renewal_date"], errors="coerce")
                default_dt = cur_dt.date() if pd.notna(cur_dt) else date.today()
                new_date = qe3.date_input(
                    "Next Renewal Date", value=default_dt, key=f"qe_dt_{sel_id}"
                )
                status_opts = ["Active", "Paused", "Cancelled"]
                cur_st = sel_row["status"] if sel_row["status"] in status_opts else "Active"
                new_status = qe4.selectbox(
                    "Status", options=status_opts, index=status_opts.index(cur_st), key=f"qe_st_{sel_id}"
                )

                b_up, b_del = st.columns(2)
                if b_up.button("💾 Save Changes", type="primary", use_container_width=True, key="qe_save_btn"):
                    # Direct SQLite update ensures next_renewal_date saves even if database.py signature differs
                    conn = get_connection()
                    conn.execute(
                        "UPDATE subscriptions SET amount_inr = ?, next_renewal_date = ?, status = ? WHERE id = ? AND user_id = ?",
                        (float(new_amt), new_date.isoformat(), new_status, int(sel_id), int(user_id)),
                    )
                    conn.commit()
                    conn.close()
                    st.session_state.pop("last_auto_mail_sig", None)
                    st.success(f"Updated **{sel_row['service_name']}** (Next renewal: {new_date.isoformat()})!")
                    st.rerun()
                if b_del.button("🗑️ Delete Permanently", use_container_width=True, key="qe_del_btn"):
                    delete_subscription(int(sel_id), user_id)
                    st.warning(f"Deleted **{sel_row['service_name']}** from ledger.")
                    st.rerun()

    # =========================================================================
    # TAB 3: SMART BANK / UPI CSV AUTO-SCANNER
    # =========================================================================
    with tab3:
        with st.container(border=True):
            st.markdown("#### 📂 Automated Savings Bank & UPI AutoPay Statement Scanner")
            st.caption(
                "Upload any raw bank statement CSV (`Date`, `Narration`, `Amount`, `Type`). Our interval-clustering parser "
                "automatically filters out friend UPI splits, ATM withdrawals, and food orders to isolate recurring mandates."
            )

            sc1, sc2 = st.columns([1.6, 1.4], gap="large")
            with sc1:
                uploaded_csv = st.file_uploader("Upload Savings Bank / UPI Statement (.csv)", type=["csv"])
            with sc2:
                demo_choice = st.radio(
                    "Or test immediately with a built-in bank statement:",
                    [
                        "None (Use uploaded file)",
                        "🏦 104-Row Realistic Bank Statement (Friend Splits + Groceries + 8 Mandates)",
                        "⚡ 22-Row Compact UPI AutoPay Statement",
                    ],
                    index=0,
                )

            raw_stmt_df = None
            base_data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
            if uploaded_csv is not None:
                raw_stmt_df = pd.read_csv(uploaded_csv)
            elif demo_choice.startswith("🏦"):
                real_p = os.path.join(base_data_dir, "realistic_bank_statement.csv")
                if os.path.exists(real_p):
                    raw_stmt_df = pd.read_csv(real_p)
            elif demo_choice.startswith("⚡"):
                simp_p = os.path.join(base_data_dir, "sample_bank_statement.csv")
                if os.path.exists(simp_p):
                    raw_stmt_df = pd.read_csv(simp_p)

            if raw_stmt_df is not None:
                detected_df = scan_bank_statement_csv(raw_stmt_df)
                occ_col = "occurrences" if "occurrences" in detected_df.columns else " occurrences"
                recurring_txn_rows = int(detected_df[occ_col].sum()) if (not detected_df.empty and occ_col in detected_df.columns) else 0
                filtered_noise_rows = max(0, len(raw_stmt_df) - recurring_txn_rows)

                m_a, m_b, m_c = st.columns(3)
                m_a.metric("Total Raw Bank Rows Scanned", f"{len(raw_stmt_df)} txns")
                m_b.metric("One-Off / Friend P2P Noise Filtered", f"{filtered_noise_rows} txns ignored")
                m_c.metric("Recurring Subscriptions Extracted", f"{len(detected_df)} mandates")

                with st.expander("🔍 Inspect Raw Uploaded Bank Statement Rows", expanded=False):
                    st.dataframe(raw_stmt_df, use_container_width=True, hide_index=True)

                if detected_df.empty:
                    st.warning("No multi-cycle recurring debits were found in this CSV.")
                else:
                    st.markdown("##### 🎯 Extracted Recurring Subscriptions & Utility Bills")
                    st.dataframe(
                        detected_df,
                        use_container_width=True,
                        hide_index=True,
                        column_config={
                            "service_name": st.column_config.TextColumn("Detected Merchant"),
                            "category": st.column_config.TextColumn("Category"),
                            "billing_cycle": st.column_config.TextColumn("Detected Cycle"),
                            "latest_amount_inr": st.column_config.NumberColumn("Latest Debit", format="₹%.2f"),
                            "avg_past_amount_inr": st.column_config.NumberColumn("Historical Avg", format="₹%.2f"),
                            "estimated_next_renewal": st.column_config.TextColumn("Projected Next Due"),
                        },
                    )

                    if st.button("📥 Import Detected Recurring Mandates into My Ledger", type="primary"):
                        existing_names = set(all_subs_df["service_name"].str.lower()) if not all_subs_df.empty else set()
                        added_cnt = 0
                        for _, r in detected_df.iterrows():
                            if r["service_name"].lower() not in existing_names:
                                default_use = 28 if r["category"] in ["Utility", "Telecom"] else 6
                                add_subscription(
                                    user_id,
                                    r["service_name"],
                                    r["category"],
                                    r["billing_cycle"],
                                    float(r["latest_amount_inr"]),
                                    float(r["avg_past_amount_inr"]),
                                    default_use,
                                    int(r["auto_pay_enabled"]),
                                    r["estimated_next_renewal"],
                                )
                                added_cnt += 1
                        st.session_state.pop("last_auto_mail_sig", None)
                        st.success(f"Imported {added_cnt} new recurring services (duplicates automatically skipped)!")
                        st.rerun()

    # =========================================================================
    # TAB 4: AI OPTIMIZER & SAVINGS AUDITOR
    # =========================================================================
    with tab4:
        if analyzed_df.empty:
            st.info("Add active subscriptions first to run Random Forest & Isolation Forest optimization.")
        else:
            with st.container(border=True):
                top_h1, top_h2 = st.columns([2.2, 1.2])
                with top_h1:
                    st.markdown("#### 🤖 AI Cost-Per-Use Verdict & Spike Diagnostics")
                    st.caption("Random Forest classifies each service into Keep, Downgrade, or Cancel with confidence scores.")
                with top_h2:
                    action_flt = st.multiselect(
                        "Filter by AI Recommendation",
                        options=["Cancel", "Downgrade", "Keep"],
                        default=["Cancel", "Downgrade", "Keep"],
                    )

                filtered_opt = analyzed_df[analyzed_df["ml_recommendation"].isin(action_flt)].copy()
                filtered_opt["action_badge"] = filtered_opt["ml_recommendation"].map(
                    {"Keep": "🟢 Keep", "Downgrade": "🟡 Downgrade", "Cancel": "🔴 Cancel"}
                )

                st.dataframe(
                    filtered_opt[
                        [
                            "service_name",
                            "category",
                            "normalized_monthly_inr",
                            "monthly_usage_count",
                            "cost_per_use_inr",
                            "action_badge",
                            "confidence_pct",
                            "potential_annual_savings_inr",
                            "insight_reason",
                        ]
                    ],
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "service_name": st.column_config.TextColumn("Service"),
                        "category": st.column_config.TextColumn("Category"),
                        "normalized_monthly_inr": st.column_config.NumberColumn("Monthly Burn", format="₹%.0f"),
                        "monthly_usage_count": st.column_config.NumberColumn("Uses/Mo"),
                        "cost_per_use_inr": st.column_config.NumberColumn("Cost / Use", format="₹%.0f"),
                        "action_badge": st.column_config.TextColumn("AI Verdict"),
                        "confidence_pct": st.column_config.ProgressColumn(
                            "ML Confidence", min_value=0, max_value=100, format="%.1f%%"
                        ),
                        "potential_annual_savings_inr": st.column_config.NumberColumn("Annual Savings", format="₹%.0f"),
                        "insight_reason": st.column_config.TextColumn("Diagnostic Explanation", width="large"),
                    },
                )

    # =========================================================================
    # TAB 5: ML LAB & INTERACTIVE VIVA SANDBOX
    # =========================================================================
    with tab5:
        with st.container(border=True):
            st.markdown("#### 🧪 Live ML Prediction Sandbox (Interactive Viva Demonstration)")
            st.caption(
                "Adjust the parameters below to test how the trained Random Forest Classifier & Isolation Forest Anomaly Engine respond in real time."
            )

            sb1, sb2, sb3, sb4 = st.columns(4)
            with sb1:
                sb_cat = st.selectbox("Test Category", list(CATEGORY_ICONS.keys()), index=0, key="sb_cat")
                sb_cycle = st.selectbox("Test Billing Cycle", ["Monthly", "Quarterly", "Yearly"], index=0, key="sb_cyc")
            with sb2:
                sb_amt = st.slider("Current Bill Amount (₹)", 99.0, 5000.0, 649.0, step=50.0, key="sb_amt")
                sb_past = st.slider("Past 3M Avg Bill (₹)", 99.0, 5000.0, 649.0, step=50.0, key="sb_past")
            with sb3:
                sb_use = st.slider("Monthly Usage Count", 0, 35, 2, key="sb_use")
                sb_auto = st.toggle("Auto-Pay Mandate Enabled", value=True, key="sb_auto")

            clf_model, iso_model = load_models()
            sb_norm = normalize_monthly_cost(sb_amt, sb_cycle)
            sb_cpu = round(sb_norm / max(sb_use, 1), 2)
            sb_hike = round(((sb_amt - sb_past) / max(sb_past, 1.0)) * 100.0, 2)
            sb_inc_share = round((sb_norm / max(monthly_income, 1.0)) * 100.0, 2)

            X_live = pd.DataFrame(
                [
                    {
                        "category": sb_cat,
                        "billing_cycle": sb_cycle,
                        "normalized_monthly_inr": sb_norm,
                        "monthly_usage_count": sb_use,
                        "cost_per_use_inr": sb_cpu,
                        "auto_pay_enabled": 1 if sb_auto else 0,
                        "price_hike_pct": sb_hike,
                        "income_share_pct": sb_inc_share,
                    }
                ]
            )
            live_pred = clf_model.predict(X_live)[0]
            live_probs = clf_model.predict_proba(X_live)[0]
            class_names = list(clf_model.classes_)

            iso_input = pd.DataFrame(
                [{"bill_ratio": sb_amt / max(sb_past, 1.0), "price_hike_pct": sb_hike, "income_share_pct": sb_inc_share}]
            )
            is_spike_live = bool(iso_model.predict(iso_input)[0] == -1 and sb_hike >= 20.0)

            with sb4:
                bg_c, fg_c, lbl_txt = ACTION_COLORS.get(live_pred, ("#EFF6FF", "#1D4ED8", live_pred))
                spike_html = (
                    '<div style="margin-top:8px;color:#DC2626;font-size:0.80rem;font-weight:700;">🚨 Isolation Forest: SPIKE ANOMALY</div>'
                    if is_spike_live
                    else '<div style="margin-top:8px;color:#15803D;font-size:0.80rem;font-weight:600;">✅ Bill Baseline: Normal</div>'
                )
                st.markdown(
                    f"""
                    <div style="background:{bg_c};border:1px solid {fg_c};border-radius:14px;padding:16px;text-align:center;">
                        <div style="font-size:0.76rem;font-weight:700;color:{fg_c};text-transform:uppercase;">Random Forest Verdict</div>
                        <div style="font-size:1.65rem;font-weight:800;color:{fg_c};margin:4px 0;">{lbl_txt}</div>
                        <div style="font-size:0.80rem;color:#334155;">Cost/Use: <b>₹{sb_cpu:,.0f}</b> • Hike: <b>{sb_hike:+.0f}%</b></div>
                        {spike_html}
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            prob_df = pd.DataFrame({"Class": class_names, "Probability (%)": (live_probs * 100.0).round(1)})
            fig_prob = px.bar(
                prob_df,
                x="Probability (%)",
                y="Class",
                orientation="h",
                color="Class",
                text="Probability (%)",
                color_discrete_map={"Keep": "#16A34A", "Downgrade": "#F59E0B", "Cancel": "#DC2626"},
            )
            fig_prob = style_plotly_fig(fig_prob, height=190)
            fig_prob.update_layout(margin=dict(t=10, b=10, l=10, r=20), showlegend=False, xaxis=dict(range=[0, 108]))
            st.plotly_chart(fig_prob, use_container_width=True)

        metrics = load_model_metrics()
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Training Dataset", f"{metrics['dataset_rows']} records")
        m2.metric("Stratified Train / Test", f"{metrics['train_rows']} / {metrics['test_rows']}")
        m3.metric("Random Forest Accuracy", f"{metrics['accuracy'] * 100:.2f}%")
        m4.metric("Unsupervised Engine", "Isolation Forest")

        mc1, mc2 = st.columns(2)
        with mc1:
            with st.container(border=True):
                cm_fig = px.imshow(
                    metrics["confusion_matrix"],
                    x=metrics["labels"],
                    y=metrics["labels"],
                    text_auto=True,
                    color_continuous_scale="Blues",
                    title="Confusion Matrix (22% Held-Out Test Set)",
                    labels=dict(x="Predicted Class", y="True Class", color="Samples"),
                )
                cm_fig = style_plotly_fig(cm_fig, height=350)
                st.plotly_chart(cm_fig, use_container_width=True)

        with mc2:
            with st.container(border=True):
                fi_df = pd.DataFrame(metrics["feature_importances"])
                fi_fig = px.bar(
                    fi_df,
                    x="importance",
                    y="feature",
                    orientation="h",
                    title="Random Forest Gini Feature Importances",
                    color="importance",
                    color_continuous_scale="Blues",
                )
                fi_fig = style_plotly_fig(fi_fig, height=350)
                fi_fig.update_layout(yaxis={"categoryorder": "total ascending"}, coloraxis_showscale=False)
                st.plotly_chart(fi_fig, use_container_width=True)

        with st.container(border=True):
            rep = metrics["classification_report"]
            rep_rows = [
                {
                    "Target Class": cls_name,
                    "Precision": round(rep[cls_name]["precision"], 3),
                    "Recall": round(rep[cls_name]["recall"], 3),
                    "F1-Score": round(rep[cls_name]["f1-score"], 3),
                    "Test Support": int(rep[cls_name]["support"]),
                }
                for cls_name in metrics["labels"]
                if cls_name in rep
            ]
            c_tbl, c_btn = st.columns([3, 1])
            with c_tbl:
                st.markdown("##### Per-Class Classification Report")
                st.dataframe(pd.DataFrame(rep_rows), use_container_width=True, hide_index=True)
            with c_btn:
                st.markdown("##### Live Model Retraining")
                st.caption("Re-fit Random Forest & Isolation Forest pipelines from `recurring_bills_dataset.csv`.")
                if st.button("🔄 Retrain ML Models Now", use_container_width=True, type="primary"):
                    new_m = train_and_save_models()
                    st.success(f"Retrained! Accuracy: {new_m['accuracy'] * 100:.2f}%")
                    st.rerun()


def main() -> None:
    user_id = st.session_state.get("user_id")
    if not user_id:
        render_login_page()
    else:
        user = get_user_by_id(user_id)
        if not user:
            st.session_state.pop("user_id", None)
            render_login_page()
        else:
            render_dashboard(user)


if __name__ == "__main__":
    main()
