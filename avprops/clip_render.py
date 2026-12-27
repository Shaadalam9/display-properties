"""Render the study's video stimuli with every display property as a parameter.

The stimuli are real dashcam clips with an explanation overlay drawn on top. The
overlay is drawn here, from per-frame geometry, so each property of the display can
be set on its own and the low and high clip of a pair differ in that property only.

The geometry is one JSON line per frame, written by extract_geometry.py (or by any
other pipeline that produces the same fields):

    <tag>_geometry.jsonl.gz   line 0: header (clip_video, fps, width, height, camera
                              constants); then one line per frame: the planned-path
                              centreline, the pedestrians and vehicles (mask polygon,
                              box, distance, track id, score), the explanation ramp and
                              label text; extract_geometry.py adds "others" (detected
                              road users the vehicle does not react to) and "conf"
    <tag>_occlusion.mp4       grayscale map; 255 = something in front of the road

Rendering needs no GPU and no models. ``Style`` holds every parameter, with neutral
defaults; each property's low and high level in study/properties.json is a set of
overrides of that baseline.
"""

from __future__ import annotations

import gzip
import json
import shutil
import subprocess
import tempfile
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Any, Iterator

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

def _hex(code: str) -> tuple[int, int, int]:
    return tuple(int(code[i:i + 2], 16) for i in (1, 3, 5))


# The four palettes of the preference study this one feeds (palette_id 0-3), with their
# colours as RGB: "target" fills, outlines and marks road users, "trajectory" draws the
# path, "highlight" is the accent (the warning icon), "second" marks vehicles when
# class_colours is on (default: the accent; violet in the standard palette, whose orange
# accent was hard to tell from the yellow), "label_text"/"label_background" the text panels. "far" is where the path's
# uncertainty gradient ends (and the low end of the confidence bar); the palettes define none.
# It is a neutral light grey, not red: red reads as danger rather than as "less certain"
# (review by Mark Colley, 2026-11-09).
FAR = _hex("#D0D0D0")
PALETTES = {
    0: {"name": "automotive_standard", "target": _hex("#FFDC00"), "trajectory": _hex("#5AC8F5"),
        "highlight": _hex("#FFA000"), "label_text": _hex("#FFFFFF"), "label_background": _hex("#000000"),
        "far": FAR, "second": _hex("#A64DFF")},
    1: {"name": "accessibility_okabe_ito", "target": _hex("#56B4E9"), "trajectory": _hex("#009E73"),
        "highlight": _hex("#E69F00"), "label_text": _hex("#111111"), "label_background": _hex("#F0E442"),
        "far": FAR},
    2: {"name": "minimalist_hud", "target": _hex("#E0E0E0"), "trajectory": _hex("#48CAE4"),
        "highlight": _hex("#90E0EF"), "label_text": _hex("#FFFFFF"), "label_background": _hex("#222222"),
        "far": FAR},
    3: {"name": "high_saliency", "target": _hex("#FF0055"), "trajectory": _hex("#CCFF00"),
        "highlight": _hex("#FF0055"), "label_text": _hex("#FFFFFF"), "label_background": _hex("#000000"),
        "far": FAR},
}

HIGHLIGHT_STYLES = ("outline", "fill", "box")
SCOPES = ("relevant", "all")


@dataclass(frozen=True)
class Style:
    """Every renderable parameter. Defaults are the neutral baseline of the study.
    trajectory_alpha, mask_alpha, background_dim_alpha and palette_id have the ranges and
    defaults of the preference study's parameter space; the other defaults come from the
    literature review (e.g. marker size: the expert mean in Jansen et al., CHI 2025)."""

    # planned path
    trajectory_alpha: float = 0.55          # path opacity, 0-1; 0 = no path
    path_half_width_m: float = 0.6          # half of the band's width on the road
    path_length_m: float = 20.0             # how far ahead the path is drawn
    path_chevrons: bool = False             # direction arrows on the band
    path_motion: bool = False               # arrows flow forward
    path_uncertainty: float = 0.0           # 0 = one hue; 1 = full gradient to "far" with distance
    chevron_spacing_m: float = 4.0
    chevron_length_m: float = 1.6
    chevron_speed_mps: float = 5.0
    manoeuvre_cue: bool = False             # icon + text for the next manoeuvre
    # road users
    mask_alpha: float = 0.14                # road-user mask opacity, 0-0.7
    highlight_style: str = "fill"           # outline | fill | box
    highlight_scope: str = "relevant"       # relevant | all
    class_colours: bool = False             # pedestrians and vehicles in different hues
    marker_size: float = 0.15               # marker above pedestrians, x box height; 0 = none
    predicted_paths: bool = False           # where moving road users are heading (2 s)
    distance_labels: bool = False
    # explanation and vehicle state
    explanation_detail: int = 0             # 0 none, 1 icon, 2 why, 3 how + why
    confidence_indicator: int = 0           # 0 none, 1 label, 2 bar
    status_opacity: float = 0.0             # mode/speed panel; 0 = none
    panel_position: str = "top"             # top | bottom, for the explanation panel
    # timing
    show_when: str = "needed"               # needed (follows the explanation ramp) | always
    lead_time_s: float = 0.0                # overlay appears this much before the ramp
    fade_s: float = 0.5                     # 0 = instant on/off
    # appearance (fixed in the study, kept as parameters)
    background_dim_alpha: float = 0.06      # darkening of the rest of the scene, 0-0.4
    palette_id: int = 0                     # PALETTES key, 0-3
    contrast: float = 0.0                   # dark halo behind elements
    text_scale: float = 1.0

    @classmethod
    def from_overrides(cls, base: "Style", overrides: dict[str, Any]) -> "Style":
        unknown = set(overrides) - STYLE_PARAMETERS
        if unknown:
            raise ValueError(f"unknown style parameter(s): {', '.join(sorted(unknown))}")
        style = replace(base, **overrides)
        style.validate()
        return style

    def validate(self) -> None:
        if self.palette_id not in PALETTES:
            raise ValueError(f"unknown palette_id {self.palette_id!r}")
        for name, top in (("trajectory_alpha", 1.0), ("mask_alpha", 0.7), ("background_dim_alpha", 0.4)):
            if not 0.0 <= getattr(self, name) <= top:
                raise ValueError(f"{name} must be within 0-{top}")
        if self.highlight_style not in HIGHLIGHT_STYLES:
            raise ValueError(f"highlight_style must be one of {HIGHLIGHT_STYLES}")
        if self.highlight_scope not in SCOPES:
            raise ValueError(f"highlight_scope must be one of {SCOPES}")
        if self.show_when not in ("needed", "always") or self.panel_position not in ("top", "bottom"):
            raise ValueError("show_when must be needed|always and panel_position top|bottom")


