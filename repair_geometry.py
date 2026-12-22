"""Repair the road-user outlines and the occlusion maps of the perception pipeline's geometry.

    uv run --extra extract python repair_geometry.py                 # every clip in study/scenes.json
    uv run --extra extract python repair_geometry.py --scene rotterdam_risky

Reads data/geometry_pipeline/, writes data/geometry_repaired/ (the same format; the scenes use it).

* Large vehicles: the pipeline ran its detector at an input size of 1280, where the outline of a
  vehicle that fills much of the picture stops at a straight line part-way. A second pass of the same
  model at 640 sees the whole vehicle. Vehicles that are large in that pass replace the parts of
  them found at 1280 (and keep their track id); short gaps in a track are filled.
* Burnt-in graphics: vehicles "found" inside a scene's ``graphic_box`` (a map or logo) are dropped.
* Track ids listed in a scene's ``not_people`` (a roadside statue, checked by eye) are dropped.
* The car's own bonnet, which the detector takes for a vehicle along the bottom edge, is dropped.
* Missed road users: the pipeline found only about half of the vehicles and people (parked and
  distant cars, people on the pavement; checked 2026-12-22). A third pass of the same model at 1280,
  tracked, adds every car, bus, truck, motorcycle, bicycle and person that no outline covers yet,
  when its track lasts at least MIN_TRACK frames (no one-frame flicker).
* Occlusion: the pipeline hid the path wherever its road segmentation saw no road, which includes
  the dark shadow under a truck. The path lies where the car really drove, so only road users (their
  outlines) and the car's own bonnet can be in front of it.
"""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

import cv2
import numpy as np

from avprops.clip_render import Camera, encode_h264, read_frames
from avprops.common import PROJECT_ROOT, load_config, load_scenes

MODEL = PROJECT_ROOT / "data" / "models" / "yolo26x-seg.pt"
CLASSES = {2: "car", 5: "bus", 7: "truck"}
LARGE_PX = 160        # a vehicle at least this wide or high is taken from the second pass
MISSED = {0: "person", 1: "bike", 2: "car", 3: "moto", 5: "bus", 7: "truck"}
MIN_TRACK = 15       # frames a missed road user must be tracked before it is added
MIN_HEIGHT = 0.025   # ... and its least height, as a share of the picture's height
MAX_GAP = 15          # frames of a track filled in when the second pass misses the vehicle


def outline(mask: np.ndarray) -> np.ndarray | None:
    """The outer contour of a vehicle's mask, holes and thin gaps (a cage) closed."""
    closed = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((21, 21), np.uint8))
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    poly = cv2.approxPolyDP(max(contours, key=cv2.contourArea), 1.5, True).reshape(-1, 2)
    return poly if len(poly) >= 3 else None


def fill(poly, size: tuple[int, int]) -> np.ndarray:
    mask = np.zeros((size[1], size[0]), np.uint8)
    if poly is not None and len(poly) >= 3:
        cv2.fillPoly(mask, [np.round(np.asarray(poly, float)).astype(np.int32)], 1)
    return mask


def large_vehicles(clip: Path, size: tuple[int, int], device: str) -> list[dict[int, dict]]:
    """Per frame {track id: vehicle} from the pass at 640, large ones only, gaps filled."""
    from ultralytics import YOLO
    model, frames = YOLO(str(MODEL)), []
    cap = cv2.VideoCapture(str(clip))
    while True:
        ok, image = cap.read()
        if not ok:
            break
        image = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
        result = model.track(image, persist=True, tracker="bytetrack.yaml", imgsz=640, conf=0.25,
                             classes=list(CLASSES), retina_masks=True, verbose=False, device=device)[0]
        found: list[tuple[float, int, dict, np.ndarray]] = []
        if result.masks is not None and result.boxes.id is not None:
            masks = (result.masks.data.cpu().numpy() > 0.5).astype(np.uint8)
            for k, box in enumerate(result.boxes):
                poly = outline(masks[k])
                if poly is None:
                    continue
                x0, y0 = poly.min(axis=0)
                x1, y1 = poly.max(axis=0)
                if max(x1 - x0, y1 - y0) < LARGE_PX:
                    continue
                found.append((float(box.conf), int(box.id), {
                    "poly": poly.tolist(), "box": [int(x0), int(y0), int(x1), int(y1)],
                    "score": round(float(box.conf), 4), "cls": CLASSES[int(box.cls)]}, fill(poly, size)))
        kept: dict[int, dict] = {}
        areas: list[np.ndarray] = []
        for _, tid, vehicle, mask in sorted(found, key=lambda f: -int(f[3].sum())):
            # the same vehicle found twice (as car and truck, or a part of it): keep the larger
            if any((mask & other).sum() > 0.7 * mask.sum() for other in areas):
                continue
            kept[tid] = vehicle
            areas.append(mask)
        frames.append(kept)
    cap.release()
    last: dict[int, int] = {}
    for i in range(len(frames)):
        for tid in list(frames[i]):
            j = last.get(tid)
            if j is not None and 1 < i - j <= MAX_GAP:
                a, b = np.array(frames[j][tid]["box"], float), np.array(frames[i][tid]["box"], float)
                poly = np.array(frames[j][tid]["poly"], float)
                for m in range(j + 1, i):
                    box = a + (b - a) * (m - j) / (i - j)
                    scale = (box[2:] - box[:2]) / np.maximum(a[2:] - a[:2], 1)
                    frames[m][tid] = dict(frames[j][tid], box=[int(round(v)) for v in box],
                                          poly=np.round((poly - a[:2]) * scale + box[:2], 1).tolist())
            last[tid] = i
    return frames


