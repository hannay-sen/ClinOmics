import json
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import pandas as pd

from pipeline.config import CONDITIONS
from pipeline.fetch import fetch_condition
from pipeline.summarize import add_summaries

ROOT = Path(__file__).resolve().parent.parent
RAW_COLUMNS = ["condition", "nct_id", "title", "status", "study_type", "phase", "sponsor",
               "enrollment", "start_raw", "completion_raw", "updated_raw", "brief_summary"]


def load_raw(db, rows):
    frame = pd.DataFrame(rows, columns=RAW_COLUMNS)
    frame["enrollment"] = pd.to_numeric(frame["enrollment"]).astype("Int64")
    text_columns = [c for c in RAW_COLUMNS if c != "enrollment"]
    db.register("frame", frame)
    db.execute("CREATE TABLE raw_trials AS SELECT enrollment, "
               + ", ".join(f"CAST({c} AS VARCHAR) AS {c}" for c in text_columns) + " FROM frame")
    db.unregister("frame")


def load_saved(db, data_dir, table, columns):
    """Create a table and refill it from last week's Parquet file, if there is one."""
    db.execute(f"CREATE TABLE {table} ({columns})")
    path = data_dir / f"{table}.parquet"
    if path.exists():
        db.execute(f"INSERT INTO {table} SELECT * FROM read_parquet(?)", [str(path)])


def record_history(db, data_dir, today):
    """Save today's status counts and list every trial whose status changed."""
    load_saved(db, data_dir, "status_history",
               "run_date DATE, condition VARCHAR, status VARCHAR, trials BIGINT")
    db.execute("DELETE FROM status_history WHERE run_date = ?", [today])
    db.execute("""INSERT INTO status_history
                  SELECT ?::DATE, condition, status, count(*)
                  FROM trials JOIN trial_conditions USING (nct_id) GROUP BY ALL""", [today])

    load_saved(db, data_dir, "status_changes",
               "run_date DATE, nct_id VARCHAR, old_status VARCHAR, new_status VARCHAR")
    previous = data_dir / "trials.parquet"
    if previous.exists():
        db.execute("""INSERT INTO status_changes
                      SELECT ?::DATE, t.nct_id, old.status, t.status
                      FROM trials t JOIN read_parquet(?) old USING (nct_id)
                      WHERE t.status <> old.status""", [today, str(previous)])


def export(db, data_dir):
    # The long official description stays out to keep the repo small.
    queries = {
        "trials": "SELECT * EXCLUDE (brief_summary) FROM trials ORDER BY nct_id",
        "trial_conditions": "SELECT * FROM trial_conditions ORDER BY ALL",
        "quality_issues": "SELECT * FROM quality_issues ORDER BY ALL",
        "status_history": "SELECT * FROM status_history ORDER BY ALL",
        "status_changes": "SELECT * FROM status_changes ORDER BY ALL",
        "summaries": "SELECT * FROM summaries ORDER BY nct_id",
    }
    for name, query in queries.items():
        path = str(data_dir / f"{name}.parquet").replace("'", "''")
        db.execute(f"COPY ({query}) TO '{path}' (FORMAT parquet, COMPRESSION zstd)")


def run(rows, data_dir=ROOT / "data", today=None, summarize=add_summaries, sample=False):
    data_dir = Path(data_dir)
    data_dir.mkdir(exist_ok=True)
    today = today or datetime.now(timezone.utc).date().isoformat()

    db = duckdb.connect()  # in memory: rebuilt from scratch each run
    load_raw(db, rows)
    db.execute((ROOT / "sql/build.sql").read_text())
    for statement in duckdb.extract_statements((ROOT / "sql/checks.sql").read_text()):
        uses_today = "today" in statement.named_parameters
        db.execute(statement, {"today": today} if uses_today else None)
    record_history(db, data_dir, today)
    load_saved(db, data_dir, "summaries",
               "nct_id VARCHAR, source_hash VARCHAR, model VARCHAR, summary VARCHAR")
    summarize(db)
    export(db, data_dir)

    info = {
        "run_date": today,
        "sample": sample,
        "trials": db.execute("SELECT count(*) FROM trials").fetchone()[0],
        "issues": db.execute("SELECT count(*) FROM quality_issues").fetchone()[0],
        "issues_by_check": dict(db.execute(
            "SELECT check_name, count(*) FROM quality_issues GROUP BY 1 ORDER BY 2 DESC").fetchall()),
        "summaries": db.execute("SELECT count(summary) FROM summaries").fetchone()[0],
    }
    (data_dir / "run_info.json").write_text(json.dumps(info, indent=2) + "\n")
    print(json.dumps(info, indent=2))
    return info


if __name__ == "__main__":
    all_rows = []
    for name, search_text in CONDITIONS.items():
        all_rows += fetch_condition(name, search_text)
    run(all_rows)
