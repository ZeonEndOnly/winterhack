import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from contracts.windows import active_windows  # noqa: E402
from module_c import charts, data_access as da, ui  # noqa: E402

ui.setup("Consumer fingerprints", "🧬")
iv = da.config()["interval_minutes"]
summ = da.load_segment_summary()
prof = da.load_segment_profiles()
feats = da.load_meter_features()
segs = da.load_segments()

if summ:
    cols = st.columns(len(summ))
    for col, s in zip(cols, summ):
        with col:
            st.markdown(f"<div style='border-left:6px solid {charts.seg_color(s['segment_id'])};padding-left:10px'>"
                        f"<b>{s['segment_label']}</b><br>{s['n_meters']} meters<br><small>{s['description']}</small></div>",
                        unsafe_allow_html=True)
    st.caption(f"Segments from K-Means on train-window features. Silhouette {summ[0].get('silhouette', 'n/a')}.")
else:
    ui.not_available("Segment summary")

st.subheader("Typical day by segment")
if prof is not None:
    c1, c2 = st.columns([1, 1])
    day = c1.radio("Day type", ["weekday", "weekend"], horizontal=True)
    metric = c2.radio("Show", ["Average meter (mean_kw)", "Whole segment (total_kw)"], horizontal=True)
    m = "mean_kw" if metric.startswith("Average") else "total_kw"
    fig = charts.segment_profiles(prof[prof["day_type"] == day], iv, m)
    shade = active_windows(da.manifest(), da.config())[0]
    charts.shade_window(fig, shade, iv, "Peak window")
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Shaded band = 25th to 75th percentile of meters in the segment.")
else:
    ui.not_available("Segment profiles")

st.subheader("Fingerprint features")
if feats is not None and segs is not None:
    f = feats[feats["window"] == "train"].merge(segs[segs["window"] == "train"][["meter_id", "segment_label"]], on="meter_id")
    cols = ["avg_kw", "peak_kw", "par", "load_factor", "peak_share", "night_ratio", "evening_share", "cv", "weekend_diff", "coverage"]
    st.dataframe(f.groupby("segment_label")[cols].median().round(3), use_container_width=True)
    with st.expander("Look up one meter"):
        mid = st.selectbox("Meter (masked ID)", sorted(f["meter_id"].unique()))
        st.dataframe(feats[feats["meter_id"] == mid].set_index("window")[cols].round(3), use_container_width=True)
else:
    ui.not_available("Meter features")
