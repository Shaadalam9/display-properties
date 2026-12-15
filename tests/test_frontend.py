"""The front end and the Python side agree (review by Mark Colley, "equivalence plan").

* A golden trace (tests/fixtures/golden_trace.jsonl, recorded with tests/frontend.py from the
  real experiment in a headless browser) is parsed into a complete record that matches the plan
  it logged, has every field simulate.py writes, and goes through the analysis.
* The live tests run the current front end again (so a change to it is checked at once), and
  once more with failing and delayed saves: every trial must still be stored.
"""

import json
import time
import urllib.error
import urllib.request

import pytest

from avprops.analysis import analyse
from avprops.common import load_config, load_properties
from avprops.crowd import plan_mismatches, read_rows, rows_to_records
from tests.frontend import TRACE, available, run_session, server, server_available

CONFIG = load_config()


def record_from(path):
    records = rows_to_records(read_rows([path]), CONFIG["attention_max_wrong"])
    assert len(records) == 1
    return records[0]


def assert_complete(record):
    """A whole session, as the plan it logged says, with every field the simulator writes."""
    import simulate
    design = json.loads((TRACE.parents[2] / "public" / "design.json").read_text())
    assert record["finished"] and record["consent"]
    assert record["attention"]["shown"] >= 5 and record["attention"]["passed"]
    assert plan_mismatches(record) == []
    assert len(record["importance"]) == len(design["properties"])
    simulated = rows_to_records([row for doc in simulate.simulate(design, 1, 0, CONFIG)[0] for row in doc["data"]],
                                CONFIG["attention_max_wrong"])[0]
    assert set(simulated) <= set(record), f"missing in the real record: {set(simulated) - set(record)}"
    for part in ("importance", "ab", "comprehension"):
        missing = set(simulated[part][0]) - set(record[part][0])
        assert not missing, f"{part}: fields the simulator writes but the front end does not: {missing}"
    for key in ("age", "nationality", "country_residence", "gender", "colour_vision_deficiency"):
        assert key in record["demographics"]
    assert record["open_question"]["hints"] and record["open_question"]["text"]
    assert record["wanted_info"] and set(record["wanted_info"].values()) <= {"no", "maybe", "yes", "always"}


def test_golden_trace_is_a_complete_session_that_follows_its_plan():
    record = record_from(TRACE)
    assert_complete(record)
    assert record["server_sessions"] == 1 and record["consent_colour_vision"]
    result = analyse([dict(record, debug=False)], load_properties(CONFIG), CONFIG)
    assert result["n_records"] == 1 and len(result["summary"]) == len(load_properties(CONFIG))


browser = pytest.mark.skipif(bool(available()), reason=available() or "browser available")


@browser
def test_live_session_matches_its_plan(tmp_path):
    data = tmp_path / "entries.jsonl"
    with server(data) as url:
        screens = run_session(url, "livecheck")
    assert screens.count("rating") == 17 and screens.count("pair") == 17
    record = record_from(data)
    assert_complete(record)
    assert record["server_sessions"] == 1 and record["server_minutes"] is not None


@browser
def test_eye_tracking_session_with_a_fake_camera(tmp_path):
    """With eye tracking on (Chromium's fake camera, no face, so no gaze estimates): the camera is
    checked, WebGazer and its face-mesh model load, calibration runs before the first video and
    the validations run (initial, recalibration, the check before the pairs and its recalibration,
    midway), gaze is recorded from the first video on, and the session completes."""
    data = tmp_path / "entries.jsonl"
    with server(data) as url:
        screens = run_session(url, "eyecheck", eye_tracking=True, timeout_s=480)
    assert "camera" in screens and "calibrate" in screens and screens.count("pair") == 17
    record = record_from(data)
    assert_complete(record)
    eye = record["eye_tracking"]
    assert eye["camera_ok"] is True
    assert [v["phase"] for v in eye["validations"]] == ["initial", "recalibration", "before_pairs",
                                                         "recalibration_pairs", "midway"]
    assert screens.index("calibrate") < screens.index("video")   # calibrated before the first video
    assert all("gaze_samples" in c for c in record["comprehension"])
    assert all(len(v["percent_in_roi"]) == 5 for v in eye["validations"])
    for pair in record["ab"]:
        gaze = pair["gaze"]
        assert set(gaze["rects"]) == {"A", "B"} and all(r and r["width"] > 0 for r in gaze["rects"].values())
        assert gaze["scroll"] and isinstance(gaze["samples"], list)


@browser
def test_saves_survive_network_faults(tmp_path):
    calls = {"n": 0}

    def flaky(route, request):
        calls["n"] += 1
        if calls["n"] <= 3:                       # the first save fails on all three attempts
            route.fulfill(status=500, body="down")
            return
        if '"task":"final"' in (request.post_data or ""):
            time.sleep(3)                         # the last save is slow, the page must wait for it
        route.continue_()

    data = tmp_path / "entries.jsonl"
    with server(data) as url:
        run_session(url, "faultcheck", route=flaky)
    record = record_from(data)
    indices = sorted({row["trial_index"] for row in read_rows([data])})
    assert indices == list(range(indices[-1] + 1)), "trials are missing"
    assert record["finished"] and record["consent"]


def post(url, rows, token=None):
    headers = {"Content-Type": "application/json"} | ({"X-Session": token} if token is not None else {})
    request = urllib.request.Request(url + "/experiment-data", data=json.dumps(rows).encode(), headers=headers)
    try:
        return urllib.request.urlopen(request, timeout=5).status
    except urllib.error.HTTPError as err:
        return err.code


@pytest.mark.skipif(bool(server_available()), reason=server_available() or "server available")
def test_server_refuses_saves_without_a_valid_session(tmp_path):
    data = tmp_path / "entries.jsonl"
    rows = [{"worker_code": "fake", "trial_index": 0, "task": "final"}]
    with server(data) as url:
        token = json.loads(urllib.request.urlopen(url + "/session", timeout=5).read())["token"]
        session_id, started, signature = token.split(".")
        forged = f"{session_id}.{int(started) - 1}.{signature}"            # changed start time
        other = f"{'0' * 24}.{started}.{signature}"                       # another session ID
        assert [post(url, rows), post(url, rows, ""), post(url, rows, "x.y.z"),
                post(url, rows, forged), post(url, rows, other)] == [403] * 5
        assert not data.exists() or not data.read_text().strip()
        assert post(url, rows, token) == 200
    doc = json.loads(data.read_text())
    assert doc["session"] == session_id and doc["started"] == int(started) and doc["received"] >= int(started)


@pytest.mark.skipif(bool(server_available()), reason=server_available() or "server available")
def test_each_campaign_has_its_own_plan_counter(tmp_path):
    """One recruitment campaign per participant region (Mark Colley, 2026-12-05): each starts at
    plan 0, unknown or missing campaigns share one counter, and debug sessions take no plan."""
    def plan(url, query=""):
        return json.loads(urllib.request.urlopen(f"{url}/session{query}", timeout=5).read())["plan"]
    with server(tmp_path / "entries.jsonl") as url:
        got = [plan(url, "?campaign=sas"), plan(url, "?campaign=sas"), plan(url, "?campaign=eca"),
               plan(url), plan(url, "?campaign=nonsense"), plan(url, "?campaign=sas&debug=true"),
               plan(url, "?campaign=sas")]
    assert got == [0, 1, 0, 0, 1, None, 2]
