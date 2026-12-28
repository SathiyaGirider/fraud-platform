"""Public demo of the Fraud Intelligence Platform.

A visitor picks an invented transaction, scores it with the live API, sees why it got
that score, and records a decision. The API key stays on this server: the visitor's
browser only talks to Streamlit, never to the API.
"""
import json
import os
import re
import secrets
import threading
from pathlib import Path

import altair as alt
import pandas as pd
import requests
import streamlit as st

REPO_URL = "https://github.com/SathiyaGirider/fraud-platform"
MAX_SCORES = 5      # per visit; protects the shared free limit for AI-written briefs
MAX_DECISIONS = 3   # per transaction
DATA = json.loads((Path(__file__).parent / "samples.json").read_text(encoding="utf-8"))

# Tier: (icon, colour, where it starts on the 0-100 scale). The same cut-offs as the API.
# The icon and the words carry the meaning too, never the colour alone.
TIERS = {
    "LOW RISK": (":material/check_circle:", "#0aac23", 0),
    "MODERATE RISK": (":material/visibility:", "#fbb315", 20),
    "ELEVATED RISK": (":material/warning:", "#f18a59", 40),
    "HIGH RISK": (":material/gpp_bad:", "#dc3c3d", 75),
}
DECISIONS = {
    "confirmed_fraud": ("Confirm fraud", "I agree with the warning", ":material/block:"),
    "false_positive": ("False positive", "This looks fine to me", ":material/thumb_up:"),
    "escalated": ("Escalate", "A senior analyst should look at this", ":material/supervisor_account:"),
}
ACCEPTED_DETAILS = 92  # how many details the API can take for one transaction, besides its ID
# How the audit trail words each status the API stores
STATUSES = {"pending": "Waiting", "confirmed_fraud": "Fraud confirmed", "false_positive": "False positive",
            "escalated": "Escalated"}
PAGE_SIZE = 10      # rows per page in the audit trail
TEXT, MUTED, BAR = "#f1f5f9", "#a8b5c9", "#338ced"


# ---------------------------------------------------------------- talking to the API

def setting(name):
    """Environment variable first, then Streamlit's secrets."""
    if os.environ.get(name):
        return os.environ[name]
    try:
        return st.secrets[name]
    except (KeyError, FileNotFoundError):
        return None


API_URL = (setting("API_URL") or "").rstrip("/")
API_KEY = setting("API_KEY")


class ApiError(Exception):
    """Carries a message that is safe to show to a visitor."""


def call_api(method, path, **kwargs):
    try:
        response = requests.request(
            method, API_URL + path, headers={"X-API-Key": API_KEY}, timeout=90, **kwargs)
    except requests.RequestException:
        raise ApiError("The scoring service didn't answer. It may still be waking up, "
                       "so please try again in a minute.")
    if response.ok:
        return response.json()
    raise ApiError({
        401: "This site isn't set up correctly (the service refused its key).",
        422: "The service rejected one of the values. Please change it and try again.",
        503: "The score couldn't be saved, so the service didn't give one. Please try again.",
    }.get(response.status_code, "Something went wrong in the scoring service. Please try again."))


@st.cache_resource(ttl=240)
def wake_api():
    """The API sleeps when nobody uses it. Wake it in the background while the visitor reads."""
    def ping():
        try:
            requests.get(API_URL + "/health", timeout=90)
        except requests.RequestException:
            pass
    threading.Thread(target=ping, daemon=True).start()


# ---------------------------------------------------------------- showing a result

def plain_name(feature):
    """'C1' -> 'Card activity count (C1)'. The dataset hides what these codes exactly mean."""
    for pattern, name in [
        (r"C\d+", "Card activity count"), (r"D\d+", "Time gap"), (r"M\d+", "Match check"),
        (r"id_\d+.*", "Device or identity detail"), (r"card.*freq|card\d", "Card detail"),
        (r"addr.*|dist\d", "Address or distance"), (r".*email.*", "Email domain"),
        (r"uid_.*|amount_to.*|card1_amt.*", "Card's past activity"),
        (r".*(Amt|amt|amount).*", "Transaction amount"), (r"hour|day.*", "Time of purchase"),
        (r"prod_.*", "Product type"), (r".*mobile.*|.*device.*|.*identity.*", "Device"),
    ]:
        if re.fullmatch(pattern, feature):
            return f"{name} ({feature})"
    return feature


