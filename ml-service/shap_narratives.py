# shap_narratives.py
# Day 16 final — covers full feat_cols list exactly as used in the pipeline

from __future__ import annotations
import math
from typing import Dict, List, Optional


# ---------------------------------------------------------------------------
# Compliance Annotation Disclaimer
# ---------------------------------------------------------------------------
#
# FATF and UK regulatory references are provided as compliance-context
# annotations only. They do not indicate money laundering, terrorist
# financing, sanctions evasion, regulatory breaches, or suspicious activity.
#
# The mappings illustrate how transaction-risk indicators may relate to
# broader financial-crime monitoring, governance, and risk-assessment
# frameworks commonly used by regulated institutions.
#
# These references are intended to support explainability and analyst
# interpretation and are not used as model features.
#
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# NARRATIVE_MAP — exact feature matches
# ---------------------------------------------------------------------------

NARRATIVE_MAP: Dict[str, Dict[str, str]] = {

    # -----------------------------------------------------------------------
    # Transaction timing
    # -----------------------------------------------------------------------
    'hour': {
        'category': 'Behavioral Timing',
        'text': (
            "The time of the transaction influenced the score."
        ),
        'fatf_ref': (
            "Supports transaction-monitoring assessments that may contribute "
            "to transaction-monitoring and risk-assessment activities associated with "
            "FATF Recommendation 20"
        ),
        'uk_ref': (
            "Relevant to ongoing monitoring under MLR 2017 Regulation 28(11) "
            "and FCA SYSC 6.3."
        ),
    },

    'day_of_week': {
        'category': 'Behavioral Timing',
        'text': (
            "The day of the transaction influenced the score."
        ),
        'fatf_ref': (
            "Contextual indicator that may support transaction-monitoring "
            "assessments associated with FATF Recommendation 20."
        ),
        'uk_ref': (
            "Supports ongoing monitoring obligations under MLR 2017 "
            "Regulation 28(11)."
        ),
    },


    # -----------------------------------------------------------------------
    # Transaction amount
    # -----------------------------------------------------------------------

    'amount_to_card_mean': {
        'category': 'Transaction Amount Anomaly',
        'text': (
            "The amount compared with this card's average influenced the "
            "score."
),
        'fatf_ref': (
            "Aligns with transaction monitoring expectations supporting FATF "
            "Recommendation 20 transaction-monitoring considerations. Significant deviation "
            "from established customer transaction patterns is a core typology "
            "indicator in FATF guidance."
        ),
        'uk_ref': (
            "Relevant to ongoing monitoring and analyst-review considerations under "
            "POCA 2002 and MLR 2017 Regulation 28, and FCA SYSC 6.3."
        ),
    },

    'log_amount': {
        'category': 'Transaction Amount Anomaly',
        'text': (
            "The transaction amount influenced the score."
),
        'fatf_ref': (
            "Supports risk assessments relevant to FATF Recommendation 20 "
            "transaction-monitoring considerations. Transactions materially inconsistent with "
            "known customer behaviour are a core typology indicator in FATF guidance."
        ),
        'uk_ref': (
            "Relevant to ongoing monitoring and financial-crime risk management "
            "under POCA 2002 and MLR 2017 Regulation 28."
        ),
    },

    # Both column name variants kept — check feat_cols for which appears
    'card1_amt_mean': {
        'category': 'Transaction Amount Anomaly',
        'text': (
            "The average past amount for this card influenced the score."
        ),
        'fatf_ref': (
            "Aligns with transaction monitoring expectations supporting FATF "
            "Recommendation 20 transaction-monitoring considerations. Deviation from "
            "established customer transaction patterns is a core typology "
            "indicator in FATF guidance."
        ),
        'uk_ref': (
            "Relevant to ongoing monitoring and analyst-review considerations under "
            "POCA 2002 and MLR 2017 Regulation 28, and FCA SYSC 6.3."
        ),
    },

    'amt_to_card1_mean': {
        'category': 'Transaction Amount Anomaly',
        'text': (
            "The amount compared with this card's average influenced the "
            "score."
),
        'fatf_ref': (
            "Aligns with transaction monitoring expectations supporting FATF "
            "Recommendation 20 transaction-monitoring considerations. Deviation from "
            "established customer transaction patterns is a core typology "
            "indicator in FATF guidance."
        ),
        'uk_ref': (
            "Relevant to ongoing monitoring and analyst-review considerations under "
            "POCA 2002 and MLR 2017 Regulation 28, and FCA SYSC 6.3."
        ),
    },

    # -----------------------------------------------------------------------
    # UID-level behavioural amount statistics
    # -----------------------------------------------------------------------

    'uid_amt_mean': {
        'category': 'Transaction Amount Anomaly',
        'text': (
            "The average past amount for this card and address influenced "
            "the score."
        ),
        'fatf_ref': (
            "Supports transaction-monitoring assessments that may contribute "
            "to transaction-monitoring and risk-assessment activities associated "
            "with FATF Recommendation 20. Deviation from expected customer transaction "
            "value patterns is a recognised anomaly indicator in transaction monitoring."
        ),
        'uk_ref': (
            "Relevant to ongoing monitoring obligations under MLR 2017 "
            "Regulation 28 and FCA SYSC 6.3."
        ),
    },

    'uid_amt_std': {
        'category': 'Transaction Amount Anomaly',
        'text': (
            "How much past amounts vary for this card and address influenced "
            "the score."
        ),
        'fatf_ref': (
            "Supports transaction-monitoring assessments that may contribute "
            "to transaction-monitoring and risk-assessment activities associated with "
            "FATF Recommendation 20"
        ),
        'uk_ref': (
            "Relevant to ongoing monitoring obligations under MLR 2017 "
            "Regulation 28."
        ),
    },

    'uid_amt_zscore': {
        'category': 'Transaction Amount Anomaly',
        'text': (
            "The amount compared with past amounts for this card and address "
            "influenced the score."
        ),
        'fatf_ref': (
            "Aligns with transaction monitoring expectations supporting FATF "
            "Recommendation 20 transaction-monitoring considerations. Statistical outliers "
            "in customer transaction amounts are a core anomaly-detection "
            "indicator."
        ),
        'uk_ref': (
            "Relevant to ongoing monitoring and analyst-review considerations under "
            "POCA 2002 and MLR 2017 Regulation 28, and FCA SYSC 6.3."
        ),
    },

    # -----------------------------------------------------------------------
    # UID-level identity count
    # -----------------------------------------------------------------------

    'uid_count': {
        'category': 'Transaction History',
        'text': (
            "The number of past transactions on record for this card and "
            "address influenced the score."
        ),
        'fatf_ref': (
            "Contributes to monitoring considerations associated with FATF "
            "R.10 (Customer Due Diligence). Identity-linkage patterns are "
            "recognised typology indicators associated with synthetic identity "
            "fraud and account takeover in FATF guidance."
        ),
       
        'uk_ref': (
            "Relevant to CDD and EDD obligations under MLR 2017 Regulations "
            "28 and 33, and FCA SYSC 6.3 financial crime controls."
        ),
    },

    # -----------------------------------------------------------------------
    # Identity presence flag
    # -----------------------------------------------------------------------

    'has_identity': {
        'category': 'Device / Network',
        'text': (
            "Whether a device type was recorded influenced the score."
        ),
        'fatf_ref': (
            "Provides contextual information regarding the availability of "
            "device and network identity attributes, which may contribute to "
            "broader transaction-risk assessments."
        ),
        'uk_ref': (
            "Relevant to MLR 2017 Regulation 18 (risk assessment) and "
            "FCA SYSC 6.3."
        ),
    },

    # -----------------------------------------------------------------------
    # Identity and email
    # -----------------------------------------------------------------------

    'email_domain_mismatch': {
        'category': 'Identity Association',
        'text': (
            "The comparison of purchaser and recipient email domains "
            "influenced the score."
        ),
        'fatf_ref': (
            "Contributes to identity-verification and customer due diligence "
            "considerations associated with FATF R.10. Identity inconsistencies "
            "may warrant additional verification depending on transaction context."
        ),
        'uk_ref': (
            "Informs CDD and EDD obligations under MLR 2017 Regulations 28 "
            "and 33, and FCA SYSC 6.3."
        ),
    },

    'purchaser_email_risk': {
        'category': 'Identity Association',
        'text': (
            "The purchaser's email provider influenced the score."
        ),
        'fatf_ref': (
            "Provides contextual information that may contribute to customer "
            "identity-assurance and due-diligence assessments associated with "
            "FATF R.10."
        ),
        'uk_ref': (
            "Relevant to CDD requirements under MLR 2017 Regulation 28 "
            "and FCA SYSC 6.3."
        ),
    },

    'p_email_freq': {
        'category': 'Identity Association',
        'text': (
            "How common the purchaser's email domain is influenced the "
            "score."
        ),
        'fatf_ref': (
            "Provides contextual information that may contribute to identity-"
            "verification and due-diligence assessments associated with FATF R.10."
        ),
        'uk_ref': (
            "Relevant to CDD obligations under MLR 2017 Regulation 28."
        ),
    },

    # -----------------------------------------------------------------------
    # Card metadata — frequency-encoded
    # card2: card issuer bank, card3: card country/type sub-category,
    # card4: network (Visa/MC), card5: card sub-type, card6: debit/credit/prepaid
    # Exact definitions are Vesta-proprietary; framed at card-attribute level.
    # -----------------------------------------------------------------------

    'card2_freq': {
        'category': 'Card / Channel Signal',
        'text': (
            "How common a masked card attribute is influenced the score."
        ),
        'fatf_ref': (
            "Provides contextual support for risk assessments within a FATF "
            "R.20 transaction monitoring framework when combined with other "
            "indicators."
        ),
        'uk_ref': (
            "Relevant to ongoing transaction monitoring under MLR 2017 "
            "Regulation 28."
        ),
    },

    'card3_freq': {
        'category': 'Card / Channel Signal',
        'text': (
            "How common a masked card attribute is influenced the score."
),
        'fatf_ref': (
            "Provides contextual support for risk assessments within a FATF "
            "R.20 transaction monitoring framework when combined with other "
            "indicators."
        ),
        'uk_ref': (
            "Relevant to ongoing transaction monitoring under MLR 2017 "
            "Regulation 28."
        ),
    },

    'card4_freq': {
        'category': 'Card / Channel Signal',
        'text': (
            "How common the card network is influenced the score."
        ),
        'fatf_ref': (
            "Provides contextual support for risk assessments within a FATF "
            "R.20 transaction monitoring framework when combined with other "
            "indicators."
        ),
        'uk_ref': (
            "Relevant to ongoing transaction monitoring under MLR 2017 "
            "Regulation 28."
        ),
    },

    'card5_freq': {
        'category': 'Card / Channel Signal',
        'text': (
            "How common a masked card attribute is influenced the score."
        ),
        'fatf_ref': (
            "Provides contextual support for risk assessments within a FATF "
            "R.20 transaction monitoring framework when combined with other "
            "indicators."
        ),
        'uk_ref': (
            "Relevant to ongoing transaction monitoring under MLR 2017 "
            "Regulation 28."
        ),
    },

    'card6_freq': {
        'category': 'Card / Channel Signal',
        'text': (
            "How common the card type (such as debit or credit) is "
            "influenced the score."
),
        'fatf_ref': (
            "Provides contextual information regarding payment-instrument "
            "characteristics and may contribute to broader transaction-risk "
            "assessments when considered alongside other indicators."
        ),
        'uk_ref': (
            "Relevant to ongoing monitoring under MLR 2017 Regulation 28 and "
            "EDD obligations under Regulation 33."
        ),
    },

    # -----------------------------------------------------------------------
    # Product category dummies (prod_C/H/R/S/W)
    # IEEE-CIS ProductCD column one-hot encoded.
    # Exact product definitions are Vesta-proprietary.
    # Framed as product-category risk signal — consistent with R.20 typology
    # guidance on product-specific fraud patterns.
    # -----------------------------------------------------------------------

    'prod_C': {
        'category': 'Product / Merchant Category',
        'text': (
            "Whether the transaction is in product category C influenced the "
            "score."
        ),
        'fatf_ref': (
            "Contributes to risk stratification supporting FATF R.20 "
            "transaction monitoring. Product-category-specific fraud "
            "patterns are a recognised typology dimension."
        ),
        'uk_ref': (
            "Relevant to ongoing monitoring under MLR 2017 Regulation 28 "
            "and FCA SYSC 6.3."
        ),
    },

    'prod_H': {
        'category': 'Product / Merchant Category',
        'text': (
            "Whether the transaction is in product category H influenced the "
            "score."
        ),
        'fatf_ref': (
            "Contributes to risk stratification supporting FATF R.20 "
            "transaction monitoring."
        ),
        'uk_ref': (
            "Relevant to ongoing monitoring under MLR 2017 Regulation 28."
        ),
    },

    'prod_R': {
        'category': 'Product / Merchant Category',
        'text': (
            "Whether the transaction is in product category R influenced the "
            "score."
        ),
        'fatf_ref': (
            "Contributes to risk stratification supporting FATF R.20 "
            "transaction monitoring."
        ),
        'uk_ref': (
            "Relevant to ongoing monitoring under MLR 2017 Regulation 28."
        ),
    },

    'prod_S': {
        'category': 'Product / Merchant Category',
        'text': (
            "Whether the transaction is in product category S influenced the "
            "score."
        ),
        'fatf_ref': (
            "Contributes to risk stratification supporting FATF R.20 "
            "transaction monitoring."
        ),
        'uk_ref': (
            "Relevant to ongoing monitoring under MLR 2017 Regulation 28."
        ),
    },

    'prod_W': {
        'category': 'Product / Merchant Category',
        'text': (
            "Whether the transaction is in product category W influenced the "
            "score."
        ),
        'fatf_ref': (
            "Contributes to risk stratification supporting FATF R.20 "
            "transaction monitoring."
        ),
        'uk_ref': (
            "Relevant to ongoing monitoring under MLR 2017 Regulation 28."
        ),
    },

    # -----------------------------------------------------------------------
    # Device and channel
    # -----------------------------------------------------------------------

    'is_mobile': {
        'category': 'Device / Network',
        'text': (
            "Whether the device was a mobile influenced the score."
        ),
        'fatf_ref': (
            "Provides contextual information regarding the transaction access "
            "channel and may contribute to broader technology and operational "
            "risk assessments."
        ),
        'uk_ref': (
            "Relevant to FCA SYSC 6.3 and technology risk assessment "
            "obligations under MLR 2017 Regulation 18."
        ),
    },

    'DeviceType': {
        'category': 'Device / Network',
        'text': (
            "Device type presents a channel risk signal contributing to the "
            "overall transaction risk assessment."
        ),
        'fatf_ref': (
            "Provides contextual information regarding the transaction channel "
            "and device environment, which may contribute to broader risk "
            "assessment activities."
        ),
        'uk_ref': (
            "Relevant to MLR 2017 Regulation 18 and FCA SYSC 6.3."
        ),
    },

    # -----------------------------------------------------------------------

    '_default': {
        'category': 'General Risk Signal',
        'text': (
            "This feature contributed a risk signal to the model's assessment. "
            "Analysts should review in the context of the full transaction profile."
        ),
        'fatf_ref': (
            "May contribute to monitoring considerations under the firm's "
            "risk-based AML programme, consistent with FATF R.1 "
            "(Risk-Based Approach)."
        ),
        'uk_ref': (
            "Relevant to MLR 2017 Regulation 28 ongoing monitoring obligations."
        ),
    },
}


