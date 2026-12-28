"""Local, read-only VÉLØ model comparison."""
import streamlit as st

from metrics import parse_export, summarize

st.set_page_config(page_title="VÉLØ model research", layout="wide")
st.title("VÉLØ model research")
st.caption("Local research only. One selection per model per race. No production writes.")
uploaded = st.file_uploader("Upload a settled evaluation CSV", type=["csv"])
if uploaded is None:
    st.info("Required columns: date, race_id, model, won, in_frame. Use 0/1 or blank for unknown.")
    st.stop()
if uploaded.size > 5 * 1024 * 1024:
    st.error("File exceeds 5 MiB.")
    st.stop()
try:
    rows = parse_export(uploaded.getvalue().decode("utf-8-sig"))
except (UnicodeDecodeError, ValueError) as exc:
    st.error(str(exc))
    st.stop()
if not rows:
    st.info("No rows in the export.")
    st.stop()
models = sorted({r["model"] for r in rows})
days = sorted({r["date"] for r in rows})
selected = st.multiselect("Models", models, default=models)
start, end = st.select_slider("Date range", options=days, value=(days[0], days[-1]))
filtered = [r for r in rows if r["model"] in selected and start <= r["date"] <= end]
summary = summarize(filtered)
if not summary:
    st.info("No matching rows.")
    st.stop()
st.dataframe(summary, use_container_width=True)
st.caption("Percentages use known outcomes only. Compare settled counts and matching races before drawing conclusions.")
st.bar_chart({g["model"]: g["win_pct"] for g in summary if g["win_pct"] is not None}) if any(
    g["win_pct"] is not None for g in summary
) else None
