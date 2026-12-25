import time
import requests
from pipeline.config import API_URL, PAGE_SIZE

FIELDS = [
    "NCTId", "BriefTitle", "OverallStatus", "StudyType", "Phase", "LeadSponsorName",
    "EnrollmentCount", "StartDate", "CompletionDate", "LastUpdatePostDate", "BriefSummary",
]


def get_page(params, tries=5):
    """GET one page, waiting longer after each temporary failure."""
    for attempt in range(tries):
        last_try = attempt == tries - 1
        try:
            response = requests.get(
                API_URL, params=params, timeout=60,
                headers={"User-Agent": "ClinOmics (student project)"},
            )
        except (requests.ConnectionError, requests.Timeout):
            if last_try:
                raise
        else:
            temporary = response.status_code == 429 or response.status_code >= 500
            if not temporary or last_try:
                response.raise_for_status()
                return response.json()
        time.sleep(2 ** attempt)


def flatten(study, condition):
    """Turn one nested API record into one flat row."""
    p = study.get("protocolSection", {})
    status = p.get("statusModule", {})
    design = p.get("designModule", {})
    return {
        "condition": condition,
        "nct_id": p.get("identificationModule", {}).get("nctId"),
        "title": p.get("identificationModule", {}).get("briefTitle"),
        "status": status.get("overallStatus"),
        "study_type": design.get("studyType"),
        "phase": "/".join(design.get("phases", [])) or None,
        "sponsor": p.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {}).get("name"),
        "enrollment": design.get("enrollmentInfo", {}).get("count"),
        "start_raw": status.get("startDateStruct", {}).get("date"),
        "completion_raw": status.get("completionDateStruct", {}).get("date"),
        "updated_raw": status.get("lastUpdatePostDateStruct", {}).get("date"),
        "brief_summary": p.get("descriptionModule", {}).get("briefSummary"),
    }


def fetch_condition(condition, search_text):
    """Fetch every page for one condition and return a list of rows."""
    params = {
        "query.cond": search_text,
        "fields": "|".join(FIELDS),
        "pageSize": PAGE_SIZE,
        "countTotal": "true",
    }
    rows, total = [], None
    while True:
        page = get_page(params)
        if total is None:
            total = page["totalCount"]
        rows += [flatten(study, condition) for study in page["studies"]]
        token = page.get("nextPageToken")
        if not token:
            break
        params["pageToken"] = token
        time.sleep(1)  # be polite to a free public API

    # Stop instead of saving half a dataset. A few rows of drift is normal
    # because trials can be added while we are paging.
    if total == 0 or abs(len(rows) - total) > max(5, total * 0.01):
        raise RuntimeError(f"{condition}: API reported {total} trials but sent {len(rows)}")
    print(f"{condition}: {len(rows)} trials")
    return rows