STYLE_PARAMETERS = {f.name for f in fields(Style)}


def style_dict(style: Style) -> dict[str, Any]:
    return asdict(style)


# ---------------------------------------------------------------- geometry input

@dataclass
class Geometry:
    header: dict[str, Any]
    frames: list[dict[str, Any]]
    occlusion_path: Path | None

    @property
    def fps(self) -> float:
        return float(self.header.get("fps") or 30.0)

    @property
    def size(self) -> tuple[int, int]:
        return int(self.header["width"]), int(self.header["height"])


def _scale_geometry(header: dict[str, Any], frames: list[dict[str, Any]], factor: float) -> None:
    """Scale every pixel coordinate in place (distances in metres stay as they are)."""
    header["width"] = int(round(header["width"] * factor / 2) * 2)
    header["height"] = int(round(header["height"] * factor / 2) * 2)
    for key in ("horizon_v", "vanish_u", "focal_px"):
        header["camera"][key] *= factor
    for frame in frames:
        ribbon = frame.get("ribbon") or {}
        if ribbon.get("centre"):
            ribbon["centre"] = (np.asarray(ribbon["centre"], float) * factor).tolist()
        for key in ("near_v", "far_v"):
            if ribbon.get(key) is not None:
                ribbon[key] *= factor
        for d in frame.get("persons", []) + frame.get("vehicles", []):
            d["box"] = [v * factor for v in d["box"]]
            if d.get("poly"):
                d["poly"] = (np.asarray(d["poly"], float) * factor).tolist()


def read_geometry(path: Path, max_width: int = 1280) -> Geometry:
    """Read a geometry dump. One made at a larger size (e.g. from 4K footage) is scaled
    down to max_width, so every stimulus is rendered at the same size."""
    opener = gzip.open if path.suffix == ".gz" else open
    header, frames = None, []
    with opener(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                record = json.loads(line)
                if record.get("type") == "header":
                    header = record
                elif record.get("type") == "frame":
                    frames.append(record)
    if header is None or not frames:
        raise ValueError(f"{path}: no header or no frames (an interrupted extraction?)")
    frames.sort(key=lambda r: r["i"])
    if max_width and int(header["width"]) > max_width:
        _scale_geometry(header, frames, max_width / int(header["width"]))
    occlusion_path = None
    if header.get("occlusion_video"):
        named = Path(header["occlusion_video"])
        beside = path.parent / named.name  # the dump may have been copied elsewhere
        occlusion_path = named if named.exists() else (beside if beside.exists() else None)
    return Geometry(header, frames, occlusion_path)


# ---------------------------------------------------------------- camera model

class Camera:
    """Flat-ground pinhole model with the clip's calibrated constants."""

    def __init__(self, header: dict[str, Any]):
        cam = header["camera"]
        self.horizon = float(cam["horizon_v"])
        self.vanish = float(cam["vanish_u"])
        self.focal = float(cam["focal_px"])
        self.height = float(cam["cam_height_m"])

    def to_ground(self, uv: np.ndarray) -> np.ndarray:
        """Pixels (N, 2) below the horizon -> ground (lateral x, forward d) in metres."""
        d = self.focal * self.height / np.maximum(uv[:, 1] - self.horizon, 1e-3)
        return np.column_stack([(uv[:, 0] - self.vanish) * d / self.focal, d])

    def to_image(self, xd: np.ndarray) -> np.ndarray:
        d = np.maximum(xd[:, 1], 0.5)
        return np.column_stack([self.vanish + self.focal * xd[:, 0] / d, self.horizon + self.focal * self.height / d])


def _arc(ground: np.ndarray) -> np.ndarray:
    return np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(ground, axis=0), axis=1))])


def path_on_ground(camera: Camera, ribbon: dict[str, Any] | None, length_m: float) -> np.ndarray | None:
    """The centreline on the ground, ordered near to far, cut at length_m of arc."""
    if not ribbon:
        return None
    centre = np.asarray(ribbon.get("centre") or [], dtype=float)
    if centre.ndim != 2 or len(centre) < 2:
        return None
    centre = centre[centre[:, 1] > camera.horizon + 1]
    if len(centre) < 2:
        return None
    if not ribbon.get("ordered"):
        centre = centre[np.argsort(-centre[:, 1])]  # row convention: nearest row first
    ground = camera.to_ground(centre)
    keep = _arc(ground) <= length_m
    return ground[keep] if keep.sum() >= 2 else None


def _extend_path(ground: np.ndarray, length_m: float, step_m: float = 1.0, min_reach_m: float = 8.0,
                 max_angle_deg: float = 12.0) -> tuple[np.ndarray, np.ndarray]:
    """The path continued straight on to ``length_m`` past where the lane detection stops.
    The detection often reaches only a few metres ahead (no visible lane lines, traffic in
    front), which made the planned path short or blink. It continues along the heading of
    its last 5 m when it saw at least ``min_reach_m`` of road (that heading clamped to
    +-``max_angle_deg``), else straight ahead. Returns the points and a weight per point:
    1 where detected, 0.05 where continued, so detected neighbours win in the smoothing."""
    arc = _arc(ground)
    weight = np.ones(len(ground))
    if arc[-1] >= length_m:
        return ground, weight
    heading = np.array([0.0, 1.0])
    if arc[-1] >= min_reach_m:
        back = ground[np.searchsorted(arc, arc[-1] - 5.0)]
        v = ground[-1] - back
        if np.linalg.norm(v) > 1e-6 and v[1] > 0:
            angle = np.clip(np.arctan2(v[0], v[1]), -np.radians(max_angle_deg), np.radians(max_angle_deg))
            heading = np.array([np.sin(angle), np.cos(angle)])
    steps = np.arange(step_m, length_m - arc[-1] + step_m, step_m)
    extra = ground[-1] + steps[:, None] * heading
    return np.vstack([ground, extra]), np.concatenate([weight, np.full(len(extra), 0.05)])


def _normals(ground: np.ndarray) -> np.ndarray:
    tangent = np.gradient(ground, axis=0)
    tangent /= np.maximum(np.linalg.norm(tangent, axis=1, keepdims=True), 1e-6)
    return np.column_stack([tangent[:, 1], -tangent[:, 0]])


# ---------------------------------------------------------------- drawing helpers

