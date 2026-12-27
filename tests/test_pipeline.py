import json

import numpy as np
import pandas as pd
import pytest

from avprops.analysis import analyse, apply_exclusions, expected_trials
from avprops.common import load_config, load_properties, load_scenes
from avprops.crowd import read_documents, read_rows, rows_to_records
from avprops.design import build_design, rating_orders
from simulate import simulate


@pytest.fixture(scope="module")
def config():
    cfg = load_config()
    return cfg


@pytest.fixture(scope="module")
def design(config):
    return build_design(config, load_properties(config), load_scenes(config))


def records_from(documents, config):
    rows = [row for doc in documents for row in doc["data"]]
    return rows_to_records(rows, config["attention_max_wrong"])


def test_rating_orders_are_latin_squares():
    orders = np.array(rating_orders(14, np.random.default_rng(0)))
    for lines in (orders, orders.T):      # every property once per participant and once per position
        assert all(sorted(line) == list(range(14)) for line in lines)


def test_screened_out_properties_are_not_shown(config, design):
    dropped = {p["id"] for p in load_properties(config, screened_only=False) if not p["screened_in"]}
    shown = {design["properties"][k]["id"] for plan in design["plans"] for k in plan["ratings"]}
    assert dropped and not dropped & shown


def test_mongoexport_lines_and_array_are_read_alike(tmp_path, design, config):
    documents, _ = simulate(design, n=3, seed=1)
    lines, array = tmp_path / "lines.json", tmp_path / "array.json"
    lines.write_text("\n".join(json.dumps(d | {"_id": {"$oid": str(i)}}) for i, d in enumerate(documents)))
    array.write_text(json.dumps(documents))
    assert len(read_documents(lines)) == len(read_documents(array)) == 3
    assert read_rows([lines]) == read_rows([array])


def test_rows_become_one_record_per_worker(design, config):
    documents, _ = simulate(design, n=4, seed=2)
    # the browser sends a participant's rows in several batches; a resent batch must not duplicate rows
    split = []
    for doc in documents:
        rows = doc["data"]
        split += [{"data": rows[:10]}, {"data": rows[10:]}, {"data": rows[5:10]}]
    records = records_from(split, config)
    assert len(records) == 4
    rec = records[0]
    assert rec["finished"] and rec["consent"]
    assert [t["property"] for t in rec["importance"]] == rec["logged_plan"]["ratings"]
    ab = design["ab"]
    pairs = [p for p in rec["ab"] if not p["catch"] and p["property"] != "no_display"]
    assert len(pairs) == ab["tunable_per_participant"] * ab["scenes_per_property"] + ab["categorical_per_participant"]
    assert sum(p["catch"] for p in rec["ab"]) == ab["catch_pairs"]
    kind = {p["id"]: p["type"] for p in design["properties"]}
    per_prop = {}
    for p in pairs:
        per_prop.setdefault(p["property"], []).append(p["scene"])
    for prop, scenes in per_prop.items():  # tunable: two different scenes; categorical: one
        assert len(set(scenes)) == len(scenes) == (1 if kind[prop] == "categorical" else ab["scenes_per_property"])


def test_analysis_recovers_simulated_truth(config, design):
    documents, truth = simulate(design, n=400, seed=5, config=config)  # five tunable two-type properties
    summary = analyse(records_from(documents, config), load_properties(config), config)["summary"]
    assert np.corrcoef(summary["rating"], [truth[p]["rating"] for p in summary.index])[0, 1] > 0.95
    # H is recovered where enough participants chose a level in both scenes
    enough = summary[summary["H_n"] >= 40]
    assert np.corrcoef(enough["H"], [truth[p]["H"] for p in enough.index])[0, 1] > 0.7
    types = [p for p in summary.index if truth[p]["kind"] == "types" and summary.loc[p, "H_n"] >= 15]
    others = [p for p in summary.index if truth[p]["kind"] != "types" and summary.loc[p, "H_n"] >= 15]
    assert types and others
    assert summary.loc[types, "H"].mean() > summary.loc[others, "H"].mean() + 0.25
    assert summary["selected"].sum() <= config["select_n"]
    assert summary["status"].notna().all() and summary["p_selected"].between(0, 1).all()


