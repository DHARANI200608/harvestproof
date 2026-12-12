import os

import pandas as pd
import streamlit as st

from claims_db import (
    init_events,
    get_all_claims,
    get_photos,
    get_events,
    add_event,
    update_status,
)
from duplicates import find_claim_duplicates
from scoring import compute_score
from officer import show_score, show_duplicates, show_weather

# the insurer sees claims verified by an officer, and claims an insurer already decided
VISIBLE = ["Officer Verified", "Insurer Accepted", "Insurer Rejected", "Insurer Needs Info"]


def decide(claim_id, insurer, status, action, note):
    update_status(claim_id, status)
    add_event(claim_id, insurer["name"], action, note)
    st.session_state.flash = f"Claim #{claim_id} is now: {status}"
    st.rerun()


def claims_list(claims):
    rows = []
    for c in claims:
        photos = get_photos(c["id"])
        dups = find_claim_duplicates(c["id"])
        result = compute_score(c, photos, len(dups), c.get("weather_status"))
        rows.append({
            "Claim ID": c["id"],
            "Farmer": c["farmer_name"],
            "Village": c["village"],
            "Crop": c["crop"],
            "Claimed": c["claimed_damage"],
            "Evidence score": result["score"] if result else None,
            "Trust level": result["level"] if result else "-",
            "Duplicates": len(dups),
            "Weather": c.get("weather_status") or "-",
            "Status": c["status"],
        })
    return pd.DataFrame(rows)


def claim_detail(claim, insurer):
    st.subheader(f"Claim #{claim['id']}")
    photos = get_photos(claim["id"])
    dups = find_claim_duplicates(claim["id"])

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Farmer", claim["farmer_name"])
    c2.metric("Village", claim["village"])
    c3.metric("Crop", claim["crop"])
    c4.metric("Area (acres)", claim["area_acres"])

    a1, a2, a3 = st.columns(3)
    a1.metric("Claimed", claim["claimed_damage"])
    a2.metric("AI detected", (claim["ai_damage"] or "-").capitalize())
    a3.metric("Current status", claim["status"])

    show_score(compute_score(claim, photos, len(dups), claim.get("weather_status")))
    show_weather(claim)
    show_duplicates(dups)

    st.markdown("#### Photos")
    if photos:
        cols = st.columns(len(photos))
        for col, p in zip(cols, photos):
            if os.path.exists(p["file_path"]):
                col.image(p["file_path"], caption=p["label"])

    st.markdown("#### Evidence trail")
    trail = [{
        "Time": claim["created_at"],
        "By": claim["farmer_name"],
        "Action": "Claim submitted",
        "Note": "",
    }]
    for e in get_events(claim["id"]):
        trail.append({
            "Time": e["created_at"],
            "By": e["actor"],
            "Action": e["action"],
            "Note": e["note"] or "",
        })
    st.dataframe(pd.DataFrame(trail), width="stretch", hide_index=True)

    st.markdown("#### Insurer decision")
    st.caption("This records a claim decision only. No payment is made in this system.")
    if claim["status"] in ("Insurer Accepted", "Insurer Rejected"):
        st.info("Final decision recorded: " + claim["status"] + ". It cannot be changed here.")
        return
    note = st.text_input("Note (optional)", key=f"inote_{claim['id']}")
    b1, b2, b3 = st.columns(3)
    if b1.button("Accept claim", key=f"iacc_{claim['id']}"):
        decide(claim["id"], insurer, "Insurer Accepted", "Accepted by insurer", note)
    if b2.button("Reject claim", key=f"irej_{claim['id']}"):
        decide(claim["id"], insurer, "Insurer Rejected", "Rejected by insurer", note)
    if b3.button("Need more info", key=f"iinfo_{claim['id']}"):
        decide(claim["id"], insurer, "Insurer Needs Info", "More information requested by insurer", note)


def show(user):
    init_events()

    if st.session_state.get("flash"):
        st.success(st.session_state.pop("flash"))

    claims = [c for c in get_all_claims() if c["status"] in VISIBLE]
    if len(claims) == 0:
        st.info("No claims are waiting for the insurer yet. Claims appear here after an officer verifies them.")
        return

    df = claims_list(claims)
    st.caption("Only claims verified by an officer are shown. Lowest evidence score first.")
    view = df.assign(_missing=df["Evidence score"].isna())
    view = view.sort_values(
        ["_missing", "Evidence score", "Claim ID"], ascending=[True, True, False]
    ).drop(columns="_missing")
    st.dataframe(view, width="stretch", hide_index=True)

    ids = [int(i) for i in view["Claim ID"]]
    chosen = st.selectbox("Open a claim", ids, format_func=lambda i: f"Claim #{i}")
    claim = next(c for c in claims if c["id"] == chosen)
    claim_detail(claim, user)