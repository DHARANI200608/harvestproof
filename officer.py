import os
from collections import Counter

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

FLAG_ORDER = {
    "Mismatch": 0,
    "Photos disagree": 1,
    "Low confidence": 2,
    "Pending AI": 3,
    "Consistent": 4,
}


def photos_agree(photos):
    """True if all photos got the same AI label, False if not, None if no per-photo results."""
    labels = [p["ai_label"] for p in photos if p.get("ai_label")]
    if len(labels) == 0:
        return None
    return len(set(labels)) == 1


def ai_flag(claim, photos):
    """Simple checks: does the AI agree with the claim, and do the photos agree with each other?"""
    if not claim.get("ai_damage"):
        return "Pending AI"
    if claim["claimed_damage"].lower() != claim["ai_damage"]:
        return "Mismatch"
    if photos_agree(photos) is False:
        return "Photos disagree"
    confidence = claim.get("ai_confidence") or 0
    if confidence < 0.5:
        return "Low confidence"
    return "Consistent"


def claims_table(claims):
    rows = []
    for c in claims:
        photos = get_photos(c["id"])
        agree = photos_agree(photos)
        dups = find_claim_duplicates(c["id"])
        conf = c.get("ai_confidence")
        result = compute_score(c, photos, len(dups), c.get("weather_status"))
        rows.append({
            "Claim ID": c["id"],
            "Farmer": c["farmer_name"],
            "Village": c["village"],
            "Claimed": c["claimed_damage"],
            "AI detected": c["ai_damage"] or "-",
            "AI confidence %": round(conf * 100) if conf else None,
            "Photos agree": "-" if agree is None else ("Yes" if agree else "No"),
            "Duplicate photos": len(dups),
            "Weather": c.get("weather_status") or "-",
            "Reported": c.get("report_status") or "Not recorded",
            "Evidence score": result["score"] if result else None,
            "Trust level": result["level"] if result else "-",
            "AI check": ai_flag(c, photos),
            "Status": c["status"],
            "Submitted on": c["created_at"],
        })
    return pd.DataFrame(rows)


def decide(claim_id, officer, status, action, note):
    update_status(claim_id, status)
    add_event(claim_id, officer["name"], action, note)
    st.session_state.flash = f"Claim #{claim_id} is now: {status}"
    st.rerun()


def show_score(result):
    st.markdown("#### Evidence Confidence Score")
    if result is None:
        st.info("No score yet. This claim has no per-photo AI results.")
        return

    s1, s2 = st.columns(2)
    s1.metric("Score (0 to 100)", result["score"])
    s2.metric("Trust level", result["level"])
    st.progress(result["score"] / 100)

    rows = []
    for name, got, maximum in result["parts"]:
        rows.append({
            "Check": name,
            "Points": got,
            "Out of": "-" if maximum is None else str(maximum),
        })
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    st.caption("Score version 3 uses the AI checks, a duplicate photo penalty and a weather mismatch penalty. Nearby-claim checks will be added.")


def show_duplicates(dups):
    st.markdown("#### Duplicate photo check")
    if not dups:
        st.success("No photo in this claim matches a photo from another claim.")
        return

    st.error(f"{len(dups)} photo(s) in this claim match photos from other claims.")
    rows = []
    for d in dups:
        rows.append({
            "Photo in this claim": d["photo"],
            "Matches claim": d["other_claim"],
            "Matching photo": d["other_photo"],
            "Other farmer": d["other_farmer"],
            "Difference (0 = identical)": d["distance"],
        })
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    st.caption("A match can also be an honest resubmission by the same farmer. The officer decides.")


def show_weather(claim):
    st.markdown("#### Weather check")
    status = claim.get("weather_status")
    note = claim.get("weather_note")
    if not status:
        st.info("No weather check was saved for this claim.")
        return
    if status == "Supports":
        st.success(note or status)
    elif status == "Contradicts":
        st.warning((note or "") + " Check this claim carefully.")
    else:
        st.info(note or status)
    st.caption("Event date: " + (claim.get("event_date") or "-") + ". Weather data by Open-Meteo.com")
    st.caption("Reported: " + (claim.get("report_status") or "Not recorded") + " (72-hour window, counted by day)")