def test_selected_properties_meet_every_rule(config, design):
    documents, _ = simulate(design, n=300, seed=4, config=config)
    summary = analyse(records_from(documents, config), load_properties(config), config)["summary"]
    chosen = summary[summary["selected"]]
    assert chosen["type"].isin(["continuous", "ordinal"]).all()
    assert (chosen["noticed_corrected"] >= config["noticed_min_share"]).all()
    assert (chosen["H"] >= config["heterogeneity_min"]).all()
    assert not summary.loc[summary["type"] == "categorical", "selected"].any()
    others = summary[summary["eligible"] & ~summary["selected"]]
    if len(chosen) and len(others):
        assert chosen["score"].min() >= others["score"].max()


def test_exclusions(config, design):
    documents, _ = simulate(design, n=20, seed=5)
    rows0, rows1, rows2, rows3 = (documents[i]["data"] for i in range(4))
    for row in rows0:
        if row["task"] == "attention":
            row["correct"] = False
    for row in rows1:
        row["debug"] = True
    for row in rows2:
        if row["task"] == "importance":
            row["rt"] = 200
    documents[3]["data"] = [row for row in rows3 if row["task"] != "final"]
    result = analyse(records_from(documents, config), load_properties(config), config)
    excluded = set(result["exclusions"].query("excluded")["pid"])
    assert {"sim0000", "sim0001", "sim0002", "sim0003"} <= excluded


def test_new_measures_are_recovered(config, design):
    from avprops.common import load_questionnaires
    from simulate import TRUST_MODERATED
    design = dict(design, questionnaires=[
        {k: q[k] for k in ("id", "name", "preamble", "labels")} | {"items": q["items"]}
        for q in load_questionnaires(config)])
    # 800, not 400: with 400 the recovery varies too much with the seed (any plans)
    documents, truth = simulate(design, n=800, seed=6, config=config)
    config = dict(config, colour_properties_without_cvd=False)  # count every pair (tested separately)
    result = analyse(records_from(documents, config), load_properties(config), config, load_questionnaires(config))
    assert abs(result["false_alarm_rate"] - truth["_global"]["false_alarm"]) < 0.05
    assert abs(result["prefers_no_display"] - truth["_global"]["prefer_no_display"]) < 0.06
    summary = result["summary"]
    # lower trust -> prefers the high (more information) level, for the moderated properties only
    r = summary["high_vs_propensity_to_trust_r"]
    moderated = r[list(TRUST_MODERATED)]
    assert (moderated < 0).all() and moderated.mean() < -0.2
    assert abs(r.drop(list(TRUST_MODERATED)).dropna().mean()) < 0.05
    # catch pairs and the no-display pair stay out of the property results
    assert "no_display" not in summary.index
    kept = set(result["participants"].query("not excluded")["pid"])
    counted = sum(1 for d in documents for row in d["data"] if row["worker_code"] in kept
                  and row["task"] == "ab" and not row["catch"] and row["property"] != "no_display")
    assert summary["ab_n"].sum() == counted
    assert (summary["comprehension_n_low"] + summary["comprehension_n_high"]).sum() == \
        result["n_kept"] * len(design["comprehension"])


def test_reversed_questionnaire_items_are_flipped(config):
    from avprops.analysis import questionnaire_scores
    from avprops.common import load_questionnaires
    ptt = [q for q in load_questionnaires(config) if q["id"] == "propensity_to_trust"]
    # strongly agrees with the two trusting items, strongly disagrees with the reversed one
    record = {"questionnaires": {"propensity_to_trust": {"ptt_1": 1, "ptt_2": 5, "ptt_3": 5}}}
    assert questionnaire_scores(record, ptt)["propensity_to_trust"] == 5.0


def test_false_alarms_can_exclude(config, design):
    documents, _ = simulate(design, n=10, seed=7)
    for row in documents[0]["data"]:
        if row["task"] == "ab" and row.get("catch"):
            row["noticed"] = True  # a difference reported between two identical clips
    strict = dict(config, max_catch_noticed=0)
    reasons = analyse(records_from(documents, strict), load_properties(strict), strict)["exclusions"] \
        .set_index("pid")["reasons"]
    assert "identical pairs" in reasons["sim0000"]