def _font(size: float) -> ImageFont.ImageFont:
    return ImageFont.load_default(size=max(8, int(round(size))))


def _mask(shape: tuple[int, int], draw) -> np.ndarray:
    """A uint8 mask (255 = covered) drawn by ``draw``."""
    m = np.zeros(shape, np.uint8)
    draw(m)
    return m


def _occlude(mask: np.ndarray, occlusion: np.ndarray | None) -> np.ndarray:
    """Hide the parts of a mask that something in front of the road covers."""
    if occlusion is None:
        return mask
    return (mask.astype(np.float32) * (1 - occlusion)).astype(np.uint8)


def _halo(mask: np.ndarray, contrast: float) -> np.ndarray:
    if contrast <= 0:
        return np.zeros_like(mask)
    k = 1 + 2 * max(1, int(round(4 * contrast)))
    return cv2.subtract(cv2.dilate(mask, np.ones((k, k), np.uint8)), mask)


class Overlay:
    """A colour + alpha layer the size of the frame, composited at the end. Each paint
    touches only the bounding box of its mask, which keeps a frame cheap to draw."""

    def __init__(self, width: int, height: int):
        self.colour = np.zeros((height, width, 3), np.float32)
        self.alpha = np.zeros((height, width), np.float32)

    def paint(self, mask: np.ndarray, rgb, opacity: float) -> None:
        if opacity <= 0:
            return
        x, y, w, h = cv2.boundingRect(mask)
        if w == 0 or h == 0:
            return
        roi = (slice(y, y + h), slice(x, x + w))
        a = (mask[roi].astype(np.float32) * (float(opacity) / 255.0))[..., None]
        rgb = np.asarray(rgb, np.float32)
        colour = rgb[roi] if rgb.ndim == 3 else rgb
        self.colour[roi] = self.colour[roi] * (1 - a) + colour * a
        self.alpha[roi] = self.alpha[roi] + a[..., 0] * (1 - self.alpha[roi])


# ---------------------------------------------------------------- renderer

def _riding(box, wheels) -> bool:
    """On a two-wheeler: a two-wheeler's box overlaps the person sideways (a third of their
    width: riders are often seen half behind their scooter) and starts below the person's top
    and not far below their box, and reaches lower than the person. In dense traffic the
    scooter in front often hides a rider's legs, so the person's box may end above the
    scooter's (Hanoi, 2026-12-22)."""
    x0, y0, x1, y1 = box
    h = y1 - y0
    for wx0, wy0, wx1, wy1 in wheels:
        overlap = max(0, min(x1, wx1) - max(x0, wx0))
        if overlap > 0.3 * (x1 - x0) and y0 < wy0 < y1 + 0.5 * h and wy1 > y1 and wy1 < y1 + 2.5 * h:
            return True
    return False


def _inside(box: np.ndarray, other: np.ndarray) -> float:
    """Share of ``box``'s area that lies inside ``other`` (boxes as x0, y0, x1, y1)."""
    w = max(0.0, min(box[2], other[2]) - max(box[0], other[0]))
    h = max(0.0, min(box[3], other[3]) - max(box[1], other[1]))
    return w * h / max(1.0, (box[2] - box[0]) * (box[3] - box[1]))