def in_graphic(box: list, graphic: list | None) -> bool:
    if not graphic:
        return False
    w = max(0, min(box[2], graphic[2]) - max(box[0], graphic[0]))
    h = max(0, min(box[3], graphic[3]) - max(box[1], graphic[1]))
    return w * h > 0.8 * max(1, (box[2] - box[0]) * (box[3] - box[1]))


def is_bonnet(box: list, size: tuple[int, int]) -> bool:
    """A wide, flat box along the bottom edge: the recording car itself, never another vehicle."""
    return box[1] > 0.85 * size[1] and box[3] > 0.97 * size[1] and box[2] - box[0] > 0.2 * size[0]


def repair(scene: dict, source: Path, out_dir: Path, device: str) -> None:
    with gzip.open(source, "rt", encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh if line.strip()]
    header, frames = rows[0], rows[1:]
    size = (int(header["width"]), int(header["height"]))
    camera = Camera({"camera": scene.get("camera") or header["camera"]})
    clip = PROJECT_ROOT / scene["clip"]
    large = large_vehicles(clip, size, device)
    graphic, not_people = scene.get("graphic_box"), set(scene.get("not_people") or [])
    names: dict[int, int] = {}   # second-pass track -> the pipeline's track id
    replaced = added = dropped = 0
    for frame in frames:
        i = int(frame["i"])
        frame["persons"] = [p for p in frame.get("persons") or [] if p.get("tid") not in not_people]
        vehicles = [v for v in frame.get("vehicles") or [] 
                    if not in_graphic(v["box"], graphic) and not is_bonnet(v["box"], size)]
        dropped += len(frame.get("vehicles") or []) - len(vehicles)
        masks = [fill(v.get("poly"), size) for v in vehicles]
        absorbed: set[int] = set()
        new, used = [], set()
        for track, vehicle in (large[i] if i < len(large) else {}).items():
            if in_graphic(vehicle["box"], graphic) or is_bonnet(vehicle["box"], size):
                continue
            whole = fill(vehicle["poly"], size)
            parts = [k for k, v in enumerate(vehicles) if k not in absorbed and v.get("cls") not in ("moto", "bike")
                     and masks[k].any() and (masks[k] & whole).sum() > 0.6 * masks[k].sum()]
            absorbed.update(parts)
            main = max(parts, key=lambda k: int(masks[k].sum())) if parts else None
            if track not in names:
                tid = int(vehicles[main].get("tid", -1)) if main is not None else -1
                names[track] = tid if tid >= 0 and tid not in names.values() else 100000 + track
            tid = names[track]
            used.add(tid)
            x0, _, x1, y1 = vehicle["box"]
            dist = vehicles[main].get("dist") if main is not None else None
            if dist is None and y1 > camera.horizon + 2:
                dist = round(float(np.hypot(*camera.to_ground(np.array([[(x0 + x1) / 2, y1]], float))[0])), 2)
            new.append(dict(vehicle, dist=dist, tid=tid))
            replaced += bool(parts)
            added += not parts
        frame["vehicles"] = new + [v for k, v in enumerate(vehicles) if k not in absorbed and
                                   (v.get("tid", -1) < 0 or v["tid"] not in used)]

    found = add_missed(frames, missed_users(clip, size, device), size, camera, graphic, not_people)

    out_dir.mkdir(parents=True, exist_ok=True)
    tag = source.name.replace("_geometry.jsonl.gz", "")
    pipeline = source.with_name(f"{tag}_occlusion.mp4")
    # the bonnet: what the road segmentation calls "not road" at the bottom for most of the clip
    sample = []
    for i in np.linspace(0, len(frames) - 1, 60).astype(int):
        sample += [(o > 0.5) for o in read_frames(pipeline, int(i), 1, gray=True, size=size)]
    bonnet = (np.mean(sample, axis=0) > 0.6)
    bonnet[: int(size[1] * 0.85)] = False
    tmp, occlusion = out_dir / f"{tag}_tmp.mp4", out_dir / f"{tag}_occlusion.mp4"
    writer = cv2.VideoWriter(str(tmp), cv2.VideoWriter_fourcc(*"mp4v"), float(header["fps"]), size)
    for frame in frames:
        mask = bonnet.astype(np.uint8)
        for det in (frame.get("persons") or []) + frame["vehicles"] + (frame.get("others") or []):
            mask |= fill(det.get("poly"), size)
        writer.write(cv2.cvtColor(cv2.GaussianBlur(mask * 255, (9, 9), 0), cv2.COLOR_GRAY2BGR))
    writer.release()
    encode_h264(tmp, occlusion)
    tmp.unlink(missing_ok=True)
    header["occlusion_video"] = occlusion.name
    header["repaired"] = "repair_geometry.py"
    with gzip.open(out_dir / source.name, "wt", encoding="utf-8") as fh:
        for row in [header, *frames]:
            fh.write(json.dumps(row) + "\n")
    print(f"{scene['id']:22s} {replaced} outlines replaced, {added} added, {dropped} dropped (graphic or bonnet), "
          f"{found} missed road users added (over all frames)", flush=True)