# ---------------------------------------------------------------------------
# FAMILY_MAP — prefix-level fallbacks for anonymised IEEE-CIS feature families
# ---------------------------------------------------------------------------
# Why families and not individual C1/C2/.../C14 entries:
#   Vesta's exact definitions are proprietary and undocumented.
#   Individual per-feature mappings would imply precision that cannot be verified.
#   Family-level mappings reflect functional interpretation supported by the
#   published IEEE-CIS benchmark literature.
#
# Interview answer:
#   "IEEE-CIS anonymizes these variables. Rather than inventing meanings I
#    cannot verify, I mapped feature families to behavioral concepts supported
#    by the benchmark paper. That is a more defensible approach."

FAMILY_MAP: Dict[str, Dict[str, str]] = {

    # C1-C14: counting features (identity / account association)
    # Official dataset description: "counting, such as how many addresses are
    # found to be associated with the payment card. Actual meaning masked."
    'C': {
        'category': 'Identity Association',
        'text': (
            "Counts linked to this payment card, such as how many addresses "
            "are associated with it, influenced the score. Their exact "
            "meaning is masked by the data provider."
        ),
        'fatf_ref': (
            "Contributes to monitoring considerations associated with FATF "
            "R.10 (Customer Due Diligence). Patterns involving linked "
            "identities or addresses are recognised as identity-association "
            "typology indicators in FATF guidance."
        ),
        'uk_ref': (
            "Relevant to CDD and ongoing monitoring obligations under "
            "MLR 2017 Regulation 28."
        ),
    },

    # D1-D15: time-delta features (behavioral recency)
    # Official dataset description: "timedelta, such as days between previous transaction"
    'D': {
        'category': 'Behavioral Timing',
        'text': (
            "Time gaps linked to this card or account, such as days since a "
            "previous transaction, influenced the score. Their exact meaning "
            "is masked by the data provider."
        ),
        'fatf_ref': (
            "Supports transaction-monitoring assessments that may contribute "
            "to transaction-monitoring and risk-assessment activities associated "
            "with FATF Recommendation 20. Deviations from established "
            "behavioural recency patterns are a recognised anomaly-detection "
            "indicator."
        ),
        'uk_ref': (
            "Relevant to ongoing monitoring obligations under MLR 2017 "
            "Regulation 28(11) and FCA SYSC 6.3."
        ),
    },

    # M1-M9: match/consistency flags
    # Official dataset description: "match, such as names on card and address"
    'M': {
        'category': 'Attribute Consistency',
        'text': (
            "Match checks on this transaction, such as name against address, "
            "influenced the score. The exact checks are masked by the data "
            "provider."
        ),
        'fatf_ref': (
            "Contributes to monitoring considerations associated with FATF "
            "R.10 (Customer Due Diligence). Attribute-consistency "
            "discrepancies are cited as identity-risk indicators in FATF "
            "typology guidance."
        ),
        'uk_ref': (
            "Relevant to CDD and EDD obligations under MLR 2017 "
            "Regulations 28 and 33."
        ),
    },

    # id_01-id_38 (numeric) and id_XX_freq (frequency-encoded):
    # both start with 'id_' so one family entry covers both patterns
    'id_': {
        'category': 'Device / Network',
        'text': (
            "Device or network details, such as browser or operating system, "
            "influenced the score. Most are masked by the data provider."
        ),
        'fatf_ref': (
            "Provides contextual information regarding device and network "
            "characteristics that may contribute to broader technology, "
            "channel-risk, and transaction-monitoring assessments."
        ),
        'uk_ref': (
            "Relevant to MLR 2017 Regulation 18 (risk assessment) and "
            "FCA SYSC 6.3."
        ),
    },

    # addr1, addr2: billing region / country
    'addr': {
        'category': 'Geographic / Location Signal',
        'text': (
            "The billing region or country influenced the score."
        ),
        'fatf_ref': (
            "Contributes to monitoring considerations associated with FATF "
            "R.10 (Customer Due Diligence) in relation to address "
            "verification, and geographic risk assessment under FATF R.1."
        ),
        'uk_ref': (
            "Relevant to CDD obligations under MLR 2017 Regulation 28 and "
            "geographic risk factors under Regulation 33."
        ),
    },

    # dist1, dist2: distance metrics between addresses
    'dist': {
        'category': 'Geographic / Location Signal',
        'text': (
            "A distance measure for this transaction influenced the score. "
            "Its exact meaning is masked by the data provider."
        ),
        'fatf_ref': (
            "Contributes to monitoring considerations associated with FATF "
            "R.10 (Customer Due Diligence), as geographic distance between "
            "identity attributes is a recognised mismatch indicator."
        ),
        'uk_ref': (
            "Relevant to ongoing monitoring obligations under MLR 2017 "
            "Regulation 28."
        ),
    },
}


