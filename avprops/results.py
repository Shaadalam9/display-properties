"""Figures, LaTeX tables and a full log of the results, made from the analysis of the participants'
answers (``analyse``). ``write_results`` is called by analysis.py after the CSV files are written.

Writes, into the output folder:
    figures/<name>.html   interactive figure (Plotly, with plotly.js embedded so it opens anywhere)
    figures/<name>.pdf    the same figure as a vector file, and .png for quick viewing
    tables/<name>.tex     LaTeX tables (booktabs), ready to \\input

Figures:
    importance        per property: the share of participants who chose a version in Task A (with
                      its bootstrap CI), and of those, the share who chose the high level
    selection         per tunable property: corrected noticing against the heterogeneity H, with the
                      thresholds of the selection rule; the selected properties are marked
    ab_preference     per property: the A/B choices for the low level, no preference and the high level
    subgroups         per property: the share who preferred the high level, calm vs risky scenes and
                      scenes from the participant's own region vs elsewhere
    wanted_info       per kind of information: how many want the display to show it
    gaze              per property: the share of on-video gaze on the video then preferred (needs
                      participants whose eye-tracking calibration passed)

Tables:
    participants      recruited and kept participants per region, with the exclusion reasons
    results           per property: importance, direction, noticing, H, score, selection probability
                      and status
    subgroups         per property and factor: noticing and preference per group, with p-values

Every value in these figures and tables is also printed, with a descriptive name.
"""

from __future__ import annotations

import math
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

STATUS_COLOURS = {"selected": "#1b7837", "eligible, below cut-off": "#7fbf7b"}
TYPE_LABEL = {"continuous": "tunable", "ordinal": "tunable", "categorical": "categorical"}
GREY, BLUE, ORANGE = "#9e9e9e", "#2c7fb8", "#e6550d"
GROUP_LABEL = {"high": "risky scenes", "low": "calm scenes", "same region": "own region",
               "other region": "other regions"}
PAIRS = ((BLUE, ORANGE), ("#7b3294", "#1a9850"))  # one colour pair per panel
LINE = dict(line_dash="dash", line_color="#444444", line_width=1.5, opacity=1)


# --------------------------------------------------------------------------------------------- helpers

def _num(v, fmt: str = ".2f", missing: str = "--") -> str:
    return missing if v is None or (isinstance(v, float) and math.isnan(v)) else format(v, fmt)


def _pct(v, missing: str = "--") -> str:
    return _num(v, ".0%", missing).replace("%", r"\%")


def _tex(text) -> str:
    out = str(text)
    for a, b in (("\\", r"\textbackslash{}"), ("&", r"\&"), ("%", r"\%"), ("#", r"\#"), ("_", r"\_"), ("$", r"\$")):
        out = out.replace(a, b)
    return out


def _table(columns: str, header: list[str], rows: list[list[str]]) -> str:
    return "\n".join([
        r"\begin{adjustbox}{max width=\textwidth}",
        rf"\begin{{tabular}}{{{columns}}}",
        r"\toprule",
        " & ".join(header) + r" \\",
        r"\midrule",
        *(" & ".join(r) + r" \\" for r in rows),
        r"\bottomrule",
        r"\end{tabular}",
        r"\end{adjustbox}",
    ]) + "\n"


def _save(fig, folder: Path, name: str, height: int) -> None:
    """Interactive HTML (plotly.js embedded) plus PDF and PNG; the static files need Kaleido and a
    Chrome browser, so a failure there is reported and the HTML is still written."""
    folder.mkdir(parents=True, exist_ok=True)
    fig.update_layout(template="simple_white", height=height, width=900, margin=dict(l=10, r=10, t=40, b=10),
                      font=dict(family="Linux Libertine, Libertinus Serif, Times New Roman, serif", size=16))
    fig.write_html(folder / f"{name}.html", include_plotlyjs=True)
    try:
        fig.write_image(folder / f"{name}.pdf")
        fig.write_image(folder / f"{name}.png", scale=2)
    except Exception as error:  # no Chrome for Kaleido, for example on a server
        print(f"  (figure {name}: only the HTML was written; static export failed: {error})")


# --------------------------------------------------------------------------------------------- participants

