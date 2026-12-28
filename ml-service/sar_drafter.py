# sar_drafter.py
# SAR narrative drafter with compliance escalation injection
# UK AML / FATF / POCA 2002 framing — DRAFT ONLY, NOT LEGAL ADVICE


from __future__ import annotations
import os
import logging
from langchain_groq import ChatGroq
from langchain_core.messages import SystemMessage, HumanMessage
import os
from dotenv import load_dotenv
from shap_narratives import combine_facts

load_dotenv()

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Compliance escalation blocks — deterministic, NOT LLM-generated
# ---------------------------------------------------------------------------

_ESCALATION_BLOCK_HIGH_RISK = """
AUTOMATED ESCALATION NOTICE — FOR ANALYST REVIEW:

This transaction has been flagged at HIGH RISK tier by the automated detection \
system. This output represents an automated escalation for human analyst review \
to determine whether a disclosure to the UK Financial Intelligence Unit (UKFIU) \
within the National Crime Agency (NCA) is required.

Under the Proceeds of Crime Act 2002 (POCA 2002), Section 330, individuals \
working in the regulated sector who know or suspect, or have reasonable \
grounds for knowing or suspecting, that another person is engaged in money \
laundering are required to make a disclosure to their nominated officer as \
soon as is practicable. Failure to make a required disclosure may constitute \
a criminal offence under POCA 2002.

IMPORTANT: This automated system does not confirm that money laundering has \
occurred and does not constitute a legal determination. It serves as an \
operational decision-support layer to assist compliance analysts in their \
assessment. The decision to escalate a matter for SAR consideration and any \
subsequent SAR submission rests solely with the authorised nominated officer \
and the firm's established compliance procedures.

Analyst action required: Review this transaction and all associated account \
history. Escalate to the nominated officer as soon as is practicable if \
suspicion is formed or cannot be ruled out.
"""

_ESCALATION_BLOCK_ELEVATED_RISK = """
ANALYST REVIEW REQUIRED:

This transaction has been flagged at ELEVATED RISK tier by the automated \
detection system. An analyst should review this case in full before a \
determination is made regarding escalation. If, following review, suspicion \
of money laundering is formed, or there are reasonable grounds for it, and it \
cannot be adequately resolved, the case should be escalated to the \
nominated officer in accordance with the firm's AML procedures and POCA 2002 \
Section 330 obligations.

IMPORTANT: This automated system does not confirm that money laundering has \
occurred and does not constitute a legal determination. It serves as an \
operational decision-support layer to assist compliance analysts in their \
assessment.
"""


# ---------------------------------------------------------------------------
# Prompt builder
# ---------------------------------------------------------------------------

import re

# Shown after any brief that mentions a masked column, so no one reads a meaning into it
_MASKED_NOTE = ("Codes such as C1, D1, M1 or id_01 are masked by the data provider; "
                "their exact meaning is not known.")


def _risk_facts(features: list) -> list:
    """Sentences for the factors that raised the score, in rank order, without repeats."""
    return combine_facts([f for f in features if f.get('shap_value', 0) > 0])


def _with_masked_note(brief: str) -> str:
    return f"{brief} {_MASKED_NOTE}" if re.search(r'\b(?:[CDM]\d+|id_\d\d|dist\d)\b', brief) else brief


def build_sar_prompt(shap_dict: dict) -> str:
    tier_info = shap_dict.get('risk_tier', {})
    amount    = shap_dict.get('amount')
    facts     = _risk_facts(shap_dict.get('top_features', []))

    lines = [f"Risk tier: {tier_info.get('tier', 'UNKNOWN')}",
             f"Fraud score: {shap_dict.get('fraud_score', 0.0):.4f} on a scale of 0 to 1"]
    if amount is not None:
        lines.append(f"Transaction amount: {amount:,.2f}")
    lines.append("Factors that raised the score, most important first:")
    lines += [f"- {f}" for f in facts] or ["- None stood out."]

    opening = f'"This transaction of {amount:,.2f}"' if amount is not None else '"This transaction"'

    return f"""Write an investigation brief from these facts.

{chr(10).join(lines)}

Write one paragraph of {'2' if len(facts) <= 1 else '2 to 4'} sentences:
1. Start with {opening}, then give the risk tier and score.
2. Report the factors in the order given, in natural sentences. Say what a group of codes is \
once, then list its codes with their values and comparisons. Keep numbers and codes (such as C1) \
exactly as given.
Stop there. The recommended action is added separately.

Rules:
- The facts above are everything that is known. Restate them; do not interpret them.
- Codes such as C1 are masked. Describe each one only in the words given. Never say what it \
might count, measure or mean.
- Do not call anything unusual, abnormal, suspicious, inconsistent or a mismatch, and do not \
suggest causes, motives or types of fraud. The comparison with past transactions speaks for itself.
- Do not compare two facts with each other unless a fact already does.
- Do not mention models, SHAP, laws, regulations or FATF.
- Plain, professional prose. No headings, bullet points or currency symbols."""


# Words that state a conclusion. Allowed only if one of the supplied facts uses them.
_CLAIM_WORDS = re.compile(
    r"mismatch|unusual|atypical|abnormal|anomal|irregular|inconsisten|deviat|suspicio|illicit|"
    r"crimin|launder|stolen|compromis|misuse|takeover|synthetic|verif|certain|legitima|"
    r"location|geograph|distinct|multiple|differ|align|suggest|\bhigh (?:count|number|volume)",
    re.IGNORECASE)
_NUMBER = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")


