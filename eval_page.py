"""Streamlit page displaying the 50-Claim Evaluation (stratified tuning / held-out split)."""

import json
from pathlib import Path

import pandas as pd
import streamlit as st

from eval_50_claims import RESULTS_JSON, run_eval_50
from ui_theme import render_metric_row, section_header

SOURCES_CSV = Path(__file__).resolve().parent / "eval_data" / "sources.csv"


def _cm_df(m: dict) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"Actual \\ Predicted": "Actual: Manipulated", "Pred: Manipulated": m.get("tp", 0), "Pred: Genuine": m.get("fn", 0)},
            {"Actual \\ Predicted": "Actual: Genuine", "Pred: Manipulated": m.get("fp", 0), "Pred: Genuine": m.get("tn", 0)},
        ]
    )


def render_eval_50_page() -> None:
    """Render held-out before/after metrics, per-type recall, tuned thresholds, and provenance."""
    section_header(
        "50-Claim Evaluation (Our Own Small Test Set)",
        "Stratified split (seed=42): thresholds chosen on tuning split ONLY; reported on held-out test split.",
        "📊",
    )
    st.info(
        "**Honest disclosure:** This is **our own small test set** (25 real photos in `eval_data/genuine/` "
        "+ 25 script-generated manipulated variants in `eval_data/manipulated/`). "
        "It never uses AI-generated images, never pads with fake data, and should not be read as a production benchmark."
    )

    c_btn1, c_btn2 = st.columns(2)
    with c_btn1:
        if st.button("▶️ Run Evaluation (Multi-Signal + CLIP)", type="primary", use_container_width=True):
            with st.spinner("Running multi-signal evaluation (dhash + mirror + ORB+RANSAC + CLIP)..."):
                run_eval_50(use_clip=True)
            st.rerun()
    with c_btn2:
        if st.button("⚡ Run Fast Evaluation (No CLIP)", use_container_width=True):
            with st.spinner("Running dhash + mirror + ORB+RANSAC evaluation..."):
                run_eval_50(use_clip=False)
            st.rerun()

    if not RESULTS_JSON.is_file():
        st.warning("No evaluation results found yet. Click a button above to run `eval_50_claims.py`.")
        return

    data = json.loads(RESULTS_JSON.read_text(encoding="utf-8"))
    if data.get("used_clip") and int(data.get("clip_ok_images", 0)) < int(data.get("total_images", 0)):
        st.warning(
            f"CLIP embeddings succeeded for only **{data.get('clip_ok_images', 0)}/{data.get('total_images', 0)}** images "
            "during this run; interpret CLIP-dependent signals carefully."
        )

    before = data.get("heldout_before_dhash_only", {})
    after = data.get("heldout_after_multisignal", data.get("metrics", {}))
    thr = data.get("chosen_thresholds_from_tune_only", {})

    st.caption(
        f"Split: **{data.get('tune_count', 0)} tuning claims** / **{data.get('heldout_test_count', 0)} held-out test claims** "
        f"(seed `{data.get('split_seed', 42)}`) • "
        f"CLIP OK: `{data.get('clip_ok_images', 0)}/{data.get('total_images', 0)}` • "
        f"OpenCV ORB: `{data.get('cv2_available', False)}`"
    )
    if thr:
        st.code(f"Frozen thresholds (selected on TUNING split ONLY): {thr}", language="python")

    st.markdown("#### Held-Out Test Split — Before vs After")
    comp_df = pd.DataFrame(
        [
            {
                "Metric": "Accuracy",
                "Before (dhash <= 5)": f"{before.get('accuracy', 0) * 100:.1f}%",
                "After (Multi-Signal)": f"{after.get('accuracy', 0) * 100:.1f}%",
            },
            {
                "Metric": "Precision",
                "Before (dhash <= 5)": f"{before.get('precision', 0) * 100:.1f}%",
                "After (Multi-Signal)": f"{after.get('precision', 0) * 100:.1f}%",
            },
            {
                "Metric": "Recall",
                "Before (dhash <= 5)": f"{before.get('recall', 0) * 100:.1f}%",
                "After (Multi-Signal)": f"{after.get('recall', 0) * 100:.1f}%",
            },
            {
                "Metric": "F1 Score",
                "Before (dhash <= 5)": f"{before.get('f1', 0) * 100:.1f}%",
                "After (Multi-Signal)": f"{after.get('f1', 0) * 100:.1f}%",
            },
            {
                "Metric": "False Positives (Genuine)",
                "Before (dhash <= 5)": f"{before.get('false_positives_on_genuine', 0)}/{before.get('genuine_total', 0)}",
                "After (Multi-Signal)": f"{after.get('false_positives_on_genuine', 0)}/{after.get('genuine_total', 0)}",
            },
        ]
    )
    st.dataframe(comp_df, use_container_width=True, hide_index=True)

    render_metric_row(
        [
            ("Held-Out Accuracy", f"{after.get('accuracy', 0) * 100:.1f}%", f"Before: {before.get('accuracy', 0) * 100:.1f}%", "leaf"),
            ("Held-Out Precision", f"{after.get('precision', 0) * 100:.1f}%", f"Before: {before.get('precision', 0) * 100:.1f}%", "gold"),
            ("Held-Out Recall", f"{after.get('recall', 0) * 100:.1f}%", f"Before: {before.get('recall', 0) * 100:.1f}%", "soil"),
            ("Held-Out F1", f"{after.get('f1', 0) * 100:.1f}%", f"Before: {before.get('f1', 0) * 100:.1f}%", "leaf"),
        ]
    )

    cm_l, cm_r = st.columns(2)
    with cm_l:
        st.markdown("##### Held-Out Confusion — Before (`dhash <= 5`)")
        st.dataframe(_cm_df(before), use_container_width=True, hide_index=True)
    with cm_r:
        st.markdown("##### Held-Out Confusion — After (Multi-Signal)")
        st.dataframe(_cm_df(after), use_container_width=True, hide_index=True)

    st.markdown("#### Held-Out Recall per Manipulation Type")
    rec_rows = []
    b_types = before.get("recall_per_type", {})
    a_types = after.get("recall_per_type", {})
    for mode in ("reuse", "crop", "flip", "brightness", "screenshot"):
        bt = b_types.get(mode, {})
        at = a_types.get(mode, {})
        rec_rows.append(
            {
                "Manipulation Type": mode,
                "Before (dhash <= 5)": f"{bt.get('caught', 0)}/{bt.get('total', 0)} ({(bt.get('recall') or 0) * 100:.0f}%)",
                "After (Multi-Signal)": f"{at.get('caught', 0)}/{at.get('total', 0)} ({(at.get('recall') or 0) * 100:.0f}%)",
            }
        )
    st.dataframe(pd.DataFrame(rec_rows), use_container_width=True, hide_index=True)

    rows = data.get("rows", [])
    if rows:
        with st.expander("View All 50 Per-Claim Signals & Reasons"):
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    if SOURCES_CSV.is_file():
        with st.expander("Photo Sources & Licenses (`eval_data/sources.csv`)"):
            st.dataframe(pd.read_csv(SOURCES_CSV), use_container_width=True, hide_index=True)

    # Step 8: Separate stress test (not used for tuning)
    stress_json = Path(__file__).resolve().parent / "eval_data" / "stress_results.json"
    if stress_json.is_file():
        st.divider()
        section_header(
            "Stress test (not used for tuning), our own small set",
            "Manipulations NOT seen during threshold selection, run with frozen thresholds.",
            "🧪",
        )
        sdata = json.loads(stress_json.read_text(encoding="utf-8"))
        st.caption(
            f"Frozen thresholds: `{sdata.get('frozen_thresholds', {})}` • "
            f"Genuine false positives: **{sdata.get('genuine_false_positives', 0)}/{sdata.get('genuine_total', 0)}** "
            f"(`{sdata.get('genuine_fpr', 0) * 100:.1f}%`) • "
            f"Overall stress recall: **{sdata.get('stress_caught', 0)}/{sdata.get('stress_total', 0)}** "
            f"(`{sdata.get('stress_recall_overall', 0) * 100:.1f}%`)"
        )
        s_rows = [
            {
                "Stress Manipulation": mode,
                "Caught / Total": f"{st_info['caught']}/{st_info['total']}",
                "Recall": f"{st_info['recall'] * 100:.1f}%",
            }
            for mode, st_info in sdata.get("per_type", {}).items()
        ]
        st.dataframe(pd.DataFrame(s_rows), use_container_width=True, hide_index=True)