# ---------------------------------------------------------------------------
# Resolver
# ---------------------------------------------------------------------------

def _resolve_narrative(feat: str) -> Dict[str, str]:
    """
    Three-tier resolution:

    Tier 1 — Exact match in NARRATIVE_MAP
      Engineered features, card freq columns, uid stats, prod dummies,
      device flags, identity flags.

    Tier 2 — Family prefix in FAMILY_MAP
      id_*   → Device / Network       (covers id_01..id_32 AND id_XX_freq)
      addr*  → Geographic
      dist*  → Geographic
      C[digit+] → Identity Association  (digit guard excludes card1_amt_mean etc.)
      D[digit+] → Behavioral Timing
      M[digit+] → Attribute Consistency

    Tier 3 — _default fallback

    Digit guard detail:
      'C13'[1:]         = '13'   isdigit() True  → C-family  ✓
      'card1_amt_mean'  lowercase 'c'             → no match  ✓
      'card6_freq'      lowercase 'c'             → no match  ✓
    """
    # Tier 1
    if feat in NARRATIVE_MAP:
        return NARRATIVE_MAP[feat]

    # Tier 2 — longer/more specific prefixes first
    if feat.startswith('id_'):
        return FAMILY_MAP['id_']
    if feat.startswith('addr'):
        return FAMILY_MAP['addr']
    if feat.startswith('dist'):
        return FAMILY_MAP['dist']

    if len(feat) >= 2 and feat[0] == 'C' and feat[1:].isdigit():
        return FAMILY_MAP['C']
    if len(feat) >= 2 and feat[0] == 'D' and feat[1:].isdigit():
        return FAMILY_MAP['D']
    if len(feat) >= 2 and feat[0] == 'M' and feat[1:].isdigit():
        return FAMILY_MAP['M']

    # Tier 3
    return NARRATIVE_MAP['_default']


