"""System Administrator portal: Users, system_config, Audit Log, TNAU Advisories, and Evaluation."""

from datetime import date

import pandas as pd
import streamlit as st

from database import (
    VALID_ROLES,
    create_user,
    get_all_config,
    get_all_users,
    get_audit_logs,
    set_config_value,
    set_user_active,
    update_user_role,
)
from deadline import format_ist
from eval_page import render_eval_50_page
from features import (
    add_tnau_advisory,
    delete_tnau_advisory,
    get_all_tnau_advisories,
    update_tnau_advisory,
)
from ui_theme import render_metric_row, section_header


def render_admin_portal(user: dict, section: str, lang: str = "en") -> None:
    """Render Admin Console across User Management, Config, Audit Logs, TNAU Advisories, and Eval."""
    users = get_all_users()
    configs = get_all_config()
    logs = get_audit_logs(limit=300)
    advisories = get_all_tnau_advisories()

    render_metric_row(
        [
            ("Total Users", str(len(users)), f"{sum(1 for u in users if u['is_active'])} active", "leaf"),
            ("Config Keys", str(len(configs)), "Audited edits", "gold"),
            ("Audit Entries", str(len(logs)), "Recent 300 loaded", "soil"),
            ("TNAU Advisories", str(len(advisories)), "Admin-verified only", "leaf"),
        ]
    )

    if section == "Users & Roles":
        section_header("User Management", "Activate/deactivate accounts or reassign roles (all changes audited).", "👥")
        df = pd.DataFrame(
            [
                {
                    "ID": u["id"],
                    "Name": u["name"],
                    "Phone": u["phone"],
                    "Role": u["role"],
                    "Village": u["village"],
                    "Active": "Yes" if int(u["is_active"]) == 1 else "No",
                    "Created (IST)": format_ist(u.get("created_at")),
                }
                for u in users
            ]
        )
        st.dataframe(df, use_container_width=True, hide_index=True)

        st.divider()
        c_edit, c_new = st.columns(2)
        with c_edit:
            st.markdown("#### Modify Existing User")
            target_id = st.selectbox(
                "Select User",
                options=[u["id"] for u in users],
                format_func=lambda uid: next(f"#{u['id']} — {u['name']} ({u['role']})" for u in users if u["id"] == uid),
            )
            target_user = next(u for u in users if u["id"] == target_id)
            new_role = st.selectbox(
                "Role",
                options=list(VALID_ROLES),
                index=list(VALID_ROLES).index(target_user["role"]),
                key=f"adm_role_{target_id}",
            )
            if st.button("Update Role", use_container_width=True, key=f"adm_role_btn_{target_id}"):
                ok, msg = update_user_role(target_id, new_role, user["name"])
                st.success(msg) if ok else st.error(msg)
                if ok:
                    st.rerun()

            is_act = int(target_user["is_active"]) == 1
            if target_id == user["id"]:
                st.caption("You cannot deactivate your own currently logged-in admin account.")
            else:
                toggle_lbl = "Deactivate User" if is_act else "Activate User"
                if st.button(toggle_lbl, use_container_width=True, key=f"adm_act_btn_{target_id}"):
                    ok, msg = set_user_active(target_id, not is_act, user["name"])
                    st.success(msg) if ok else st.error(msg)
                    if ok:
                        st.rerun()

        with c_new:
            st.markdown("#### Create New Account")
            with st.form("admin_create_user"):
                nm = st.text_input("Full Name")
                ph = st.text_input("Phone")
                vl = st.text_input("Village / City")
                rl = st.selectbox("Role", options=list(VALID_ROLES))
                pw = st.text_input("Temporary Password (min 6 chars)", type="password")
                sub = st.form_submit_button("Create Account", use_container_width=True)
            if sub:
                ok, msg = create_user(nm, ph, pw, rl, vl)
                st.success(msg) if ok else st.error(msg)
                if ok:
                    st.rerun()

    elif section == "System Config":
        section_header("Configurable System Rules", "Every configuration change is written to audit_log.", "⚙️")
        for cfg in configs:
            with st.form(f"cfg_form_{cfg['key']}"):
                st.markdown(f"**`{cfg['key']}`**")
                st.caption(cfg.get("description") or "")
                new_val = st.text_input("Value", value=str(cfg["value"]), key=f"cfg_val_{cfg['key']}")
                st.caption(f"Last updated by {cfg.get('updated_by') or 'system'} at {format_ist(cfg.get('updated_at'))}")
                if st.form_submit_button(f"Save {cfg['key']}"):
                    set_config_value(cfg["key"], new_val.strip(), updated_by=user["name"], description=cfg.get("description"))
                    st.success(f"Updated `{cfg['key']}` = `{new_val.strip()}` (logged to audit_log).")
                    st.rerun()

    elif section == "Audit Log":
        section_header("System Audit Log Viewer", "Filter system-wide actions across roles, config, claims, and payouts.", "📜")
        if not logs:
            st.info("No audit log entries recorded yet.")
            return
        df = pd.DataFrame(logs)
        f1, f2, f3 = st.columns(3)
        with f1:
            roles = ["All"] + sorted(df["actor_role"].dropna().unique().tolist())
            role_f = st.selectbox("Filter by Role", roles)
        with f2:
            actions = ["All"] + sorted(df["action"].dropna().unique().tolist())
            action_f = st.selectbox("Filter by Action", actions)
        with f3:
            search_q = st.text_input("Search actor / details")

        filtered = df.copy()
        if role_f != "All":
            filtered = filtered[filtered["actor_role"] == role_f]
        if action_f != "All":
            filtered = filtered[filtered["action"] == action_f]
        if search_q.strip():
            q = search_q.strip().lower()
            filtered = filtered[
                filtered["actor"].fillna("").str.lower().str.contains(q)
                | filtered["details"].fillna("").str.lower().str.contains(q)
            ]

        st.dataframe(
            filtered[["id", "created_at", "actor", "actor_role", "action", "target_type", "target_id", "details"]],
            use_container_width=True,
            hide_index=True,
        )

    elif section == "TNAU Advisories":
        section_header(
            "TNAU Recovery-vs-Replanting Advisory Manager",
            "Only store real, verified TNAU entries with source citation & date. Leave empty otherwise — never invent advice.",
            "📚",
        )
        if not advisories:
            st.info("The `tnau_advisories` table is currently empty. Add verified TNAU entries below with citation and date.")
        else:
            st.dataframe(pd.DataFrame(advisories), use_container_width=True, hide_index=True)

            st.markdown("#### Edit or Delete Existing Entry")
            edit_id = st.selectbox(
                "Select Entry ID",
                options=[a["id"] for a in advisories],
                format_func=lambda aid: next(
                    f"#{a['id']} — {a['district']} / {a['crop']} / {a['damage_category']} ({a['source_date']})"
                    for a in advisories if a["id"] == aid
                ),
            )
            cur = next(a for a in advisories if a["id"] == edit_id)
            with st.form(f"edit_adv_{edit_id}"):
                c1, c2 = st.columns(2)
                with c1:
                    d_ed = st.text_input("District", value=cur["district"])
                    cr_ed = st.text_input("Crop", value=cur["crop"])
                    dm_ed = st.text_input("Damage Category", value=cur["damage_category"])
                    gs_ed = st.text_input("Growth Stage", value=cur["growth_stage"])
                with c2:
                    sc_ed = st.text_input("Source Citation (mandatory)", value=cur["source_citation"])
                    sd_ed = st.text_input("Source Date (YYYY-MM-DD)", value=cur["source_date"])
                    mn_ed = st.text_area("Monitoring Notes", value=cur.get("monitoring_notes") or "")
                rec_ed = st.text_area("Recovery Considerations", value=cur["recovery_considerations"])
                rep_ed = st.text_area("Replanting Considerations", value=cur["replanting_considerations"])
                save_ed = st.form_submit_button("Save Changes")
            if save_ed:
                ok, msg = update_tnau_advisory(edit_id, d_ed, cr_ed, dm_ed, gs_ed, rec_ed, rep_ed, mn_ed, sc_ed, sd_ed, user["name"])
                st.success(msg) if ok else st.error(msg)
                if ok:
                    st.rerun()
            if st.button(f"🗑️ Delete Advisory #{edit_id}", key=f"del_adv_{edit_id}"):
                ok, msg = delete_tnau_advisory(edit_id, user["name"])
                st.warning(msg) if ok else st.error(msg)
                if ok:
                    st.rerun()

        st.divider()
        st.markdown("#### Add Verified TNAU Advisory Entry")
        with st.form("add_tnau_adv_form"):
            c1, c2 = st.columns(2)
            with c1:
                dist = st.text_input("District", placeholder="e.g., Thanjavur")
                crop = st.text_input("Crop", placeholder="e.g., Paddy")
                dmg = st.text_input("Damage Category", placeholder="e.g., Flood / Drought")
                stage = st.text_input("Growth Stage", placeholder="e.g., Vegetative / Flowering")
            with c2:
                src_cite = st.text_input("Source Citation (mandatory)", placeholder="Exact TNAU circular / agritech URL")
                src_date = st.date_input("Source Date", value=date.today()).isoformat()
                mon_notes = st.text_area("Monitoring Notes (optional)")
            rec = st.text_area("Recovery Considerations (copied from verified TNAU source)")
            rep = st.text_area("Replanting Considerations (copied from verified TNAU source)")
            submitted = st.form_submit_button("Add Verified Advisory Entry", use_container_width=True)
        if submitted:
            ok, msg = add_tnau_advisory(dist, crop, dmg, stage, rec, rep, mon_notes, src_cite, src_date, user["name"])
            st.success(msg) if ok else st.error(msg)
            if ok:
                st.rerun()

    else:
        render_eval_50_page()
