"""
Rebuild the amount, email, card-frequency and value-range lookups that pipeline.py loads.

Usage (from ml-service/):  python build_lookups.py [--train PATH] [--out DIR]

An interrupted save once truncated train.csv and these lookups were built from
it unnoticed, so the script refuses to run on an incomplete train split.
"""
import argparse
import re
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CARD_COLS = ['card2', 'card3', 'card4', 'card5', 'card6']
RANGE_COLS = re.compile(r'[CD]\d+|dist\d|id_\d\d')  # masked numeric columns


def check_complete(n_train, n_val):
    """The split is 80/10/10, so train must have about 8 times the rows of val."""
    if not 7.9 <= n_train / n_val <= 8.1:
        raise SystemExit(f"Refusing to build: train has {n_train:,} rows, "
                         f"expected about {8 * n_val:,}. Is the file truncated?")


def build(df):
    return {
        'amount_card_stats': {
            'card1_amt_mean': df.groupby('card1')['TransactionAmt'].mean(),
            'global_amt_median': df['TransactionAmt'].median(),
        },
        'email_freq_stats': {
            'p_email_freq': df['P_emaildomain'].value_counts(normalize=True),
        },
        'card_freq_stats': {
            c: df[c].value_counts(normalize=True) for c in CARD_COLS
        },
    }


def build_value_ranges(df, cols):
    """1,001 evenly spaced quantiles per column, recorded values only: lets the
    explanation say how a masked value compares with past transactions."""
    grid = np.linspace(0, 1, 1001)
    return {c: np.quantile(df[c].dropna().to_numpy(float), grid) for c in cols}


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--train', default=ROOT / 'data/processed/train_engineered.csv')
    ap.add_argument('--val', default=ROOT / 'data/processed/val_engineered.csv')
    ap.add_argument('--out', default=ROOT / 'models')
    a = ap.parse_args()

    n_val = len(pd.read_csv(a.val, usecols=['TransactionID']))
    range_cols = [c for c in joblib.load(ROOT / 'models/feature_cols.pkl') if RANGE_COLS.fullmatch(c)]
    df = pd.read_csv(a.train, usecols=['card1', 'TransactionAmt', 'P_emaildomain'] + CARD_COLS + range_cols)
    check_complete(len(df), n_val)
    lookups = {**build(df), 'value_ranges': build_value_ranges(df, range_cols)}
    for name, obj in lookups.items():
        joblib.dump(obj, Path(a.out) / f'{name}.pkl')
    print(f"Built {len(lookups)} lookups from {len(df):,} rows, {df['card1'].nunique():,} cards -> {a.out}")