def test_subgroups_find_colour_vision_and_criticality_effects(config, design):
    from avprops.common import load_questionnaires
    from simulate import COLOUR_DEPENDENT, HIGH_CRITICALITY_EFFECT
    documents, _ = simulate(design, n=1200, seed=8, config=config)
    records = records_from(documents, config)
    result = analyse(records, load_properties(config), config, load_questionnaires(config), load_scenes(config))
    sub = result["subgroups"]
    for prop in COLOUR_DEPENDENT:
        rows = sub[(sub["property"] == prop) & (sub["factor"] == "colour_vision")].set_index("group")
        assert rows.loc["deficiency", "noticed_share"] < rows.loc["typical", "noticed_share"] - 0.25
        assert rows["p_noticed_differs"].iloc[0] < 0.05
    for prop in HIGH_CRITICALITY_EFFECT:
        rows = sub[(sub["property"] == prop) & (sub["factor"] == "criticality")].set_index("group")
        assert rows.loc["high", "prefer_high_share"] > rows.loc["low", "prefer_high_share"]
        assert rows["p_prefer_high_differs"].iloc[0] < 0.05
    # people with a colour vision deficiency are left out of the colour properties' main results
    cvd = {r["pid"] for r in records if r["demographics"].get("colour_vision_deficiency") == "Yes"}
    kept = set(result["participants"].query("not excluded")["pid"])
    for prop in COLOUR_DEPENDENT:
        counted = sum(1 for r in records if r["pid"] in kept - cvd for p in r["ab"]
                      if p["property"] == prop and not p["catch"])
        assert result["summary"].loc[prop, "ab_n"] == counted


def test_duplicate_ip_keeps_the_first_and_is_masked(config, design, tmp_path):
    documents, _ = simulate(design, n=6, seed=8)
    for k, doc in enumerate(documents):
        doc["ip"] = f"203.0.113.{k}"
    documents[4]["ip"] = documents[1]["ip"]           # participant 4 took part again from 1's address
    path = tmp_path / "entries.jsonl"
    path.write_text("\n".join(json.dumps(d) for d in documents) + "\n")
    records = rows_to_records(read_rows([path]), config["attention_max_wrong"])
    result = analyse(records, load_properties(config), config)
    reasons = result["exclusions"].set_index("pid")["reasons"]
    assert "same IP address" in reasons["sim0004"] and "same IP address" not in reasons["sim0001"]
    ips = result["participants"].set_index("pid")["ip"]
    assert ips["sim0004"] == ips["sim0001"] and all(ip.startswith("0.0.0.") for ip in ips)
    assert "203.0.113" not in result["participants"].to_csv()


def records_with_ips(documents, config, tmp_path):
    """Records read from the file the server writes, so every row carries its document's IP address."""
    path = tmp_path / "entries.jsonl"
    path.write_text("\n".join(json.dumps(d) for d in documents) + "\n")
    return rows_to_records(read_rows([path]), config["attention_max_wrong"])


def attentive(document):
    """The simulated participant answers every attention check correctly."""
    for row in document["data"]:
        if row["task"] == "attention":
            row["correct"] = True
    return document


def test_reloaded_session_is_kept_but_ended_sessions_still_count(config, design, tmp_path):
    documents, _ = simulate(design, n=3, seed=12)
    for k, doc in enumerate(documents):
        attentive(doc)["ip"] = f"198.51.100.{k}"
    # participant 0 reloaded the page halfway: that attempt has another code and never ended
    reloaded = {"ip": documents[0]["ip"],
                "data": [dict(r, worker_code="AVFIRSTATTEMPT") for r in documents[0]["data"][:25]]}
    # participant 1 was first stopped by the attention checks, then came back under a new code
    stopped = {"ip": documents[1]["ip"],
               "data": [dict(r, worker_code="AVSTOPPEDFIRST", **({"correct": False} if r["task"] == "attention" else {}))
                        for r in documents[1]["data"] if r["task"] != "final"]}
    records = records_with_ips([reloaded, stopped] + documents, config, tmp_path)
    reasons = analyse(records, load_properties(config), config)["exclusions"].set_index("pid")["reasons"]
    assert reasons["sim0000"] == "" and reasons["sim0002"] == ""
    assert reasons["AVFIRSTATTEMPT"] == "did not finish"
    assert "same IP address as an earlier participant" in reasons["sim0001"]


