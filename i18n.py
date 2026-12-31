"""English and Tamil UI and Evidence Coach strings for HarvestProof."""

LANGUAGES = {
    "en": "English",
    "ta": "தமிழ் (Tamil)",
}

STRINGS: dict[str, dict[str, str]] = {
    # General / Navigation / Boundaries
    "app_title": {
        "en": "HarvestProof",
        "ta": "HarvestProof (அறுவடை சான்று)",
    },
    "app_subtitle": {
        "en": "AI-Powered Crop Damage Assessment & Evidence Verification",
        "ta": "செயற்கை நுண்ணறிவு பயிர் சேத மதிப்பீடு மற்றும் சான்று சரிபார்ப்பு",
    },
    "hard_boundary": {
        "en": (
            "Decision-Support Boundary: HarvestProof provides risk signals only. "
            "It does not process payments, and human officers and insurers always decide."
        ),
        "ta": (
            "முக்கிய வரம்பு: HarvestProof அபாய சமிக்ஞைகளை மட்டுமே வழங்குகிறது. "
            "பணம் செலுத்துதல் இதில் இல்லை; அதிகாரிகள் மற்றும் காப்பீட்டாளர்களே இறுதி முடிவு எடுப்பார்கள்."
        ),
    },
    "weather_credit": {
        "en": "Weather data by Open-Meteo.com",
        "ta": "வானிலை தரவு: Open-Meteo.com",
    },
    "language_label": {
        "en": "Language / மொழி",
        "ta": "மொழி / Language",
    },
    "logout": {
        "en": "Logout",
        "ta": "வெளியேறு",
    },
    # Farmer navigation & claim form
    "nav_farmer_submit": {
        "en": "Submit Claim",
        "ta": "புதிய கோரிக்கை",
    },
    "nav_farmer_claims": {
        "en": "My Claims",
        "ta": "எனது கோரிக்கைகள்",
    },
    "nav_farmer_overview": {
        "en": "Overview",
        "ta": "மேலோட்டம்",
    },
    "crop_label": {
        "en": "Crop Type",
        "ta": "பயிர் வகை",
    },
    "damage_label": {
        "en": "Claimed Damage Type",
        "ta": "சேத வகை",
    },
    "area_label": {
        "en": "Affected Area (acres)",
        "ta": "பாதிக்கப்பட்ட பரப்பளவு (ஏக்கர்)",
    },
    "village_label": {
        "en": "Village / Taluk",
        "ta": "கிராமம் / தாலுகா",
    },
    "lat_label": {
        "en": "Latitude (typed)",
        "ta": "அட்சரேகை (Latitude)",
    },
    "lon_label": {
        "en": "Longitude (typed)",
        "ta": "தீர்க்கரேகை (Longitude)",
    },
    "event_date_label": {
        "en": "Damage Event Date",
        "ta": "சேதம் ஏற்பட்ட தேதி",
    },
    "note_label": {
        "en": "Field Description / Notes",
        "ta": "வயல் விவரம் / குறிப்பு",
    },
    "submit_claim_btn": {
        "en": "Submit Claim & Run Evidence Checks",
        "ta": "கோரிக்கையை சமர்ப்பித்து சான்று சோதனை நடத்து",
    },
    "missing_photos_error": {
        "en": "Submission blocked: all 5 guided photos (NE, NW, SE, SW, Close-up) are required.",
        "ta": "சமர்ப்பிப்பு தடுக்கப்பட்டது: 5 வழிகாட்டப்பட்ட புகைப்படங்களும் (NE, NW, SE, SW, அருகில்) கட்டாயம்.",
    },
    "test_mode_banner": {
        "en": "TEST_MODE = True (Upload enabled for laptop testing; switch to False for camera-only field capture).",
        "ta": "TEST_MODE = True (மடிக்கணினி சோதனைக்காக பதிவேற்றம் இயக்கப்பட்டது; களத்தில் கேமரா மட்டுமே பயன்படுத்த False ஆக்கவும்).",
    },
    "camera_mode_banner": {
        "en": "CAMERA-ONLY MODE (TEST_MODE = False): Live camera capture required for field proof.",
        "ta": "கேமரா மட்டும் முறை (TEST_MODE = False): நேரடி கேமரா புகைப்படம் தேவை.",
    },
    # Evidence Coach (F3)
    "coach_header": {
        "en": "Evidence Coach (Pre-Save Guidance)",
        "ta": "சான்று வழிகாட்டி (சேமிப்பதற்கு முன் சரிபார்ப்பு)",
    },
    "coach_guidance_note": {
        "en": "Warnings guide photo quality and never silently block an honest claim.",
        "ta": "எச்சரிக்கைகள் புகைப்பட தரத்தை மேம்படுத்த உதவும்; நேர்மையான கோரிக்கையை அமைதியாகத் தடுக்காது.",
    },
    "coach_too_dark": {
        "en": "{slot}: Photo looks too dark (mean brightness {val:.0f}/255). Retake in better daylight.",
        "ta": "{slot}: புகைப்படம் மிகவும் இருட்டாக உள்ளது (பிரகாசம் {val:.0f}/255). நல்ல பகல் வெளிச்சத்தில் எடுக்கவும்.",
    },
    "coach_too_bright": {
        "en": "{slot}: Photo looks overexposed/too bright (mean brightness {val:.0f}/255). Avoid harsh glare.",
        "ta": "{slot}: புகைப்படம் அதிக வெளிச்சமாக உள்ளது (பிரகாசம் {val:.0f}/255). நேரடி சூரிய ஒளியைத் தவிர்க்கவும்.",
    },
    "coach_too_small": {
        "en": "{slot}: Resolution is small ({w}x{h} px). Capture at least 400x300 px for clear inspection.",
        "ta": "{slot}: புகைப்பட அளவு சிறியது ({w}x{h} px). தெளிவான ஆய்வுக்கு குறைந்தது 400x300 px தேவை.",
    },
    "coach_blurry": {
        "en": "{slot}: Photo appears blurry (edge variance {val:.1f}). Hold steady and focus on the crop.",
        "ta": "{slot}: புகைப்படம் மங்கலாக உள்ளது (விளிம்பு தெளிவு {val:.1f}). கேமராவை அசைவின்றி பிடித்து எடுக்கவும்.",
    },
    "coach_duplicate_slot": {
        "en": "Duplicate image detected across slots: {slot_a} and {slot_b} appear to be the same photo.",
        "ta": "ஒரே புகைப்படம் இரு இடங்களில் உள்ளது: {slot_a} மற்றும் {slot_b} ஒரே படமாக உள்ளன.",
    },
    "coach_missing_closeup": {
        "en": "Close-up photo is missing. Please capture a close-up of affected leaves, stems, or water level.",
        "ta": "அருகிலுள்ள (Close-up) புகைப்படம் இல்லை. பாதிக்கப்பட்ட இலை, தண்டு அல்லது நீர் மட்டத்தை அருகில் எடுக்கவும்.",
    },
    "coach_all_ok": {
        "en": "All 5 guided photos passed Evidence Coach quality checks.",
        "ta": "5 வழிகாட்டப்பட்ட புகைப்படங்களும் சான்று வழிகாட்டி தர சோதனையில் தேர்ச்சி பெற்றன.",
    },
    # Deadline & Timeline (F9, F14e)
    "deadline_on_time": {
        "en": "On time — within the 72-hour PMFBY reporting window ({hours:.1f} hrs remaining).",
        "ta": "நேரத்திற்குள் — 72 மணி நேர PMFBY அறிக்கை காலத்திற்குள் உள்ளது ({hours:.1f} மணி மீதம்).",
    },
    "deadline_urgent": {
        "en": "Urgent — under 24 hours left in the 72-hour reporting window ({hours:.1f} hrs remaining).",
        "ta": "அவசரம் — 72 மணி நேர கால அவகாசத்தில் 24 மணி நேரத்திற்கும் குறைவாக உள்ளது ({hours:.1f} மணி மீதம்).",
    },
    "deadline_late": {
        "en": "Late — past the 72-hour reporting window ({hours:.1f} hrs overdue).",
        "ta": "தாமதம் — 72 மணி நேர அறிக்கை கால அவகாசம் முடிந்துவிட்டது ({hours:.1f} மணி தாமதம்).",
    },
    "timeline_title": {
        "en": "Claim Status Timeline",
        "ta": "கோரிக்கை நிலை வரிசை",
    },
    # Storm & Baseline
    "storm_alert_title": {
        "en": "Heavy Rain Forecast Alert",
        "ta": "கனமழை முன்னெச்சரிக்கை",
    },
    "storm_alert_body": {
        "en": "Heavy rainfall ({mm:.1f} mm) is forecast near your coordinates. Consider photographing your healthy field now as baseline ('before') photos.",
        "ta": "உங்கள் பகுதியில் கனமழை ({mm:.1f} mm) கணிக்கப்பட்டுள்ளது. முன்னெச்சரிக்கையாக ஆரோக்கியமான வயலின் 'முன்' புகைப்படங்களை இப்போது எடுத்துக்கொள்ளவும்.",
    },
    "baseline_note": {
        "en": "Optional: upload up to 5 'before' photos of your healthy field. Note: capture time cannot be proven without camera-only mode.",
        "ta": "விருப்பம்: ஆரோக்கியமான வயலின் 5 'முன்' புகைப்படங்கள் வரை சேர்க்கலாம். குறிப்பு: கேமரா-மட்டும் முறை இல்லாமல் எடுத்த நேரத்தை நிரூபிக்க முடியாது.",
    },
    # Officer & Insurer
    "officer_title": {
        "en": "Officer Verification Desk",
        "ta": "அதிகாரி சரிபார்ப்புப் பிரிவு",
    },
    "insurer_title": {
        "en": "Insurer Decision Desk",
        "ta": "காப்பீட்டாளர் முடிவுப் பிரிவு",
    },
}


def t(key: str, lang: str = "en", **kwargs) -> str:
    """Return a localized string for key in 'en' or 'ta', formatted with kwargs."""
    entry = STRINGS.get(key)
    if entry is None:
        return key
    template = entry.get(lang) or entry.get("en") or key
    if kwargs:
        try:
            return template.format(**kwargs)
        except (KeyError, ValueError):
            return template
    return template