def participant_overview(result: dict) -> dict:
    """Counts, exclusion reasons, regions and demographics of the kept participants."""
    people = result["participants"]
    kept = people[~people["excluded"]]
    reasons = Counter(r for rs in people.loc[people["excluded"], "reasons"] for r in str(rs).split("; ") if r)
    regions = pd.DataFrame({
        "recruited": people["region"].fillna("unknown").value_counts(),
        "kept": kept["region"].fillna("unknown").value_counts(),
    }).fillna(0).astype(int).sort_index()
    overview = {
        "records": int(result["n_records"]),
        "kept": int(result["n_kept"]),
        "exclusion_reasons": dict(reasons.most_common()),
        "regions": regions,
        "eye_tracking_ok_share": float(kept["eye_tracking_ok"].dropna().astype(float).mean())
        if kept["eye_tracking_ok"].notna().any() else np.nan,
        "colour_vision_deficiency": int((kept["colour_vision_deficiency"] == "Yes").sum()),
        "false_alarm_rate": float(result["false_alarm_rate"]),
        "prefers_no_display_share": float(result["prefers_no_display"]),
    }
    demographics = result.get("demographics")
    if demographics is not None and len(demographics):
        ages = pd.to_numeric(demographics.get("age"), errors="coerce").dropna() if "age" in demographics else pd.Series(dtype=float)
        if len(ages):
            overview.update(age_mean=float(ages.mean()), age_sd=float(ages.std()), age_min=int(ages.min()),
                            age_max=int(ages.max()))
        elif "age_band" in demographics:
            overview["age_bands"] = demographics["age_band"].value_counts().sort_index().to_dict()
        if "gender" in demographics:
            overview["gender"] = demographics["gender"].fillna("not given").value_counts().to_dict()
    return overview


def participants_table(overview: dict) -> str:
    regions = overview["regions"]
    rows = [[_tex(region), str(r.recruited), str(r.kept)] for region, r in regions.iterrows()]
    rows.append([r"\textit{Total}", str(int(regions["recruited"].sum())), str(int(regions["kept"].sum()))])
    return _table("lrr", ["Region", "Recruited", "Kept"], rows)


# --------------------------------------------------------------------------------------------- tables

def results_table(summary: pd.DataFrame) -> str:
    order = summary.sort_values("rating", ascending=False)
    rows = []
    for _, r in order.iterrows():
        rows.append([
            _tex(r["name"]), TYPE_LABEL.get(r["type"], r["type"]),
            f"{_pct(r['rating'])} [{_pct(r['rating_ci_low'])}, {_pct(r['rating_ci_high'])}]",
            _pct(r.get("part1_high_share")), _pct(r["noticed_corrected"]), _num(r["H"]),
            _num(r["score"]), _pct(r["p_selected"]), _tex(r["status"]),
        ])
    return _table("llrrrrrrl", ["Property", "Type", "Importance [95\\% CI]", "Chose high", "Noticed",
                                "$H$", "Score", "P(selected)", "Status"], rows)


def subgroups_table(subgroups: pd.DataFrame, summary: pd.DataFrame) -> str:
    rows = []
    for (prop, factor), g in subgroups.groupby(["property", "factor"], sort=False):
        groups = list(g.itertuples())
        noticed = "; ".join(f"{_tex(x.group)} {_pct(x.noticed_share)}" for x in groups)
        high = "; ".join(f"{_tex(x.group)} {_pct(x.prefer_high_share)}" for x in groups)
        rows.append([_tex(summary.loc[prop, "name"]) if prop in summary.index else _tex(prop),
                     _tex(factor.replace("_", " ")), noticed, _num(groups[0].p_noticed_differs, ".3f"),
                     high, _num(groups[0].p_prefer_high_differs, ".3f")])
    return _table("llllll", ["Property", "Factor", "Noticed", "$p$", "Preferred high", "$p$"], rows)


# --------------------------------------------------------------------------------------------- figures

def importance_figure(summary: pd.DataFrame):
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots
    s = summary.sort_values("rating")
    fig = make_subplots(rows=1, cols=2, shared_yaxes=True, horizontal_spacing=0.06,
                        subplot_titles=("Chose a version (it matters)", "Of those, chose the high level"))
    colours = [BLUE if TYPE_LABEL.get(t) == "tunable" else ORANGE for t in s["type"]]
    fig.add_trace(go.Bar(x=s["rating"], y=s["name"], orientation="h", marker_color=colours, showlegend=False,
                         error_x=dict(type="data", symmetric=False, array=s["rating_ci_high"] - s["rating"],
                                      arrayminus=s["rating"] - s["rating_ci_low"]),
                         hovertemplate="%{y}: %{x:.0%}<extra></extra>"), row=1, col=1)
    fig.add_trace(go.Bar(x=s["part1_high_share"], y=s["name"], orientation="h", marker_color=colours,
                         showlegend=False, hovertemplate="%{y}: %{x:.0%} chose the high level<extra></extra>"),
                  row=1, col=2)
    fig.add_vline(x=0.5, row=1, col=2, **LINE)
    for name, colour in (("tunable", BLUE), ("categorical", ORANGE)):
        fig.add_trace(go.Bar(x=[None], y=[None], marker_color=colour, name=name), row=1, col=1)
    fig.update_xaxes(range=[0, 1], tickformat=".0%")
    fig.update_layout(legend=dict(orientation="h", y=-0.08))
    return fig