def missed_users(clip: Path, size: tuple[int, int], device: str) -> list[list[dict]]:
    """Per frame the road users of a tracked pass at 1280 (cls as in the geometry; persons "person")."""
    from ultralytics import YOLO
    model, frames = YOLO(str(MODEL)), []
    cap = cv2.VideoCapture(str(clip))
    while True:
        ok, image = cap.read()
        if not ok:
            break
        image = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
        result = model.track(image, persist=True, tracker="bytetrack.yaml", imgsz=1280, conf=0.35,
                             classes=list(MISSED), retina_masks=True, verbose=False, device=device)[0]
        found = []
        if result.masks is not None and result.boxes.id is not None:
            masks = (result.masks.data.cpu().numpy() > 0.5).astype(np.uint8)
            for k, box in enumerate(result.boxes):
                poly = outline(masks[k])
                if poly is None:
                    continue
                x0, y0 = poly.min(axis=0)
                x1, y1 = poly.max(axis=0)
                if y1 - y0 < MIN_HEIGHT * size[1]:
                    continue
                found.append({"poly": poly.tolist(), "box": [int(x0), int(y0), int(x1), int(y1)],
                              "score": round(float(box.conf), 4), "cls": MISSED[int(box.cls)], "track": int(box.id)})
        frames.append(found)
    cap.release()
    length: dict[int, int] = {}
    for found in frames:
        for user in found:
            length[user["track"]] = length.get(user["track"], 0) + 1
    return [[u for u in found if length[u["track"]] >= MIN_TRACK] for found in frames]


def add_missed(frames: list[dict], missed: list[list[dict]], size: tuple[int, int], camera: Camera,
               graphic, not_people: set) -> int:
    """Add the road users of the third pass that no outline of the frame covers yet."""
    added = 0
    for frame in frames:
        i = int(frame["i"])
        known = [fill(d.get("poly"), size) for d in (frame.get("persons") or []) + frame["vehicles"]]
        covered = np.zeros((size[1], size[0]), np.uint8)
        for mask in known:
            covered |= mask
        for user in missed[i] if i < len(missed) else []:
            tid = 200000 + user["track"]
            if in_graphic(user["box"], graphic) or is_bonnet(user["box"], size) or tid in not_people:
                continue
            mask = fill(user["poly"], size)
            if not mask.any() or (mask & covered).sum() > 0.3 * mask.sum():
                continue
            covered |= mask
            x0, _, x1, y1 = user["box"]
            dist = None
            if y1 > camera.horizon + 2:
                dist = round(float(np.hypot(*camera.to_ground(np.array([[(x0 + x1) / 2, y1]], float))[0])), 2)
            record = {"poly": user["poly"], "box": user["box"], "score": user["score"], "dist": dist, "tid": tid}
            if user["cls"] == "person":
                frame.setdefault("persons", []).append(record)
            else:
                frame["vehicles"].append(dict(record, cls=user["cls"]))
            added += 1
    return added


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scene", nargs="+", help="only these scenes")
    parser.add_argument("--device", default="mps")
    args = parser.parse_args()
    out_dir, done = PROJECT_ROOT / "data" / "geometry_repaired", set()
    for scene in load_scenes(load_config()):
        if not scene.get("clip") or (args.scene and scene["id"] not in args.scene):
            continue
        source = PROJECT_ROOT / "data" / "geometry_pipeline" / Path(scene["geometry"]).name
        if source not in done:
            done.add(source)
            repair(scene, source, out_dir, args.device)


if __name__ == "__main__":
    main()
