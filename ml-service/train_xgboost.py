"""
Train XGBoost on the same 105 features as the Random Forest and compare the two.

Saves models/fraud_model_xgb.pkl and models/threshold_xgb.pkl beside the current
model. It never overwrites a file.

Settings are fixed in advance; validation picks the threshold; test is scored once.
Decision rule: switch only if the 95% interval of the test PR-AUC difference
(XGBoost - Random Forest) is above zero.

Result on 2026-12-26: rule not met (-0.003 to +0.019). XGBoost was adopted anyway for
about equal accuracy with much faster SHAP and a far smaller file.

From ml-service, with the MLflow server running:
    mlflow server --backend-store-uri sqlite:///mlflow.db --artifacts-destination ./mlartifacts --host 127.0.0.1 --port 5000
    python train_xgboost.py
    python train_xgboost.py --smoke    # small quick check: no test data, no MLflow, nothing saved
"""
import argparse
import gc
import json
import sys
import tempfile
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, precision_recall_curve, roc_auc_score
from xgboost import XGBClassifier

ROOT = Path(__file__).resolve().parent.parent
DATA, MODELS = ROOT / 'data' / 'processed', ROOT / 'models'
MODEL_OUT, THRESHOLD_OUT = MODELS / 'fraud_model_xgb.pkl', MODELS / 'threshold_xgb.pkl'
EXPECTED_ROWS = {'train': 472_432, 'val': 59_054, 'test': 59_054}

PARAMS = dict(
    n_estimators=700, learning_rate=0.1, max_depth=8, min_child_weight=5,
    subsample=0.8, colsample_bytree=0.6, tree_method='hist', random_state=35,
)


def load(split, cols, nrows=None):
    """Same preparation as the Random Forest: feature order from feature_cols.pkl, NaN -> -999."""
    X, y = [], []
    for part in pd.read_csv(DATA / f'{split}_engineered.csv', usecols=[*cols, 'isFraud'],
                            chunksize=50_000, nrows=nrows):
        y.append(part['isFraud'].to_numpy())
        X.append(part[cols].astype('float32').fillna(-999).to_numpy())
    X, y = np.concatenate(X), np.concatenate(y)
    if nrows is None and len(X) != EXPECTED_ROWS[split]:
        sys.exit(f"{split}: {len(X):,} rows, expected {EXPECTED_ROWS[split]:,}. File incomplete, stopping.")
    return X, y


def best_f1_threshold(y, p):
    """Same rule as notebook 03."""
    precision, recall, thresholds = precision_recall_curve(y, p)
    f1 = 2 * precision * recall / (precision + recall + 1e-8)
    return float(thresholds[f1[:-1].argmax()])


def evaluate(y, p, threshold):
    flagged = p >= threshold
    caught = int((flagged & (y == 1)).sum())
    precision, recall = caught / max(flagged.sum(), 1), caught / (y == 1).sum()
    return {
        'pr_auc': float(average_precision_score(y, p)),
        'roc_auc': float(roc_auc_score(y, p)),
        'precision': float(precision),
        'recall': float(recall),
        'f1': float(2 * precision * recall / max(precision + recall, 1e-8)),
        'flagged': int(flagged.sum()),
        'fraud_caught': caught,
    }


def bootstrap_difference(y, p_new, p_old, n=1000, seed=35):
    """95% interval of the PR-AUC difference over resampled test rows."""
    rng = np.random.default_rng(seed)
    diffs = []
    for _ in range(n):
        i = rng.integers(0, len(y), len(y))
        diffs.append(average_precision_score(y[i], p_new[i]) - average_precision_score(y[i], p_old[i]))
    return [float(v) for v in np.percentile(diffs, [2.5, 97.5])]