def selection_figure(summary: pd.DataFrame, config: dict):
    import plotly.graph_objects as go
    s = summary[summary["H"].notna()]
    fig = go.Figure()
    for selected, group in s.groupby(s["status"] == "selected"):
        fig.add_trace(go.Scatter(
            x=group["noticed_corrected"], y=group["H"], mode="markers+text", text=group["name"],
            textposition=[("top center", "bottom center", "middle right", "middle left")[k % 4]
                          for k in range(len(group))], name="selected" if selected else "not selected",
            marker=dict(size=10 + 30 * group["rating"].fillna(0), color="#1b7837" if selected else GREY,
                        line=dict(width=1, color="black")),
            customdata=np.stack([group["rating"], group["score"].fillna(np.nan)], axis=-1),
            hovertemplate="%{text}<br>noticed %{x:.0%}<br>H %{y:.2f}<br>importance %{customdata[0]:.0%}"
                          "<extra></extra>"))
    fig.add_vline(x=config["noticed_min_share"], annotation_text=f"noticed {config['noticed_min_share']:.0%}",
                  annotation_position="top left", **LINE)
    fig.add_hline(y=config.get("heterogeneity_min", 0.0), annotation_text=f"H {config.get('heterogeneity_min', 0.0):.2f}",
                  annotation_position="bottom left", **LINE)
    fig.update_xaxes(title="Noticed (minus false alarms)", tickformat=".0%", range=[0, 1.05])
    fig.update_yaxes(title="Heterogeneity H", range=[min(-0.2, float(s["H"].min()) - 0.05) if len(s) else -0.2, 1.05])
    fig.update_layout(legend=dict(orientation="h", y=-0.15), title="Marker size: importance")
    return fig


def ab_preference_figure(summary: pd.DataFrame):
    import plotly.graph_objects as go
    s = summary.sort_values("prefer_high_share")
    fig = go.Figure()
    for column, label, colour in (("prefer_low_share", "preferred the low level", ORANGE),
                                  ("no_preference_share", "no preference", GREY),
                                  ("prefer_high_share", "preferred the high level", BLUE)):
        fig.add_trace(go.Bar(x=s[column], y=s["name"], orientation="h", name=label, marker_color=colour,
                             hovertemplate="%{y}: %{x:.0%} " + label + "<extra></extra>"))
    fig.update_layout(barmode="stack", legend=dict(orientation="h", y=-0.1, traceorder="normal"))
    fig.update_xaxes(tickformat=".0%", range=[0, 1.001])
    return fig


def subgroups_figure(subgroups: pd.DataFrame, summary: pd.DataFrame):
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots
    factors = [f for f in ("criticality", "region_match") if f in set(subgroups["factor"])]
    titles = {"criticality": "Calm vs risky scenes", "region_match": "Own region vs elsewhere"}
    fig = make_subplots(rows=1, cols=max(1, len(factors)), shared_yaxes=True, horizontal_spacing=0.04,
                        subplot_titles=[titles[f] for f in factors])
    names = summary["name"].to_dict()
    for k, factor in enumerate(factors, start=1):
        sub = subgroups[subgroups["factor"] == factor]
        for j, (group, g) in enumerate(sub.groupby("group")):
            group = GROUP_LABEL.get(str(group), str(group))
            fig.add_trace(go.Scatter(x=g["prefer_high_share"], y=g["property"].map(names), mode="markers",
                                     name=group, marker=dict(size=9, color=PAIRS[k - 1][j % 2]),
                                     legendgroup=f"{factor}{group}",
                                     hovertemplate="%{y}, " + str(group) + ": %{x:.0%} preferred high<extra></extra>"),
                          row=1, col=k)
        fig.add_vline(x=0.5, row=1, col=k, **LINE)
    fig.update_xaxes(tickformat=".0%", range=[0, 1], title="Preferred the high level")
    fig.update_layout(legend=dict(orientation="h", y=-0.15))
    return fig


def wanted_figure(wanted: pd.DataFrame, labels: dict[str, str]):
    import plotly.graph_objects as go
    w = wanted.sort_values("wanted")
    names = w["item"].map(lambda i: labels.get(i, i))
    fig = go.Figure()
    for column, colour in (("no", "#d7301f"), ("maybe", "#fdbb84"), ("yes", "#9ecae1"), ("always", "#08519c")):
        fig.add_trace(go.Bar(x=w[column], y=names, orientation="h", name=column.replace("always", "yes, all the time"),
                             marker_color=colour, hovertemplate="%{y}: %{x:.0%}<extra></extra>"))
    fig.update_layout(barmode="stack", legend=dict(orientation="h", y=-0.25, traceorder="normal"))
    fig.update_xaxes(tickformat=".0%", range=[0, 1.001])
    return fig


