"""GRID DNA · Executive overview (home page). Run: streamlit run module_c/streamlit_app.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from module_c import api_client, data_access as da, ui  # noqa: E402

ui.setup("Executive overview")

dq = da.load_data_quality()
pw = da.load_peak_windows()
summ = da.load_segment_summary()
pcs = da.load_pcs()
an = da.load_anomalies()
sens = da.load_sensitivity()
recs = da.load_recommendations()

# ---- the one decision, first ----
st.subheader("Where to act first")
if pcs is not None and summ:
    seg = pcs[pcs["level"] == "segment"].sort_values("pcs_pct", ascending=False)
    top = seg.iloc[0]
    names = {s["segment_id"]: s["segment_label"] for s in summ}
    sizes = {s["segment_id"]: s["n_meters"] for s in summ}
    label = names.get(int(top["segment_id"]), f"Segment {int(top['segment_id'])}")
    total = sum(sizes.values()) or 1
    line = (f"**{label}** ({sizes.get(int(top['segment_id']), 0)} meters, "
            f"{100 * sizes.get(int(top['segment_id']), 0) / total:.0f}% of the base) use "
            f"**{top['pcs_pct']:.0f}% of peak-window energy**.")
    if sens is not None:
        s10 = sens[(sens["segment_id"] == top["segment_id"]) & (sens["shift_pct"] == 10)]
        if len(s10):
            line += (f" Moving 10% of their peak use off-peak would cut the system peak by about "
                     f"**{s10['peak_reduction_kw'].iat[0]:.1f} kW ({s10['peak_reduction_pct'].iat[0]:.1f}%)**.")
    st.success(line)
    if recs:
        r = recs[0]
        st.markdown(f"**Recommended action:** {r['action']}  \nConfidence: *{r['confidence']}* · "
                    f"{r['data_quality_note']}")
    st.caption("Peak share is a share of energy in the peak window, not proof of cause. Effects are scenario estimates, not verified savings.")
else:
    ui.not_available("Peak contribution by segment")

# ---- tonight's brief (Bedrock on AWS when configured, otherwise the fixed template) ----
st.subheader("Tonight's brief")
lang = st.radio("Language", ["English", "हिंदी"], horizontal=True, label_visibility="collapsed")
lang_code = "hi" if lang != "English" else "en"
SOURCE_NOTE = {
    "bedrock": "Worded by Amazon Bedrock, Guardrail on, every number checked against the facts",
    "template": "Fixed template (no AI model configured)",
    "template_after_check": "Bedrock draft used a number not in the facts, so the fixed template is shown",
    "template_after_guardrail": "Bedrock Guardrail blocked the draft, so the fixed template is shown",
    "template_after_error": "Bedrock unavailable, so the fixed template is shown",
    "refused_stale": "Refused: data too old to advise on",
}
if api_client.base_url():
    dec, ms, err = api_client.call("GET", f"/decision?lang={lang_code}")
    latest = (dec or {}).get("latest_brief")
    ai_on = bool((dec or {}).get("model_configured"))
    label = "Write tonight's brief now with Amazon Bedrock" if ai_on else "Write tonight's brief now (fixed template, Bedrock off)"
    if st.button(label, type="primary"):
        with st.spinner("Lambda → Bedrock → Guardrail → number check ..." if ai_on else "Lambda → template → number check ..."):
            res, ms2, err2 = api_client.call("POST", "/brief", {"lang": lang_code})
        if res:
            latest = {"text": res["text"], "source": res["source"], "model_id": res.get("model_id"),
                      "sk": "just now", "trigger": "api", "problems": res.get("problems", [])}
            st.caption(f"Round trip {ms2:.0f} ms")
        else:
            st.error(f"API call failed: {err2}")
    if latest:
        st.info(latest["text"], icon="📝")
        st.caption(f"{SOURCE_NOTE.get(latest['source'], latest['source'])} · model `{latest.get('model_id', '-')}` · "
                   f"written {latest.get('sk')} ({latest.get('trigger')}) · stored in DynamoDB")
        if st.button("🔊 Listen (Amazon Polly)"):
            sp, _, e3 = api_client.call("POST", "/speak", {"lang": lang_code})
            if sp and sp.get("mp3_base64"):
                import base64
                st.audio(base64.b64decode(sp["mp3_base64"]), format="audio/mp3")
            else:
                st.caption(f"Speech unavailable: {e3 or (sp or {}).get('error')}")
        if latest.get("problems"):
            with st.expander("Why the AI draft was not used"):
                st.write(latest["problems"])
    elif dec:
        st.info(dec["template_brief"], icon="📝")
        st.caption("No stored brief yet. EventBridge writes one every day at 17:30 IST.")
    else:
        st.warning(f"AWS API unreachable ({err}). Showing nothing rather than a guess.")
else:
    try:
        from brief.facts import build_facts
        from brief.writer import write_brief
        b = write_brief(build_facts(da.artifacts_dir()), lang=lang_code)
        st.info(b["text"], icon="📝")
        st.caption(SOURCE_NOTE.get(b["source"], b["source"]) + " · set GRID_DNA_API_URL to use Bedrock on AWS")
    except Exception:  # noqa: BLE001
        ui.not_available("Tonight's brief")

# ---- KPIs ----
c = st.columns(5)
if dq:
    c[0].metric("Meters", f"{dq['meters']:,}", help=f"{dq['meters_with_details']} have consumer details")
    c[1].metric("Missing intervals", f"{dq['missing_pct']:.2f}%")
else:
    c[0].metric("Meters", "n/a")
    c[1].metric("Missing intervals", "n/a")
sysw = next((p for p in (pw or []) if p["group"] == "all" and p["day_type"] == "weekday"), None)
c[2].metric("System peak (weekday)", f"{sysw['peak_start']}-{sysw['peak_end']}" if sysw else "n/a",
            help=f"Peak {sysw['peak_kw']:.1f} kW, PAR {sysw['par']:.2f}" if sysw else None)
c[3].metric("Consumer segments", len(summ) if summ else "n/a")
from brief.facts import meters_to_review  # noqa: E402
c[4].metric("Meters to review", meters_to_review(an) if an is not None else "n/a",
            help="Unusual-use flags with a score of 0.6 or more (same rule as the brief). Gaps in the readings are "
                 "counted under data quality, not here. Statistical screens only; every flag requires review")

left, right = st.columns([3, 2])
with left:
    st.subheader("Segments at a glance")
    if summ:
        df = pd.DataFrame([{"Segment": s["segment_label"], "Meters": s["n_meters"], "What it looks like": s["description"]}
                           for s in summ])
        if pcs is not None:
            share = pcs[pcs.level == "segment"].set_index("segment_id")["pcs_pct"]
            df["Peak share %"] = [round(float(share.get(s["segment_id"], float("nan"))), 1) for s in summ]
        st.dataframe(df, hide_index=True, use_container_width=True)
    else:
        ui.not_available("Segment summary")
with right:
    st.subheader("Shift sensitivity")
    if sens is not None and summ:
        names = {s["segment_id"]: s["segment_label"] for s in summ}
        t = sens.assign(Segment=sens["segment_id"].map(names)).pivot_table(
            index="Segment", columns="shift_pct", values="peak_reduction_kw")
        t.columns = [f"{int(c_)}% shift (kW)" for c_ in t.columns]
        st.dataframe(t.round(1), use_container_width=True)
        st.caption("System peak reduction if that segment moves X% of peak-window energy to 10:00-16:00.")
    else:
        ui.not_available("Sensitivity table")

with st.expander("Data quality"):
    if dq:
        st.json({k: dq[k] for k in ("rows", "date_range", "missing_pct", "duplicate_pct", "flag_counts",
                                    "meters_with_details", "meters_with_load_survey") if k in dq})
    else:
        ui.not_available("Data quality report")
