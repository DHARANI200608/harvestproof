"""HarvestProof entry point: farming-style UI, English/Tamil toggle, auth, and 5-role routing."""

import html
import streamlit as st

from admin_page import render_admin_portal
from database import authenticate_user, init_db, register_farmer
from farmer import (
    render_farmer_bank_view,
    render_farmer_claims_view,
    render_recovery_advisor_view,
    render_storm_baseline_view,
    render_submit_claim_view,
)
from i18n import LANGUAGES, t
from insurer import render_insurer_portal
from officer import render_officer_portal
from senior_approver import render_senior_approver_portal
from ui_theme import (
    inject_theme,
    render_brand_logo,
    render_card,
    render_hero,
    render_notification_panel,
)

st.set_page_config(
    page_title="HarvestProof | Crop Damage Evidence Verification",
    page_icon="🌾",
    layout="wide",
    initial_sidebar_state="expanded",
)


def render_auth_page(lang: str) -> None:
    """Display the farming-style login and farmer-only self-registration page."""
    top_left, top_right = st.columns([4, 1])
    with top_left:
        render_brand_logo(t("app_title", lang), t("app_subtitle", lang))
    with top_right:
        lang = st.selectbox(
            t("language_label", lang),
            options=list(LANGUAGES.keys()),
            format_func=lambda code: LANGUAGES[code],
            key="lang_auth",
        )
        st.session_state["lang"] = lang

    render_hero(
        tag="Tamil Nadu Crop Relief & PMFBY Evidence Support",
        title="Verify Field Damage With Transparent, Tamper-Evident Proof",
        subtitle=(
            "Guided 5-photo capture, CLIP AI checks, healthy green share indicator, dhash duplicate detection, "
            "Open-Meteo weather cross-checks, live stage timelines, and simulated payout tracking."
        ),
        variant="farmer",
    )

    left_col, right_col = st.columns([1.2, 0.95], gap="large")

    with left_col:
        login_tab, register_tab = st.tabs(["🔑 Sign In / உள்நுழைக", "🌱 Farmer Registration / பதிவு"])

        with login_tab:
            with st.form("login_form"):
                st.subheader("Account Login")
                st.caption("Sign in with your registered phone number and password.")
                phone = st.text_input("Phone Number / தொலைபேசி எண்", placeholder="e.g., 9000000001")
                password = st.text_input("Password / கடவுச்சொல்", type="password", placeholder="Enter your password")
                submitted = st.form_submit_button("Sign In to HarvestProof", use_container_width=True)

            if submitted:
                user = authenticate_user(phone=phone, password=password)
                if user is None:
                    st.error("Invalid phone number or password (or account deactivated).")
                else:
                    st.session_state["user"] = user
                    st.rerun()

        with register_tab:
            st.caption(
                "Self-registration creates a **Farmer** account only. "
                "Officer, Insurer, Senior Approver, and Admin accounts are managed by administrators."
            )
            with st.form("register_form"):
                st.subheader("Create Farmer Account")
                name = st.text_input("Full Name / முழு பெயர்", placeholder="e.g., Senthil Kumar")
                phone = st.text_input("Phone Number / தொலைபேசி எண்", placeholder="10-digit mobile number")
                village = st.text_input("Village / Taluk / கிராமம்", placeholder="e.g., Orathanadu")
                password = st.text_input("Password (min 6 chars)", type="password")
                confirm_password = st.text_input("Confirm Password", type="password")
                reg_submitted = st.form_submit_button("Register Farmer", use_container_width=True)

            if reg_submitted:
                if password != confirm_password:
                    st.error("Passwords do not match.")
                else:
                    ok, message = register_farmer(name=name, phone=phone, password=password, village=village)
                    st.success(f"{message} You can now sign in.") if ok else st.error(message)

    with right_col:
        st.markdown(
            render_card(
                title="Decision-Support & Simulated Payouts",
                body=(
                    "HarvestProof gives tamper-evident evidence signals. Human officers and insurers decide every claim. "
                    "Payout tracking is SIMULATED — no real bank or DBT transfers happen."
                ),
                badge="Honest",
                icon="🛡️",
                tone="gold",
            )
            + "<div style='height:0.75rem'></div>"
            + render_card(
                title="Five Role-Isolated Portals",
                body="Farmer, Agriculture Officer, Insurer, Senior Approver, and System Admin — each with dedicated tools and audit logs.",
                badge="5 Roles",
                icon="👥",
                tone="soft",
            )
            + "<div style='height:0.75rem'></div>"
            + render_card(
                title="Tamper-Evident PDF + QR",
                body=f"{t('weather_credit', lang)}. Every claim seals SHA-256 photo & data hashes with a downloadable PDF and QR code.",
                badge="SHA-256",
                icon="🔐",
            ),
            unsafe_allow_html=True,
        )


