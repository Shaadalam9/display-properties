"""The path the car really drove, from the footage, for drawing its "planned" path.

The clips are recorded drives, so where the car will be in the next seconds is known: it is
where it actually went. This module rebuilds that path per frame:

* forward distance per frame: the travelled metres the perception pipeline stores in the
  geometry (``ribbon.phase_m``, its visual odometry along the road);
* heading change per frame: from the image. When the car turns by dpsi, the whole scene
  shifts sideways by about focal x dpsi pixels. Forward motion moves points away from the
  vanishing point instead, which is small near the vanishing column, so the heading change is
  the robust (weighted) median of the sideways flow of features near that column. Road users
  (their outlines in the geometry), the car's own bonnet and burnt-in logos (pixels that do
  not change over the clip) are left out. The pipeline's own heading drifted in 8 of the 20
  clips (its check: "scene is quiet but heading drifts"), which this replaces.

Integrating both gives the car's pose per frame; the path of frame i is the car's positions
after frame i, in the car's frame at i (lateral x to the right, forward d), cut at a length.
The renderer projects it onto the road with the clip's flat-ground camera, as before.
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from avprops.common import PROJECT_ROOT

SCALE = 0.5            # flow is computed at half size (640 x 360)
CENTRE_SIGMA_PX = 160  # weight of a feature by its distance from the vanishing column (full size)


def _static_mask(cap: cv2.VideoCapture, n_frames: int, shape: tuple[int, int], samples: int = 40) -> np.ndarray:
    """Pixels that hardly change over the clip (bonnet, dashboard, burnt-in logos): True = static."""
    stack = []
    for k in np.linspace(0, n_frames - 1, samples).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(k))
        ok, frame = cap.read()
        if ok:
            stack.append(cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), shape[::-1]).astype(np.float32))
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    std = np.std(np.stack(stack), axis=0)
    return cv2.dilate((std < 6.0).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0


def _road_user_mask(frame: dict, shape: tuple[int, int]) -> np.ndarray:
    """Outlines of the detected people and vehicles of a geometry frame, at the flow's size."""
    mask = np.zeros(shape, np.uint8)
    for obj in (frame.get("persons") or []) + (frame.get("vehicles") or []):
        poly = obj.get("poly")
        if poly and len(poly) >= 3:
            cv2.fillPoly(mask, [np.round(np.asarray(poly, float) * SCALE).astype(np.int32)], 1)
        elif obj.get("box"):
            x0, y0, x1, y1 = (np.asarray(obj["box"], float) * SCALE).astype(int)
            mask[max(0, y0):y1, max(0, x0):x1] = 1
    return cv2.dilate(mask, np.ones((7, 7), np.uint8)) > 0


def heading_changes(clip: Path, geometry: list[dict], camera: dict[str, float]) -> np.ndarray:
    """Heading change (radians, to the right positive) from each frame to the next."""
    cap = cv2.VideoCapture(str(clip))
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    shape = (int(h * SCALE), int(w * SCALE))
    static = _static_mask(cap, n, shape)
    focal, u0 = camera["focal_px"] * w / 1280, camera["vanish_u"] * w / 1280
    horizon = camera["horizon_v"] * h / 720
    far = np.zeros(shape, bool)                  # far field: above the horizon and the far road
    far[: int((horizon + 40) * SCALE)] = True
    dpsi = np.zeros(max(n - 1, 0))
    ok, frame = cap.read()
    prev = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), shape[::-1]) if ok else None
    for i in range(n - 1):
        ok, frame = cap.read()
        if not ok or prev is None:
            break
        gray = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), shape[::-1])
        mask = ~static & far
        if i < len(geometry):
            mask &= ~_road_user_mask(geometry[i], shape)
        points = cv2.goodFeaturesToTrack(prev, maxCorners=500, qualityLevel=0.01, minDistance=6,
                                         mask=mask.astype(np.uint8) * 255)
        if points is not None and len(points) >= 8:
            moved, status, _ = cv2.calcOpticalFlowPyrLK(prev, gray, points, None, winSize=(21, 21), maxLevel=3)
            good = status.ravel() == 1
            p0, p1 = points.reshape(-1, 2)[good] / SCALE, moved.reshape(-1, 2)[good] / SCALE
            if len(p0) >= 8:
                # a turn shifts a point by f*dpsi*(1+((u-u0)/f)^2); undo the factor
                dx = (p1[:, 0] - p0[:, 0]) / (1 + ((p0[:, 0] - u0) / focal) ** 2)
                weight = np.exp(-((p0[:, 0] - u0) / CENTRE_SIGMA_PX) ** 2)
                order = np.argsort(dx)
                cum = np.cumsum(weight[order])
                median_dx = dx[order][np.searchsorted(cum, cum[-1] / 2)]
                dpsi[i] = -np.arctan2(median_dx, focal)   # scene moves left when the car turns right
        prev = gray
    cap.release()
    return dpsi


