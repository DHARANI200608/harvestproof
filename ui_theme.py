"""Farming-style AgriTech UI theme and reusable components for HarvestProof."""

import html
from typing import Optional

import streamlit as st

from database import get_user_notifications, mark_notifications_read
from deadline import format_ist

# Palette: Deep leaf green, light paddy green, wheat gold, soil brown, cream background
PALETTE = {
    "leaf_deep": "#1B4332",
    "leaf_mid": "#2D6A4F",
    "paddy_light": "#E6F2E1",
    "paddy_border": "#C1D9B8",
    "wheat_gold": "#C89B3C",
    "wheat_soft": "#FBF3DE",
    "soil_brown": "#5C4033",
    "soil_dark": "#2B2118",
    "cream_bg": "#FAF6EE",
    "card_bg": "#FFFFFF",
    "muted_text": "#5E5146",
    "danger_bg": "#FDECEC",
    "danger_fg": "#9B2226",
    "warn_bg": "#FFF4DB",
    "warn_fg": "#8A5A00",
    "info_bg": "#E7F1F8",
    "info_fg": "#1D4E73",
    "success_bg": "#E2F2E6",
    "success_fg": "#1B5E20",
}

BRAND_SVG = """
<svg width="40" height="40" viewBox="0 0 40 40" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <rect width="40" height="40" rx="11" fill="#1B4332"/>
  <path d="M20 7L30 11.5V19.8C30 26.2 25.7 31.6 20 33.2C14.3 31.6 10 26.2 10 19.8V11.5L20 7Z"
        fill="#2D6A4F" stroke="#E0C068" stroke-width="1.6"/>
  <path d="M20 13.5C16.2 15.5 14.8 19.2 16.8 23.4C19.5 22.6 22.1 20.5 23.2 17.6C23.8 16.1 23.2 14.5 20 13.5Z"
        fill="#E6F2E1"/>
  <path d="M20 16.5V26" stroke="#1B4332" stroke-width="1.6" stroke-linecap="round"/>
</svg>
""".strip()

SIMULATED_PAYOUT_NOTICE = (
    "Simulated - a real deployment would connect to a bank / DBT API. "
    "No real money moves and no full bank account numbers are stored."
)

# Color mapping per workflow/payout stage: (bg, fg, border, icon)
STATUS_STYLES: dict[str, tuple[str, str, str, str]] = {
    "submitted": ("#E7F1F8", "#1D4E73", "#B8D4E8", "📥"),
    "ai checked": ("#E6F2E1", "#1B4332", "#B8D5AD", "🤖"),
    "officer review": ("#FFF4DB", "#8A5A00", "#E8CC80", "🔍"),
    "more photos requested": ("#FDEFE0", "#9C4A00", "#F0C596", "📸"),
    "needs more evidence": ("#FDEFE0", "#9C4A00", "#F0C596", "📸"),
    "farmer re-uploads evidence": ("#E7F1F8", "#1D4E73", "#B8D4E8", "🔄"),
    "officer verified": ("#DFF0E3", "#1B5E20", "#A9D5B2", "✅"),
    "forwarded to insurer": ("#DFF0E3", "#1B5E20", "#A9D5B2", "📤"),
    "insurer review": ("#FFF4DB", "#8A5A00", "#E8CC80", "🏦"),
    "insurer need more info": ("#FDEFE0", "#9C4A00", "#F0C596", "❓"),
    "escalated to senior": ("#F4E8F8", "#5B2182", "#D7B6E6", "⚖️"),
    "returned for review": ("#FFF4DB", "#8A5A00", "#E8CC80", "↩️"),
    "insurer accepted": ("#D4EDDA", "#14532D", "#8CC89A", "✔️"),
    "approved": ("#D4EDDA", "#14532D", "#8CC89A", "✔️"),
    "amount entered": ("#FBF3DE", "#6F4E00", "#DFC26E", "💰"),
    "payment initiated": ("#E7F1F8", "#1D4E73", "#B8D4E8", "⏳"),
    "paid": ("#D4EDDA", "#14532D", "#8CC89A", "💵"),
    "payment failed": ("#FDECEC", "#9B2226", "#EBB3B5", "⚠️"),
    "farmer confirms receipt": ("#D4EDDA", "#14532D", "#8CC89A", "🤝"),
    "closed": ("#E4E0D8", "#3E3228", "#C8C0B2", "🔒"),
    "officer rejected": ("#FDECEC", "#9B2226", "#EBB3B5", "✖️"),
    "insurer rejected": ("#FDECEC", "#9B2226", "#EBB3B5", "✖️"),
    "rejected": ("#FDECEC", "#9B2226", "#EBB3B5", "✖️"),
    "appeal requested": ("#F4E8F8", "#5B2182", "#D7B6E6", "📣"),
    "appeal review": ("#F4E8F8", "#5B2182", "#D7B6E6", "⚖️"),
    "appeal upheld": ("#FDECEC", "#9B2226", "#EBB3B5", "🔒"),
    "appeal reconsidered": ("#DFF0E3", "#1B5E20", "#A9D5B2", "♻️"),
}