def test_forged_completion_is_flagged_and_left_out(config, design, tmp_path):
    from payments import payments
    documents, _ = simulate(design, n=3, seed=13)
    for k, doc in enumerate(documents):
        attentive(doc)["ip"] = f"198.51.100.{k}"
    # one row sent to the server by hand: the last page, for a made-up code
    forged = {"ip": "203.0.113.9", "data": [{"worker_code": "AVFORGEDCODE00", "trial_index": 0, "task": "final",
                                             "response": {"comment": ""}}]}
    records = records_with_ips(documents + [forged], config, tmp_path)
    properties = load_properties(config)
    result = analyse(records, properties, config)
    ratings, ab = expected_trials(config, properties)
    reasons = result["exclusions"].set_index("pid")["reasons"]
    assert reasons["AVFORGEDCODE00"] == f"incomplete data (no consent, 0 of {ratings} importance ratings, 0 of {ab} A/B pairs)"
    assert result["n_kept"] == 3
    review = payments(records, config, properties).set_index("code")["review"]
    assert review["AVFORGEDCODE00"].startswith("incomplete data") and review["sim0000"] == ""


def test_design_versions_are_not_pooled_silently(config, design):
    documents, _ = simulate(design, n=6, seed=14)
    for k, doc in enumerate(documents):
        for row in attentive(doc)["data"]:
            if k < 3:
                row["design_generated_at"] = "2026-01-01T00:00:00+00:00"
    properties = load_properties(config)
    with pytest.raises(ValueError, match="different designs"):
        analyse(records_from(documents, config), properties, config)
    current = dict(config, design_versions=[design["generated_at"]])
    reasons = analyse(records_from(documents, current), properties, current)["exclusions"]["reasons"]
    assert [r.startswith("other design version") for r in reasons] == [True] * 3 + [False] * 3


def test_other_study_is_left_out(config, design):
    documents, _ = simulate(design, n=2, seed=15)
    other = config["study_id"] + "_other"
    for row in documents[0]["data"]:
        row["study_id"] = other
    reasons = analyse(records_from(documents, config), load_properties(config), config)["exclusions"] \
        .set_index("pid")["reasons"]
    assert f"other study ({other})" in reasons["sim0000"]
    assert "other study" not in reasons["sim0001"]


def test_public_export_has_no_codes_ips_or_exact_ages(config, design, tmp_path):
    from avprops.publish import anonymise
    documents, _ = simulate(design, n=5, seed=9)
    for k, doc in enumerate(documents):
        doc["ip"] = f"203.0.113.{k}"
    path = tmp_path / "entries.jsonl"
    path.write_text("\n".join(json.dumps(d) for d in documents) + "\n")
    records = rows_to_records(read_rows([path]), config["attention_max_wrong"])
    tables = anonymise(records, seed=1)
    text = "".join(t.to_csv() for t in tables.values())
    assert "sim000" not in text and "203.0.113" not in text
    people = tables["participants"]
    assert sorted(people["participant"]) == [f"P{k:04d}" for k in range(1, 6)]
    assert "age" not in people and people["age_band"].str.match(r"^\d+(-\d+|\+)$").all()
    assert len(tables["ab"]) and len(tables["importance"])


def test_payment_status(config, design):
    from payments import payments
    documents, _ = simulate(design, n=3, seed=10)
    for row in documents[0]["data"]:
        if row["task"] == "attention":
            row["correct"] = False
    documents[0]["data"] = [r for r in documents[0]["data"] if r["task"] != "final"]
    documents[1]["data"] = [r for r in documents[1]["data"] if r["task"] not in ("final", "attention")]
    status = payments(records_from(documents, config), config).set_index("code")["status"]
    assert status.to_dict() == {"sim0000": "partial", "sim0001": "none", "sim0002": "full"}


