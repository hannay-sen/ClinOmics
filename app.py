import json
import os
from pathlib import Path

import altair as alt
import duckdb
import streamlit as st

DATA = Path(os.environ.get("DATA_DIR", Path(__file__).parent / "data"))
COLORS = ["#257de0", "#f47230", "#00b894"]
INK, MUTED, GRID = "#191919", "#666666", "#e7e7e7"

st.set_page_config(page_title="ClinOmics", page_icon="🧠", layout="wide")
st.title("ClinOmics")
st.write("Clinical trials for Alzheimer's, Parkinson's and ALS, updated every week.")

if not (DATA / "run_info.json").exists():
    st.info("No data yet. Run `python -m pipeline.run`, or start the weekly workflow on GitHub.")
    st.stop()

info = json.loads((DATA / "run_info.json").read_text())
if info["sample"]:
    st.warning("Sample data: these trials are made up for testing.")


def sql(query, params=None):
    """Query the Parquet files as if they were SQL tables."""
    db = duckdb.connect()
    for name in ["trials", "trial_conditions", "quality_issues",
                 "status_history", "status_changes", "summaries"]:
        db.read_parquet(str(DATA / f"{name}.parquet")).create_view(name)
    return db.execute(query, params or {}).df()


def label(column):
    """RECRUITING -> Recruiting, inside a SQL query."""
    return f"upper({column}[1]) || lower(replace({column}[2:], '_', ' '))"


def style(chart, height):
    return (chart.properties(height=height)
            .configure_view(stroke=None)
            .configure_axis(labelColor=MUTED, titleColor=MUTED, gridColor=GRID, domain=False,
                            ticks=False, labelFontSize=12, titleFontSize=12, titleFontWeight="normal")
            .configure_legend(labelColor=MUTED, labelFontSize=12, title=None, orient="top"))


all_conditions = sql("SELECT DISTINCT condition FROM trial_conditions ORDER BY 1")["condition"].tolist()
color = alt.Color("condition:N", scale=alt.Scale(domain=all_conditions, range=COLORS))
picked = st.multiselect("Conditions", all_conditions, default=all_conditions)
if not picked:
    st.info("Pick at least one condition.")
    st.stop()

here = {"picked": picked}
IN_PICKED = "nct_id IN (SELECT nct_id FROM trial_conditions WHERE list_contains($picked, condition))"

numbers = sql(f"""
    SELECT (SELECT count(*) FROM trials WHERE {IN_PICKED}) AS trials,
           (SELECT count(*) FROM trials WHERE {IN_PICKED} AND status = 'RECRUITING') AS recruiting,
           (SELECT count(*) FROM status_changes WHERE {IN_PICKED}
              AND run_date = (SELECT max(run_date) FROM status_history)) AS changes
""", here).iloc[0]
a, b, c, d = st.columns(4)
a.metric("Trials tracked", f"{numbers.trials:,}")
b.metric("Recruiting now", f"{numbers.recruiting:,}")
c.metric("Status changes, latest run", f"{numbers.changes:,}")
d.metric("Last updated", info["run_date"])

progress, search, quality = st.tabs(["Study progress", "Find a trial", "Data quality"])

