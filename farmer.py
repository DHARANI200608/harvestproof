import os
from datetime import date, datetime

import pandas as pd
import streamlit as st
from PIL import Image

from database import (
    create_claim,
    add_photo,
    get_farmer_claims,
    save_ai_result,
    save_weather_result,
    save_report_status,
)
from duplicates import dhash
from weather import check_weather
from farmer_checks import (
    PHOTO_LABELS,
    run_ai,
    find_duplicates,
    show_ai_result,
    show_weather,
)

UPLOAD_DIR = "uploads"

# True = allow image upload for testing on a laptop
# False = camera only (use this for the final demo)
TEST_MODE = True

CROPS = ["Paddy", "Banana", "Sugarcane", "Cotton", "Maize", "Other"]
DAMAGE_TYPES = ["Flood", "Drought", "Pest"]


def reporting_window(event_date):
    """Days since the damage, and a message for the 72-hour reporting window."""
    days = (date.today() - event_date).days
    if days <= 0:
        return "green", "Damage reported today. You are well inside the 72-hour window."
    if days <= 2:
        left = 3 - days
        return "orange", f"{days} day(s) since the damage. About {left} day(s) left in the 72-hour window. Report now."
    return "red", f"{days} days since the damage. The 72-hour window has passed, so this claim may be marked late."


def new_claim_tab(user):
    st.subheader("Submit a new claim")

    col1, col2 = st.columns(2)
    with col1:
        crop = st.selectbox("Crop", CROPS)
        damage = st.selectbox("Type of damage", DAMAGE_TYPES)
        area = st.number_input("Field area (acres)", min_value=0.1, value=1.0, step=0.1)
    with col2:
        village = st.text_input("Village", value=user["village"] or "")
        # for now the farmer types the location, auto GPS comes later
        lat = st.number_input("Latitude", value=11.1085, format="%.6f")
        lon = st.number_input("Longitude", value=77.3411, format="%.6f")
        event_date = st.date_input(
            "Date the damage happened", value=date.today(), max_value=date.today()
        )

    colour, message = reporting_window(event_date)
    if colour == "green":
        st.success(message)
    elif colour == "orange":
        st.warning(message)
    else:
        st.error(message)

    description = st.text_area("What happened? (short note)")

    if TEST_MODE:
        st.markdown("### Upload 5 photos (test mode)")
        st.caption("Test mode is ON. The final version will allow camera only.")
    else:
        st.markdown("### Take 5 photos with the camera")

    photos = {}
    for i, label in enumerate(PHOTO_LABELS):
        if TEST_MODE:
            photos[label] = st.file_uploader(
                label, type=["jpg", "jpeg", "png", "webp"], key=f"up_{i}"
            )
        else:
            photos[label] = st.camera_input(label, key=f"cam_{i}")

    if not st.button("Submit claim"):
        return

    # all 5 photos are required
    missing = [label for label, p in photos.items() if p is None]
    if missing:
        st.error("Please add all 5 photos. Missing: " + ", ".join(missing))
        return
    if village.strip() == "":
        st.error("Please enter the village name.")
        return

    images = [Image.open(photos[label]).convert("RGB") for label in PHOTO_LABELS]
    hashes = [dhash(img) for img in images]

    # run the AI first, so each photo gets its own result
    ai = None
    ai_error = None
    try:
        with st.spinner("Running AI check (the first time can take a minute)..."):
            ai = run_ai(images)
    except Exception as e:
        ai_error = str(e)

    claim_id = create_claim(
        user["id"], crop, damage, area, lat, lon, village.strip(), description,
        event_date.isoformat(),
    )

    days_late = (date.today() - event_date).days
    save_report_status(claim_id, "On time" if days_late <= 2 else "Late")

    folder = os.path.join(UPLOAD_DIR, f"claim_{claim_id}")
    os.makedirs(folder, exist_ok=True)

    for i, label in enumerate(PHOTO_LABELS):
        path = os.path.join(folder, f"photo_{i + 1}.jpg")
        images[i].save(path, "JPEG")
        taken_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        photo_label, photo_conf = ai[4][i] if ai else (None, None)
        add_photo(claim_id, path, label, taken_at, photo_label, photo_conf, hashes[i])

    duplicates = find_duplicates(claim_id, hashes)

    # compare the claim with real rainfall at the field location
    with st.spinner("Checking the weather..."):
        weather = check_weather(damage, lat, lon, event_date)
    save_weather_result(claim_id, weather["status"], weather["message"])

    st.success(f"Claim #{claim_id} submitted successfully.")

    if ai:
        best, confidence, severity, average, per_photo = ai
        save_ai_result(claim_id, best, confidence, severity)
        show_ai_result(damage, best, confidence, severity, average, per_photo, duplicates)
    else:
        st.error(f"AI check failed: {ai_error}")

    show_weather(weather)


def my_claims_tab(user):
    st.subheader("My claims")
    rows = get_farmer_claims(user["id"])

    if len(rows) == 0:
        st.info("You have not submitted any claims yet.")
        return

    df = pd.DataFrame([dict(r) for r in rows])
    df["ai_confidence"] = pd.to_numeric(df["ai_confidence"], errors="coerce") * 100
    df["ai_confidence"] = df["ai_confidence"].round(0)
    df["event_date"] = df["event_date"].fillna("-")
    df["weather_status"] = df["weather_status"].fillna("-")
    df = df[[
        "id", "crop", "claimed_damage", "ai_damage", "ai_confidence",
        "severity", "event_date", "weather_status", "village", "area_acres",
        "status", "created_at",
    ]]
    df.columns = [
        "Claim ID", "Crop", "Claimed", "AI detected", "AI confidence %",
        "Non-green %", "Damage date", "Weather", "Village", "Acres",
        "Status", "Submitted on",
    ]
    st.dataframe(df, width="stretch", hide_index=True)


def show(user):
    st.title("Farmer Dashboard")
    tab1, tab2 = st.tabs(["New Claim", "My Claims"])
    with tab1:
        new_claim_tab(user)
    with tab2:
        my_claims_tab(user)