def risk_scale(score, tier):
    """The 0-100 scale cut into the four tiers, with a marker where this score lands."""
    starts = [start for _, _, start in TIERS.values()] + [100]
    zones = pd.DataFrame([
        {"Tier": name.replace(" RISK", "").capitalize(), "from": start + 0.3, "to": end - 0.3,
         "middle": (start + end) / 2, "color": color, "opacity": 1.0 if name == tier else 0.28,
         "Range": f"{start} to {end}"}
        for (name, (_, color, start)), end in zip(TIERS.items(), starts[1:])])
    x = alt.Scale(domain=[0, 100])
    bars = alt.Chart(zones).mark_bar(height=14, cornerRadius=4).encode(
        x=alt.X("from:Q", scale=x, axis=None), x2="to:Q", y=alt.value(30),
        color=alt.Color("color:N", scale=None), opacity=alt.Opacity("opacity:Q", scale=None),
        tooltip=["Tier", "Range"])
    names = alt.Chart(zones).mark_text(color=MUTED, fontSize=12).encode(
        x=alt.X("middle:Q", scale=x), y=alt.value(52), text="Tier")
    marker = alt.Chart(pd.DataFrame([{"score": score}])).mark_point(
        shape="triangle-down", size=130, filled=True, color=TEXT, opacity=1).encode(
        x=alt.X("score:Q", scale=x), y=alt.value(14), tooltip=[alt.Tooltip("score:Q", title="Score", format=".1f")])
    cutoffs = alt.layer(*[
        alt.Chart(pd.DataFrame({"at": [at]})).mark_text(
            color=MUTED, fontSize=12, align={0: "left", 100: "right"}.get(at, "center")).encode(
            x=alt.X("at:Q", scale=x), y=alt.value(70), text="at:Q") for at in starts])
    return (bars + names + marker + cutoffs).properties(height=80, background="transparent").configure_view(strokeWidth=0)


def reasons_chart(groups):
    rows = [{"Reason": plain_name(f["feature"]), "Points": f["shap_value"] * 100}
            for g in groups for f in g["features"]]
    data = pd.DataFrame(rows).sort_values("Points", ascending=False)
    data["Label"] = data["Points"].map("+{:.1f}".format)
    # Each name sits above its bar, so long names fit on a phone too
    base = alt.Chart(data).encode(
        y=alt.Y("Reason:N", sort=None, axis=None),
        tooltip=["Reason", alt.Tooltip("Label", title="Points added")])
    x = alt.X("Points:Q", axis=None, scale=alt.Scale(domain=[0, data["Points"].max() * 1.25]))
    names = base.mark_text(align="left", dy=-11, color=TEXT, fontSize=13).encode(x=alt.value(0), text="Reason")
    bars = base.mark_bar(color=BAR, height=14, yOffset=8, cornerRadiusEnd=4).encode(x=x)
    labels = base.mark_text(align="left", dx=6, dy=8, color=TEXT, fontSize=13, fontWeight=600).encode(x=x, text="Label")
    return (names + bars + labels).properties(
        height=46 * len(data), background="transparent").configure_view(strokeWidth=0)


OPENINGS = {
    "LOW RISK": "Nothing here looks much like fraud to the model.",
    "MODERATE RISK": "The model sees a few mild warning signs, just enough to flag this.",
    "ELEVATED RISK": "The model sees clear warning signs here.",
    "HIGH RISK": "The model sees a strong fraud pattern here.",
}


