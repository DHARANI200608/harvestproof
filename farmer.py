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
    get_hashed_photos,
)
from duplicates import dhash, hamming, MAX_DISTANCE
from weather import check_weather

UPLOAD_DIR = "uploads"

# True = allow image upload for testing on a laptop
# False = camera only (use this for the final demo)
TEST_MODE = True

CROPS = ["Paddy", "Banana", "Sugarcane", "Cotton", "Maize", "Other"]
DAMAGE_TYPES = ["Flood", "Drought", "Pest"]
PHOTO_LABELS = [
    "North-East corner",
    "North-West corner",
    "South-East corner",
    "South-West corner",
    "Close-up of damage",
]


def run_ai(images):
    """Runs the AI on all photos. Returns best label, confidence, severity, average scores, per-photo results."""
    # imported here so the login page stays fast
    from ai_model import predict_damage
    from severity import estimate_severity

    totals = {}
    severities = []
    per_photo = []
    for img in images:
        label, conf, scores = predict_damage(img)
        per_photo.append((label, conf))
        for name, value in scores.items():
            totals[name] = totals.get(name, 0.0) + value
        severities.append(estimate_severity(img))

    count = len(images)
    average = {name: value / count for name, value in totals.items()}
    best = max(average, key=average.get)
    severity = round(sum(severities) / count, 1)
    return best, average[best], severity, average, per_photo


def find_duplicates(claim_id, hashes):
    """Compares the new fingerprints with photos from other claims."""
    others = get_hashed_photos(claim_id)
    found = []
    for i, new_hash in enumerate(hashes):
        for other in others:
            if hamming(new_hash, other["photo_hash"]) <= MAX_DISTANCE:
                found.append((PHOTO_LABELS[i], other["claim_id"], other["label"]))
                break
    return found


def show_ai_result(claimed, label, confidence, severity, average, per_photo, duplicates):
    st.subheader("AI result")

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Farmer claimed", claimed)
    col2.metric("AI detected", label.capitalize())
    col3.metric("Confidence", f"{confidence * 100:.0f}%")
    col4.metric("Non-green area", f"{severity:.0f}%")

    if claimed.lower() == label:
        st.success("The AI agrees with the claimed damage type.")
    else:
        st.warning("The AI sees something different from the claim. The officer will review it.")

    # do the 5 photos agree with each other?
    kinds = set(p[0] for p in per_photo)
    if len(kinds) > 1:
        st.warning("The 5 photos do not agree with each other. The officer will check them.")

    if duplicates:
        st.error(
            f"{len(duplicates)} of your photos match photos in earlier claims. "
            "The officer will check this."
        )

    rows = []
    for photo_name, (p_label, p_conf) in zip(PHOTO_LABELS, per_photo):
        rows.append({
            "Photo": photo_name,
            "AI says": p_label,
            "Confidence %": round(p_conf * 100),
        })
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

    st.caption("Non-green area is a rough indicator of damage extent. A better severity method comes later.")


def show_weather(weather):
    st.subheader("Weather check")
    status = weather["status"]
    if status == "Supports":
        st.success(weather["message"])
    elif status == "Contradicts":
        st.warning(weather["message"] + " The officer will review it.")
    else:
        st.info(weather["message"])
    st.caption("Weather data by Open-Meteo.com")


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

    if st.button("Submit claim"):
        # all 5 photos are required
        missing = [label for label, p in photos.items() if p is None]
        if missing:
            st.error("Please add all 5 photos. Missing: " + ", ".join(missing))
            return
        if village.strip() == "":
            st.error("Please enter the village name.")
            return

        # read all images first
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

        folder = os.path.join(UPLOAD_DIR, f"claim_{claim_id}")
        os.makedirs(folder, exist_ok=True)

        for i, label in enumerate(PHOTO_LABELS):
            path = os.path.join(folder, f"photo_{i + 1}.jpg")
            images[i].save(path, "JPEG")
            taken_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            if ai:
                photo_label, photo_conf = ai[4][i]
            else:
                photo_label, photo_conf = None, None
            add_photo(claim_id, path, label, taken_at, photo_label, photo_conf, hashes[i])

        duplicates = find_duplicates(claim_id, hashes)

        # compare the