def test_scene_limit_mixes_risk_and_countries():
    from avprops.design import limit_scenes
    scenes = [{"id": f"s{k}", "criticality": "high" if k < 4 else "low", "country": ["NL", "NL", "US", "IN", "NL", "JP"][k]}
              for k in range(6)]
    checked = {f"s{k}": {"p": {"changed": 1.0 - k / 10}} for k in range(6)}  # s0 differs most
    limited = limit_scenes({"p": [s["id"] for s in scenes]}, scenes, checked, 3)["p"]
    meta = {s["id"]: s for s in scenes}
    assert len(limited) == 3 and "s0" in limited
    assert {meta[s]["criticality"] for s in limited} == {"high", "low"}
    assert len({meta[s]["country"] for s in limited}) == 3
    assert limit_scenes({"p": ["s0", "s1"]}, scenes, checked, 0) == {"p": ["s0", "s1"]}


def test_heterogeneity_tells_stable_types_from_coin_flips():
    from avprops.analysis import icc_two
    rng = np.random.default_rng(0)
    types = rng.choice([-1.0, 1.0], 400)                      # each person always picks their level
    assert icc_two(types, types) == pytest.approx(1.0)
    flips = rng.choice([-1.0, 1.0], (2, 400))                 # nobody cares: two independent coin flips
    assert abs(icc_two(*flips)) < 0.12
    consensus = np.where(rng.random((2, 400)) < 0.9, 1.0, -1.0)  # everyone prefers high, with slips
    assert abs(icc_two(*consensus)) < 0.12


def test_scrubbed_file_has_no_ips_and_the_same_exclusions(config, design, tmp_path):
    from scrub_ips import scrub
    documents, _ = simulate(design, n=6, seed=16)
    for k, doc in enumerate(documents):
        attentive(doc)["ip"] = f"203.0.113.{k}"
    documents[4]["ip"] = documents[1]["ip"]           # a second participation from one address
    scrubbed, n = scrub(documents)
    assert n == 5 and "203.0.113" not in json.dumps(scrubbed)
    properties = load_properties(config)
    before = analyse(records_with_ips(documents, config, tmp_path), properties, config)["exclusions"]
    after = analyse(records_with_ips(scrubbed, config, tmp_path), properties, config)["exclusions"]
    assert before.set_index("pid")["reasons"].to_dict() == after.set_index("pid")["reasons"].to_dict()
    assert scrub(scrubbed)[1] == 0                    # running it again changes nothing


def test_plans_follow_the_design(design):
    from avprops.design import expand_plan
    kind = {p["id"]: p["type"] for p in design["properties"]}
    ab = design["ab"]
    for raw in design["plans"][:100]:
        plan = expand_plan(raw, design)
        pairs = [p for p in plan["pairs"] if not p["catch"] and p["property"] != "no_display"]
        scenes = {}
        for p in pairs:
            assert p["scene"] in ab["scenes"][p["property"]]       # only scenes where the pair differs
            assert {p["a_level"], p["b_level"]} == {"low", "high"}
            scenes.setdefault(p["property"], []).append(p["scene"])
        assert sum(kind[p] != "categorical" for p in scenes) == ab["tunable_per_participant"]
        for prop, used in scenes.items():
            assert len(set(used)) == len(used) == (1 if kind[prop] == "categorical" else ab["scenes_per_property"])
        catches = [p for p in plan["pairs"] if p["catch"]]
        assert len(catches) == ab["catch_pairs"] and all(p["a_level"] == p["b_level"] for p in catches)
        assert sum(p["property"] == "no_display" for p in plan["pairs"]) == int(ab["no_display"])
        shown = plan["pairs"]  # a property's two pairs are never shown one right after the other
        assert not any(a["property"] == b["property"] and not a["catch"] and not b["catch"]
                       for a, b in zip(shown, shown[1:]))