def plain_words(result):
    """A short explanation built only from what the API returned. No AI is involved."""
    tier = result["risk_tier"]["tier"]
    if tier == "LOW RISK":
        return ("Nothing stood out enough to flag it. A low score isn't proof that it's safe, so normal "
                "monitoring continues.")
    text = []
    facts = " ".join(g["narrative"] for g in result["top_shap"])
    # "C1 is 20, higher than 94% of past transactions" -> {"C1": ("20", "higher than 94%")}
    values = {code: (value, comparison) for code, value, comparison in re.findall(
        r"(\w+) is (\d[\d,]*(?:\.\d+)?), ((?:higher|lower) than \d+%|a typical value)", facts)}
    reasons = sorted((f for g in result["top_shap"] for f in g["features"]), key=lambda f: -f["shap_value"])
    if reasons:
        top = reasons[0]["feature"]
        name = plain_name(top)
        text.append(f"The biggest reason is the {name[0].lower() + name[1:]}")
        value, comparison = values.get(top, ("", "a typical value"))
        text[-1] += "." if comparison == "a typical value" else f": it is {value}, {comparison} of past transactions."
    typical = [f["feature"] for f in reasons if values.get(f["feature"], ("", ""))[1] == "a typical value"]
    if typical:
        listed = " and ".join([", ".join(typical[:-1]), typical[-1]] if typical[1:] else typical)
        text.append(f"{listed} {'are' if typical[1:] else 'is'} ordinary taken alone, but the model weighs all "
                    "the details together, so an ordinary value can still add to the score.")
    text.append("A score isn't proof of fraud, which is why a person decides.")
    return " ".join(text)


def format_brief(brief):
    """Lay the brief out in parts without changing its words. Returns (main text, small note).

    The API itself adds "Recommended action:" and "Codes such as", so those are safe places
    to split. The rest is the AI's wording: one bullet per sentence or per item in a list.
    """
    text, codes, note = brief.partition(" Codes such as ")
    text, _, action = text.partition(" Recommended action: ")
    opening, *facts = re.split(r"(?<=\.)\s+(?=[A-Z])", text)
    lines = [opening]
    if facts:
        lines.append("**What raised the score**")
        if facts[0] == "The main factors that raised the score were as follows.":
            facts.pop(0)  # the backup brief's own lead-in, which would only repeat the heading
        if len(facts) == 1:
            intro, colon, listed = facts.pop(0).partition(": ")
            lines.append(intro + colon)
            facts = listed.split("; ") if listed else facts
    bullets = []
    for fact in facts:
        intro, colon, listed = fact.partition(": ")
        # A list stays under its own intro, so nothing else looks like part of it
        bullets += [f"- {intro}:"] + [f"    - {item}" for item in listed.split("; ")] if colon else [
            f"- {item}" for item in fact.split("; ")]
    if bullets:
        lines.append("\n".join(bullets))
    if action:
        lines += ["**Recommended action**", action]
    return "\n\n".join(lines), (codes + note).strip()


def show_result(result):
    tier = result["risk_tier"]["tier"]
    icon, _, _ = TIERS[tier]
    score = result["fraud_score"] * 100

    verdict, number = st.columns([3, 2], vertical_alignment="center")
    verdict.markdown(f"## {icon} {tier.capitalize()}")
    number.metric("Fraud score", f"{score:.1f} / 100")
    st.altair_chart(risk_scale(score, tier), width="stretch")
    st.write(OPENINGS[tier])

    st.markdown("#### Why it got this score", help="Other details also move the score up or down. The data provider "
                                                   "hides what codes like C1 exactly mean.")
    if result["top_shap"]:
        st.altair_chart(reasons_chart(result["top_shap"]), width="stretch")
        only_counts = all(re.fullmatch(r"C\d+", f["feature"]) for g in result["top_shap"] for f in g["features"])
        st.caption("Points each main reason added to the score."
                   + (" These are all counts linked to this card." if only_counts else ""))
    else:
        st.write("None of the main factors raised the score.")


def show_sent(sent):
    details = len([k for k, v in sent.items() if k != "TransactionID" and v is not None])
    st.markdown("#### What the model got")
    sent_side, blank_side = st.columns(2)
    sent_side.metric("Details sent", details)
    blank_side.metric("Left blank", ACCEPTED_DETAILS - details)
    with st.expander("See everything that was sent"):
        st.write("The model reads far more than the 4 things you can change. The rest of the sample stays the same.")
        st.write("Real transactions have gaps too: in the training data, a typical one had 51 of these 92 details "
                 "blank. The model learned from those gaps, so a blank is information, not an error.")
        st.json(sent)


