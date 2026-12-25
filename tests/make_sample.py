import random
import shutil

from pipeline.config import CONDITIONS
from pipeline.run import ROOT, run
from pipeline.summarize import add_summaries

STATUSES = ["COMPLETED"] * 9 + ["RECRUITING"] * 4 + ["ACTIVE_NOT_RECRUITING", "TERMINATED",
            "NOT_YET_RECRUITING", "WITHDRAWN", "UNKNOWN", "UNKNOWN"]


def sample_rows(n=300):
    rng = random.Random(7)
    rows = []
    for c, condition in enumerate(CONDITIONS):
        for i in range(n):
            status = rng.choice(STATUSES)
            start = rng.randint(2006, 2022) if status in ("COMPLETED", "UNKNOWN") else rng.randint(2022, 2026)
            rows.append({
                "condition": condition, "nct_id": f"NCT9{c}{i:06d}",
                "title": f"Made-up study {i} of drug X in {condition}", "status": status,
                "study_type": "INTERVENTIONAL", "phase": rng.choice(["PHASE1", "PHASE2", "PHASE3", None]),
                "sponsor": f"Sample Sponsor {i % 9}", "enrollment": rng.randint(10, 500),
                "start_raw": rng.choice([f"{start}-03", f"{start}-06-15", f"{start}-09-01"]) if i % 40 else None,
                "completion_raw": f"{start + 3}-12" if i % 25 else None,
                "updated_raw": f"2026-{rng.randint(1, 11):02d}-10",
                "brief_summary": f"This made-up study tests drug X in people with {condition}.",
            })
    return rows


if __name__ == "__main__":
    folder = ROOT / "sample_data"
    shutil.rmtree(folder, ignore_errors=True)

    def fake_summaries(db):
        add_summaries(db, ask=lambda prompt: "Sample summary: researchers are testing a made-up drug in volunteers.")

    rows = sample_rows()
    for week, today in enumerate(["2026-12-07", "2026-12-14", "2026-12-21"]):
        recruiting = [r for r in rows if r["status"] == "RECRUITING"]
        for row in recruiting[: week * 6]:
            row["status"] = "ACTIVE_NOT_RECRUITING"
        run(rows, folder, today, fake_summaries, sample=True)