def test_plans_are_counterbalanced(design):
    """Plans are handed out in turn, so any run of consecutive plans is balanced, as in a
    counterbalanced design: rating orders, compared properties, scenes per property and sides."""
    from collections import Counter
    from avprops.design import expand_plan
    plans = [expand_plan(raw, design) for raw in design["plans"]]
    n = len(design["properties"])
    for start in range(0, len(plans) - n + 1, n):  # in every block each property is at each position once
        assert all(len(set(position)) == n for position in zip(*(p["ratings"] for p in plans[start:start + n])))
    real = [[q for q in p["pairs"] if not q["catch"]] for p in plans]
    kind = {p["id"]: p["type"] for p in design["properties"]}
    for group in (lambda k: kind[k] != "categorical", lambda k: kind[k] == "categorical"):
        counts = Counter(q["property"] for pairs in real for q in pairs if q["property"] != "no_display" and group(q["property"]))
        assert max(counts.values()) - min(counts.values()) <= 2 * design["ab"]["scenes_per_property"]
    for prop, allowed in design["ab"]["scenes"].items():
        scenes = Counter(q["scene"] for pairs in real for q in pairs if q["property"] == prop)
        assert max(scenes.values()) - min(scenes.values()) <= 1 and set(scenes) == set(allowed)
    for pairs in real:  # high level (or the display) on A in half of a participant's pairs
        on_a = sum(q["a_level"] in ("high", "baseline") for q in pairs)
        assert abs(on_a - len(pairs) / 2) <= 1
        by_prop = {}
        for q in pairs:
            by_prop.setdefault(q["property"], []).append(q["a_level"])
        assert all(sorted(levels) == ["high", "low"] for levels in by_prop.values() if len(levels) == 2)
    for p in plans:  # catch pairs not at the start and not next to each other
        catch = [k for k, q in enumerate(p["pairs"]) if q["catch"]]
        assert all(k >= 2 for k in catch) and not any(b - a == 1 for a, b in zip(catch, catch[1:]))


def test_every_campaign_is_balanced_on_its_own(design):
    """Each campaign (participant region) gets plans 0, 1, 2, ... from its own counter, so each
    region's participants are a prefix of the plan list. Every prefix must be balanced, not only
    the full list: no property twice at a position within a block of rating orders, compared properties and their scenes
    within one participant of each other, and the high level on side A in half of each property's
    pairs (within one)."""
    from collections import Counter
    from avprops.design import expand_plan
    plans = [expand_plan(raw, design) for raw in design["plans"]]
    kind = {p["id"]: p["type"] for p in design["properties"]}
    size = len(design["properties"])
    for start in range(0, len(plans), size):
        block = [p["ratings"] for p in plans[start:start + size]]
        assert all(len(set(position)) == len(block) for position in zip(*block))
    per_property = design["ab"]["scenes_per_property"]
    for n in range(1, min(len(plans), 200) + 1):
        real = [q for p in plans[:n] for q in p["pairs"] if not q["catch"] and q["property"] != "no_display"]
        for categorical, size in ((False, per_property), (True, 1)):
            group = [k for k in kind if (kind[k] == "categorical") == categorical]
            counts = Counter(q["property"] for q in real if q["property"] in group)
            assert max(counts.get(k, 0) for k in group) - min(counts.get(k, 0) for k in group) <= size, n
        for prop, allowed in design["ab"]["scenes"].items():
            scenes = Counter(q["scene"] for q in real if q["property"] == prop)
            assert max(scenes.get(s, 0) for s in allowed) - min(scenes.get(s, 0) for s in allowed) <= 1, (n, prop)
        on_a, total = Counter(), Counter()
        for q in real:
            if q["a_level"] in ("high", "low"):
                total[q["property"]] += 1
                on_a[q["property"]] += q["a_level"] == "high"
        assert all(abs(on_a[k] - total[k] / 2) <= 1 for k in total), n


def test_campaigns_need_a_clip_from_their_region(config):
    from avprops.design import campaign_regions
    regions = {"IN": "South Asia", "NL": "Europe & Central Asia", "KE": "Sub-Saharan Africa"}
    assert campaign_regions({"campaigns": {"sas": "South Asia"}}, ["IN", "NL"], regions) == {"sas": "South Asia"}
    with pytest.raises(ValueError, match="no clip"):
        campaign_regions({"campaigns": {"ssa": "Sub-Saharan Africa"}}, ["IN", "NL"], regions)
    with pytest.raises(ValueError, match="not a region"):
        campaign_regions({"campaigns": {"x": "Atlantis"}}, ["IN"], regions)