# ---------------------------------------------------------------------------
# Value-aware text: says what the feature value actually was
# ---------------------------------------------------------------------------
# SHAP gives the size of a feature's effect, not its value, so text chosen by
# feature name alone can contradict the transaction. The map texts above are
# neutral; these replace them whenever the feature values are supplied.

def _share(v: float) -> str:
    return 'less than 0.1%' if v < 0.001 else f'{v:.1%}'


def _ratio_text(r: float) -> str:
    base = "the average on record for this card (or a typical amount if the card is new)"
    if r >= 1.05:
        return f"The amount is {r:.1f} times {base}."
    if r <= 0.95:
        pct = 'less than 1%' if r < 0.01 else f'{r:.0%}'
        return f"The amount is {pct} of {base}."
    return f"The amount is close to {base}."


def _freq_text(what: str, v: float) -> str:
    if v == 0:
        return f"{what} is missing or was not seen in past transactions."
    return f"{what} appears in {_share(v)} of past transactions that record it."


def _value_text(feat: str, row: Dict[str, float]) -> Optional[str]:
    """Sentence stating the feature's value, or None to keep the neutral map text."""
    v = float(row[feat])
    no_history = row.get('uid_count') == 0

    if feat == 'hour':
        return (f"The transaction falls in hour {v:.0f} (0 to 23) of the data's daily cycle; "
                "the local time is unknown.")
    if feat == 'day_of_week':
        return (f"The transaction falls on day {v:.0f} (0 to 6) of the data's weekly cycle; "
                "the actual weekday is unknown.")
    if feat in ('amount_to_card_mean', 'amt_to_card1_mean'):
        return _ratio_text(v)
    if feat == 'log_amount':
        return f"The transaction amount is {math.expm1(v):,.2f}."
    if feat == 'card1_amt_mean':
        return (f"The average past amount for this card is {v:,.2f} "
                "(the overall average is used if the card is new).")
    if feat == 'uid_count':
        if v == 0:
            return "No past transactions are on record for this card and address."
        noun = 'transaction is' if v == 1 else 'transactions are'
        return f"{v:,.0f} past {noun} on record for this card and address."
    if feat in ('uid_amt_mean', 'uid_amt_std', 'uid_amt_zscore') and no_history:
        return ("No past transactions are on record for this card and address, so its amount "
                "is compared with the overall average.")
    if feat == 'uid_amt_mean':
        return f"The average past amount for this card and address is {v:,.2f}."
    if feat == 'uid_amt_std':
        return f"Past amounts for this card and address have a standard deviation of {v:,.2f}."
    if feat == 'uid_amt_zscore':
        side = 'above' if v > 0 else 'below'
        if row.get('uid_amt_std') == 0:  # no spread on record: the feature is a plain difference
            if abs(v) < 0.005:
                return "The amount equals the average for this card and address."
            return f"The amount is {abs(v):,.2f} {side} the average for this card and address."
        if abs(v) < 1:
            return "The amount is within the usual range for this card and address."
        return (f"The amount is {abs(v):.1f} standard deviations {side} the average "
                "for this card and address.")
    if feat == 'has_identity':
        return "A device type was recorded." if v else "No device type was recorded."
    if feat == 'is_mobile':
        return ("The transaction was made from a mobile device." if v else
                "The device is not recorded as a mobile.")
    if feat == 'email_domain_mismatch':
        return ("The purchaser and recipient email domains differ, or only one was provided." if v else
                "The purchaser and recipient email domains are the same, or neither was provided.")
    if feat == 'purchaser_email_risk':
        return ("The purchaser's email is with Gmail, Yahoo, Hotmail or anonymous.com." if v else
                "The purchaser's email is missing, or is not with Gmail, Yahoo, Hotmail or anonymous.com.")
    if feat == 'p_email_freq':
        return _freq_text("The purchaser's email domain", v)
    if feat == 'card4_freq':
        return _freq_text("The card network", v)
    if feat == 'card6_freq':
        return _freq_text("The card type (such as debit or credit)", v)
    if feat in ('card2_freq', 'card3_freq', 'card5_freq'):
        return _freq_text("A masked attribute of this card", v)
    if feat.startswith('prod_'):
        return f"The transaction is {'' if v else 'not '}in product category {feat[5:]}."
    return None