with progress:
    left, right = st.columns(2)
    with left:
        st.subheader("Trials by status")
        by_status = sql(f"""SELECT {label('status')} AS status, count(*) AS trials
                            FROM trials WHERE {IN_PICKED} GROUP BY 1""", here)
        base = alt.Chart(by_status).encode(
            x=alt.X("trials:Q", axis=None),
            y=alt.Y("status:N", sort="-x", title=None, axis=alt.Axis(labelLimit=200)),
            tooltip=[alt.Tooltip("status", title="Status"), alt.Tooltip("trials", title="Trials", format=",")])
        bars = base.mark_bar(color=COLORS[0], cornerRadiusEnd=4, size=18)
        counts = base.mark_text(align="left", dx=5, color=INK).encode(text=alt.Text("trials:Q", format=","))
        st.altair_chart(style(bars + counts, 340), theme=None, width="stretch")
    with right:
        st.subheader("Trials started each year")
        by_year = sql("""SELECT condition, year(start_date) AS year, count(*) AS trials
                         FROM trials JOIN trial_conditions USING (nct_id)
                         WHERE list_contains($picked, condition)
                           AND year(start_date) BETWEEN 2005 AND year($today::DATE) - 1
                         GROUP BY ALL""", {**here, "today": info["run_date"]})
        lines = alt.Chart(by_year).mark_line(strokeWidth=2, point=alt.OverlayMarkDef(size=60)).encode(
            x=alt.X("year:Q", title=None, axis=alt.Axis(format="d", grid=False, tickMinStep=1)),
            y=alt.Y("trials:Q", title="Trials"), color=color,
            tooltip=[alt.Tooltip("condition", title="Condition"), alt.Tooltip("year", title="Year"),
                     alt.Tooltip("trials", title="Trials", format=",")])
        st.altair_chart(style(lines, 340), theme=None, width="stretch")
        st.caption("Full years only, since 2005.")

    history = sql("""SELECT run_date, condition, trials FROM status_history
                     WHERE status = 'RECRUITING' AND list_contains($picked, condition)""", here)
    if history["run_date"].nunique() > 1:
        st.subheader("Recruiting trials, week by week")
        weekly = alt.Chart(history).mark_line(strokeWidth=2, point=alt.OverlayMarkDef(size=60)).encode(
            x=alt.X("run_date:T", title=None, axis=alt.Axis(grid=False, format="%b %d")),
            y=alt.Y("trials:Q", title="Recruiting trials"), color=color,
            tooltip=[alt.Tooltip("condition", title="Condition"), alt.Tooltip("run_date:T", title="Week"),
                     alt.Tooltip("trials", title="Recruiting", format=",")])
        st.altair_chart(style(weekly, 240), theme=None, width="stretch")

    st.subheader("Recent status changes")
    changes = sql(f"""
        SELECT s.run_date::VARCHAR AS "Found on", t.title AS "Trial",
               {label('s.old_status')} AS "Was", {label('s.new_status')} AS "Now",
               'https://clinicaltrials.gov/study/' || t.nct_id AS "Link"
        FROM status_changes s JOIN trials t USING (nct_id)
        WHERE {IN_PICKED} ORDER BY s.run_date DESC, t.title LIMIT 200""", here)
    if changes.empty:
        st.write("None yet. Changes show up from the second weekly run.")
    else:
        st.dataframe(changes, hide_index=True, width="stretch",
                     column_config={"Link": st.column_config.LinkColumn(display_text="Open")})

with search:
    one, two = st.columns([2, 1])
    words = one.text_input("Search titles and sponsors")
    statuses = sql(f"SELECT DISTINCT {label('status')} AS s FROM trials ORDER BY 1")["s"].tolist()
    chosen = two.selectbox("Status", ["Any"] + statuses,
                           index=statuses.index("Recruiting") + 1 if "Recruiting" in statuses else 0)
    only_summaries = st.checkbox("Only trials with a plain-English summary")
    found = sql(f"""
        SELECT t.*, {label('t.status')} AS status_label, s.summary
        FROM trials t LEFT JOIN summaries s USING (nct_id)
        WHERE {IN_PICKED}
          AND ($status = 'Any' OR status_label = $status)
          AND contains(lower(concat_ws(' ', t.title, t.sponsor)), lower($words))
          AND (NOT $only OR s.summary IS NOT NULL)
        ORDER BY s.summary IS NULL, t.last_updated DESC NULLS LAST
    """, {**here, "status": chosen, "words": words.strip(), "only": only_summaries})
    st.caption(f"{len(found):,} trials found" + (", showing the first 25" if len(found) > 25 else "")
               + ". Summaries are written by an AI model and can be wrong. This is not medical advice.")
    for trial in found.head(25).itertuples():
        with st.container(border=True):
            st.markdown(f"**[{trial.nct_id}](https://clinicaltrials.gov/study/{trial.nct_id})**")
            st.text(trial.title)
            facts = [trial.status_label, trial.phase, trial.sponsor]
            st.caption(" · ".join(str(f).replace("_", " ") for f in facts if isinstance(f, str)))
            if isinstance(trial.summary, str):
                st.text(trial.summary)

with quality:
    st.write("Every run checks the data before it reaches this page. Trials with an invalid status are "
             "left out and repeated rows are merged. Everything else stays in, and is listed here.")
    issues = sql("SELECT check_name AS \"Check\", count(*) AS \"Issues\" FROM quality_issues GROUP BY 1 ORDER BY 2 DESC")
    st.metric("Issues found in the latest run, all conditions", f"{info['issues']:,}")
    st.dataframe(issues, hide_index=True)
    st.dataframe(sql("""SELECT check_name AS "Check", nct_id AS "Trial", detail AS "Detail",
                               'https://clinicaltrials.gov/study/' || nct_id AS "Link"
                        FROM quality_issues ORDER BY 1, 2"""),
                 hide_index=True, width="stretch",
                 column_config={"Link": st.column_config.LinkColumn(display_text="Open")})

st.caption("Data: ClinicalTrials.gov, U.S. National Library of Medicine.")