def _smooth(values: np.ndarray, window: int) -> np.ndarray:
    if window <= 1 or len(values) < window:
        return values
    kernel = np.ones(window) / window
    return np.convolve(np.pad(values, (window // 2, window - 1 - window // 2), mode="edge"), kernel, mode="valid")


def driven_path(clip: Path, geometry_file: Path, smooth_s: float = 0.5,
                heading_smooth_s: float | None = None) -> dict[str, Any]:
    """The car's pose per frame (x right, d forward, heading psi; metres and radians, from the
    first frame) from the footage, with the heading changes it was built from.
    ``heading_smooth_s`` (a scene setting) averages the heading changes over that many seconds
    instead: for a clip on a straight road whose path sways with short spikes of the measured
    heading (traffic crossing the middle of the picture; Cairo, Shadab 2026-12-19). A mean keeps
    the total turn, a median did not."""
    with gzip.open(geometry_file, "rt") as fh:
        rows = [json.loads(line) for line in fh]
    header, frames = rows[0], [r for r in rows[1:] if r.get("type", "frame") == "frame"]
    fps = float(header["fps"])
    phase = np.array([float((f.get("ribbon") or {}).get("phase_m") or 0.0) for f in frames])
    ds = np.clip(np.diff(phase, prepend=phase[0]), 0, None)
    dpsi = heading_changes(clip, frames, header["camera"])
    dpsi = np.concatenate([[0.0], dpsi])[:len(frames)]
    if len(dpsi) < len(frames):
        dpsi = np.pad(dpsi, (0, len(frames) - len(dpsi)))
    window = max(1, int(round(smooth_s * fps)))
    # a car that stands still does not turn: whatever sideways flow there is then comes from
    # traffic passing in front of it
    moving = _smooth(ds, window) * fps > 0.5
    dpsi = np.where(moving, dpsi, 0.0)
    if heading_smooth_s:
        dpsi = _smooth(dpsi, max(1, int(round(heading_smooth_s * fps))))
    else:
        dpsi = _smooth(dpsi, window)
    ds = _smooth(ds, max(1, window // 2))
    psi = np.cumsum(dpsi)
    x = np.cumsum(ds * np.sin(psi))
    d = np.cumsum(ds * np.cos(psi))
    return {"fps": fps, "frames": len(frames), "x": x.round(3).tolist(), "d": d.round(3).tolist(),
            "psi": psi.round(5).tolist(), "dpsi": dpsi.round(6).tolist(), "ds": ds.round(4).tolist()}


def path_ahead(pose: dict[str, Any], index: int, length_m: float, step_m: float = 0.5) -> np.ndarray | None:
    """The positions the car will drive through after frame ``index``, in the car's frame at
    that moment (lateral x right, forward d), resampled every ``step_m`` and cut at ``length_m``
    of arc. When the clip ends first, the path continues straight along the last heading."""
    x, d, psi = (np.asarray(pose[k], float) for k in ("x", "d", "psi"))
    if index >= len(x):
        return None
    rel = np.column_stack([x[index:] - x[index], d[index:] - d[index]])
    c, s = np.cos(psi[index]), np.sin(psi[index])
    local = np.column_stack([c * rel[:, 0] - s * rel[:, 1], s * rel[:, 0] + c * rel[:, 1]])
    arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(local, axis=0), axis=1))])
    if arc[-1] < length_m:   # past the end of the clip: straight on
        heading = psi[-1] - psi[index]
        extra = np.arange(step_m, length_m - arc[-1] + step_m, step_m)
        local = np.vstack([local, local[-1] + extra[:, None] * np.array([np.sin(heading), np.cos(heading)])])
        arc = np.concatenate([arc, arc[-1] + extra])
    keep = np.concatenate([[True], np.diff(arc) > 1e-6])   # standing still adds no points
    local, arc = local[keep], arc[keep]
    if len(arc) < 2:
        return None
    targets = np.arange(0.0, length_m + 1e-9, step_m)
    path = np.column_stack([np.interp(targets, arc, local[:, 0]), np.interp(targets, arc, local[:, 1])])
    return path


def trajectory_file(clip: Path | str) -> Path:
    """Where the driven path of a clip is stored."""
    return PROJECT_ROOT / "data" / "trajectory" / f"{Path(clip).stem}.json"


def load_trajectory(clip: Path | str | None) -> dict[str, Any] | None:
    if not clip:
        return None
    path = trajectory_file(clip)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
