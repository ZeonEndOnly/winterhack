import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from module_c import data_access as da, ui  # noqa: E402

ui.setup("Action centre", "✅")
recs = da.load_recommendations()
an = da.load_anomalies()
CONF = {"high": "🟢 high", "medium": "🟡 medium", "low": "🔴 low"}

st.subheader("Recommended actions")
if recs:
    for r in sorted(recs, key=lambda x: x["priority"]):
        with st.container(border=True):
            a, b = st.columns([3, 1])
            a.markdown(f"**{r['priority']}. {r['target_label']}**  \n{r['action']}")
            b.markdown(f"Confidence: {CONF.get(r['confidence'], r['confidence'])}")
            e = r["estimated_effect"]
            parts = []
            if e.get("peak_kw") is not None:
                parts.append(f"peak −{e['peak_kw']:.1f} kW")
            if e.get("shifted_kwh") is not None:
                parts.append(f"{e['shifted_kwh']:.1f} kWh/day moved")
            parts.append(f"₹{e['inr_or_null']:,.0f}" if e.get("inr_or_null") is not None else "₹ not estimated (no tariff data used)")
            a.caption("Estimated effect: " + " · ".join(parts))
            with st.expander("Evidence and assumptions"):
                st.markdown("**Evidence**\n" + "\n".join(f"- {x}" for x in r["evidence"]))
                if r["assumptions"]:
                    st.markdown("**Assumptions**\n" + "\n".join(f"- {x}" for x in r["assumptions"]))
                st.caption(r["data_quality_note"])
else:
    ui.not_available("Recommendations")

st.subheader("Meters flagged for review")
st.caption("These are statistical screens, not findings. Nothing here indicates theft or a fault until a person checks it.")
if an is not None and len(an):
    c1, c2 = st.columns(2)
    types = c1.multiselect("Flag type", sorted(an["flag_type"].unique()), default=sorted(an["flag_type"].unique()))
    min_s = c2.slider("Minimum score", 0.0, 1.0, 0.5, 0.05)
    view = an[an["flag_type"].isin(types) & (an["score"] >= min_s)].sort_values("score", ascending=False)
    st.dataframe(view, hide_index=True, use_container_width=True,
                 column_config={"score": st.column_config.ProgressColumn("score", min_value=0, max_value=1, format="%.2f")})
    st.download_button("Download review list (CSV)", view.to_csv(index=False).encode(), "meters_to_review.csv", "text/csv")
elif an is not None:
    st.success("No meters flagged.")
else:
    ui.not_available("Anomaly flags")
