"""Shared page furniture: source/freshness strip, 'not available yet' states, small formatters."""
from __future__ import annotations


import streamlit as st

from module_c import data_access as da


def setup(title: str, icon: str = "⚡"):
    st.set_page_config(page_title=f"GRID DNA · {title}", page_icon=icon, layout="wide")
    st.title(title)
    _sidebar()


def _sidebar():
    m = da.manifest()
    with st.sidebar:
        st.markdown("### Data source")
        if not m:
            st.warning("No artifacts found. Run `python run_pipeline.py --mock` to try the app with mock data.")
            return
        producer = m.get("producer", "?")
        if producer == "mock":
            st.error("MOCK DATA. Numbers are synthetic, for building and demo only.")
        ds = m.get("data_source")
        if ds:
            w = ds.get("window") or ["?", "?"]
            st.info(f"**Public dataset**, historical readings (not live): {ds.get('source')}, "
                    f"{w[0]} to {w[1]}. Licence {ds.get('licence')}, [{ds.get('doi')}](https://doi.org/{str(ds.get('doi', '')).removeprefix('doi:')}).")
        created = m.get("created_at", "")
        try:
            from brief.facts import built_age
            age = built_age(created)
            age_s = f"{age.days} d ago" if age.days else f"{age.seconds // 3600} h {age.seconds % 3600 // 60} min ago"
        except Exception:  # noqa: BLE001
            age_s = "unknown"
        dq = da.load_data_quality() or {}
        st.caption(
            f"Producer: **{producer}** · built {created} ({age_s})  \n"
            f"Contract v{m.get('contract_version')} · {m.get('interval_minutes')}-min intervals  \n"
            f"Meter data: {' to '.join(s[:10] for s in dq.get('date_range', [])) or 'n/a'}  \n"
            f"Folder: `{da.artifacts_dir()}`")


def not_available(what: str):
    st.info(f"**{what}** not available yet. The pipeline has not produced this file.", icon="⏳")


def kw(v, d=1):
    return "n/a" if v is None else f"{v:,.{d}f} kW"