def write_brief(narrative):
    body, note = format_brief(narrative["investigation_brief"])
    st.markdown(body)
    if note:
        st.caption(note)
    st.caption("Written by AI, with its numbers checked by code. "
               "The recommended action follows a fixed rule."
               if narrative["narrative_source"] == "llm" else
               "Backup text from a fixed template. It's used when an AI brief isn't "
               "available or doesn't pass the fact check.")


def show_brief(result):
    narrative = result["narrative"]
    tabs = st.tabs(["Full analyst brief", "In plain words"] if narrative else ["In plain words"])
    if narrative:
        with tabs[0]:
            write_brief(narrative)
    with tabs[-1]:
        st.write(plain_words(result))
        st.caption("Put together from the score and reasons by fixed rules, not by AI.")


# Our own plain summary of each official notice. The notice itself is shown word for word below it.
PLAIN_NOTICE = {
    "HIGH RISK": "An analyst should check this alert. If they suspect money laundering, or can't rule it out, they "
                 "should pass it to the firm's money laundering officer.",
    "ELEVATED RISK": "An analyst should review this case fully before deciding. If they suspect money laundering and "
                     "can't resolve that suspicion, they should pass it to the firm's money laundering officer.",
}


def show_compliance(result):
    st.markdown("#### UK compliance")
    notice = (result["narrative"] or {}).get("compliance_notice")
    if notice:
        st.write(PLAIN_NOTICE[result["risk_tier"]["tier"]])
        st.caption("The law calls this person the nominated officer.")
        with st.expander("Read the official notice"):
            st.write(notice)
            st.caption("Fixed text, never written by AI, because legal wording has to be the same every time.")
    else:
        st.write("No escalation notice at this risk level.")
    rules = list(dict.fromkeys(group["uk_ref"] for group in result["top_shap"]))
    if rules:
        st.markdown("**UK rules linked to this alert**\n\n" + "\n".join(f"- {rule}" for rule in rules))
    if any("CDD" in rule for rule in rules):
        st.caption("CDD means customer due diligence: knowing who your customer is.")


def show_decision(result, live):
    """live is False for the saved example: it isn't in the database, so its buttons are off."""
    st.markdown("#### What would you decide?")
    st.write(f"The system suggests: **{result['risk_tier']['action'].split(' — ')[0].capitalize()}**")
    transaction_id = result["transaction_id"]
    history = st.session_state.get("history", [])
    for column, (status, (label, meaning, icon)) in zip(st.columns(3), DECISIONS.items()):
        with column:
            if st.button(label, key=status, icon=icon, width="stretch", disabled=not live or len(history) >= MAX_DECISIONS):
                try:
                    call_api("PATCH", f"/predictions/{transaction_id}",
                             json={"status": status, "analyst_id": "demo-visitor"})
                    st.session_state.history = call_api("GET", f"/predictions/{transaction_id}/history")
                    st.rerun()
                except ApiError as error:
                    st.error(str(error))
            st.caption(meaning)

    if not live:
        st.info("Press **Score it** first, then decide.", icon=":material/touch_app:")
    if history:
        st.success("Your decision was saved. You can change your mind, and every change is kept.",
                   icon=":material/check_circle:")
        st.dataframe(
            [{"Time (UTC)": h["timestamp"][:19].replace("T", " "),
              "Decision": DECISIONS[h["status"]][0], "By": h["analyst_id"]} for h in history],
            hide_index=True, width="stretch")
    if live:
        st.caption("Transaction ID. Find it in the **Audit trail** tab.")
        st.code(str(transaction_id), language=None)
    st.caption("This is a made-up transaction, so no choice is wrong. A person makes the final decision, "
               "and it's recorded.")


# ---------------------------------------------------------------- the two tabs

