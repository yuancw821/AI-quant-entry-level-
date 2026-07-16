import time
import json
import numpy as np
import pandas as pd
from flask import Flask, request, jsonify, render_template
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.tree import DecisionTreeClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score, precision_score, recall_score, f1_score,
    roc_auc_score, roc_curve, confusion_matrix
)
from xgboost import XGBClassifier
import os

app = Flask(__name__)

DATA_PATH = os.path.join(os.path.dirname(__file__), "model_data_stock.csv")

_cache = {}

def load_data():
    if "df" in _cache:
        return _cache["df"]
    df = pd.read_csv(DATA_PATH)
    df["Y"] = df["Y"].astype(str).str.strip().map(lambda x: 1 if x.lower() == "true" else 0)
    _cache["df"] = df
    return df

def get_split_data():
    if "split" in _cache:
        return _cache["split"]
    df = load_data()
    feature_cols = [c for c in df.columns if c not in ("Date", "Code", "Y")]
    X = df[feature_cols].values.astype(float)
    y = df["Y"].values.astype(int)

    X_train, X_tmp, y_train, y_tmp = train_test_split(
        X, y, test_size=0.30, random_state=42, stratify=y
    )
    X_val, X_test, y_val, y_test = train_test_split(
        X_tmp, y_tmp, test_size=0.50, random_state=42, stratify=y_tmp
    )

    scaler = StandardScaler()
    X_train = scaler.fit_transform(X_train)
    X_val = scaler.transform(X_val)
    X_test = scaler.transform(X_test)

    result = {
        "feature_cols": feature_cols,
        "X_train": X_train, "y_train": y_train,
        "X_val": X_val, "y_val": y_val,
        "X_test": X_test, "y_test": y_test,
    }
    _cache["split"] = result
    return result

def build_model(model_type, params):
    params = params or {}
    if model_type == "logistic_regression":
        return LogisticRegression(
            C=float(params.get("C", 1.0)),
            max_iter=int(params.get("max_iter", 1000)),
            solver="lbfgs",
            random_state=42
        )
    elif model_type == "decision_tree":
        return DecisionTreeClassifier(
            max_depth=int(params.get("max_depth", 5)),
            min_samples_split=int(params.get("min_samples_split", 2)),
            min_samples_leaf=int(params.get("min_samples_leaf", 1)),
            random_state=42
        )
    elif model_type == "random_forest":
        return RandomForestClassifier(
            n_estimators=int(params.get("n_estimators", 100)),
            max_depth=int(params.get("max_depth", 8)),
            min_samples_split=int(params.get("min_samples_split", 2)),
            random_state=42,
            n_jobs=-1
        )
    elif model_type == "xgboost":
        return XGBClassifier(
            n_estimators=int(params.get("n_estimators", 100)),
            max_depth=int(params.get("max_depth", 6)),
            learning_rate=float(params.get("learning_rate", 0.1)),
            subsample=float(params.get("subsample", 0.8)),
            random_state=42,
            n_jobs=-1,
            eval_metric="logloss",
            use_label_encoder=False
        )
    else:
        raise ValueError(f"Unsupported model type: {model_type}")

def sanitize_float(v, default=0.0):
    x = float(v)
    if np.isnan(x) or np.isinf(x):
        return default
    return round(x, 4)

def calc_metrics(model, X, y):
    y_pred = model.predict(X)
    y_proba = model.predict_proba(X)[:, 1]
    try:
        auc = round(float(roc_auc_score(y, y_proba)), 4)
    except ValueError:
        auc = 0.5
    return {
        "accuracy": round(float(accuracy_score(y, y_pred)), 4),
        "precision": round(float(precision_score(y, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y, y_pred, zero_division=0)), 4),
        "auc": auc,
    }

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/data_info")
def data_info():
    df = load_data()
    feature_cols = [c for c in df.columns if c not in ("Date", "Code", "Y")]
    y_counts = df["Y"].value_counts().to_dict()
    dates = sorted(df["Date"].unique().tolist())
    total = len(df)
    return jsonify({
        "total_samples": total,
        "num_features": len(feature_cols),
        "feature_names": feature_cols,
        "label_distribution": {
            "True": int(y_counts.get(1, 0)),
            "False": int(y_counts.get(0, 0)),
        },
        "dates": dates,
        "split_info": {
            "train": int(total * 0.70),
            "validation": int(total * 0.15),
            "test": int(total * 0.15),
        }
    })

@app.route("/api/train", methods=["POST"])
def train():
    try:
        body = request.get_json(force=True)
        model_type = body.get("model_type")
        params = body.get("params", {})

        data = get_split_data()
        model = build_model(model_type, params)

        t0 = time.time()
        model.fit(data["X_train"], data["y_train"])
        train_time = round(time.time() - t0, 2)

        metrics = {
            "train": calc_metrics(model, data["X_train"], data["y_train"]),
            "validation": calc_metrics(model, data["X_val"], data["y_val"]),
            "test": calc_metrics(model, data["X_test"], data["y_test"]),
        }

        y_test = data["y_test"]
        y_test_proba = model.predict_proba(data["X_test"])[:, 1]
        y_test_pred = model.predict(data["X_test"])
        cm = confusion_matrix(y_test, y_test_pred)
        fpr, tpr, _ = roc_curve(y_test, y_test_proba)

        result = {
            "model_type": model_type,
            "status": "success",
            "training_time_sec": train_time,
            "metrics": metrics,
            "confusion_matrix": {
                "tn": int(cm[0, 0]),
                "fp": int(cm[0, 1]),
                "fn": int(cm[1, 0]),
                "tp": int(cm[1, 1]),
            },
            "roc_curve": {
                "fpr": [sanitize_float(v) for v in fpr],
                "tpr": [sanitize_float(v) for v in tpr],
                "auc": metrics["test"]["auc"],
            },
        }

        if model_type in ("decision_tree", "random_forest", "xgboost"):
            importances = model.feature_importances_
            idx_sorted = np.argsort(importances)[::-1]
            result["feature_importance"] = {
                "names": [data["feature_cols"][i] for i in idx_sorted],
                "values": [sanitize_float(importances[i]) for i in idx_sorted],
            }

        if model_type == "logistic_regression":
            coefs = np.abs(model.coef_[0])
            idx_sorted = np.argsort(coefs)[::-1]
            result["feature_importance"] = {
                "names": [data["feature_cols"][i] for i in idx_sorted],
                "values": [sanitize_float(coefs[i]) for i in idx_sorted],
            }

        return jsonify(result)

    except Exception as e:
        return jsonify({
            "status": "error",
            "message": str(e),
            "supported_models": ["logistic_regression", "decision_tree", "random_forest", "xgboost"]
        }), 400

if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