def claim_detail(claim, officer):
    st.subheader(f"Claim #{claim['id']} details")
    photos = get_photos(claim["id"])
    dups = find_claim_duplicates(claim["id"])

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Farmer", claim["farmer_name"])
    col2.metric("Village", claim["village"])
    col3.metric("Crop", claim["crop"])
    col4.metric("Area (acres)", claim["area_acres"])
    st.markdown("**Farmer's note:** " + (claim["description"] or "-"))

    show_score(compute_score(claim, photos, len(dups), claim.get("weather_status")))
    show_weather(claim)
    show_duplicates(dups)

    st.markdown("#### AI check")
    conf = claim.get("ai_confidence")
    severity = claim.get("severity")
    a1, a2, a3, a4 = st.columns(4)
    a1.metric("Claimed", claim["claimed_damage"])
    a2.metric("AI detected", (claim["ai_damage"] or "-").capitalize())
    a3.metric("Confidence", f"{conf * 100:.0f}%" if conf else "-")
    a4.metric("Non-green area", f"{severity:.0f}%" if severity is not None else "-")

    flag = ai_flag(claim, photos)
    if flag == "Mismatch":
        st.warning("The AI detected a different damage type from the claim. Check the photos carefully.")
    elif flag == "Photos disagree":
        st.warning("The photos in this claim do not agree with each other. Check them carefully.")
    elif flag == "Low confidence":
        st.info("The AI agrees with the claim, but with low confidence.")
    elif flag == "Pending AI":
        st.info("The AI check has not run for this claim.")
    else:
        st.success("The AI agrees with the claim and the photos agree with each other.")

    st.markdown("#### Photos and AI result per photo")
    if photos_agree(photos) is False:
        counts = Counter(p["ai_label"] for p in photos if p.get("ai_label"))
        summary = ", ".join(f"{name}: {n}" for name, n in counts.most_common())
        st.caption("AI result across photos: " + summary)

    if photos:
        cols = st.columns(len(photos))
        for col, p in zip(cols, photos):
            if os.path.exists(p["file_path"]):
                if p.get("ai_label"):
                    pct = round((p.get("ai_confidence") or 0) * 100)
                    caption = f"{p['label']}  \nAI: {p['ai_label']} ({pct}%)"
                else:
                    caption = f"{p['label']}  \nAI: not checked"
                col.image(p["file_path"], caption=caption)
            else:
                col.write("Photo file missing")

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

    st.markdown("#### Officer decision")
    note = st.text_input("Note (optional)", key=f"note_{claim['id']}")
    b1, b2, b3 = st.columns(3)
    if b1.button("Approve (verified)", key=f"approve_{claim['id']}"):
        decide(claim["id"], officer, "Officer Verified", "Verified by officer", note)
    if b2.button("Reject", key=f"reject_{claim['id']}"):
        decide(claim["id"], officer, "Rejected", "Rejected by officer", note)
    if b3.button("Request more photos", key=f"more_{claim['id']}"):
        decide(claim["id"], officer, "More Info Needed", "More photos requested", note)


def claims_tab(claims, officer):
    df = claims_table(claims)

    f1, f2, f3 = st.columns(3)
    village_pick = f1.multiselect("Village", sorted(df["Village"].dropna().unique()))
    status_pick = f2.multiselect("Status", sorted(df["Status"].unique()))
    level_pick = f3.multiselect("Trust level", sorted(df["Trust level"].unique()))

    view = df
    if village_pick:
        view = view[view["Village"].isin(village_pick)]
    if status_pick:
        view = view[view["Status"].isin(status_pick)]
    if level_pick:
        view = view[view["Trust level"].isin(level_pick)]

    # claims with duplicate photos first, then lowest evidence score, claims without a score last
    view = view.assign(
        _has_dup=view["Duplicate photos"] > 0,
        _missing=view["Evidence score"].isna(),
    )
    view = view.sort_values(
        ["_has_dup", "_missing", "Evidence score", "Claim ID"],
        ascending=[False, True, True, False],
    )
    view = view.drop(columns=["_has_dup", "_missing"])

    st.caption("Claims with duplicate photos come first, then the lowest evidence score.")
    st.dataframe(view, width="stretch", hide_index=True)

    ids = [int(i) for i in view["Claim ID"]]
    if len(ids) == 0:
        st.info("No claims match the filters.")
        return

    chosen = st.selectbox("Open a claim", ids, format_func=lambda i: f"Claim #{i}")
    claim = next(c for c in claims if c["id"] == chosen)
    claim_detail(claim, officer)


def map_tab(claims):
    points = pd.DataFrame(claims)[["latitude", "longitude"]].dropna()
    st.map(points)
    st.caption("Each dot is one claim. Test claims share one default location for now.")


def analytics_tab(claims):
    df = claims_table(claims)
    c1, c2 = st.columns(2)
    c1.markdown("**Claims by AI-detected type**")
    c1.bar_chart(df["AI detected"].value_counts())
    c2.markdown("**Claims by trust level**")
    c2.bar_chart(df["Trust level"].value_counts())
    st.markdown("**Claims by status**")
    st.bar_chart(df["Status"].value_counts())
    st.markdown("**Claims by village**")
    st.bar_chart(df["Village"].value_counts())


def show(user):
    init_events()
    st.title("Officer Dashboard")

    if st.session_state.get("flash"):
        st.success(st.session_state.pop("flash"))

    claims = get_all_claims()
    if len(claims) == 0:
        st.info("No claims yet.")
        return

    tab1, tab2, tab3 = st.tabs(["Claims", "Map", "Analytics"])
    with tab1:
        claims_tab(claims, user)
    with tab2:
        map_tab(claims)
    with tab3:
        analytics_tab(claims)