import hashlib
import re
import requests
from pipeline.config import MAX_SUMMARIES_PER_RUN, OLLAMA_MODEL, OLLAMA_URL

PROMPT = """Rewrite this clinical trial description for someone with no medical training.
Rules:
- Write 2 or 3 short sentences.
- Say what is being tested, in whom, and what the researchers want to learn.
- Use only facts from the text. Do not say the treatment works and do not give advice.
- Reply with the summary only.

Title: {title}
Description: {text}
"""


def source_hash(title, text):
    """Changes only when the trial's text changes, so we never redo finished work."""
    return hashlib.sha256(f"{title}\n{text}".encode()).hexdigest()


def problem_with(summary, source):
    """A simple safety check. Returns the reason to reject a summary, or None."""
    if not 40 <= len(summary) <= 900:
        return "bad length"
    known = set(re.findall(r"\d+(?:\.\d+)?", source.replace(",", "")))
    used = set(re.findall(r"\d+(?:\.\d+)?", summary.replace(",", "")))
    if used - known:
        return f"numbers not in the source: {sorted(used - known)}"
    return None


def ask_ollama(prompt):
    response = requests.post(
        f"{OLLAMA_URL}/api/generate",
        json={"model": OLLAMA_MODEL, "prompt": prompt, "stream": False,
              "options": {"temperature": 0, "num_predict": 200}},
        timeout=300,
    )
    response.raise_for_status()
    return response.json()["response"].strip()


def add_summaries(db, limit=MAX_SUMMARIES_PER_RUN, ask=ask_ollama):
    """Summarize recruiting trials first, then the most recently updated."""
    done = dict(db.execute("SELECT nct_id, source_hash FROM summaries").fetchall())
    trials = db.execute("""
        SELECT nct_id, title, brief_summary FROM trials
        WHERE brief_summary IS NOT NULL
        ORDER BY status = 'RECRUITING' DESC, last_updated DESC NULLS LAST, nct_id
    """).fetchall()

    todo = []
    for nct_id, title, text in trials:
        digest = source_hash(title, text)
        if done.get(nct_id) != digest:
            todo.append((nct_id, title, text, digest))

    saved = 0
    for nct_id, title, text, digest in todo[:limit]:
        try:
            summary = ask(PROMPT.format(title=title, text=text[:4000]))
        except requests.RequestException as error:
            print(f"Ollama is not answering, so summaries stop here: {error}")
            break
        reason = problem_with(summary, f"{title}\n{text}")
        if reason:
            print(f"{nct_id}: summary rejected ({reason})")
            summary = None  
            saved += 1
        db.execute("DELETE FROM summaries WHERE nct_id = ?", [nct_id])
        db.execute("INSERT INTO summaries VALUES (?, ?, ?, ?)", [nct_id, digest, OLLAMA_MODEL, summary])
    print(f"Summaries: {saved} new, {max(0, len(todo) - limit)} left for later runs")
