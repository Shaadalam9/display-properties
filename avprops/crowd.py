"""Read the crowdsourced data and turn it into one record per participant.

The experiment sends batches of jsPsych rows to the server, which stores each batch as
one document ``{"data": [rows]}`` in the MongoDB collection ``entries`` (or, without a
database, as one line of data/entries.jsonl). A ``mongoexport`` of the collection has
the same shape, one document per line, or a JSON array with ``--jsonArray``.

Rows are grouped by ``worker_code``; a row sent twice is kept once. Every row carries a
``task`` field set in public/js/experiment.js, which decides how it is read.

Each document also holds the participant's IP address (``ip``), added by the server. It is
only used to find people who took part more than once (analysis.apply_exclusions keeps the
first participant of each address), after which ``mask_ips`` replaces the addresses with
placeholders (0.0.0.1, 0.0.0.2, ...), as in bazilinskyy/text-crowdsourced, so that no
output holds them.
"""

from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path
from typing import Any, Iterable


def read_documents(path: Path) -> list[dict]:
    """Documents of a mongoexport (lines or a JSON array) or of data/entries.jsonl."""
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    if text.startswith("["):
        return json.loads(text)
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def read_rows(paths: Iterable[Path]) -> list[dict]:
    rows = []
    for path in paths:
        for doc in read_documents(path):
            data = doc.get("data", [])
            ip = doc.get("ip")
            # what the server added to the batch: its session token's ID and start time and the
            # time the batch arrived, by the server's clock (app.js)
            server = {f"server_{k}": doc[k] for k in ("session", "started", "received") if doc.get(k) is not None}
            for row in data if isinstance(data, list) else [data]:
                row = dict(row, ip=ip) if ip and "ip" not in row else row
                rows.append(dict(row, **server) if server else row)
    return rows


def mask_ips(records: list[dict]) -> None:
    """Replace each IP address by a placeholder, the same one for the same address, numbered
    in order of arrival."""
    masked: dict[str, str] = {}
    for rec in sorted(records, key=lambda r: r.get("arrival", 0)):
        if rec.get("ip"):
            rec["ip"] = masked.setdefault(rec["ip"], f"0.0.0.{len(masked) + 1}")


def download(uri: str, out: Path) -> None:
    """Export the ``entries`` collection with mongoexport (as in ehmi-vehicles)."""
    if not uri:
        raise SystemExit("download_data is on but mongodb_uri is empty in secret")
    if shutil.which("mongoexport") is None:
        raise SystemExit("mongoexport is not installed (MongoDB Database Tools)")
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["mongoexport", "--uri", uri, "--collection", "entries", "--type", "json", "--out", str(out)],
                   check=True)


def _rt(row: dict) -> int | None:
    return None if row.get("rt") is None else int(row["rt"])


def _gaze(t: dict) -> dict:
    """An A/B trial's eye tracking: samples [x, y, t] (screen pixels, ms since the trial started),
    the screen rectangle of each video when the trial started, the scroll log [t, scrollY] and when
    each video started playing."""
    def rect(r):
        return {k: r.get(k) for k in ("left", "top", "width", "height")} if r else None
    targets = t.get("webgazer_targets") or {}
    return {"samples": [[s.get("x"), s.get("y"), s.get("t")] for s in t.get("webgazer_data") or []],
            "rects": {"A": rect(targets.get("#video-a")), "B": rect(targets.get("#video-b"))},
            "scroll": t.get("scroll_log") or [[0, 0]],
            "timing": t.get("video_timing") or {}}