# ---------------------------------------------------------------------------
# Risk tier
# ---------------------------------------------------------------------------

def get_fraud_risk_tier(fraud_prob: float, threshold: float = 0.17) -> dict:
    """
    Converts fraud probability to analyst-facing risk tier.

    The bottom boundary of the tier ladder is anchored to the tuned
    classification threshold (default 0.17, from Week 2 F1-optimal tuning).
    This ensures internal consistency: any transaction classified as
    is_fraud=True (prob >= threshold) enters the analyst workflow at
    MODERATE RISK or above — never LOW RISK.

    Tier boundaries:
      HIGH RISK     >= 0.75  : Auto-escalation, SAR drafting initiated.
      ELEVATED RISK >= 0.40  : Analyst review required.
      MODERATE RISK >= threshold (0.17): Monitor — below ELEVATED but above
                               the classification boundary.
      LOW RISK      < threshold        : Below classification threshold —
                               standard monitoring, no analyst action.

    Args:
        fraud_prob : model output probability (0.0–1.0)
        threshold  : classification threshold from threshold.pkl (default 0.17)
    """
    # max() keeps every score below the threshold at LOW RISK, even if a
    # retrained model's threshold is above a fixed tier cut-off.
    if fraud_prob >= max(0.75, threshold):
        return {
            'tier':       'HIGH RISK',
            'action':     'ESCALATE — Enhanced analyst investigation required. '
                          'Review transaction context and supporting evidence.',
            'color_code': 'RED',
        }
    elif fraud_prob >= max(0.40, threshold):
        return {
            'tier':       'ELEVATED RISK',
            'action':     'REVIEW — Analyst assessment required. '
                          'Further investigation may be warranted based on transaction context.',
            'color_code': 'AMBER',
        }
    elif fraud_prob >= threshold:
        return {
            'tier':       'MODERATE RISK',
            'action':     'MONITOR — Transaction flagged above classification threshold. '
                          'Continue standard transaction monitoring.',
            'color_code': 'YELLOW',
        }
    else:
        return {
            'tier':       'LOW RISK',
            'action':     'MONITOR — No immediate action required. '
                          'Continue standard transaction monitoring.',
            'color_code': 'GREEN',
        }


