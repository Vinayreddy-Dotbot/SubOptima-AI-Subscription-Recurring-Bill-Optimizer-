"""
Machine Learning Inference & Smart CSV Auto-Scanner Utilities.
Automatically loads pre-trained models or triggers retraining if models are absent/version-mismatched.
"""

import json
import os
import re
from datetime import date, timedelta
from typing import Dict, Tuple
import joblib
import numpy as np
import pandas as pd

from train_model import train_and_save_models

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.path.join(BASE_DIR, "models")
CLF_PATH = os.path.join(MODELS_DIR, "waste_classifier.pkl")
ISO_PATH = os.path.join(MODELS_DIR, "bill_anomaly_model.pkl")
METRICS_PATH = os.path.join(MODELS_DIR, "model_metrics.json")

CYCLE_DIVISOR = {"Monthly": 1.0, "Quarterly": 3.0, "Yearly": 12.0}


def load_models():
    """Loads Random Forest and Isolation Forest pipelines, retraining automatically if needed."""
    try:
        if not (os.path.exists(CLF_PATH) and os.path.exists(ISO_PATH)):
            train_and_save_models()
        clf = joblib.load(CLF_PATH)
        iso = joblib.load(ISO_PATH)
        return clf, iso
    except Exception:
        train_and_save_models()
        return joblib.load(CLF_PATH), joblib.load(ISO_PATH)


def load_model_metrics() -> Dict:
    if not os.path.exists(METRICS_PATH):
        return train_and_save_models()
    with open(METRICS_PATH, "r") as f:
        return json.load(f)


def normalize_monthly_cost(amount_inr: float, billing_cycle: str) -> float:
    return round(float(amount_inr) / CYCLE_DIVISOR.get(billing_cycle, 1.0), 2)


def analyze_subscriptions_df(subs_df: pd.DataFrame, monthly_income: float) -> pd.DataFrame:
    """Enriches user subscriptions DataFrame with ML predictions, cost-per-use, spike alerts, and savings."""
    if subs_df.empty:
        return subs_df

    clf, iso = load_models()
    df = subs_df.copy()

    df["normalized_monthly_inr"] = df.apply(
        lambda r: normalize_monthly_cost(r["amount_inr"], r["billing_cycle"]), axis=1
    )
    df["cost_per_use_inr"] = (
        df["normalized_monthly_inr"] / np.maximum(df["monthly_usage_count"], 1)
    ).round(2)
    df["price_hike_pct"] = (
        ((df["amount_inr"] - df["avg_past_3m_amount"]) / np.maximum(df["avg_past_3m_amount"], 1.0)) * 100.0
    ).round(2)
    df["income_share_pct"] = ((df["normalized_monthly_inr"] / max(monthly_income, 1.0)) * 100.0).round(2)

    feature_cols = [
        "category",
        "billing_cycle",
        "normalized_monthly_inr",
        "monthly_usage_count",
        "cost_per_use_inr",
        "auto_pay_enabled",
        "price_hike_pct",
        "income_share_pct",
    ]

    preds = clf.predict(df[feature_cols])
    probs = clf.predict_proba(df[feature_cols]).max(axis=1)

    df["ml_recommendation"] = preds
    df["confidence_pct"] = (probs * 100.0).round(1)

    # Anomaly detection for variable/recurring bills via Isolation Forest
    df["bill_ratio"] = df["amount_inr"] / np.maximum(df["avg_past_3m_amount"], 1.0)
    iso_preds = iso.predict(df[["bill_ratio", "price_hike_pct", "income_share_pct"]])
    df["is_bill_spike"] = (iso_preds == -1) & (df["price_hike_pct"] >= 20.0)

    # Estimated annual savings if user follows ML recommendation
    def calc_annual_savings(row) -> float:
        annual_cost = row["normalized_monthly_inr"] * 12.0
        if row["ml_recommendation"] == "Cancel":
            return round(annual_cost, 2)
        if row["ml_recommendation"] == "Downgrade":
            return round(annual_cost * 0.35, 2)
        return 0.0

    def explain_reason(row) -> str:
        if row["is_bill_spike"]:
            return f"Abnormal bill spike (+{row['price_hike_pct']:.0f}% vs 3-month avg)"
        if row["ml_recommendation"] == "Cancel":
            return f"Very low usage ({row['monthly_usage_count']}/mo) -> Rs.{row['cost_per_use_inr']:.0f}/use"
        if row["ml_recommendation"] == "Downgrade":
            if row["price_hike_pct"] > 18:
                return f"Recent price hike (+{row['price_hike_pct']:.0f}%); check cheaper plan"
            return f"High cost-per-use (Rs.{row['cost_per_use_inr']:.0f}) or budget share ({row['income_share_pct']:.1f}%)"
        return "Healthy utilization & fair cost-per-use"

    df["potential_annual_savings_inr"] = df.apply(calc_annual_savings, axis=1)
    df["insight_reason"] = df.apply(explain_reason, axis=1)
    plan_tips = {
        "netflix": "Switch to Netflix Basic (₹199/mo)",
        "spotify": "Switch to Spotify Student Plan (₹59/mo)",
        "youtube": "Switch to YouTube Student Plan (₹89/mo)",
        "chatgpt": "Switch to ChatGPT Go / Free Tier",
        "prime": "Switch to Amazon Prime Lite (₹799/yr)",
        "hotstar": "Switch to Mobile Plan (₹499/yr)",
        "adobe": "Switch to Adobe Student / Photography Plan",
        "canva": "Switch to Canva Free / GitHub Student Pack",
        "cult": "Pause membership or switch to Cult Play",
    }
    for kw, tip in plan_tips.items():
        mask = df["service_name"].str.lower().str.contains(kw, na=False) & df["ml_recommendation"].isin(["Downgrade", "Cancel"])
        df.loc[mask, "insight_reason"] = df.loc[mask, "insight_reason"] + f" • Tip: {tip}"
    return df


