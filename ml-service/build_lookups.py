"""
Rebuild the amount, email and card-frequency lookups that pipeline.py loads.

Usage (from ml-service/):  python build_lookups.py [--train PATH] [--out DIR]

An interrupted save once truncated train.csv and these lookups were built from
it unnoticed, so the script refuses to run on an incomplete train split.
"""
import argparse
from pathlib import Path

import joblib
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CARD_COLS = ['card2', 'card3', 'card4', 'card5', 'card6']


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


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--train', default=ROOT / 'data/processed/train_engineered.csv')
    ap.add_argument('--val', default=ROOT / 'data/processed/val_engineered.csv')
    ap.add_argument('--out', default=ROOT / 'models')
    a = ap.parse_args()

    n_val = len(pd.read_csv(a.val, usecols=['TransactionID']))
    df = pd.read_csv(a.train, usecols=['card1', 'TransactionAmt', 'P_emaildomain'] + CARD_COLS)
    check_complete(len(df), n_val)
    for name, obj in build(df).items():
        joblib.dump(obj, Path(a.out) / f'{name}.pkl')
    print(f"Built 3 lookups from {len(df):,} rows, {df['card1'].nunique():,} cards -> {a.out}")