def gaze_figure(gaze: pd.DataFrame, summary: pd.DataFrame):
    import plotly.graph_objects as go
    g = gaze.assign(name=gaze["property"].map(summary["name"].to_dict()).fillna(gaze["property"]))
    g = g.sort_values("share_on_preferred")
    fig = go.Figure(go.Bar(x=g["share_on_preferred"], y=g["name"], orientation="h", marker_color=BLUE,
                           customdata=g["participants"],
                           hovertemplate="%{y}: %{x:.0%} of on-video gaze on the preferred video "
                                         "(%{customdata} participants)<extra></extra>"))
    fig.add_vline(x=0.5, **LINE)
    fig.update_xaxes(tickformat=".0%", range=[0, 1], title="Share of on-video gaze on the video then preferred")
    return fig


# --------------------------------------------------------------------------------------------- log

def _print_frame(title: str, frame: pd.DataFrame) -> None:
    print(f"\n--- {title}")
    print(frame.to_string(float_format=lambda v: f"{v:.3f}") if len(frame) else "(none)")


def print_results(overview: dict, result: dict) -> None:
    print("\n=== Participants")
    for key in ("records", "kept", "eye_tracking_ok_share", "colour_vision_deficiency", "false_alarm_rate",
                "prefers_no_display_share", "age_mean", "age_sd", "age_min", "age_max", "age_bands", "gender"):
        if key in overview:
            value = overview[key]
            print(f"{key}: {value:.3f}" if isinstance(value, float) else f"{key}: {value}")
    print("exclusion reasons (a participant can have several):")
    for reason, n in overview["exclusion_reasons"].items():
        print(f"  {reason}: {n}")
    _print_frame("participants per region", overview["regions"])
    s = result["summary"]
    _print_frame("Task A: importance (share who chose a version) with 95% CI, and share who chose the high level",
                 s[["name", "type", "rating", "rating_ci_low", "rating_ci_high", "rating_n", "part1_choosers",
                    "part1_high_share"]].sort_values("rating", ascending=False))
    _print_frame("Task B: noticing (raw and minus false alarms), A/B preference shares, heterogeneity H",
                 s[["name", "ab_n", "noticed_share", "noticed_corrected", "prefer_low_share", "no_preference_share",
                    "prefer_high_share", "majority_level", "H", "H_n"]])
    _print_frame("selection: score (importance x H), probability of being selected, status",
                 s[["name", "eligible", "score", "p_selected", "selected", "status"]].sort_values("score", ascending=False))
    _print_frame("comprehension after the low vs the high level (Fisher's exact test)",
                 s[["name", "comprehension_n_low", "comprehension_low", "comprehension_n_high", "comprehension_high",
                    "comprehension_p"]].dropna(subset=["comprehension_n_low"]))
    trait = [c for c in s.columns if c.startswith("high_vs_")]
    _print_frame("correlation of choosing the high level with trust and affinity for technology", s[["name", *trait]])
    _print_frame("subgroups: noticing and preference per group", result["subgroups"])
    _print_frame("gaze: share of time on the videos, switches per pair, share of on-video gaze on the preferred video",
                 result["gaze"])
    _print_frame("wanted information: share per answer", result["wanted_info"])
    _print_frame("open question: share who ticked each example", result["hints"])


# --------------------------------------------------------------------------------------------- entry point

def write_results(result: dict, config: dict, out: Path, wanted_labels: dict[str, str] | None = None) -> None:
    """Write the figures and tables of the results into ``out`` and print every value."""
    overview = participant_overview(result)
    print_results(overview, result)
    summary = result["summary"]
    tables = out / "tables"
    tables.mkdir(parents=True, exist_ok=True)
    (tables / "participants.tex").write_text(participants_table(overview))
    (tables / "results.tex").write_text(results_table(summary))
    (tables / "subgroups.tex").write_text(subgroups_table(result["subgroups"], summary))

    figures = out / "figures"
    n = len(summary)
    _save(importance_figure(summary), figures, "importance", 120 + 28 * n)
    _save(selection_figure(summary, config), figures, "selection", 520)
    _save(ab_preference_figure(summary), figures, "ab_preference", 120 + 28 * n)
    if len(result["subgroups"]):
        _save(subgroups_figure(result["subgroups"], summary), figures, "subgroups", 140 + 28 * n)
    if len(result["wanted_info"]):
        _save(wanted_figure(result["wanted_info"], wanted_labels or {}), figures, "wanted_info",
              max(320, 160 + 30 * len(result["wanted_info"])))
    if len(result["gaze"]):
        _save(gaze_figure(result["gaze"], summary), figures, "gaze", 120 + 28 * len(result["gaze"]))
    else:
        print("  (figure gaze: no participant with a passed eye-tracking calibration and gaze samples)")
    print(f"\nWrote the figures to {figures} and the tables to {tables}")
