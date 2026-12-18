"""Rebuild the path each clip's car really drove (see avprops/trajectory.py) and store it as
data/trajectory/<clip>.json, which render_stimuli.py then draws as the planned path.

    uv run python extract_trajectory.py            # every clip in study/scenes.json
    uv run python extract_trajectory.py --scene kigali_risky
"""

from __future__ import annotations

import argparse
import json

from avprops.common import PROJECT_ROOT
from avprops.trajectory import driven_path, trajectory_file


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scene", action="append", help="only these scenes (repeatable)")
    args = parser.parse_args()
    scenes = json.loads((PROJECT_ROOT / "study" / "scenes.json").read_text(encoding="utf-8"))
    scenes = scenes["scenes"] if isinstance(scenes, dict) else scenes
    done = set()
    for scene in scenes:
        if not scene.get("clip") or not scene.get("geometry") or (args.scene and scene["id"] not in args.scene):
            continue
        clip = PROJECT_ROOT / scene["clip"]
        if clip in done:
            continue
        done.add(clip)
        pose = driven_path(clip, PROJECT_ROOT / scene["geometry"], heading_smooth_s=scene.get("heading_smooth_s"))
        out = trajectory_file(clip)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(pose), encoding="utf-8")
        print(f"{scene['id']:24s} {clip.stem}: {sum(pose['ds']):.0f} m, heading change "
              f"{pose['psi'][-1] * 57.2958:+.0f} deg -> {out.relative_to(PROJECT_ROOT)}", flush=True)


if __name__ == "__main__":
    main()