class ClipRenderer:
    """Draws the display over a clip, frame by frame, for one style."""

    def __init__(self, geometry: Geometry, scene: dict[str, Any] | None = None):
        self.geometry = geometry
        self.scene = scene or {}
        # the scene's camera wins over the one stored with the geometry, so a calibration
        # can be corrected in scenes.json without extracting the geometry again
        self.camera = Camera({"camera": self.scene["camera"]} if self.scene.get("camera") else geometry.header)
        self.width, self.height = geometry.size
        self.fps = geometry.fps
        # the planned path is the path the car really drove next (the clips are recorded
        # drives; avprops/trajectory.py, extract_trajectory.py); clips without it fall back
        # to the lane detected in each frame
        from avprops.trajectory import load_trajectory
        self._pose = load_trajectory(self.scene.get("clip"))
        if self._pose is not None and self._pose["frames"] != len(geometry.frames):
            raise ValueError(f"{self.scene.get('id')}: trajectory has {self._pose['frames']} frames, "
                             f"the geometry {len(geometry.frames)}; run extract_trajectory.py again")
        self._relevant_vehicles = self._vehicle_relevance()
        self._speed = self._speed_track()
        self._confidence = self._confidence_track()
        self._riders = self._rider_tracks()
        self._tracks = self._track_positions()
        self._markers = self._marker_tracks()
        self._paths = self._smoothed_paths() if self._pose is None else None

    # --- per-clip tracks

    def _smoothed_paths(self, smooth_s: float = 0.2, max_length_m: float = 80.0) -> list[np.ndarray | None]:
        """The planned path per frame, smoothed over time. The lane detection behind it
        wobbles from frame to frame, so a path drawn from each frame alone trembles. Each
        frame keeps its own distances ahead; the sideways position at each distance is the
        mean over the frames within +-``smooth_s`` (centred, so it does not lag)."""
        raw = [path_on_ground(self.camera, f.get("ribbon"), max_length_m) for f in self.geometry.frames]
        raw = [_extend_path(g, max_length_m) if g is not None else None for g in raw]
        half = max(1, int(round(smooth_s * self.fps)))
        out: list[np.ndarray | None] = []
        for i, item in enumerate(raw):
            if item is None:
                out.append(None)
                continue
            ground, _ = item
            d = ground[:, 1]
            xs, ws = [], []
            for j in range(max(0, i - half), min(len(raw), i + half + 1)):
                if raw[j] is None:
                    continue
                other, weight = raw[j]
                order = np.argsort(other[:, 1])
                xs.append(np.interp(d, other[order, 1], other[order, 0], left=np.nan, right=np.nan))
                ws.append(np.interp(d, other[order, 1], weight[order], left=0.0, right=0.0))
            xs, ws = np.vstack(xs), np.vstack(ws)
            ws = np.where(np.isnan(xs), 0.0, ws)
            total = ws.sum(axis=0)
            x = np.where(total > 0, (np.nan_to_num(xs) * ws).sum(axis=0) / np.maximum(total, 1e-9), np.nan)
            out.append(np.column_stack([np.where(np.isnan(x), ground[:, 0], x), d]))
        return out

    def _path(self, index: int, length_m: float) -> np.ndarray | None:
        """The path of a frame, cut at length_m of arc: where the car drove next, or else the
        smoothed lane centre."""
        if self._pose is not None:
            from avprops.trajectory import path_ahead
            ground = path_ahead(self._pose, index, length_m)
            if ground is None:
                return None
            ground = ground[ground[:, 1] > 1.0]   # nothing under the camera itself
            return ground if len(ground) >= 2 else None
        ground = self._paths[index]
        if ground is None:
            return None
        keep = _arc(ground) <= length_m
        return ground[keep] if keep.sum() >= 2 else None

    def _marker_tracks(self, smooth_s: float = 0.15, gap_s: float = 0.3) -> dict[int, list[dict]]:
        """Pedestrian markers per frame, smoothed along each track. The detector's box jitters
        from frame to frame and sometimes misses a frame, so a marker drawn on the raw box
        jumps and blinks. Per track: gaps up to ``gap_s`` are filled by linear interpolation,
        then centre, top and scale are averaged over a centred window of +-``smooth_s`` (a
        centred window does not lag behind steady movement). Untracked detections (no tid)
        are drawn raw in ``_draw_highlights``."""
        raw: dict[int, dict[int, tuple[np.ndarray, dict]]] = {}
        for idx, f in enumerate(self.geometry.frames):
            for det in self._pedestrians(f):
                tid = int(det.get("tid", -1))
                if tid < 0:
                    continue
                x0, y0, x1, y1 = det["box"]
                px_per_m = self.camera.focal / max(5.0, float(det["dist"])) if det.get("dist") else (y1 - y0) / 1.7
                raw.setdefault(tid, {})[idx] = (np.array([(x0 + x1) / 2, y0, px_per_m], float), det)
        half, gap = max(1, int(round(smooth_s * self.fps))), max(1, int(round(gap_s * self.fps)))
        markers: dict[int, list[dict]] = {}
        for tid, track in raw.items():
            idxs = sorted(track)
            values = {i: track[i][0] for i in idxs}
            dets = {i: track[i][1] for i in idxs}
            for a, b in zip(idxs, idxs[1:]):
                if 1 < b - a <= gap:
                    for i in range(a + 1, b):
                        w = (i - a) / (b - a)
                        values[i] = (1 - w) * values[a] + w * values[b]
                        dets[i] = dets[a]
            for i in values:
                window = [values[j] for j in range(i - half, i + half + 1) if j in values]
                cx, top, px_per_m = np.mean(window, axis=0)
                markers.setdefault(i, []).append({"cx": cx, "top": top, "px_per_m": px_per_m, "det": dets[i]})
        for i, marks in markers.items():
            # one marker per person: a second, partial box of the same person (only the legs,
            # found as a track of its own) lies mostly inside the larger box
            boxes = [np.array(m["det"]["box"], float) for m in marks]
            area = [max(1.0, (b[2] - b[0]) * (b[3] - b[1])) for b in boxes]
            markers[i] = [m for k, m in enumerate(marks) if not any(
                area[j] > area[k] and _inside(boxes[k], boxes[j]) > 0.6 for j in range(len(marks)))]
        return markers

    def _speed_track(self) -> np.ndarray:
        """km/h per frame from the travelled-metres phase (``ribbon.phase_m``), when the geometry has it."""
        phases = [(f.get("ribbon") or {}).get("phase_m") for f in self.geometry.frames]
        if len(phases) < 2 or any(p is None for p in phases):
            return np.full(len(phases), np.nan)
        speed = np.clip(np.gradient(np.asarray(phases, float)) * self.fps * 3.6, 0, None)
        k = max(1, int(self.fps))
        return np.convolve(speed, np.ones(k) / k, mode="same")

    def _confidence_track(self) -> np.ndarray:
        """Detection confidence of the road users the vehicle reacts to, smoothed over 1 s."""
        values, last = [], 1.0
        for f in self.geometry.frames:
            scores = [float(d.get("conf", d.get("score", 1.0))) for d in self._relevant(f)]
            last = float(np.mean(scores)) if scores else last
            values.append(last)
        k = max(1, int(self.fps))
        padded = np.pad(np.asarray(values), (k, k), mode="edge")
        return np.convolve(padded, np.ones(k) / k, mode="same")[k:-k]

    def _track_positions(self) -> dict[int, dict[int, np.ndarray]]:
        """Ground position (x, d) of every tracked road user, per frame."""
        tracks: dict[int, dict[int, np.ndarray]] = {}
        for idx, f in enumerate(self.geometry.frames):
            for det in self._everyone(f):
                tid = int(det.get("tid", -1))
                if tid < 0:
                    continue
                x0, _, x1, y1 = det["box"]
                if y1 <= self.camera.horizon + 2:
                    continue
                tracks.setdefault(tid, {})[idx] = self.camera.to_ground(np.array([[(x0 + x1) / 2, y1]], float))[0]
        return tracks

    # --- which road users

    def _relevant(self, frame: dict) -> list[dict]:
        index = int(frame["i"])
        return ([dict(d, kind="person") for d in frame.get("persons") or []]
                + [dict(d, kind="vehicle") for k, d in enumerate(frame.get("vehicles") or [])
                   if d.get("relevant") or (index, k) in self._relevant_vehicles])

    def _vehicle_relevance(self, corridor_m: float = 2.5, reach_m: float = 30.0, ahead_s: float = 3.0,
                           hold_s: float = 0.5) -> set[tuple[int, int]]:
        """Vehicles that matter to the car: (frame, index in the frame's vehicles). With the
        driven path known, a vehicle matters when the point where it meets the road lies within
        corridor_m of the path the car takes in the next reach_m. A tracked vehicle is marked
        from ahead_s before it first matters (so its highlight does not come late, once the car
        is already close) until hold_s after it last does. Without a driven path: none (the
        geometry's own "relevant" flags still count)."""
        if self._pose is None:
            return set()
        from avprops.trajectory import path_ahead
        hits: dict[int | tuple, list[int]] = {}
        frames = self.geometry.frames
        for index, frame in enumerate(frames):
            vehicles = frame.get("vehicles") or []
            if not vehicles:
                continue
            path = path_ahead(self._pose, index, reach_m)
            if path is None:
                continue
            for k, d in enumerate(vehicles):
                x0, y0, x1, y1 = d["box"]
                if y1 <= self.camera.horizon + 2:
                    continue
                ground = self.camera.to_ground(np.array([[0.5 * (x0 + x1), y1]], float))[0]
                half = 0.5 * (x1 - x0) * ground[1] / self.camera.focal   # half the vehicle's width
                gap = np.min(np.hypot(path[:, 0] - ground[0], path[:, 1] - ground[1])) - half
                if gap <= corridor_m and ground[1] <= reach_m:
                    hits.setdefault(int(d["tid"]) if d.get("tid", -1) >= 0 else (index, k), []).append(index)
        ahead, hold = int(round(ahead_s * self.fps)), int(round(hold_s * self.fps))
        out: set[tuple[int, int]] = set()
        for track, seen in hits.items():
            if isinstance(track, tuple):
                out.add(track)
                continue
            first, last = max(0, min(seen) - ahead), min(len(frames) - 1, max(seen) + hold)
            for index in range(first, last + 1):
                for k, d in enumerate(frames[index].get("vehicles") or []):
                    if d.get("tid") == track:
                        out.add((index, k))
        return out

    def _everyone(self, frame: dict) -> list[dict]:
        persons = [dict(d, kind="person") for d in frame.get("persons") or []]
        vehicles = [dict(d, kind="vehicle") for d in frame.get("vehicles") or []]
        others = [dict(d, kind=d.get("kind", "vehicle" if d.get("cls") not in ("person", "bicycle") else "person"))
                  for d in frame.get("others") or []]
        return persons + vehicles + others

    def _rider_tracks(self, share: float = 0.3) -> set[int]:
        """Tracks of people seen riding a two-wheeler in at least ``share`` of their frames: in
        dense traffic the scooter under a rider is often hidden or missed for a while, and the
        rider should not turn into a pedestrian then."""
        seen: dict[int, int] = {}
        rides: dict[int, int] = {}
        for frame in self.geometry.frames:
            everyone = self._everyone(frame)
            wheels = self._wheels(everyone)
            for d in everyone:
                tid = int(d.get("tid", -1))
                if d["kind"] != "person" or tid < 0:
                    continue
                seen[tid] = seen.get(tid, 0) + 1
                rides[tid] = rides.get(tid, 0) + _riding(d["box"], wheels)
        return {tid for tid, n in seen.items() if rides.get(tid, 0) >= share * n}

    @staticmethod
    def _wheels(everyone: list[dict]) -> list:
        # two-wheeler class names of both geometry sources ("bike"/"moto" or COCO's names)
        return [d["box"] for d in everyone if d.get("cls") in ("bicycle", "motorcycle", "bike", "moto")]

    def _pedestrians(self, frame: dict) -> list[dict]:
        """People on foot: detected persons that are not riding a bicycle or motorcycle (see
        ``_riding``; a track that rides for a good part of the clip counts as a rider throughout)
        and not sitting in a vehicle."""
        everyone = self._everyone(frame)
        wheels = self._wheels(everyone)
        riders = self._riders

        height = self.height
        bodies = [d["box"] for d in everyone if d["kind"] == "vehicle" and d.get("cls") not in
                  ("bicycle", "motorcycle", "bike", "moto")]

        def seated(box) -> bool:
            """Inside a car, bus, truck or rickshaw: within its box, head below its top and feet
            well above where it meets the road (a person on foot in front of it stands lower).
            When the vehicle runs off the bottom of the picture, where it meets the road is not
            seen: then the person's box must lie almost wholly inside the vehicle's."""
            x0, y0, x1, y1 = box
            for vx0, vy0, vx1, vy1 in bodies:
                overlap = max(0, min(x1, vx1) - max(x0, vx0))
                if y0 < vy0 - 0.05 * (vy1 - vy0):
                    continue
                if vy1 >= height - 3:
                    if overlap > 0.8 * (x1 - x0):
                        return True
                elif overlap > 0.6 * (x1 - x0) and y1 <= vy1 - 0.1 * (vy1 - vy0):
                    return True
            return False

        return [d for d in everyone if d["kind"] == "person" and d.get("cls", "person") == "person"
                and not _riding(d["box"], wheels) and int(d.get("tid", -1)) not in riders
                and not seated(d["box"])]

    def _shown(self, frame: dict, style: Style) -> list[dict]:
        return self._relevant(frame) if style.highlight_scope == "relevant" else self._everyone(frame)

    # --- timing

    def visibility(self, style: Style) -> np.ndarray:
        """Overlay strength per frame (0..1) after show_when, lead time and fade. The event
        window is the scene's ``event_s`` when given, else the ramp stored in the geometry."""
        if self.scene.get("event_s"):
            t0, t1 = self.scene["event_s"]
            ramp = np.asarray([float(t0 <= f["i"] / self.fps <= t1) for f in self.geometry.frames])
        else:
            ramp = np.asarray([float(f.get("ramp", 1.0)) for f in self.geometry.frames])
        if style.show_when == "always":
            on = np.ones_like(ramp)
        else:
            on = (ramp > 0.05).astype(float)
            lead = int(round(style.lead_time_s * self.fps))
            if lead > 0:
                on = np.array([on[i:i + lead + 1].max() for i in range(len(on))])
            # in a clip whose event comes late, the display is on by 2 s into the video, not
            # only a few seconds before the end (it came too late; review, 2026-12-11)
            if "start_s" in self.scene and on.any():
                latest = int(round((float(self.scene["start_s"]) + 2.0) * self.fps))
                first = int(np.argmax(on > 0))
                if first > latest:
                    on[latest:first] = 1.0
        n = int(round(style.fade_s * self.fps))
        if n > 1 and len(on) > 0:
            on = np.convolve(np.pad(on, (n, n), mode="edge"), np.ones(n) / n, mode="same")[n:-n]
        return np.clip(on, 0, 1)

    # --- layers

    def _draw_path(self, ov: Overlay, frame: dict, style: Style, pal: dict, index: int, occlusion) -> None:
        if style.trajectory_alpha <= 0:
            return
        ground = self._path(index, style.path_length_m)
        if ground is None:
            return
        shape = (self.height, self.width)
        normal = _normals(ground)
        left = self.camera.to_image(ground - normal * style.path_half_width_m)
        right = self.camera.to_image(ground + normal * style.path_half_width_m)
        band = _mask(shape, lambda m: cv2.fillPoly(
            m, [np.vstack([left, right[::-1]]).round().astype(np.int32)], 255, cv2.LINE_AA))
        band = _occlude(band, occlusion)
        ov.paint(_halo(band, style.contrast), (0, 0, 0), 0.6 * style.contrast)

        if style.path_uncertainty > 0:
            # colour along the path: near = path hue, far = "far" hue, by image row
            rows = np.arange(self.height, dtype=np.float32)
            # the path starts below the picture: the gradient starts where it comes into view
            near_v, far_v = min(left[0, 1], self.height), left[-1, 1]
            t = np.clip((near_v - rows) / max(near_v - far_v, 1.0), 0, 1) * style.path_uncertainty
            colour = (np.outer(1 - t, pal["trajectory"]) + np.outer(t, pal["far"]))[:, None, :]
            ov.paint(band, np.broadcast_to(colour, (self.height, self.width, 3)), style.trajectory_alpha)
        else:
            ov.paint(band, pal["trajectory"], style.trajectory_alpha)

        if style.path_chevrons:
            phase = 0.0
            if style.path_motion:
                phase = float((frame.get("ribbon") or {}).get("phase_m", 0.0)) + index / self.fps * style.chevron_speed_mps
            arc = _arc(ground)
            marks = []
            for s in np.arange(style.chevron_spacing_m - phase % style.chevron_spacing_m, arc[-1] - style.chevron_length_m,
                               style.chevron_spacing_m):
                at = lambda a, col: np.interp(a, arc, col)  # noqa: E731
                tip = np.array([at(s + style.chevron_length_m, ground[:, 0]), at(s + style.chevron_length_m, ground[:, 1])])
                base = np.array([at(s, ground[:, 0]), at(s, ground[:, 1])])
                side = np.array([at(s, normal[:, 0]), at(s, normal[:, 1])])
                w = style.path_half_width_m * 0.9
                pts = np.array([base - side * w, tip, base + side * w, base + (tip - base) * 0.45])
                marks.append(self.camera.to_image(pts).round().astype(np.int32))
            if marks:
                chev = _mask(shape, lambda m: cv2.fillPoly(m, marks, 255, cv2.LINE_AA))
                chev = _occlude(chev, occlusion)
                ov.paint(chev, (255, 255, 255), min(1.0, style.trajectory_alpha + 0.2))

    def _colour_for(self, det: dict, style: Style, pal: dict):
        return pal.get("second", pal["highlight"]) if style.class_colours and det["kind"] == "vehicle" else pal["target"]

    def _draw_highlights(self, ov: Overlay, frame: dict, style: Style, pal: dict, index: int = 0) -> list[dict]:
        shape = (self.height, self.width)
        shown = self._shown(frame, style)
        thick = max(2, int(round(self.height / 120)))   # outlines stay visible in the delivered size
        for det in shown:
            colour = self._colour_for(det, style, pal)
            x0, y0, x1, y1 = (int(v) for v in det["box"])
            poly = np.asarray(det.get("poly") or [], dtype=float)
            has_poly = poly.ndim == 2 and poly.shape[1:] == (2,) and len(poly) >= 3
            pts = poly.round().astype(np.int32) if has_poly else np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], np.int32)
            if style.mask_alpha > 0:
                if style.highlight_style == "fill":
                    m = _mask(shape, lambda m: cv2.fillPoly(m, [pts], 255, cv2.LINE_AA))
                    opacity = style.mask_alpha
                elif style.highlight_style == "outline":
                    # the same opacity as a fill: outline vs fill compares the style, not the strength
                    m = _mask(shape, lambda m: cv2.polylines(m, [pts], True, 255, thick, cv2.LINE_AA))
                    opacity = style.mask_alpha
                else:
                    m = _mask(shape, lambda m: cv2.rectangle(m, (x0, y0), (x1, y1), 255, thick, cv2.LINE_AA))
                    opacity = min(1.0, style.mask_alpha * 2)
                ov.paint(_halo(m, style.contrast), (0, 0, 0), 0.6 * style.contrast)
                ov.paint(m, colour, opacity)
        if style.marker_size > 0:
            # markers go on every pedestrian, whichever road users are highlighted; tracked
            # ones follow the smoothed track (see _marker_tracks), untracked ones the raw box
            marks = list(self._markers.get(index, []))
            for det in self._pedestrians(frame):
                if int(det.get("tid", -1)) < 0:
                    x0, y0, x1, y1 = det["box"]
                    px_per_m = self.camera.focal / max(5.0, float(det["dist"])) if det.get("dist") else (y1 - y0) / 1.7
                    marks.append({"cx": (x0 + x1) / 2, "top": y0, "px_per_m": px_per_m, "det": det})
            for mark in marks:
                # marker_size is read as the marker's radius in metres, so it shrinks with
                # distance like a real object; closer than 5 m it stops growing
                r = max(2, int(round(style.marker_size * mark["px_per_m"])))
                centre = (int(round(mark["cx"])), int(round(mark["top"])) - r - 4)
                m = _mask(shape, lambda m: cv2.circle(m, centre, r, 255, -1, cv2.LINE_AA))
                ov.paint(_halo(m, max(style.contrast, 0.3)), (0, 0, 0), 0.5)
                ov.paint(m, self._colour_for(mark["det"], style, pal), 0.95)
        return shown

    def _sideways_speed(self, tid: int, index: int, max_mps: float = 15.0) -> float | None:
        """Sideways speed (m/s) of a road user over the last second, or None when its track is
        too short or jumps. Earlier positions are moved into the car's present frame with the
        driven path, so that the car's own turning is not taken for movement of the others."""
        track, window = self._tracks.get(tid, {}), int(round(self.fps))
        seen = [i for i in range(index - window, index + 1) if i in track]
        if index not in track or len(seen) < 0.7 * window:
            return None
        ground = np.array([track[i] for i in seen], float)
        if self._pose is not None:
            x, d, psi = (np.asarray(self._pose[k], float) for k in ("x", "d", "psi"))
            turn = psi[seen]
            world = np.column_stack([x[seen] + np.cos(turn) * ground[:, 0] + np.sin(turn) * ground[:, 1],
                                     d[seen] - np.sin(turn) * ground[:, 0] + np.cos(turn) * ground[:, 1]])
            rel = world - [x[index], d[index]]
            ground = np.column_stack([np.cos(psi[index]) * rel[:, 0] - np.sin(psi[index]) * rel[:, 1],
                                      np.sin(psi[index]) * rel[:, 0] + np.cos(psi[index]) * rel[:, 1]])
        t = (np.array(seen) - index) / self.fps
        speed, offset = np.polyfit(t, ground[:, 0], 1)
        off_line = float(np.sqrt(np.mean((ground[:, 0] - (speed * t + offset)) ** 2)))
        if abs(speed) > max_mps or off_line > 0.5 + 0.1 * abs(speed):   # a jump of the track, not movement
            return None
        return float(speed)

    def _draw_predictions(self, ov: Overlay, frame_index: int, style: Style, pal: dict, shown: list[dict]) -> None:
        if not style.predicted_paths:
            return
        arrows = []
        for det in shown:
            tid = int(det.get("tid", -1))
            # Only sideways movement: distances to others are too coarse for a speed along the road.
            speed = self._sideways_speed(tid, frame_index)
            if speed is None or abs(speed) < 0.5:
                continue
            now = self._tracks[tid][frame_index]
            if now[1] > 40.0:
                continue
            ends = self.camera.to_image(np.array([now, now + [2.0 * speed, 0.0]]))
            ends[:, 1] = np.minimum(ends[:, 1], 0.96 * self.height)   # feet below the picture: keep it in view
            if abs(ends[1, 0] - ends[0, 0]) > 12:
                arrows.append(ends)
        if arrows:
            thick = max(3, int(round(self.height / 130)))

            def draw(m):
                for start, end in arrows:
                    side = np.sign(end[0] - start[0])
                    head = min(4.0 * thick, 0.6 * abs(end[0] - start[0]))
                    neck = (end[0] - side * head, end[1])
                    cv2.line(m, tuple(int(round(v)) for v in start), tuple(int(round(v)) for v in neck), 255, thick, cv2.LINE_AA)
                    tip = np.array([end, [neck[0], end[1] - 0.6 * head], [neck[0], end[1] + 0.6 * head]])
                    cv2.fillPoly(m, [tip.round().astype(np.int32)], 255, cv2.LINE_AA)

            mask = _mask((self.height, self.width), draw)
            ov.paint(_halo(mask, 0.5), (0, 0, 0), 0.5)
            ov.paint(mask, (255, 255, 255), 0.95)

    def _dim_mask(self, frame: dict, style: Style, index: int = 0) -> np.ndarray:
        keep = np.zeros((self.height, self.width), np.uint8)
        for det in self._shown(frame, style):
            x0, y0, x1, y1 = (int(v) for v in det["box"])
            cv2.rectangle(keep, (x0 - 6, y0 - 6), (x1 + 6, y1 + 6), 255, -1)
        ground = self._path(index, style.path_length_m) if style.trajectory_alpha > 0 else None
        if ground is not None:
            n = _normals(ground)
            w = style.path_half_width_m + 0.5
            pts = np.vstack([self.camera.to_image(ground - n * w), self.camera.to_image(ground + n * w)[::-1]])
            cv2.fillPoly(keep, [pts.round().astype(np.int32)], 255)
        return 1.0 - cv2.GaussianBlur(keep, (0, 0), 12).astype(np.float32) / 255.0

    def _draw_text(self, image: Image.Image, frame: dict, style: Style, pal: dict, shown, index: int,
                   strength: float) -> None:
        draw = ImageDraw.Draw(image, "RGBA")
        unit = self.height / 720 * style.text_scale
        a = int(round(255 * strength))

        def boxed(xy, text, size, anchor="la", panel_alpha=170):
            font = _font(size)
            box = draw.textbbox(xy, text, font=font, anchor=anchor)
            pad = int(size * 0.4)
            draw.rounded_rectangle((box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad), radius=pad,
                                   fill=pal["label_background"] + (int(round(panel_alpha * strength)),))
            draw.text(xy, text, font=font, fill=pal["label_text"] + (a,), anchor=anchor)
            return box

        if style.distance_labels:
            for det in shown:
                if det.get("dist") is not None:
                    x0, y0, x1, _ = det["box"]
                    boxed(((x0 + x1) / 2, y0 - 14 * unit), f"{float(det['dist']):.0f} m", 18 * unit, "md")

        panel_y = 36 * unit if style.panel_position == "top" else self.height - 110 * unit
        if style.explanation_detail >= 1:
            why, how = self.scene.get("why", ""), self.scene.get("how", "")
            text = {2: why, 3: f"{how}: {why[:1].lower() + why[1:]}" if how and why else why}.get(
                style.explanation_detail, "")
            icon = 34 * unit
            cx = self.width / 2 - (draw.textlength(text, font=_font(28 * unit)) / 2 + icon * 0.8 if text else 0)
            cy = panel_y + icon / 2
            # warning icon: a rounded triangle with an exclamation mark
            tri = [(cx, cy - icon / 2), (cx + icon / 2, cy + icon / 2), (cx - icon / 2, cy + icon / 2)]
            draw.polygon(tri, fill=pal["highlight"] + (a,))
            draw.text((cx, cy + icon * 0.12), "!", font=_font(icon * 0.6), fill=(0, 0, 0, a), anchor="mm")
            if text:
                boxed((cx + icon * 0.9, cy), text, 28 * unit, "lm")

        if style.manoeuvre_cue and self.scene.get("manoeuvre"):
            text = self.scene["manoeuvre"]
            x, y = 40 * unit, panel_y + (60 * unit if style.explanation_detail else 0)
            # one dark panel behind the icon and the text: the icon alone is lost against the sky
            length = draw.textlength(text, font=_font(24 * unit))
            draw.rounded_rectangle((x - 6 * unit, y - 4 * unit, x + 64 * unit + length + 12 * unit, y + 48 * unit),
                                   radius=10 * unit, fill=pal["label_background"] + (int(round(170 * strength)),))
            draw.text((x + 56 * unit, y + 22 * unit), text, font=_font(24 * unit), fill=pal["label_text"] + (a,), anchor="lm")
            d = -1 if "left" in text.lower() else 1 if "right" in text.lower() else 0
            cx, cy, s = x + 24 * unit, y + 22 * unit, 18 * unit
            if "stop" in text.lower() or "wait" in text.lower():
                draw.regular_polygon((cx, cy, s), 8, rotation=22.5, fill=(220, 40, 40, a))
            elif d == 0:
                draw.polygon([(cx, cy - s), (cx + s * .7, cy), (cx + s * .25, cy), (cx + s * .25, cy + s),
                              (cx - s * .25, cy + s), (cx - s * .25, cy), (cx - s * .7, cy)], fill=pal["trajectory"] + (a,))
            else:
                draw.polygon([(cx + d * s, cy), (cx, cy - s * .7), (cx, cy - s * .25), (cx - d * s, cy - s * .25),
                              (cx - d * s, cy + s * .25), (cx, cy + s * .25), (cx, cy + s * .7)], fill=pal["trajectory"] + (a,))

        if style.status_opacity > 0:
            speed = self._speed[index] if index < len(self._speed) else np.nan
            if np.isnan(speed) and self.scene.get("speed_kmh") is not None:
                speed = float(self.scene["speed_kmh"])
            text = "AUTOMATED" + ("" if np.isnan(speed) else f"   {speed:.0f} km/h")
            boxed((40 * unit, self.height - 36 * unit), text, 22 * unit, "ld", int(255 * style.status_opacity))

        if style.confidence_indicator:
            c = float(self._confidence[index]) if index < len(self._confidence) else 1.0
            x1, y1 = self.width - 40 * unit, self.height - 36 * unit
            if style.confidence_indicator == 1:
                boxed((x1, y1), "Confident" if c >= 0.6 else "Uncertain", 22 * unit, "rd")
            else:
                # titled in plain words, with its two ends named, so a passenger can read it without
                # knowing what "confidence" means here (Shadab, 2026-12-27; titled "Confidence" before)
                w, h = 180 * unit, 14 * unit
                boxed((x1, y1 - h - 10 * unit), "How sure the car is", 18 * unit, "rd")
                draw.rounded_rectangle((x1 - w, y1 - h, x1, y1), radius=h / 2, fill=(0, 0, 0, int(a * 0.65)))   # dark, so a grey (low) bar shows
                colour = pal["trajectory"] if c >= 0.6 else pal["far"]
                draw.rounded_rectangle((x1 - w, y1 - h, x1 - w + max(h, w * c), y1), radius=h / 2, fill=colour + (a,))
                ends = _font(13 * unit)
                for x, text, anchor in ((x1 - w, "Unsure", "la"), (x1, "Sure", "ra")):
                    draw.text((x, y1 + 5 * unit), text, font=ends, fill=pal["label_text"] + (a,), anchor=anchor,
                              stroke_width=max(1, int(2 * unit)), stroke_fill=pal["label_background"] + (a,))

    # --- frame

    def render_frame(self, image_bgr: np.ndarray, index: int, style: Style, strength: float,
                     occlusion: np.ndarray | None = None) -> np.ndarray:
        if strength <= 0:
            return image_bgr
        frame = self.geometry.frames[index]
        pal = PALETTES[style.palette_id]
        out = image_bgr.astype(np.float32)
        if style.background_dim_alpha > 0:
            out *= 1 - (self._dim_mask(frame, style, index) * style.background_dim_alpha * strength)[..., None]
        ov = Overlay(self.width, self.height)
        self._draw_path(ov, frame, style, pal, index, occlusion)
        shown = self._draw_highlights(ov, frame, style, pal, index)
        self._draw_predictions(ov, index, style, pal, shown)
        a = (ov.alpha * strength)[..., None]
        out = out * (1 - a) + ov.colour[..., ::-1] * a
        out = np.clip(out, 0, 255).astype(np.uint8)
        if (style.distance_labels or style.explanation_detail or style.manoeuvre_cue or style.status_opacity > 0
                or style.confidence_indicator):
            image = Image.fromarray(cv2.cvtColor(out, cv2.COLOR_BGR2RGB))
            self._draw_text(image, frame, style, pal, shown, index, strength)
            out = cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR)
        return out