def _unsupported_claims(brief: str, facts: str) -> list:
    """
    Numbers and conclusion words in the brief that the facts do not contain.
    A prompt cannot guarantee the model adds nothing, so the text is checked too.
    It cannot catch every invention: other wording can still slip through.
    """
    known = [float(n.replace(',', '')) for n in _NUMBER.findall(facts)]

    def supported(n: str) -> bool:
        value, decimals = float(n.replace(',', '')), len(n.partition('.')[2])
        return any(abs(round(k, decimals) - value) < 1e-9 for k in known)

    lower = facts.lower()
    return ([n for n in _NUMBER.findall(brief) if not supported(n)] +
            [w for w in _CLAIM_WORDS.findall(brief) if w.lower() not in lower])


# ---------------------------------------------------------------------------
# Narrative fallback — used when Groq is unavailable, key missing, or empty response
# ---------------------------------------------------------------------------

def _build_fallback_brief(tier: str, features: list) -> str:
    """
    Constructs a rule-based investigation brief from SHAP narratives directly.
    Used when the Groq LLM call fails, the API key is missing, or returns an
    empty response.

    Interview framing: "The LLM is an enhancement layer, not a dependency.
    Core fraud scoring and compliance escalation continue even if narrative
    generation fails."
    """
    risk_narratives = _risk_facts(features)
    if risk_narratives:
        return (
            f"This transaction has been classified as {tier}. "
            "The main factors that raised the score were as follows. "
            f"{' '.join(risk_narratives)}"
        )
    return (
        f"This transaction has been classified as {tier}. "
        "No dominant risk-increasing factors were identified by the automated system."
    )


# ---------------------------------------------------------------------------
# Main drafter
# ---------------------------------------------------------------------------

def draft_sar_narrative(shap_dict: dict) -> dict:
    """
    Generate a complete SAR narrative from a shap_dict.

    Returns:
        investigation_brief : LLM-generated prose, or rule-based fallback
        compliance_notice   : deterministic escalation block, or None for LOW RISK
        risk_tier           : tier string
        full_narrative      : combined string for display and audit logging
        llm_model           : model name used (aids audit log on Day 23+)
        narrative_source    : 'llm' | 'fallback' — lets audit log record which path ran
    """
    tier     = shap_dict.get('risk_tier', {}).get('tier', 'LOW RISK')
    action   = shap_dict.get('risk_tier', {}).get('action', '')
    features = shap_dict.get('top_features', [])

    LLM_MODEL = 'openai/gpt-oss-120b'
    narrative_source = 'llm'

    try:
        # API key validation now lives inside the try block — a missing key
        # is treated the same as any other LLM-unavailable condition and
        # falls through to the rule-based brief, rather than crashing the
        # whole request. The LLM is an enhancement layer, not a dependency.
        api_key = os.getenv('GROQ_API_KEY')
        if not api_key:
            raise ValueError(
                "GROQ_API_KEY not configured. "
                "Set it in your .env file and ensure load_dotenv() runs at startup."
            )

        llm = ChatGroq(
        model=LLM_MODEL,
        temperature=0,            # restating facts, so no variety wanted
        max_tokens=800,           # was 400 — room for reasoning + answer
        reasoning_effort="low",   # new — caps hidden reasoning so it doesn't eat the whole budget
        timeout=15,               # seconds per attempt; without it a silent Groq blocks the request forever
        max_retries=1,            # so the fallback brief takes over after about 30 s at worst
        api_key=api_key
)

        system_prompt = (
            "You are a fraud analyst writing internal case notes. You restate the "
            "supplied facts clearly and add nothing to them."
        )
        prompt = build_sar_prompt(shap_dict)

        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=prompt),
        ]

        response = llm.invoke(messages)
        
        investigation_brief = (
            response.content.strip()
            if response and response.content
            else None
        )

        # The model sometimes uses narrow spaces and special hyphens: "96\u202f%"
        investigation_brief = re.sub(r'[\u00a0\u202f\u2009]', ' ', investigation_brief or '')
        investigation_brief = re.sub(r'(?<=\d) %', '%', investigation_brief).replace('\u2011', '-')

        if not investigation_brief:
            raise ValueError("Groq returned an empty response.")

        facts = prompt.partition("Write one paragraph")[0]
        unsupported = _unsupported_claims(investigation_brief, facts)
        if unsupported:
            raise ValueError(f"Groq added claims that are not in the facts: {unsupported}")

    except Exception as e:
        # Missing API key, Groq outage, rate limit, empty response — all fall
        # back to the rule-based brief instead of raising.
        logger.warning(f"[sar_drafter] LLM call failed: {e}. Using fallback brief.", exc_info=True)
        investigation_brief = _build_fallback_brief(tier, features)
        narrative_source = 'fallback'
        LLM_MODEL = 'none'

    # Added here, not by the LLM, so the action is always complete and word for word
    if action:
        investigation_brief = f"{investigation_brief} Recommended action: {action}"
    investigation_brief = _with_masked_note(investigation_brief)

    # Deterministic compliance block — always injected regardless of LLM path
    # MODERATE RISK = above classification threshold but below ELEVATED (0.40).
    # No compliance escalation notice required — standard monitoring tier.
    if tier == 'HIGH RISK':
        compliance_notice = _ESCALATION_BLOCK_HIGH_RISK.strip()
    elif tier == 'ELEVATED RISK':
        compliance_notice = _ESCALATION_BLOCK_ELEVATED_RISK.strip()
    else:
        # LOW RISK and MODERATE RISK — no escalation notice
        compliance_notice = None

    full_narrative = (
        f"{investigation_brief}\n\n{'-' * 60}\n{compliance_notice}"
        if compliance_notice
        else investigation_brief
    )

    return {
        'investigation_brief': investigation_brief,
        'compliance_notice':   compliance_notice,
        'risk_tier':           tier,
        'full_narrative':      full_narrative,
        'llm_model':           LLM_MODEL,
        'narrative_source':    narrative_source,
    }