def test_region_and_driving_side_matches(config):
    from avprops.analysis import _group_of, driving_side, region_of
    assert (region_of("BD"), driving_side("BD")) == ("South Asia", "left")
    assert (region_of("EG"), driving_side("JP")) == ("Middle East, North Africa, Afghanistan & Pakistan", "left")
    scenes = {"jaipur": {"country": "IN"}, "kobe": {"country": "JP"}, "chicago": {"country": "US"}}
    bangladeshi = {"demographics": {"country_residence": "AE", "country_longest": "BD"}}
    group = lambda factor, scene: _group_of(factor, bangladeshi, {"scene": scene}, scenes)
    assert [group("region_match", s) for s in scenes] == ["same region", "other region", "other region"]
    assert [group("side_match", s) for s in scenes] == ["same side", "same side", "other side"]
    assert [group("familiarity", s) for s in scenes] == ["other country"] * 3


def test_simulated_sessions_follow_their_logged_plan(config, design):
    from avprops.crowd import plan_mismatches
    documents, _ = simulate(design, n=20, seed=17, config=config)
    records = records_from(documents, config)
    assert all(r["plan_index"] is not None for r in records)
    assert [plan_mismatches(r) for r in records] == [[] for _ in records]
    # a drifted record is caught
    records[0]["ab"][0]["scene"] = "somewhere_else"
    assert plan_mismatches(records[0])


def test_property_with_several_high_levels_is_reported_per_alternative(config):
    # the palette is screened out of the study, but is the property with several high levels
    properties = [p | {"screened_in": True} for p in load_properties(config, screened_only=False)
                  if p["screened_in"] or p["id"] == "palette_id"]
    design = build_design(config, properties, load_scenes(config))
    documents, _ = simulate(design, n=300, seed=18, config=config)
    summary = analyse(records_from(documents, config), properties, config)["summary"]
    by_variant = summary.loc["palette_id", "majority_by_variant"]
    assert all(v in by_variant for v in ("okabe_ito", "minimalist_hud", "high_saliency"))
    assert summary.loc["path_width", "majority_by_variant"] == ""
    if summary.loc["palette_id", "status"].startswith("categorical"):
        assert "per alternative" in summary.loc["palette_id", "status"]


def test_public_data_reproduce_the_analysis(config, design, tmp_path):
    from avprops.analysis import apply_exclusions
    from avprops.common import load_questionnaires
    from avprops.publish import anonymise, load_public
    documents, _ = simulate(design, n=120, seed=19, config=config)
    for row in documents[0]["data"]:                    # one participant the analysis excludes
        if row["task"] == "attention":
            row["correct"] = False
    records = records_from(documents, config)
    properties, questionnaires = load_properties(config), load_questionnaires(config)
    raw = analyse(records_from(documents, config), properties, config, questionnaires)
    _, exclusions = apply_exclusions(records, config, properties)
    for name, table in anonymise(records, seed=3, exclusions=exclusions).items():
        table.to_csv(tmp_path / f"{name}.csv", index=False)
    public = analyse(load_public(tmp_path, [q["id"] for q in questionnaires]), properties, config, questionnaires)
    assert public["n_kept"] == raw["n_kept"] < 120     # the same participants kept
    columns = ["rating", "noticed_corrected", "H", "H_n", "score", "majority_by_variant", "status"]
    pd.testing.assert_frame_equal(public["summary"][columns].sort_index(), raw["summary"][columns].sort_index())


