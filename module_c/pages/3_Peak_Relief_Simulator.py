import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from contracts.windows import active_windows, slot_to_hhmm  # noqa: E402
from module_c import api_client, charts, data_access as da, ui  # noqa: E402

ui.setup("Peak Relief Simulator", "🎚️")
cfg = da.config()
iv = cfg["interval_minutes"]
simulate, sim_source = da.get_simulate()
curve = da.load_group_curve()
prps = da.load_prps()
pw = da.load_peak_windows()

if curve is None:
    ui.not_available("Group load curves")
    st.stop()

labels = {f"seg_{int(r.segment_id)}": r.segment_label for r in prps.itertuples()} if prps is not None else {}
times = [slot_to_hhmm(s, iv) for s in range(24 * 60 // iv)] + ["24:00"]

with st.sidebar:
    st.markdown("### Scenario")
    seg_groups = sorted(g for g in curve["group"].unique() if g.startswith("seg_"))
    grp = st.selectbox("Who shifts", seg_groups, format_func=lambda g: labels.get(g, g))
    day = st.radio("Day type", ["weekday", "weekend"], horizontal=True)
    det = next((p for p in (pw or []) if p["group"] == "all" and p["day_type"] == day), None)
    default_peak, default_dest = active_windows(da.manifest(), cfg)
    pk = st.select_slider("Peak window", options=times[:-1], value=(default_peak[0], default_peak[1]),
                          help="Starts at the peak detected in the data")
    dests = [default_dest] + [tuple(d) for d in cfg["windows"]["offpeak_destinations"] if tuple(d) != default_dest]
    dest = st.selectbox("Shift to", dests, format_func=lambda d: f"{d[0]}-{d[1]}")
    shift = st.slider("Share of peak-window use moved (%)", 0, 30, 10)
    part = st.slider("Participation (%)", 0, 100, 100, step=5) / 100

seg_curve = curve[(curve["group"] == grp) & (curve["day_type"] == day)][["slot", "kw"]]
all_curve = curve[(curve["group"] == "all") & (curve["day_type"] == day)][["slot", "kw"]]
r = simulate(seg_curve, tuple(pk), tuple(dest), float(shift), part, iv)

# apply the segment's change to the whole system
delta = r.scenario.set_index("slot")["kw"] - r.baseline.set_index("slot")["kw"]
base_all = all_curve.set_index("slot")["kw"].reindex(delta.index).fillna(0)
new_all = base_all + delta
sys_red = base_all.max() - new_all.max()

m = st.columns(4)
m[0].metric("System peak today", ui.kw(base_all.max()))
m[1].metric("System peak after shift", ui.kw(new_all.max()), delta=f"{-sys_red:,.1f} kW", delta_color="inverse")
m[2].metric("Peak cut", f"{100 * sys_red / base_all.max():.1f}%" if base_all.max() else "n/a")
m[3].metric("Energy moved per day", f"{r.energy_shifted_kwh:,.1f} kWh")

base_df = pd.DataFrame({"slot": base_all.index, "kw": base_all.to_numpy()})
new_df = pd.DataFrame({"slot": new_all.index, "kw": new_all.to_numpy()})
st.plotly_chart(charts.sim_chart(base_df, new_df, iv, pk, dest), use_container_width=True)
st.caption(f"Whole-system load, {day}. Only **{labels.get(grp, grp)}** shift. "
           f"Segment PAR {r.par_before:.2f} → {r.par_after:.2f}. Energy is conserved: nothing is saved, only moved.")
for c in r.caveats:
    st.warning(c, icon="⚠️")
if det and (det["peak_start"], det["peak_end"]) != tuple(pk):
    st.info(f"Detected system peak for {day}s is {det['peak_start']}-{det['peak_end']}.")
st.caption(f"Simulator: `{sim_source}`")

if api_client.base_url():
    res, ms, err = api_client.call("POST", "/simulate", {"group": grp, "day_type": day, "shift_pct": shift,
                                                        "participation": part, "peak": list(pk), "dest": list(dest)})
    if res:
        same = abs(res["system_peak_cut_kw"] - sys_red) < 0.01
        st.success(f"Same scenario on AWS Lambda: system peak cut {res['system_peak_cut_kw']:,.1f} kW in {ms:.0f} ms "
                   f"{'(matches)' if same else '(differs: check data versions)'}", icon="☁️")
    else:
        st.caption(f"AWS Lambda check unavailable: {err}")
