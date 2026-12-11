"""Eye tracking in the A/B pairs (WebGazer, webcam): where on the screen people looked.

WebGazer estimates gaze from the webcam image in the browser, about once every 100 ms; its error is
typically 100-200 px, so it can tell the two videos apart (each about 590 x 330 px) and give coarse
positions within a video, but not single display elements per sample. All of it is exploratory.

A sample [x, y, t] is in screen pixels, t in ms since the trial started. The videos' rectangles are
taken when the trial starts; scrolling moves them, so they are shifted by the scroll log.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def tracking_ok(record: dict, min_percent_in_roi: float = 50.0) -> bool:
    """Whether the participant's calibration was good enough for the gaze analysis of the A/B
    pairs: the last validation before them (initial, after a recalibration, or the check right
    before the pairs and its recalibration, since 2026-12-11) had at least min_percent_in_roi of
    the samples within 200 px of every point."""
    before = [v for v in (record.get("eye_tracking") or {}).get("validations", [])
              if v.get("phase") in ("initial", "recalibration", "before_pairs", "recalibration_pairs")]
    return bool(before) and bool(before[-1]["percent_in_roi"]) and min(before[-1]["percent_in_roi"]) >= min_percent_in_roi


def _scroll_at(scroll: list, t: float) -> float:
    y = scroll[0][1] if scroll else 0
    for when, value in scroll:
        if when > t:
            break
        y = value
    return y


def locate(gaze: dict, sample: list) -> tuple[str | None, float | None, float | None]:
    """Which video a sample falls on ('A', 'B' or None) and where in it (0..1 from the left, top)."""
    x, y, t = sample
    if x is None or y is None:
        return None, None, None
    shift = (gaze["scroll"][0][1] if gaze.get("scroll") else 0) - _scroll_at(gaze.get("scroll") or [], t or 0)
    for video, r in (gaze.get("rects") or {}).items():
        if not r or not r.get("width") or not r.get("height"):
            continue
        u, v = (x - r["left"]) / r["width"], (y - (r["top"] + shift)) / r["height"]
        if 0 <= u <= 1 and 0 <= v <= 1:
            return video, u, v
    return None, None, None


def clip_time(gaze: dict, video: str, t: float) -> float | None:
    """Seconds into the (looping) clip at trial time t, or None if its start was not logged."""
    timing = (gaze.get("timing") or {}).get(video) or {}
    start, duration = timing.get("start_ms"), timing.get("duration_s")
    if start is None or not duration or t < start:
        return None
    return ((t - start) / 1000) % duration


def pair_gaze(pair: dict) -> dict[str, Any] | None:
    """Per A/B pair: samples, share on A, on B and elsewhere, switches between the videos, and the
    share of on-video time spent on the video the participant then preferred."""
    gaze = pair.get("gaze")
    if not gaze or not gaze.get("samples"):
        return None
    where = [locate(gaze, s)[0] for s in gaze["samples"]]
    on = [w for w in where if w]
    switches = sum(1 for a, b in zip(on, on[1:]) if a != b)
    n = len(where)
    share = {v: where.count(v) / n for v in ("A", "B")}
    chosen = pair.get("preferred_option")
    on_chosen = (on.count(chosen) / len(on)) if on and chosen in ("A", "B") else np.nan
    return {"samples": n, "share_a": share["A"], "share_b": share["B"], "share_off": 1 - share["A"] - share["B"],
            "switches": switches, "share_on_preferred": on_chosen}


def gaze_summary(records: list[dict], min_percent_in_roi: float = 50.0) -> pd.DataFrame:
    """Per property, over participants whose calibration passed: mean share of time on the videos,
    switches per pair, and the share of on-video time on the preferred video (0.5 = no bias)."""
    rows = []
    for rec in records:
        if not tracking_ok(rec, min_percent_in_roi):
            continue
        for pair in rec.get("ab", []):
            g = pair_gaze(pair)
            if g and not pair.get("catch"):
                rows.append({"pid": rec["pid"], "property": pair["property"], **g})
    columns = ["property", "pairs", "participants", "share_on_videos", "switches", "share_on_preferred"]
    if not rows:
        return pd.DataFrame(columns=columns)
    df = pd.DataFrame(rows)
    out = df.groupby("property").agg(pairs=("pid", "size"), participants=("pid", "nunique"),
                                     share_off=("share_off", "mean"), switches=("switches", "mean"),
                                     share_on_preferred=("share_on_preferred", "mean")).reset_index()
    out["share_on_videos"] = 1 - out.pop("share_off")
    return out[columns]