def render_farmer_overview(user: dict, lang: str) -> None:
    """Render simple farming-style Farmer landing overview cards."""
    grid = (
        '<div class="hp-grid-3">'
        + render_card(
            title="1. Submit Claim",
            body="5 clear field photos (NE, NW, SE, SW, Close-up) with simple Evidence Coach guidance.",
            badge="Step 1",
            icon="📷",
            tone="soft",
        )
        + render_card(
            title="2. Live Status",
            body="See every review step in a clear timeline. Re-upload extra photos if the officer asks.",
            badge="Step 2",
            icon="📅",
        )
        + render_card(
            title="3. Payout Tracker (Simulated)",
            body="Save only the last 4 digits of your bank account and confirm when simulated payout shows Paid.",
            badge="Step 3",
            icon="💰",
            tone="gold",
        )
        + "</div>"
    )
    st.markdown(grid, unsafe_allow_html=True)
    st.info(
        f"Welcome, **{user['name']}** ({user['village']}). "
        "Use the left menu to submit a claim, check status, save a Storm-Ready Baseline, or view TNAU advisories."
    )


def route_dashboard(user: dict, lang: str) -> None:
    """Render role-specific sidebar navigation and route strictly to the user's portal."""
    role = user["role"]
    nav_options_by_role = {
        "farmer": [
            "Overview",
            "Submit Claim",
            "My Claims",
            "Storm-Ready Baseline",
            "Bank Details (Sim)",
            "Recovery Advisor",
        ],
        "officer": ["Verification Queue", "Field Map & Clusters", "Analytics", "50-Claim Evaluation"],
        "insurer": ["Verified Claims", "Simulated Payouts", "Decision Ledger", "Hash Verification"],
        "senior_approver": ["Escalations", "Appeals", "Pending Monitor"],
        "admin": ["Users & Roles", "System Config", "Audit Log", "TNAU Advisories", "50-Claim Evaluation"],
    }

    if role not in nav_options_by_role:
        st.error(f"Unknown user role: {role}")
        return

    with st.sidebar:
        render_brand_logo(t("app_title", lang), t("app_subtitle", lang))
        lang_choice = st.selectbox(
            t("language_label", lang),
            options=list(LANGUAGES.keys()),
            index=0 if lang == "en" else 1,
            format_func=lambda code: LANGUAGES[code],
            key="lang_sidebar",
        )
        st.session_state["lang"] = lang_choice
        lang = lang_choice

        role_display = role.replace("_", " ").title()
        st.markdown(
            f"""
            <div class="hp-sidebar-profile">
                <div class="hp-sidebar-name">{html.escape(user['name'])}</div>
                <div class="hp-sidebar-meta">{html.escape(user['village'])}</div>
                <span class="hp-pill">{html.escape(role_display)}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        selected_section = st.radio("Navigation / Menu", options=nav_options_by_role[role], key=f"nav_{role}")
        st.divider()
        render_notification_panel(int(user["id"]))
        st.divider()
        st.caption(t("weather_credit", lang))
        if st.button(f"🚪 {t('logout', lang)}", use_container_width=True):
            st.session_state["user"] = None
            st.rerun()

    render_hero(
        tag=f"{role.replace('_', ' ').title()} Portal • {user['village']}",
        title=user["name"],
        subtitle=t("hard_boundary", lang),
        variant=role,
    )

    if role == "farmer":
        if selected_section == "Overview":
            render_farmer_overview(user, lang)
        elif selected_section == "Submit Claim":
            render_submit_claim_view(user, lang=lang)
        elif selected_section == "My Claims":
            render_farmer_claims_view(user, lang=lang)
        elif selected_section == "Storm-Ready Baseline":
            render_storm_baseline_view(user, lang=lang)
        elif selected_section == "Bank Details (Sim)":
            render_farmer_bank_view(user)
        else:
            render_recovery_advisor_view()
    elif role == "officer":
        render_officer_portal(user, selected_section, lang=lang)
    elif role == "insurer":
        render_insurer_portal(user, selected_section, lang=lang)
    elif role == "senior_approver":
        render_senior_approver_portal(user, selected_section, lang=lang)
    elif role == "admin":
        render_admin_portal(user, selected_section, lang=lang)


def ensure_bootstrap_data() -> None:
    """On first start with an empty DB, idempotently seed the 5 demo users and TNAU entries."""
    init_db()
    with __import__("database").get_connection() as conn:
        user_count = int(conn.execute("SELECT COUNT(*) FROM users;").fetchone()[0])
        tnau_count = int(conn.execute("SELECT COUNT(*) FROM tnau_advisories;").fetchone()[0])
    if user_count == 0:
        from seed_users import seed_default_users

        seed_default_users()
    if tnau_count == 0:
        try:
            from seed_tnau_entries import main as seed_tnau_main
            from seed_tnau_tiruvarur import main as seed_tnau_tvr_main

            seed_tnau_main()
            seed_tnau_tvr_main()
        except Exception:
            pass


def main() -> None:
    """Initialize database, apply farming-style theme, and route to auth or role dashboard."""
    ensure_bootstrap_data()
    user = st.session_state.get("user")
    compact = bool(user and user.get("role") != "farmer")
    inject_theme(compact=compact)

    if "user" not in st.session_state:
        st.session_state["user"] = None
    if "lang" not in st.session_state:
        st.session_state["lang"] = "en"

    if st.session_state["user"] is None:
        render_auth_page(st.session_state["lang"])
    else:
        route_dashboard(st.session_state["user"], st.session_state["lang"])


if __name__ == "__main__":
    main()