def test_server_session_checks():
    """Rows of one code from two session tokens, or a completion faster than the server's clock
    allows, are excluded (and so flagged for the payment review)."""
    from avprops.crowd import rows_to_records
    config = load_config()

    def rows(code, session, started, received):
        meta = {"server_session": session, "server_started": started, "server_received": received}
        return [{"worker_code": code, "trial_index": 0, "task": "consent", "response": {"consent": "Yes"}, **meta},
                {"worker_code": code, "trial_index": 1, "task": "final", "response": {}, **meta}]

    minute = 60000
    data = (rows("ok", "a", 0, 25 * minute) + rows("fast", "b", 0, 3 * minute)
            + rows("two", "c", 0, 20 * minute)[:1] + rows("two", "d", 0, 30 * minute)[1:])
    records = {r["pid"]: r for r in rows_to_records(data, config["attention_max_wrong"])}
    assert records["ok"]["server_sessions"] == 1 and records["ok"]["server_minutes"] == 25
    _, table = apply_exclusions(list(records.values()), config)
    reasons = table.set_index("pid")["reasons"]
    assert "browser sessions" not in reasons["ok"] and "server's clock" not in reasons["ok"]
    assert "finished in 3.0 min by the server's clock" in reasons["fast"]
    assert "rows from 2 browser sessions" in reasons["two"]


def test_colour_vision_needs_its_own_consent():
    """Colour vision is health data: the record keeps whether its separate consent was given, and
    without the answer the participant counts in neither colour vision group."""
    from avprops.analysis import has_cvd
    rows = [{"worker_code": "a", "trial_index": 0, "task": "consent",
             "response": {"consent": "Yes", "consent_colour_vision": "No"}},
            {"worker_code": "a", "trial_index": 1, "task": "demographics", "response": {"gender": "Male"}}]
    record = rows_to_records(rows, 1)[0]
    assert record["consent"] and not record["consent_colour_vision"]
    assert "colour_vision_deficiency" not in record["demographics"] and not has_cvd(record)


def test_gaze_is_placed_on_the_videos():
    from avprops.gaze import clip_time, locate, pair_gaze, tracking_ok
    gaze = {"rects": {"A": {"left": 0, "top": 100, "width": 600, "height": 340},
                      "B": {"left": 624, "top": 100, "width": 600, "height": 340}},
            "scroll": [[0, 0], [5000, 200]],                       # scrolled 200 px down at 5 s
            "timing": {"A": {"start_ms": 500, "duration_s": 14.0}},
            "samples": [[300, 270, 1000], [900, 270, 2000], [900, 270, 3000], [300, 600, 4000],
                        [300, 70, 6000]]}                          # after the scroll A sits at y -100..240
    assert locate(gaze, [300, 270, 1000]) == ("A", 0.5, 0.5)
    assert locate(gaze, [900, 270, 2000])[0] == "B"
    assert locate(gaze, [300, 600, 4000])[0] is None              # below the videos
    assert locate(gaze, [300, 70, 6000])[0] == "A"
    assert clip_time(gaze, "A", 15500) == 1.0 and clip_time(gaze, "B", 2000) is None
    g = pair_gaze({"gaze": gaze, "preferred_option": "B"})
    assert g["samples"] == 5 and g["share_a"] == 0.4 and g["share_b"] == 0.4 and g["switches"] == 2
    assert g["share_on_preferred"] == 0.5
    ok = {"eye_tracking": {"validations": [{"phase": "initial", "percent_in_roi": [80, 70, 90, 60, 75]}]}}
    poor = {"eye_tracking": {"validations": [{"phase": "initial", "percent_in_roi": [80, 70, 0, 60, 75]}]}}
    assert tracking_ok(ok) and not tracking_ok(poor) and not tracking_ok({})


def test_results_figures_and_tables(config, design, tmp_path, capsys):
    from avprops.results import write_results
    documents, _ = simulate(design, n=120, seed=3, config=config)
    result = analyse(records_from(documents, config), load_properties(config), config, None, load_scenes(config))
    write_results(result, config, tmp_path)
    for name in ("importance", "selection", "ab_preference"):
        html = (tmp_path / "figures" / f"{name}.html").read_text()
        assert "Plotly" in html and 'src="https://cdn.plot.ly' not in html  # plotly.js embedded, opens offline
    for name in ("participants", "results", "subgroups"):
        tex = (tmp_path / "tables" / f"{name}.tex").read_text()
        assert r"\toprule" in tex and r"\bottomrule" in tex
    results = (tmp_path / "tables" / "results.tex").read_text()
    assert all(name.replace("_", r"\_") in results for name in result["summary"]["name"])
    log = capsys.readouterr().out
    assert "=== Participants" in log and "Task A: importance" in log and "selection: score" in log