# ---------------------------------------------------------------- clips

def read_frames(path: Path, start: int, count: int, gray: bool = False,
                size: tuple[int, int] | None = None) -> Iterator[np.ndarray]:
    cap = cv2.VideoCapture(str(path))
    cap.set(cv2.CAP_PROP_POS_FRAMES, start)
    try:
        for _ in range(count):
            ok, image = cap.read()
            if not ok:
                return
            if size and (image.shape[1], image.shape[0]) != size:
                image = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
            yield cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0 if gray else image
    finally:
        cap.release()


def render_variants(geometry: Geometry, clip_video: Path, styles: list[tuple[str, Style | None]], out_dir: Path,
                    start_s: float = 0.0, duration_s: float | None = None, scene: dict | None = None) -> int:
    """Render several styles of one clip in a single pass over its frames, each to
    out_dir/<name>.mp4 as H.264 (browser playable). A style of None writes the clip with
    no display at all. Returns the frames per clip."""
    renderer = ClipRenderer(geometry, scene)
    start = int(round(start_s * geometry.fps))
    count = len(geometry.frames) - start if duration_s is None else int(round(duration_s * geometry.fps))
    count = max(0, min(count, len(geometry.frames) - start))
    strengths = {name: renderer.visibility(style) if style is not None else None for name, style in styles}
    occlusions = (read_frames(geometry.occlusion_path, start, count, gray=True, size=geometry.size)
                  if geometry.occlusion_path else None)
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out_dir) as tmp:
        writers = {name: cv2.VideoWriter(str(Path(tmp) / f"{name}.mp4"), cv2.VideoWriter_fourcc(*"mp4v"),
                                         geometry.fps, geometry.size) for name, _ in styles}
        written = 0
        try:
            for k, image in enumerate(read_frames(clip_video, start, count, size=geometry.size)):
                occlusion = next(occlusions, None) if occlusions is not None else None
                i = start + k
                for name, style in styles:
                    if style is None:
                        writers[name].write(image)
                    else:
                        writers[name].write(renderer.render_frame(image, i, style, float(strengths[name][i]), occlusion))
                written += 1
        finally:
            for writer in writers.values():
                writer.release()
        for name, _ in styles:
            encode_h264(Path(tmp) / f"{name}.mp4", out_dir / f"{name}.mp4")
    return written


def render_clip(geometry: Geometry, clip_video: Path, style: Style, out_path: Path,
                start_s: float = 0.0, duration_s: float | None = None, scene: dict | None = None) -> int:
    """Render one stimulus clip to out_path (H.264)."""
    return render_variants(geometry, clip_video, [(out_path.stem, style)], out_path.parent, start_s, duration_s, scene)


# Delivered clips: drawn at the geometry's size (1280x720), sent at 960x540. Two clips play
# side by side at about 600 px each, so nothing is lost, and a participant loads about a third
# of the data (~35 MB instead of ~100 MB), which matters on slow connections.
STIMULUS_WIDTH = 960
STIMULUS_CRF = 30


def encode_h264(src: Path, dst: Path, width: int = STIMULUS_WIDTH, crf: int = STIMULUS_CRF) -> None:
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("ffmpeg is needed to encode H.264, which browsers require")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vf", f"scale={width}:-2",
                    "-c:v", "libx264", "-preset", "slow", "-pix_fmt", "yuv420p", "-crf", str(crf),
                    "-movflags", "+faststart", "-an", str(dst)], check=True)