MERCHANT_KEYWORD_MAP = {
    "NETFLIX": ("Netflix Subscription", "OTT"),
    "SPOTIFY": ("Spotify Premium", "OTT"),
    "PRIME": ("Amazon Prime", "OTT"),
    "HOTSTAR": ("Disney+ Hotstar", "OTT"),
    "YOUTUBE": ("YouTube Premium", "OTT"),
    "BESCOM": ("BESCOM Electricity", "Utility"),
    "ELECTRIC": ("Electricity Bill", "Utility"),
    "BWSSB": ("BWSSB Water Bill", "Utility"),
    "WATER": ("Water Utility Bill", "Utility"),
    "JIOFIBER": ("JioFiber Broadband", "Telecom"),
    "ACT FIBER": ("ACT Fibernet", "Telecom"),
    "AIRTEL": ("Airtel Postpaid/Broadband", "Telecom"),
    "CHATGPT": ("ChatGPT Plus", "SaaS/Cloud"),
    "OPENAI": ("ChatGPT Plus", "SaaS/Cloud"),
    "ICLOUD": ("iCloud+ Storage", "SaaS/Cloud"),
    "GOOGLE ONE": ("Google One Cloud", "SaaS/Cloud"),
    "ADOBE": ("Adobe Creative Cloud", "SaaS/Cloud"),
    "CANVA": ("Canva Pro", "SaaS/Cloud"),
    "CULT": ("Cult.fit Membership", "Fitness"),
    "GYM": ("Gym Membership", "Fitness"),
}


def _normalize_merchant(desc: str) -> Tuple[str, str]:
    upper_desc = str(desc).upper()
    for kw, (clean_name, cat) in MERCHANT_KEYWORD_MAP.items():
        if kw in upper_desc:
            return clean_name, cat
    cleaned = re.sub(r"[^A-Z0-9 ]", " ", upper_desc)
    tokens = [t for t in cleaned.split() if t not in {"UPI", "AUTOPAY", "POS", "MANDATE", "BBPS", "PVT", "LTD", "INDIA"} and not t.isdigit()]
    fallback = " ".join(tokens[:3]).title() or "Recurring Service"
    return fallback, "SaaS/Cloud"


def scan_bank_statement_csv(raw_df: pd.DataFrame) -> pd.DataFrame:
    """
    Scans raw bank/UPI CSV transactions (`transaction_date`, `description`, `amount`, optional `txn_type`)
    and automatically identifies recurring subscriptions and utility bills.
    """
    df = raw_df.copy()
    col_map = {c.lower().strip(): c for c in df.columns}

    date_col = col_map.get("transaction_date") or col_map.get("date") or df.columns[0]
    desc_col = col_map.get("description") or col_map.get("narration") or col_map.get("merchant") or df.columns[1]
    amt_col = col_map.get("amount") or col_map.get("debit") or df.columns[2]
    type_col = col_map.get("txn_type") or col_map.get("type")

    if type_col and type_col in df.columns:
        df = df[df[type_col].astype(str).str.upper().str.contains("DEBIT|DR", na=True)]

    df["parsed_date"] = pd.to_datetime(df[date_col], errors="coerce")
    df["parsed_amount"] = pd.to_numeric(df[amt_col], errors="coerce")
    df = df.dropna(subset=["parsed_date", "parsed_amount"])

    parsed_merchants = df[desc_col].apply(_normalize_merchant)
    df["service_name"] = [m[0] for m in parsed_merchants]
    df["category"] = [m[1] for m in parsed_merchants]
    df["has_autopay_tag"] = df[desc_col].astype(str).str.upper().str.contains("AUTOPAY|MANDATE|BBPS").astype(int)

    detected = []
    for svc, grp in df.groupby("service_name"):
        if len(grp) < 2:
            continue
        grp_sorted = grp.sort_values("parsed_date")
        diffs = grp_sorted["parsed_date"].diff().dt.days.dropna()
        median_gap = float(diffs.median()) if not diffs.empty else 30.0

        if 20 <= median_gap <= 40:
            cycle = "Monthly"
            next_days = 30
        elif 75 <= median_gap <= 105:
            cycle = "Quarterly"
            next_days = 90
        elif 340 <= median_gap <= 380:
            cycle = "Yearly"
            next_days = 365
        else:
            continue

        latest_amt = round(float(grp_sorted["parsed_amount"].iloc[-1]), 2)
        past_avg = round(float(grp_sorted["parsed_amount"].iloc[:-1].mean()), 2)
        last_date = grp_sorted["parsed_date"].iloc[-1].date()
        next_due = max(last_date + timedelta(days=next_days), date.today() + timedelta(days=7))

        detected.append(
            {
                "service_name": svc,
                "category": grp_sorted["category"].iloc[-1],
                "billing_cycle": cycle,
                "occurrences": int(len(grp_sorted)),
                "latest_amount_inr": latest_amt,
                "avg_past_amount_inr": past_avg,
                "auto_pay_enabled": int(grp_sorted["has_autopay_tag"].max()),
                "estimated_next_renewal": next_due.isoformat(),
            }
        )

    return pd.DataFrame(detected)