def try_it():
    top, bottom = st.container(), st.container()
    left, right = top.columns(2, gap="medium")
    with left.container(border=True, height="stretch", key="card_input"):
        st.markdown("#### Pick a transaction")
        samples = DATA["samples"]
        name = st.radio("Sample", list(samples), index=3, label_visibility="collapsed",
                        captions=[s["description"] for s in samples.values()])

        st.markdown("#### Change it if you like")
        txn = dict(samples[name]["transaction"])
        # The sample's name is in each key, so picking another sample loads its own values
        txn["TransactionAmt"] = st.number_input(
            "Amount (US dollars)", 1.0, 5000.0, float(txn["TransactionAmt"]), step=10.0, key=f"amount {name}")
        txn["C1"] = st.slider(
            "Card activity count", 0, 100, int(txn["C1"]), key=f"c1 {name}",
            help="A high count matters a lot for some purchases and very little for others. The dataset calls this "
                 "C1, and its provider hides exactly what is counted. Only C1 changes here, not the card's other counts.")
        st.caption("How many things, such as addresses, are linked to this card. Usually 3 or fewer.")
        email_side, device_side = st.columns(2)
        domains = ["gmail.com", "outlook.com", "hotmail.com", "yahoo.com", "icloud.com"]
        email = email_side.selectbox("Email domain", domains, domains.index(txn["P_emaildomain"]), key=f"email {name}")
        if "R_emaildomain" in txn:
            txn["R_emaildomain"] = email
        txn["P_emaildomain"] = email
        devices = ["mobile", "desktop"]
        txn["DeviceType"] = device_side.selectbox("Device", devices, devices.index(txn["DeviceType"]), key=f"device {name}")

        used = st.session_state.get("used", 0)
        clicked = st.button("Score it", type="primary", width="stretch",
                            disabled=used >= MAX_SCORES)
        st.caption(f"{MAX_SCORES - used} of {MAX_SCORES} scores left in this visit."
                   if used < MAX_SCORES else "That's all the scores for this visit. Thanks for trying it!")

        if clicked:
            txn["TransactionID"] = 10**11 + secrets.randbelow(9 * 10**11)
            try:
                with st.spinner("Scoring… the first one can take up to a minute if the service was asleep."):
                    result = call_api("POST", "/predict", json=txn)
                st.session_state.update(result=result, sent=txn, name=name, history=[], used=used + 1)
                st.rerun()
            except ApiError as error:
                st.error(str(error))

    scored = st.session_state.get("result")
    result = scored or DATA["example"]["result"]
    shown_name = st.session_state.name if scored else DATA["example"]["sample"]
    shown = st.session_state.sent if scored else samples[shown_name]["transaction"]
    outdated = {k: v for k, v in shown.items() if k != "TransactionID"} != {
        k: v for k, v in txn.items() if k != "TransactionID"}

    with right.container(border=True, height="stretch", key="card_result"):
        amount = f"{shown['TransactionAmt']:,.2f}"
        if outdated:
            st.warning(f"You've changed the transaction. This result is still for “{shown_name}” at \\${amount}. "
                       "Press **Score it** to update it.", icon=":material/update:")
        if scored:
            st.caption(f"Live result for “{shown_name}”, \\${amount}")
        else:
            st.caption(f"Saved example for “{shown_name}”, \\${amount}. Press **Score it** for a live one.")
        show_result(result)
        show_sent(shown)

    with bottom.container(border=True, key="card_brief"):
        show_brief(result)
    left, right = bottom.columns(2, gap="medium")
    with left.container(border=True, height="stretch", key="card_decision"):
        show_decision(result, live=bool(scored))
    with right.container(border=True, height="stretch", key="card_compliance"):
        show_compliance(result)


def first_page():
    st.session_state.audit_page = 0


def show_story(record):
    """One transaction from start to finish: the score, then every decision in order."""
    icon, _, _ = TIERS[record["risk_tier"]]
    clock = lambda timestamp: timestamp[:19].replace("T", " ")
    history = call_api("GET", f"/predictions/{record['transaction_id']}/history")
    story, why = st.columns(2, gap="medium")
    with story.container(border=True, height="stretch", key="card_story"):
        st.markdown(f"#### Story of {record['transaction_id']}")
        steps = [f"{icon} **Scored {record['fraud_score'] * 100:.1f} / 100**, {record['risk_tier'].lower()}  \n"
                 f"{clock(record['timestamp'])} UTC, model {record['model_version']}"]
        steps += [f"{DECISIONS[h['status']][2] if h['status'] in DECISIONS else ':material/undo:'} "
                  f"**{STATUSES[h['status']]}** by {h['analyst_id']}  \n{clock(h['timestamp'])} UTC" for h in history]
        for step in steps:
            st.markdown(step)
        st.caption("Each decision is added as a new line. Earlier ones are never overwritten."
                   if history else "No decision yet.")
        reasons = [f for f in record["top_shap"] if f["shap_value"] > 0]
        if reasons:
            st.markdown("#### Reasons saved with the score")
            st.altair_chart(reasons_chart([{"features": reasons}]), width="stretch")
    with why.container(border=True, height="stretch", key="card_saved_brief"):
        st.markdown("#### Brief saved with the score")
        if record["narrative"]:
            write_brief(record["narrative"])
        else:
            st.write("No brief was saved.")