def rows_to_records(rows: list[dict], attention_max_wrong: int) -> list[dict[str, Any]]:
    """Group jsPsych rows by participant into the record format the analysis reads."""
    by_worker: dict[str, dict[int, dict]] = {}
    arrival: dict[str, int] = {}  # order in which participants' first rows reached the server
    for row in rows:
        code = row.get("worker_code")
        if code is None or row.get("trial_index") is None:
            continue
        by_worker.setdefault(code, {})[int(row["trial_index"])] = row
        arrival.setdefault(code, len(arrival))

    records = []
    for code, indexed in by_worker.items():
        trials = [indexed[i] for i in sorted(indexed)]
        first = trials[0]
        record: dict[str, Any] = {
            "pid": code,
            "arrival": arrival[code],
            "ip": next((t["ip"] for t in trials if t.get("ip")), None),
            "study_id": first.get("study_id"),
            "design_generated_at": first.get("design_generated_at"),
            "debug": any(bool(t.get("debug")) for t in trials),
            "platform": first.get("platform", ""),
            "campaign": first.get("campaign", ""),
            "prolific_study_id": first.get("prolific_study_id", ""),
            "prolific_session_id": first.get("prolific_session_id", ""),
            "consent": False,
            "demographics": {},
            "open_question": None,
            "questionnaires": {},
            "comprehension": [],
            "bws": [],
            "ab": [],
            "eye_tracking": {"camera_ok": None, "validations": []},
            "wanted_info": {},
            "final_comment": "",
            "finished": False,
        }
        attention = []
        for t in trials:
            task = t.get("task")
            response = t.get("response") or {}
            if task == "instructions" and "bws_version" in t:
                record["bws_version"] = t["bws_version"]
                record["plan_index"] = t.get("plan_index")
                # the session's assignments as logged when it started, to check against what it did
                record["logged_plan"] = {"ab": t.get("ab_plan") or [], "comprehension": t.get("comprehension_plan") or []}
            elif task == "consent":
                record["consent"] = response.get("consent") == "Yes"
                # separate consent for the colour vision question (health data); without it the
                # question is not asked and colour vision is unknown
                record["consent_colour_vision"] = response.get("consent_colour_vision") == "Yes"
            elif task == "demographics":
                record["demographics"].update(response)
            elif task == "open_question":
                # text, and the examples ticked (hints; sessions before 2026-12-11 had text only)
                record["open_question"] = {"scene": t.get("scene"), "text": response.get("open", ""),
                                           "hints": list(response.get("hints") or []),
                                           "rt_ms": _rt(t), "hidden": bool(t.get("hidden"))}
            elif task == "wanted_info":
                # per kind of information: no / maybe / yes / always
                record["wanted_info"] = dict(response)
            elif task == "bws":
                record["bws"].append({"trial": t["trial"], "items": t["items"], "best": t["best"],
                                      "worst": t["worst"], "rt_ms": _rt(t), "hidden": bool(t.get("hidden"))})
            elif task == "ab":
                record["ab"].append({key: t.get(key) for key in (
                    "index", "property", "scene", "a_level", "b_level", "noticed", "preferred_option",
                    "preferred_level", "preference", "importance", "ratings", "high_variant")}
                    | {"catch": bool(t.get("catch")), "rt_ms": _rt(t), "hidden": bool(t.get("hidden")),
                       "replays": t.get("replays")}
                    | ({"gaze": _gaze(t)} if t.get("webgazer_data") is not None else {}))
            elif task == "camera":
                # the camera check stores {camera_ok: true} as its value, or camera_ok false itself
                record["eye_tracking"]["camera_ok"] = bool(t.get("camera_ok", (t.get("value") or {}).get("camera_ok")))
            elif task == "validate":
                # per validation point: share of gaze samples within roi_radius (200 px) of it, and
                # the distance of the gaze centroid from it
                # (a point without gaze samples counts as 0% and has no offset)
                offsets = [round(math.hypot(o["x"], o["y"]), 1) if o and o.get("x") is not None and o.get("y") is not None
                           else None for o in t.get("average_offset") or []]
                record["eye_tracking"]["validations"].append({
                    "phase": t.get("phase"),
                    "percent_in_roi": [float(x) if x is not None else 0.0 for x in t.get("percent_in_roi") or []],
                    "offset_px": offsets})
            elif task == "questionnaire":
                # survey-likert stores the index of the chosen label; store 1..n
                record["questionnaires"].setdefault(t["questionnaire"], {}).update(
                    {item: int(index) + 1 for item, index in response.items()})
            elif task == "comprehension":
                record["comprehension"].append({key: t.get(key) for key in (
                    "index", "scene", "property", "level", "high_variant", "answer", "correct")}
                    | {"rt_ms": _rt(t), "hidden": bool(t.get("hidden")), "replays": t.get("replays")}
                    | ({"gaze_samples": t.get("webgazer_data")} if t.get("webgazer_data") is not None else {}))
            elif task == "attention":
                attention.append(bool(t.get("correct")))
            elif task == "final":
                record["final_comment"] = response.get("comment", "")
                record["finished"] = True
        wrong = attention.count(False)
        record["attention"] = {"shown": len(attention), "wrong": wrong, "passed": wrong <= attention_max_wrong}
        # the server's view of the session: how many session tokens the rows came with (a real
        # session has one) and how long it took from opening the study to the last stored batch
        sessions = {t["server_session"] for t in trials if t.get("server_session")}
        started = [t["server_started"] for t in trials if t.get("server_started") is not None]
        received = [t["server_received"] for t in trials if t.get("server_received") is not None]
        record["server_sessions"] = len(sessions) if sessions else None
        record["server_minutes"] = (round((max(received) - min(started)) / 60000, 2)
                                    if started and received else None)
        records.append(record)
    return records


def plan_mismatches(record: dict[str, Any], design: dict[str, Any] | None = None) -> list[str]:
    """Where a session's record differs from the plan it logged when it started (empty when it
    matches field for field): its A/B pairs in order, its comprehension clips and, with the design,
    its BWS trials. A front end and an analysis that drifted apart show up here."""
    logged = record.get("logged_plan") or {}
    problems = []
    pairs = sorted(record.get("ab", []), key=lambda p: p.get("index", 0))
    if len(pairs) != len(logged.get("ab", [])):
        problems.append(f"{len(pairs)} A/B pairs, plan has {len(logged.get('ab', []))}")
    for k, (done, planned) in enumerate(zip(pairs, logged.get("ab", []))):
        for key in ("property", "scene", "a_level", "b_level", "high_variant", "catch"):
            if done.get(key) != planned.get(key) and not (key == "catch" and not done.get(key) and not planned.get(key)):
                problems.append(f"pair {k}: {key} {done.get(key)!r}, plan {planned.get(key)!r}")
    done_c = sorted(record.get("comprehension", []), key=lambda c: c.get("index", 0))  # shown in random order
    if len(done_c) != len(logged.get("comprehension", [])):
        problems.append(f"{len(done_c)} comprehension clips, plan has {len(logged.get('comprehension', []))}")
    for k, (done, planned) in enumerate(zip(done_c, logged.get("comprehension", []))):
        for key in ("scene", "property", "level", "high_variant"):
            if done.get(key) != planned.get(key):
                problems.append(f"comprehension {k}: {key} {done.get(key)!r}, plan {planned.get(key)!r}")
    if design is not None and record.get("bws_version") is not None:
        expected = design["bws"]["versions"][record["bws_version"]]
        shown = [t["items"] for t in sorted(record.get("bws", []), key=lambda t: t["trial"])]
        if shown != expected[:len(shown)] or len(shown) != len(expected):
            problems.append("BWS trials differ from the logged version")
    return problems
