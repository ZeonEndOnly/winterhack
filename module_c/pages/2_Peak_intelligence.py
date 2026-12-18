import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from module_c import charts, data_access as da, ui  # noqa: E402

ui.setup("Peak intelligence", "📈")
iv = da.config()["interval_minutes"]
curve = da.load_group_curve()
pw = da.load_peak_windows()
pcs = da.load_pcs()
prps = da.load_prps()
w = da.load_prps_weights()

if curve is not None:
    groups = sorted(curve["group"].unique(), key=lambda g: (g != "all", g))
    labels = {}
    if prps is not None:
        labels = {f"seg_{int(r.segment_id)}": r.segment_label for r in prps.itertuples()}
    c1, c2 = st.columns(2)
    grp = c1.selectbox("Group", groups, format_func=lambda g: "All meters" if g == "all" else labels.get(g, g))
    day = c2.radio("Day type", ["weekday", "weekend"], horizontal=True)
    sub = curve[(curve["group"] == grp) & (curve["day_type"] == day)].sort_values("slot")
    p = next((x for x in (pw or []) if x["group"] == grp and x["day_type"] == day), None)
    st.plotly_chart(charts.group_curve(sub, "Aggregate load", iv, (p["peak_start"], p["peak_end"]) if p else None),
                    use_container_width=True)
    if p:
        m = st.columns(3)
        m[0].metric("Detected peak window", f"{p['peak_start']}-{p['peak_end']}")
        m[1].metric("Peak load", ui.kw(p["peak_kw"]))
        m[2].metric("Peak-to-average ratio", f"{p['par']:.2f}" if p["par"] else "n/a")
else:
    ui.not_available("Group load curves")

left, right = st.columns(2)
with left:
    st.subheader("Who drives the peak (PCS)")
    if pcs is not None:
        s = pcs[pcs["level"] == "segment"].copy()
        if prps is not None:
            s["label"] = s["segment_id"].map(prps.set_index("segment_id")["segment_label"])
        else:
            s["label"] = s["id"]
        s = s.sort_values("pcs_pct", ascending=False)
        st.plotly_chart(charts.bar(s, "label", "pcs_pct", "segment_id", "% of peak-window energy"), use_container_width=True)
        st.caption("Energy share in the peak window. It shows contribution, not cause.")
        with st.expander("Top 20 meters by peak contribution"):
            st.dataframe(pcs[pcs["level"] == "meter"].nlargest(20, "pcs_pct")[["id", "segment_id", "peak_kwh", "pcs_pct"]]
                         .round(3), hide_index=True, use_container_width=True)
    else:
        ui.not_available("Peak Contribution Share")
with right:
    st.subheader("Peak Relief Potential Score")
    if prps is not None:
        show = prps[["rank", "segment_label", "prps", "peak_share_n", "peakiness_n", "shift_opportunity_n",
                     "stability_n", "data_confidence_n"]].sort_values("rank")
        st.dataframe(show.round(2), hide_index=True, use_container_width=True)
        if w:
            st.caption("Weights: " + ", ".join(f"{k[2:]} {v}" for k, v in w.items() if k.startswith("w_")) + f". {w.get('notes', '')}")
    else:
        ui.not_available("PRPS")