# ---------------------------------------------------------------------------
# SHAP narrative extraction
# ---------------------------------------------------------------------------

def get_shap_narratives(
    shap_values_row: list,
    feature_names: list,
    top_n: int = 5,
    feature_values: Optional[list] = None,
) -> List[Dict]:
    """
    Extract top SHAP contributors and translate to compliance-annotated narratives.

    Returns list of dicts sorted by abs_impact descending:
        feature, category, shap_value, direction,
        narrative, fatf_ref, uk_ref, abs_impact
    """
    row = dict(zip(feature_names, feature_values)) if feature_values is not None else None
    impacts = []
    for i, feat in enumerate(feature_names):
        val     = float(shap_values_row[i])
        mapping = _resolve_narrative(feat)
        impacts.append({
            'feature':    feat,
            'category':   mapping['category'],
            'shap_value': round(val, 5),
            'direction':  'increases fraud risk' if val > 0 else 'reduces fraud risk',
            'narrative':  (_value_text(feat, row) if row else None) or mapping['text'],
            'fatf_ref':   mapping['fatf_ref'],
            'uk_ref':     mapping['uk_ref'],
            'abs_impact': abs(val),
        })

    impacts.sort(key=lambda x: x['abs_impact'], reverse=True)
    return impacts[:top_n]


