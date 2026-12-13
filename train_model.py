"""
Machine Learning Training Pipeline for Subscription & Recurring Bill Optimizer.
Trains two complementary models:
1. Random Forest Classifier (`waste_classifier.pkl`) -> Predicts Keep / Downgrade / Cancel
2. Isolation Forest (`bill_anomaly_model.pkl`) -> Flags abnormal utility & telecom bill spikes
Saves evaluation metrics to `models/model_metrics.json` for interactive visualization in Streamlit.
"""

import json
import os
import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(BASE_DIR, "data", "recurring_bills_dataset.csv")
MODELS_DIR = os.path.join(BASE_DIR, "models")

CATEGORICAL_FEATURES = ["category", "billing_cycle"]
NUMERIC_FEATURES = [
    "normalized_monthly_inr",
    "monthly_usage_count",
    "cost_per_use_inr",
    "auto_pay_enabled",
    "price_hike_pct",
    "income_share_pct",
]


def train_and_save_models() -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    df = pd.read_csv(DATA_PATH)

    # --- 1. Supervised Subscription Optimization Classifier ---
    X = df[CATEGORICAL_FEATURES + NUMERIC_FEATURES]
    y = df["action_label"]

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.22, random_state=42, stratify=y
    )

    preprocessor = ColumnTransformer(
        transformers=[
            ("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL_FEATURES),
            ("num", StandardScaler(), NUMERIC_FEATURES),
        ]
    )

    clf_pipeline = Pipeline(
        steps=[
            ("preprocessor", preprocessor),
            (
                "classifier",
                RandomForestClassifier(
                    n_estimators=180,
                    max_depth=10,
                    min_samples_leaf=2,
                    random_state=42,
                    class_weight="balanced",
                ),
            ),
        ]
    )

    clf_pipeline.fit(X_train, y_train)
    y_pred = clf_pipeline.predict(X_test)

    acc = float(accuracy_score(y_test, y_pred))
    labels_order = ["Keep", "Downgrade", "Cancel"]
    cm = confusion_matrix(y_test, y_pred, labels=labels_order).tolist()
    report = classification_report(y_test, y_pred, labels=labels_order, output_dict=True)

    # Extract readable feature importances
    ohe = clf_pipeline.named_steps["preprocessor"].named_transformers_["cat"]
    cat_feature_names = list(ohe.get_feature_names_out(CATEGORICAL_FEATURES))
    all_feature_names = cat_feature_names + NUMERIC_FEATURES
    importances = clf_pipeline.named_steps["classifier"].feature_importances_

    feat_imp = sorted(
        [{"feature": f, "importance": round(float(imp), 4)} for f, imp in zip(all_feature_names, importances)],
        key=lambda x: x["importance"],
        reverse=True,
    )

    joblib.dump(clf_pipeline, os.path.join(MODELS_DIR, "waste_classifier.pkl"))

    # --- 2. Unsupervised Utility & Bill Spike Detector (Isolation Forest) ---
    util_df = df[df["category"].isin(["Utility", "Telecom"])].copy()
    util_df["bill_ratio"] = util_df["amount_inr"] / np.maximum(util_df["avg_past_3m_amount"], 1.0)
    anomaly_features = util_df[["bill_ratio", "price_hike_pct", "income_share_pct"]]

    iso_pipeline = Pipeline(
        steps=[
            ("scaler", StandardScaler()),
            ("isoforest", IsolationForest(n_estimators=150, contamination=0.18, random_state=42)),
        ]
    )
    iso_pipeline.fit(anomaly_features)
    joblib.dump(iso_pipeline, os.path.join(MODELS_DIR, "bill_anomaly_model.pkl"))

    metrics = {
        "dataset_rows": int(len(df)),
        "train_rows": int(len(X_train)),
        "test_rows": int(len(X_test)),
        "accuracy": round(acc, 4),
        "labels": labels_order,
        "confusion_matrix": cm,
        "classification_report": report,
        "feature_importances": feat_imp[:10],
    }

    with open(os.path.join(MODELS_DIR, "model_metrics.json"), "w") as f:
        json.dump(metrics, f, indent=2)

    return metrics


if __name__ == "__main__":
    results = train_and_save_models()
    print("=== Subscription & Recurring Bill Optimizer: ML Training Complete ===")
    print(f"Dataset Size : {results['dataset_rows']} records")
    print(f"Test Accuracy: {results['accuracy'] * 100:.2f}%")
    print("Top Feature Importances:")
    for item in results["feature_importances"][:5]:
        print(f"  - {item['feature']}: {item['importance']:.4f}")
