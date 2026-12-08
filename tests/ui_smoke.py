"""Headless smoke test of the Streamlit UI (needs requirements-ui.txt).

Not named test_*.py so the core unittest run does not need Streamlit.
Run: .venv/bin/python tests/ui_smoke.py
"""
from pathlib import Path
import json
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")
# (suite, fault, method, expected decision banner)
CASES = [
    ("Pilot", "replay", "Documented rules", "ACCEPTED"),
    ("Pilot", "ambiguous", "Documented rules", "HUMAN REVIEW"),
    ("Under-specified", "undoc_combined", "Inference rules", "HUMAN REVIEW"),
    ("Under-specified", "undoc_rename_item_pair", "Retry + fallback controller (offline)", "HUMAN REVIEW"),
    ("Held-out", "triple_items", "Retry + fallback controller (offline)", "ACCEPTED"),
]

for suite, fault, method, expected in CASES:
    at = AppTest.from_file(APP, default_timeout=120).run()
    assert not at.exception, at.exception
    at.radio(key="demo_suite").set_value(suite).run()
    faults = [o.split(":")[0] for o in at.selectbox(key="demo_fault").options]
    at.selectbox(key="demo_fault").select_index(faults.index(fault)).run()
    at.selectbox(key="demo_method").select_index(list(at.selectbox(key="demo_method").options).index(method)).run()
    at.button(key="demo_inject").click().run()
    at.button(key="demo_repair").click().run()
    assert not at.exception, at.exception
    banners = [m.value for m in [*at.success, *at.warning, *at.error]]
    assert any(expected in b for b in banners), (fault, banners)
    if expected == "ACCEPTED":
        assert any("Matches the clean report exactly." in b for b in banners), (fault, banners)
    print(f"ok  {fault:24} {method:40} {expected}")

# Old local artifacts must not hide the repository's published evidence.
at = AppTest.from_file(APP, default_timeout=120).run()
assert not at.exception, at.exception
assert at.selectbox(key='results_source').value == 'Published results'
root = Path(APP).parent / 'results'
path = root / 'verifier_quality_results.json'
quality = json.loads(path.read_text()) if path.exists() else None
if not quality or quality.get('stopped') or quality.get('complete_pools') != quality.get('expected_pools'):
    quality = json.loads((root / 'historical_quality_replay.json').read_text())
paired = [df.value for df in at.dataframe if 'Checker / N' in df.value.columns]
assert paired and int(paired[0].iloc[0]['Cases']) == next(iter(quality['summary'].values()))['cases']
live_path = root / 'live_eval_results.json'
if live_path.exists():
    live = json.loads(live_path.read_text())
    expected = f"{live['completed_cases']}/{live['expected_cases']} completed cases"
    assert any(expected in caption.value for caption in at.caption)
at.selectbox(key='results_source').set_value('Local runs').run()
assert not at.exception, at.exception
assert at.selectbox(key='results_source').value == 'Local runs'
at.selectbox(key='results_source').set_value('Published results').run()
assert not at.exception, at.exception
print('ok  published evidence stays separate from older local runs')