def audit_trail():
    st.markdown("### Every score and decision is saved")
    st.write("Search for a transaction or tick one in the table to see its whole story: what was decided, when, by whom and why.")
    search_side, filter_side = st.columns(2)
    typed = search_side.text_input("Transaction ID", placeholder="All or part of the number", max_chars=20,
                                   key="audit_search", on_change=first_page)
    status = filter_side.selectbox("Decision", ["all", *STATUSES], key="audit_status", on_change=first_page,
                                   format_func=lambda value: STATUSES.get(value, "All decisions"))
    digits = re.sub(r"[^0-9]", "", typed)
    if typed and not digits:
        st.info("Transaction IDs only contain numbers.")
        return

    page = st.session_state.setdefault("audit_page", 0)
    params = {"limit": PAGE_SIZE, "offset": page * PAGE_SIZE}
    if digits:
        params["transaction_id"] = digits
    if status != "all":
        params["status"] = status
    try:
        with st.spinner("Loading the audit trail…"):
            found = call_api("GET", "/predictions", params=params)
        records, total = found["results"], found["total"]
        if not records:
            st.info("Nothing matches that search." if digits or status != "all" else
                    "Nothing is saved yet. Score a transaction in the **Try it** tab first.")
            return

        first = page * PAGE_SIZE + 1
        st.caption(f"{first} to {first + len(records) - 1} of {total:,}")
        chosen = st.dataframe(
            [{"Transaction ID": r["transaction_id"], "Score": r["fraud_score"] * 100,
              "Latest decision": STATUSES[r["status"]], "Risk level": r["risk_tier"].capitalize(),
              "Scored at (UTC)": r["timestamp"][:19].replace("T", " "), "Decided by": r["analyst_id"] or ""}
             for r in records],
            hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
            # A new search or page starts with its first row open
            selection_default={"selection": {"rows": [0]}}, key=f"audit {digits} {status} {page}",
            column_config={"Score": st.column_config.ProgressColumn(
                format="%.1f", min_value=0, max_value=100, width="small")})

        with st.container(horizontal=True):
            if st.button("Newer", icon=":material/chevron_left:", disabled=page == 0):
                st.session_state.audit_page -= 1
                st.rerun()
            if st.button("Older", icon=":material/chevron_right:", disabled=first + PAGE_SIZE > total):
                st.session_state.audit_page += 1
                st.rerun()

        if chosen.selection.rows:
            show_story(records[chosen.selection.rows[0]])
        st.caption("This is a shared demo, so you'll see other visitors' made-up transactions too.")
    except ApiError as error:
        st.error(str(error))


STEPS = [
    ("Score", "An XGBoost model, trained on about 470,000 past transactions, reads 105 "
                                  "numbers worked out from the transaction and gives a fraud score."),
    ("Explain", "SHAP works out how much each detail pushed that score up or down."),
    ("Summarise", "An AI model (gpt-oss-120b, run on Groq) writes a short summary from those facts. Code checks it, and a "
                                          "fixed template replaces it if the check finds something the facts don't support."),
    ("Decide", "A person makes the decision. The score, the reasons and the decision are "
                                        "saved, so they can be traced later."),
]
MEASURES = [
    ("Recall", "50.4%", "It catches about half of all fraud."),
    ("Precision", "57.5%", "About 6 in 10 of its warnings are really fraud."),
    ("PR-AUC", "0.541", "Random guessing would score about 0.037."),
]
# (title, the rule in simple words, where this project shows it, link)
UK_RULES = [
    ("Keep watching", "Firms must keep monitoring a customer's transactions, not only check them once.",
     "Each transaction sent is scored, and the score and its reasons are saved.",
     "[Money Laundering Regulations 2017, Regulation 28](https://www.legislation.gov.uk/uksi/2017/692/regulation/28)"),
    ("Report suspicion", "People working in regulated firms who know or suspect money laundering, or "
     "have reasonable grounds to, must report it.",
     "Elevated and High alerts carry a fixed notice about this duty.",
     "[Proceeds of Crime Act 2002, Section 330](https://www.legislation.gov.uk/ukpga/2002/29/section/330)"),
    ("A person decides", "The firm's nominated officer reviews each internal report and decides if "
     "it must go to the National Crime Agency.",
     "An analyst makes the decision, not the model, and each one is recorded.",
     "[Proceeds of Crime Act 2002, Section 331](https://www.legislation.gov.uk/ukpga/2002/29/section/331)"),
]