def tier_counts(p, threshold):
    from shap_narratives import get_fraud_risk_tier
    return pd.Series([get_fraud_risk_tier(v, threshold)['tier'] for v in p]).value_counts().to_dict()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--smoke', action='store_true')
    ap.add_argument('--tracking-uri', default='http://127.0.0.1:5000')
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding='utf-8')  # MLflow prints emoji, which a Windows console cannot encode

    for path in (MODEL_OUT, THRESHOLD_OUT):
        if path.exists() and not args.smoke:
            sys.exit(f"{path} already exists; not overwriting it.")

    cols = list(joblib.load(MODELS / 'feature_cols.pkl'))
    params = {**PARAMS, 'n_estimators': 20} if args.smoke else PARAMS

    if not args.smoke:
        # Connect before training, so a stopped server fails now and not at the end
        import mlflow
        import mlflow.xgboost
        mlflow.set_tracking_uri(args.tracking_uri)
        mlflow.set_experiment('fraud-detection-ieee-cis')

    X, y = load('train', cols, 40_000 if args.smoke else None)
    X_val, y_val = load('val', cols, 20_000 if args.smoke else None)
    print(f"train {X.shape}, val {X_val.shape}", flush=True)

    start = time.time()
    model = XGBClassifier(**params, n_jobs=-1).fit(X, y)
    train_seconds = time.time() - start
    train_pr_auc = float(average_precision_score(y, model.predict_proba(X)[:, 1]))
    del X, y
    gc.collect()

    p_val = model.predict_proba(X_val)[:, 1].astype('float64')
    threshold = best_f1_threshold(y_val, p_val)
    results = {'train_seconds': train_seconds, 'train_pr_auc': train_pr_auc, 'threshold': threshold,
               'val_xgb': evaluate(y_val, p_val, threshold), 'val_tiers_xgb': tier_counts(p_val, threshold)}

    if args.smoke:
        assert abs(results['val_xgb']['f1'] - max(
            evaluate(y_val, p_val, t)['f1'] for t in np.quantile(p_val, np.linspace(.5, .999, 200)))) < 0.02
        print(json.dumps(results, indent=2))
        print('interval, model against itself:', bootstrap_difference(y_val, p_val, p_val, n=20))
        return

    with mlflow.start_run(run_name='xgboost_105features_v2') as run:
        mlflow.log_params({'model': 'xgboost', 'feature_count': len(cols), **params,
                           'chosen_threshold': round(threshold, 4)})
        # Saved before test is opened, so nothing can be tuned on it
        joblib.dump(model, MODEL_OUT)
        joblib.dump(threshold, THRESHOLD_OUT)

        X_test, y_test = load('test', cols)
        p_test = model.predict_proba(X_test)[:, 1].astype('float64')

        rf, rf_threshold = joblib.load(MODELS / 'fraud_model.pkl'), float(joblib.load(MODELS / 'threshold.pkl'))
        rf.set_params(n_jobs=4)
        rf_val = rf.predict_proba(pd.DataFrame(X_val, columns=cols))[:, 1]
        rf_test = rf.predict_proba(pd.DataFrame(X_test, columns=cols))[:, 1]

        low, high = bootstrap_difference(y_test, p_test, rf_test)
        results.update({
            'test_xgb': evaluate(y_test, p_test, threshold), 'test_tiers_xgb': tier_counts(p_test, threshold),
            'val_rf': evaluate(y_val, rf_val, rf_threshold),
            'test_rf': evaluate(y_test, rf_test, rf_threshold), 'test_tiers_rf': tier_counts(rf_test, rf_threshold),
            'test_pr_auc_diff_95': [low, high], 'switch_to_xgboost': low > 0, 'mlflow_run_id': run.info.run_id,
        })

        print(json.dumps(results, indent=2), flush=True)  # before logging, so a logging error cannot lose them
        mlflow.log_metrics({'train_pr_auc': train_pr_auc, 'train_seconds': train_seconds,
                            'test_pr_auc_diff_low': low, 'test_pr_auc_diff_high': high})
        for split in ('val', 'test'):
            mlflow.log_metrics({f'{split}_{k}': v for k, v in results[f'{split}_xgb'].items()})
        mlflow.log_dict(results, 'comparison_with_random_forest.json')
        with tempfile.TemporaryDirectory() as tmp:
            scores = Path(tmp) / 'scores.npz'
            np.savez_compressed(scores, y_val=y_val, xgb_val=p_val, rf_val=rf_val,
                                y_test=y_test, xgb_test=p_test, rf_test=rf_test)
            mlflow.log_artifact(str(scores))
        mlflow.xgboost.log_model(model, name='xgboost', pip_requirements=['xgboost==3.2.0', 'scikit-learn==1.8.0'])


if __name__ == '__main__':
    main()