def inject_theme(compact: bool = False) -> None:
    """Apply HarvestProof farming-style CSS theme to Streamlit."""
    btn_pad = "0.45rem 0.85rem" if compact else "0.7rem 1.15rem"
    btn_font = "0.9rem" if compact else "1rem"
    st.markdown(
        f"""
        <style>
        :root {{
            --hp-leaf-deep: {PALETTE['leaf_deep']};
            --hp-leaf-mid: {PALETTE['leaf_mid']};
            --hp-paddy: {PALETTE['paddy_light']};
            --hp-paddy-border: {PALETTE['paddy_border']};
            --hp-gold: {PALETTE['wheat_gold']};
            --hp-gold-soft: {PALETTE['wheat_soft']};
            --hp-soil: {PALETTE['soil_brown']};
            --hp-text: {PALETTE['soil_dark']};
            --hp-muted: {PALETTE['muted_text']};
            --hp-cream: {PALETTE['cream_bg']};
            --hp-card: {PALETTE['card_bg']};
        }}

        html, body, [class*="css"] {{
            font-family: "Segoe UI", "Noto Sans Tamil", "Inter", system-ui, -apple-system, sans-serif;
            color: var(--hp-text);
        }}

        .stApp {{
            background-color: var(--hp-cream);
        }}

        .block-container {{
            padding-top: 1.35rem;
            padding-bottom: 2.5rem;
            max-width: 1260px;
        }}

        section[data-testid="stSidebar"] {{
            background-color: #F2EEE4;
            border-right: 1px solid #DDD4C2;
        }}

        .hp-brand-row {{
            display: flex;
            align-items: center;
            gap: 0.8rem;
            margin-bottom: 0.65rem;
        }}

        .hp-brand-title {{
            font-size: 1.4rem;
            font-weight: 800;
            color: var(--hp-leaf-deep);
            letter-spacing: -0.02em;
            line-height: 1.15;
            margin: 0;
        }}

        .hp-brand-sub {{
            font-size: 0.82rem;
            color: var(--hp-soil);
            margin: 0.12rem 0 0 0;
        }}

        .hp-hero {{
            background: linear-gradient(135deg, #1B4332 0%, #2D6A4F 68%, #4F7F48 100%);
            color: #FFFFFF;
            border-radius: 16px;
            padding: 1.3rem 1.6rem;
            margin-bottom: 1.1rem;
            border-bottom: 4px solid var(--hp-gold);
            box-shadow: 0 8px 22px rgba(27, 67, 50, 0.16);
        }}

        .hp-hero-officer {{
            background: linear-gradient(135deg, #1B4332 0%, #2B5940 70%, #5C4033 130%);
        }}

        .hp-hero-insurer {{
            background: linear-gradient(135deg, #1C3A32 0%, #2E5E4E 70%, #8C6D2E 135%);
        }}

        .hp-hero-senior {{
            background: linear-gradient(135deg, #3D291C 0%, #5C4033 60%, #2D6A4F 130%);
        }}

        .hp-hero-admin {{
            background: linear-gradient(135deg, #2B2118 0%, #4A382B 60%, #1B4332 130%);
        }}

        .hp-hero-tag {{
            display: inline-block;
            background: rgba(251, 243, 222, 0.18);
            color: #FBE9B7;
            border: 1px solid rgba(224, 192, 104, 0.55);
            border-radius: 999px;
            padding: 0.18rem 0.72rem;
            font-size: 0.74rem;
            font-weight: 700;
            letter-spacing: 0.04em;
            text-transform: uppercase;
            margin-bottom: 0.45rem;
        }}

        .hp-hero h1, .hp-hero h2 {{
            color: #FFFFFF;
            margin: 0 0 0.28rem 0;
            font-weight: 750;
            letter-spacing: -0.015em;
        }}

        .hp-hero p {{
            color: #F0F6EC;
            margin: 0;
            font-size: 0.93rem;
            line-height: 1.48;
        }}

        .hp-grid-3 {{
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 0.95rem;
            margin-bottom: 1rem;
        }}

        .hp-grid-4 {{
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 0.85rem;
            margin-bottom: 1rem;
        }}

        .hp-card {{
            background: var(--hp-card);
            border: 1px solid #DFD7C8;
            border-radius: 14px;
            padding: 1.05rem 1.2rem;
            box-shadow: 0 3px 12px rgba(92, 64, 51, 0.06);
        }}

        .hp-card-soft {{
            background: var(--hp-paddy);
            border: 1px solid var(--hp-paddy-border);
        }}

        .hp-card-gold {{
            background: var(--hp-gold-soft);
            border: 1px solid #E5CC86;
        }}

        .hp-card-header {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 0.5rem;
            margin-bottom: 0.42rem;
            flex-wrap: wrap;
        }}

        .hp-card-title {{
            font-size: 1rem;
            font-weight: 700;
            color: var(--hp-leaf-deep);
            margin: 0;
        }}

        .hp-card-body {{
            font-size: 0.9rem;
            color: var(--hp-muted);
            line-height: 1.5;
            margin: 0;
        }}

        .hp-metric-card {{
            background: #FFFFFF;
            border: 1px solid #DFD7C8;
            border-top: 4px solid var(--hp-leaf-mid);
            border-radius: 12px;
            padding: 0.85rem 1rem;
            box-shadow: 0 2px 8px rgba(43, 33, 24, 0.05);
        }}

        .hp-metric-gold {{ border-top-color: var(--hp-gold); }}
        .hp-metric-soil {{ border-top-color: var(--hp-soil); }}
        .hp-metric-danger {{ border-top-color: #B42318; }}

        .hp-metric-label {{
            font-size: 0.78rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.03em;
            color: var(--hp-muted);
            margin-bottom: 0.25rem;
        }}

        .hp-metric-val {{
            font-size: 1.45rem;
            font-weight: 800;
            color: var(--hp-leaf-deep);
            line-height: 1.15;
        }}

        .hp-metric-sub {{
            font-size: 0.8rem;
            color: var(--hp-soil);
            margin-top: 0.2rem;
        }}

        .hp-badge {{
            display: inline-block;
            padding: 0.22rem 0.65rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 700;
            border: 1px solid transparent;
            white-space: nowrap;
        }}

        .hp-pill {{
            display: inline-block;
            padding: 0.16rem 0.58rem;
            border-radius: 999px;
            font-size: 0.73rem;
            font-weight: 700;
            background: var(--hp-paddy);
            color: var(--hp-leaf-deep);
            border: 1px solid var(--hp-paddy-border);
            white-space: nowrap;
        }}

        .hp-section-hdr {{
            border-left: 4px solid var(--hp-gold);
            padding: 0.15rem 0 0.15rem 0.75rem;
            margin: 0.85rem 0 0.65rem 0;
        }}

        .hp-section-hdr h3 {{
            margin: 0;
            font-size: 1.15rem;
            font-weight: 750;
            color: var(--hp-leaf-deep);
        }}

        .hp-section-hdr p {{
            margin: 0.15rem 0 0 0;
            font-size: 0.85rem;
            color: var(--hp-muted);
        }}

        .hp-sim-banner {{
            background: var(--hp-gold-soft);
            border: 1px solid #DFC26E;
            border-left: 5px solid var(--hp-gold);
            border-radius: 10px;
            padding: 0.7rem 1rem;
            font-size: 0.88rem;
            font-weight: 600;
            color: #5B3E00;
            margin-bottom: 0.85rem;
        }}

        .hp-sidebar-profile {{
            background: #FFFFFF;
            border: 1px solid #D8CEBC;
            border-left: 4px solid var(--hp-leaf-mid);
            border-radius: 12px;
            padding: 0.8rem 0.92rem;
            margin-bottom: 0.85rem;
        }}

        .hp-sidebar-name {{
            font-weight: 750;
            font-size: 0.96rem;
            color: var(--hp-leaf-deep);
            margin-bottom: 0.15rem;
        }}

        .hp-sidebar-meta {{
            font-size: 0.82rem;
            color: var(--hp-muted);
            margin-bottom: 0.42rem;
        }}

        .hp-vtimeline {{
            border-left: 3px solid var(--hp-paddy-border);
            margin: 0.5rem 0 0.8rem 0.6rem;
            padding-left: 1.1rem;
        }}

        .hp-vt-item {{
            position: relative;
            background: #FFFFFF;
            border: 1px solid #E2DACB;
            border-radius: 10px;
            padding: 0.58rem 0.85rem;
            margin-bottom: 0.55rem;
        }}

        .hp-vt-dot {{
            position: absolute;
            left: -1.52rem;
            top: 0.72rem;
            width: 0.72rem;
            height: 0.72rem;
            border-radius: 50%;
            background: var(--hp-leaf-mid);
            border: 2px solid var(--hp-cream);
        }}

        .hp-vt-dot-warn {{ background: var(--hp-gold); }}
        .hp-vt-dot-danger {{ background: #B42318; }}

        .hp-vt-meta {{
            font-size: 0.78rem;
            color: var(--hp-muted);
            margin-top: 0.15rem;
        }}

        .hp-vt-reason {{
            font-size: 0.86rem;
            color: var(--hp-soil);
            margin-top: 0.25rem;
            background: #FAF6EE;
            padding: 0.28rem 0.5rem;
            border-radius: 6px;
        }}

        div[data-testid="stForm"] {{
            background: #FFFFFF;
            border: 1px solid #DFD7C8;
            border-radius: 14px;
            padding: 1.15rem 1.25rem;
            box-shadow: 0 3px 14px rgba(92, 64, 51, 0.05);
        }}

        .stButton > button,
        div[data-testid="stFormSubmitButton"] > button {{
            border-radius: 10px;
            font-weight: 700;
            font-size: {btn_font};
            padding: {btn_pad};
            border: 1.5px solid var(--hp-leaf-mid);
            transition: all 0.15s ease-in-out;
        }}

        div[data-testid="stFormSubmitButton"] > button,
        .stButton > button[kind="primary"] {{
            background-color: var(--hp-leaf-deep);
            color: #FFFFFF;
            border-color: var(--hp-leaf-deep);
        }}

        div[data-testid="stFormSubmitButton"] > button:hover,
        .stButton > button[kind="primary"]:hover {{
            background-color: var(--hp-leaf-mid);
            border-color: var(--hp-leaf-mid);
            color: #FFFFFF;
        }}

        @media (max-width: 900px) {{
            .hp-grid-3, .hp-grid-4 {{
                grid-template-columns: 1fr;
            }}
            .hp-hero {{
                padding: 1rem 1.05rem;
            }}
            .block-container {{
                padding-top: 0.85rem;
                padding-left: 0.75rem;
                padding-right: 0.75rem;
            }}
        }}

        @media (max-width: 768px) {{
            div[data-testid="stHorizontalBlock"] {{
                flex-wrap: wrap !important;
                gap: 0.65rem !important;
            }}
            div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] {{
                flex: 1 1 100% !important;
                min-width: 100% !important;
                width: 100% !important;
            }}
            .stButton > button,
            div[data-testid="stFormSubmitButton"] > button {{
                width: 100% !important;
                min-height: 2.85rem;
            }}
            .hp-badge {{
                white-space: normal;
            }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def status_badge(status: str) -> str:
    """Return an HTML colored status badge pill for any workflow or payout stage."""
    key = (status or "Submitted").strip().lower()
    bg, fg, border, icon = STATUS_STYLES.get(key, ("#E4E0D8", "#3E3228", "#C8C0B2", "📌"))
    safe_label = html.escape(status or "Submitted")
    return (
        f'<span class="hp-badge" style="background:{bg};color:{fg};border-color:{border};">'
        f"{icon} {safe_label}</span>"
    )


def render_brand_logo(title: str, subtitle: str) -> None:
    """Render the HarvestProof brand header with wheat/leaf SVG and emoji."""
    st.markdown(
        f"""
        <div class="hp-brand-row">
            {BRAND_SVG}
            <div>
                <p class="hp-brand-title">🌾 {html.escape(title)}</p>
                <p class="hp-brand-sub">🌿 {html.escape(subtitle)}</p>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_hero(tag: str, title: str, subtitle: str, variant: str = "farmer") -> None:
    """Render a role-themed hero banner."""
    cls_map = {
        "farmer": "hp-hero",
        "officer": "hp-hero hp-hero-officer",
        "insurer": "hp-hero hp-hero-insurer",
        "senior_approver": "hp-hero hp-hero-senior",
        "admin": "hp-hero hp-hero-admin",
    }
    hero_cls = cls_map.get(variant, "hp-hero")
    st.markdown(
        f"""
        <div class="{hero_cls}">
            <span class="hp-hero-tag">{html.escape(tag)}</span>
            <h2>{html.escape(title)}</h2>
            <p>{html.escape(subtitle)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_card(title: str, body: str, badge: str = "", icon: str = "", tone: str = "default") -> str:
    """Return HTML for a styled HarvestProof card."""
    cls = "hp-card"
    if tone == "soft":
        cls += " hp-card-soft"
    elif tone == "gold":
        cls += " hp-card-gold"
    badge_html = f'<span class="hp-pill">{html.escape(badge)}</span>' if badge else ""
    icon_html = f"{icon} " if icon else ""
    return (
        f'<div class="{cls}">'
        f'  <div class="hp-card-header">'
        f'    <p class="hp-card-title">{icon_html}{html.escape(title)}</p>'
        f'    {badge_html}'
        f'  </div>'
        f'  <p class="hp-card-body">{html.escape(body)}</p>'
        f'</div>'
    )


def metric_card(label: str, value: str, sub: str = "", tone: str = "leaf") -> str:
    """Return HTML for a compact KPI metric card."""
    cls = "hp-metric-card"
    if tone == "gold":
        cls += " hp-metric-gold"
    elif tone == "soil":
        cls += " hp-metric-soil"
    elif tone == "danger":
        cls += " hp-metric-danger"
    sub_html = f'<div class="hp-metric-sub">{html.escape(sub)}</div>' if sub else ""
    return (
        f'<div class="{cls}">'
        f'  <div class="hp-metric-label">{html.escape(label)}</div>'
        f'  <div class="hp-metric-val">{html.escape(str(value))}</div>'
        f'  {sub_html}'
        f'</div>'
    )


def render_metric_row(items: list[tuple[str, str, str, str]]) -> None:
    """Render a responsive row of metric cards: (label, value, sub, tone)."""
    grid_cls = "hp-grid-4" if len(items) >= 4 else "hp-grid-3"
    cards = "".join(metric_card(lbl, val, sub, tone) for lbl, val, sub, tone in items)
    st.markdown(f'<div class="{grid_cls}">{cards}</div>', unsafe_allow_html=True)


def section_header(title: str, subtitle: str = "", icon: str = "🌾") -> None:
    """Render a consistent farming-themed section heading."""
    sub_html = f"<p>{html.escape(subtitle)}</p>" if subtitle else ""
    st.markdown(
        f'<div class="hp-section-hdr"><h3>{icon} {html.escape(title)}</h3>{sub_html}</div>',
        unsafe_allow_html=True,
    )


def render_simulated_payout_banner() -> None:
    """Display mandatory honest disclaimer on every payout/bank screen."""
    st.markdown(
        f'<div class="hp-sim-banner">🧪 {html.escape(SIMULATED_PAYOUT_NOTICE)}</div>',
        unsafe_allow_html=True,
    )


def timeline(claim: dict, history: Optional[list[dict]] = None) -> None:
    """Render a vertical stage timeline for a claim from stage_history or current claim state."""
    current_status = claim.get("status", "Submitted")
    st.markdown(
        f'<div style="margin-bottom:0.45rem;"><strong>Current Stage:</strong> {status_badge(current_status)}</div>',
        unsafe_allow_html=True,
    )

    if history:
        items_html = []
        for entry in history:
            to_st = str(entry.get("to_status") or "")
            actor = str(entry.get("actor") or "")
            reason = str(entry.get("reason") or "")
            ts = format_ist(entry.get("created_at"))
            low = to_st.lower()
            dot_cls = "hp-vt-dot"
            if "reject" in low or "fail" in low or "upheld" in low:
                dot_cls += " hp-vt-dot-danger"
            elif "need" in low or "more" in low or "escalat" in low or "review" in low:
                dot_cls += " hp-vt-dot-warn"
            reason_html = f'<div class="hp-vt-reason">{html.escape(reason)}</div>' if reason else ""
            items_html.append(
                f'<div class="hp-vt-item">'
                f'  <span class="{dot_cls}"></span>'
                f'  <div>{status_badge(to_st)}</div>'
                f'  <div class="hp-vt-meta">{html.escape(actor)} &bull; {html.escape(ts)}</div>'
                f'  {reason_html}'
                f'</div>'
            )
        st.markdown(f'<div class="hp-vtimeline">{"".join(items_html)}</div>', unsafe_allow_html=True)
        return

    # Fallback summary timeline if no stage_history rows exist yet (legacy seeded claims)
    ai_lbl = claim.get("ai_damage") or "Pending"
    fallback = [
        ("Submitted", f"Farmer submitted claim on {format_ist(claim.get('created_at'))}", True),
        ("AI Checked", f"CLIP zero-shot: {ai_lbl}", bool(claim.get("ai_damage"))),
        (current_status, f"Last updated: {format_ist(claim.get('updated_at') or claim.get('created_at'))}", True),
    ]
    items_html = []
    for st_name, detail, active in fallback:
        dot_cls = "hp-vt-dot" if active else "hp-vt-dot hp-vt-dot-warn"
        items_html.append(
            f'<div class="hp-vt-item">'
            f'  <span class="{dot_cls}"></span>'
            f'  <div>{status_badge(st_name)}</div>'
            f'  <div class="hp-vt-meta">{html.escape(detail)}</div>'
            f'</div>'
        )
    st.markdown(f'<div class="hp-vtimeline">{"".join(items_html)}</div>', unsafe_allow_html=True)


def render_notification_panel(user_id: int) -> None:
    """Display unread in-app notifications in the sidebar with mark-all-read action."""
    notes = get_user_notifications(user_id)
    unread = [n for n in notes if int(n.get("is_read") or 0) == 0]
    label = f"🔔 Notifications ({len(unread)} unread)" if unread else "🔔 Notifications"
    with st.expander(label, expanded=bool(unread)):
        if not notes:
            st.caption("No notifications yet.")
            return
        for note in notes[:8]:
            prefix = "🆕 " if int(note.get("is_read") or 0) == 0 else ""
            st.markdown(f"**{prefix}{note['title']}**")
            st.caption(f"{note['message']} ({format_ist(note['created_at'])})")
        if unread:
            if st.button("Mark all read", key=f"mark_read_{user_id}", use_container_width=True):
                mark_notifications_read(user_id)
                st.rerun()