# ---------------------------------------------------------------------------
# Full SHAP dict — flows to SAR drafter (Day 17) and audit log (Week 4)
# ---------------------------------------------------------------------------

def build_shap_dict(
    transaction_id: str,
    fraud_prob: float,
    shap_values_row: list,
    feature_names: list,
    threshold: float = 0.17,
    feature_values: Optional[list] = None,
) -> dict:
    """
    Authoritative SHAP explanation artefact for one transaction.
    Consumed by: build_sar_prompt() (Day 17), /predict API response (Week 4),
                 PostgreSQL audit log (Week 4).

    Args:
        transaction_id  : transaction identifier string
        fraud_prob      : model output probability (0.0–1.0)
        shap_values_row : 1D SHAP values array for this transaction
        feature_names   : ordered feature column list
        threshold       : classification threshold from threshold.pkl (default 0.17).
                          Passed into get_fraud_risk_tier() so the tier ladder bottom
                          boundary stays consistent with the binary fraud decision.
        feature_values  : the model's input row, same order as feature_names. Lets the
                          text state real values; without it the text stays neutral.

    Keys returned:
        transaction_id : str
        fraud_score    : float
        risk_tier      : dict  (tier, action, color_code)
        risk_themes    : list[str]  unique positive-SHAP categories in rank order
        top_features   : list[dict] → see get_shap_narratives()
    """
    top_features = get_shap_narratives(shap_values_row, feature_names, top_n=5,
                                       feature_values=feature_values)
    risk_themes  = list(dict.fromkeys(
        f['category'] for f in top_features if f['shap_value'] > 0
    ))

    return {
        'transaction_id': transaction_id,
        'fraud_score':    round(float(fraud_prob), 4),
        'risk_tier':      get_fraud_risk_tier(fraud_prob, threshold=threshold),
        'risk_themes':    risk_themes,
        'top_features':   top_features,
    }


