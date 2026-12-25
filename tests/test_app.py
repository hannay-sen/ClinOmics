from pathlib import Path
from streamlit.testing.v1 import AppTest
from pipeline.run import run
from tests.make_sample import sample_rows

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def test_dashboard_opens(tmp_path, monkeypatch):
    run(sample_rows(30), tmp_path, "2026-12-21", lambda db: None, sample=True)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert not app.exception
    assert app.metric[0].value == "90"
    app.multiselect[0].set_value(["ALS"]).run()
    assert not app.exception
    assert app.metric[0].value == "30"


def test_dashboard_without_data(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert not app.exception and "No data yet" in app.info[0].value
