"""LaTeX tables of the study material, made from the study files and the design.

    uv run python make_tables.py          # -> docs/tables/

Writes:
    properties.tex   the display properties: group, type and the two levels (study/properties.json,
                     public/design.json)
    scenes.tex       the driving scenes: place, World Bank region, calm or risky, source video,
                     and what each scene is used for (study/scenes.json, public/design.json)

Both are printed as well, so the log shows every table.
"""

from __future__ import annotations

import json
import re

from avprops.common import PROJECT_ROOT

OUT = PROJECT_ROOT / "docs" / "tables"
COUNTRY = {"US": "USA", "EG": "Egypt", "NL": "Netherlands", "ES": "Spain", "MX": "Mexico", "IN": "India",
           "VN": "Vietnam", "JP": "Japan", "AU": "Australia", "RW": "Rwanda"}
# short labels for the World Bank regions, explained in the table caption
REGION = {"East Asia & Pacific": "EAP", "Europe & Central Asia": "ECA", "Latin America & Caribbean": "LAC",
          "Middle East, North Africa, Afghanistan & Pakistan": "MENAAP", "North America": "NA", "South Asia": "SA",
          "Sub-Saharan Africa": "SSA"}
TYPE = {"continuous": "tunable (continuous)", "ordinal": "tunable (ordered)", "categorical": "categorical"}


def tex(text: str) -> str:
    """Escape text for LaTeX, with typographic quotes."""
    out = str(text).replace("\\", r"\textbackslash{}")
    for a, b in (("&", r"\&"), ("%", r"\%"), ("#", r"\#"), ("_", r"\_"), ("$", r"\$")):
        out = out.replace(a, b)
    out = out.replace(" m)", r"\,m)").replace("e.g. ", r"e.g.\ ")
    # 'quoted' -> `quoted'
    words = out.split("'")
    if len(words) > 1:
        rebuilt = words[0]
        for k, w in enumerate(words[1:]):
            opening = rebuilt[-1:] in (" ", "(", "") and k % 2 == 0
            rebuilt += ("`" if opening else "'") + w
        out = rebuilt
    return out


def region_name(name: str) -> str:
    return name.replace(" & ", " and ")


def source_of(scene: dict) -> tuple[str, int]:
    """YouTube video id and the second the scene starts in it (the clip's start in the video, from
    the scene's source or the clip's file name, plus the scene's start in the clip)."""
    src = scene.get("source") or {}
    video, start = src.get("video"), src.get("start_s")
    if video is None:
        match = re.match(r"(.{11})_(\d+)_", scene["clip"].split("/")[-1])
        video, start = match.group(1), float(match.group(2))
    return video, int(round(start + scene.get("start_s", 0)))


def properties_table(design: dict, props: list[dict]) -> str:
    rows, last = [], None
    for p in design["properties"]:
        full = next(q for q in props if q["id"] == p["id"])
        group = full["element"] if full["element"] != last else ""
        last = full["element"]
        rows.append(f"    {tex(group)} & {tex(p['name'])} & {TYPE[p['type']]} & {tex(p['low'])} & "
                    f"{tex(p['high'])} \\\\")
    return "\n".join([
        r"  \begin{tabular}{lllll}",
        r"    \toprule",
        r"    Group & Property & Type & Low level & High level \\",
        r"    \midrule",
        *rows,
        r"    \bottomrule",
        r"  \end{tabular}",
    ])


def scenes_table(design: dict, scenes: list[dict], regions: dict, props: list[dict]) -> str:
    used = {s["id"] for s in design["scenes"]}
    shown = {p["id"] for p in design["properties"]}
    examples = {(p.get("example") or {}).get("scene") for p in props if p["id"] in shown}
    comprehension = {c["scene"] for c in design["comprehension"]}
    ab = {}
    for prop, ids in design["ab"]["scenes"].items():
        for i in ids:
            ab[i] = ab.get(i, 0) + 1
    order = sorted((s for s in scenes if s["id"] in used),
                   key=lambda s: (region_name(regions.get(s["country"], "")), COUNTRY[s["country"]],
                                  (s.get("source") or {}).get("city") or "", s["criticality"] != "low"))
    rows = []
    for s in order:
        video, start = source_of(s)
        use = []
        if s["id"] in comprehension:
            use.append("comprehension")
        if s["id"] == design.get("baseline_scene"):
            use.append("open question")
        if s["id"] in examples:
            use.append("Task A video")
        rows.append(f"    {tex(s['name'])} & {COUNTRY[s['country']]} & {REGION[regions[s['country']]]} & "
                    f"{'risky' if s['criticality'] == 'high' else 'calm'} & "
                    f"\\texttt{{{tex(video)}}} at {start // 60}:{start % 60:02d} & {ab.get(s['id'], 0)} & "
                    f"{', '.join(use) or '--'} \\\\")
    return "\n".join([
        r"  \begin{tabular}{lllllrl}",
        r"    \toprule",
        r"    Scene & Country & Region & Situation & Source (start) & A/B & Also used for \\",
        r"    \midrule",
        *rows,
        r"    \bottomrule",
        r"  \end{tabular}",
    ])


def main() -> None:
    design = json.loads((PROJECT_ROOT / "public" / "design.json").read_text())
    props = json.loads((PROJECT_ROOT / "study" / "properties.json").read_text())
    props = props["properties"] if isinstance(props, dict) else props
    scenes = json.loads((PROJECT_ROOT / "study" / "scenes.json").read_text())["scenes"]
    regions = json.loads((PROJECT_ROOT / "study" / "regions.json").read_text())["regions"]
    OUT.mkdir(parents=True, exist_ok=True)
    for name, body in (("properties", properties_table(design, props)),
                       ("scenes", scenes_table(design, scenes, regions, props))):
        (OUT / f"{name}.tex").write_text(f"%% made by make_tables.py from the study files; do not edit by hand\n{body}\n")
        print(f"--- {name} table ({OUT / f'{name}.tex'})\n{body}\n")


if __name__ == "__main__":
    main()