# ---------------------------------------------------------------------------
# Unit test — run before Day 17
# ---------------------------------------------------------------------------

if __name__ == '__main__':

    FEAT_COLS = [
        'hour', 'day_of_week', 'log_amount', 'amount_to_card_mean',
        'email_domain_mismatch', 'purchaser_email_risk', 'p_email_freq',
        'is_mobile', 'has_identity', 'card2_freq', 'card3_freq', 'card4_freq',
        'card5_freq', 'card6_freq', 'uid_count', 'uid_amt_mean', 'uid_amt_std',
        'uid_amt_zscore', 'card1_amt_mean', 'amt_to_card1_mean',
        'prod_C', 'prod_H', 'prod_R', 'prod_S', 'prod_W',
        'C1', 'C2', 'C3', 'C4', 'C5', 'C6', 'C7', 'C8', 'C9', 'C10',
        'C11', 'C12', 'C13', 'C14',
        'D1', 'D2', 'D3', 'D4', 'D5', 'D6', 'D7', 'D8', 'D9', 'D10',
        'D11', 'D12', 'D13', 'D14', 'D15',
        'M1', 'M2', 'M3', 'M4', 'M5', 'M6', 'M7', 'M8', 'M9',
        'dist1', 'dist2', 'addr1', 'addr2',
        'id_01', 'id_02', 'id_03', 'id_04', 'id_05', 'id_06', 'id_07',
        'id_08', 'id_09', 'id_10', 'id_11', 'id_13', 'id_14', 'id_17',
        'id_18', 'id_19', 'id_20', 'id_21', 'id_22', 'id_24', 'id_25',
        'id_26', 'id_32',
        'id_12_freq', 'id_15_freq', 'id_16_freq', 'id_23_freq', 'id_27_freq',
        'id_28_freq', 'id_29_freq', 'id_30_freq', 'id_31_freq', 'id_33_freq',
        'id_34_freq', 'id_35_freq', 'id_36_freq', 'id_37_freq', 'id_38_freq',
    ]

    print(f"=== Full feat_cols coverage check ({len(FEAT_COLS)} features) ===\n")

    default_hits = []
    category_counts: Dict[str, int] = {}

    for f in FEAT_COLS:
        m = _resolve_narrative(f)
        cat = m['category']
        category_counts[cat] = category_counts.get(cat, 0) + 1
        if cat == 'General Risk Signal':
            default_hits.append(f)
            print(f"  DEFAULT: {f}")

    print()
    if default_hits:
        print(f"WARNING: {len(default_hits)} feature(s) still hitting _default:")
        for f in default_hits:
            print(f"  - {f}")
    else:
        print(f"✓ Zero features falling to _default across all {len(FEAT_COLS)} features.")

    print("\nCategory distribution:")
    for cat, count in sorted(category_counts.items(), key=lambda x: -x[1]):
        print(f"  {count:>3}  {cat}")

    print("\n=== Digit guard sanity check ===\n")
    guard_tests = {
        'C13':            'Identity Association',
        'D2':             'Behavioral Timing',
        'M5':             'Attribute Consistency',
        'id_01':          'Device / Network',
        'id_12_freq':     'Device / Network',
        'card1_amt_mean': 'Transaction Amount Anomaly',
        'card6_freq':     'Card / Channel Signal',
        'uid_count':      'Transaction History',
        'prod_W':         'Product / Merchant Category',
        'has_identity':   'Device / Network',
        'uid_amt_zscore': 'Transaction Amount Anomaly',
    }
    all_pass = True
    for feat, expected in guard_tests.items():
        actual = _resolve_narrative(feat)['category']
        status = '✓' if actual == expected else '✗'
        if actual != expected:
            all_pass = False
        print(f"  {status} {feat:<22} expected={expected:<32} got={actual}")

    print()
    print("All guard tests passed." if all_pass else "GUARD TESTS FAILED — fix before Day 17.")