def how_it_works():
    st.markdown("### What happens when you press “Score it”")
    st.markdown("\n".join(f"{number}. **{title}.** {text}" for number, (title, text) in enumerate(STEPS, 1)))

    st.markdown("### Built around UK compliance")
    st.write("These three UK rules shaped what happens after a transaction is scored.")
    for column, (title, rule, here, link) in zip(st.columns(3), UK_RULES):
        with column.container(border=True, height="stretch", key=f"card_{title}"):
            st.markdown(f"#### {title}")
            st.write(rule)
            st.write(f"**In this project:** {here}")
            st.caption(link)

    st.markdown("### How good is it?")
    st.write("Measured once on 59,054 later transactions the model had never seen. About 3.7% of them were fraud.")
    for column, (name, value, meaning) in zip(st.columns(3), MEASURES):
        with column:
            st.metric(name, value)
            st.caption(meaning)

    st.markdown(f"""
### Good to know
- The transactions here are invented. The model was trained on the public [IEEE-CIS dataset](https://www.kaggle.com/c/ieee-fraud-detection), which hides what many of its columns mean.
- You can change 4 things in each sample, but the model reads the whole transaction. Real transactions have many blank details, so the model learned what a blank means too.
- Amounts are in US dollars, as in the dataset.
- More activity doesn't always mean more risk. For the most common kind of purchase in the data, only about 1 to 2% was fraud, whether the card's count was low or high. For some other kinds, fraud rose sharply with the count.
- What you score here is saved without anything that identifies you.
- This is a demo, not a tool for real decisions or legal advice.
""")


st.set_page_config(page_title="Fraud Intelligence Platform", page_icon=":material/shield:", layout="wide")
# The only custom CSS: lift the cards off the page background, use less empty space on top,
# brighter small text, and a lighter blue where blue is used for text
st.html("<style>[class*='st-key-card_']{background:#121a2c} "
        "[data-testid='stMainBlockContainer']{padding-top:4.5rem;max-width:1240px} "
        "[data-testid='stCaptionContainer']{color:#a8b5c9;font-size:.92rem;opacity:1} "
        "[data-testid='stCaptionContainer'] *{color:inherit;font-size:inherit} "
        "[role='tab'][aria-selected='true'] *, [data-testid='stSliderThumbValue']{color:#7db4ff}</style>")

with st.container(horizontal=True, vertical_alignment="center", horizontal_alignment="distribute"):
    st.title("Fraud Intelligence Platform", icon=":material/shield:", width="content")
    st.link_button("Code on GitHub", REPO_URL)
st.write("Score a made-up card transaction for fraud, see **why** it looks risky, and decide what to do next. "
         "Handling money gained from fraud can be money laundering, so UK anti-money-laundering rules can apply too.")

if not (API_URL and API_KEY):
    st.error("This site isn't set up yet: API_URL and API_KEY are missing.")
    st.stop()
wake_api()

tab_try, tab_audit, tab_how = st.tabs(
    ["Try it", "Audit trail", "How it works"],
    key="page", on_change="rerun")
with tab_try:
    try_it()
with tab_audit:
    if tab_audit.open:  # asks the database only while someone is looking at it
        audit_trail()
with tab_how:
    how_it_works()

st.divider()
st.caption("Built by Sathiya Girider")
