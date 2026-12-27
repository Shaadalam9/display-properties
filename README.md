# Which visual properties matter in AV explanation displays

A crowdsourced study to decide which visual properties of an automated-vehicle (AV) explanation display are worth
personalising. Participants watch real dashcam clips with an explanation display drawn on top. For each of 14 display
properties they choose the version they prefer (or say they don't mind), and they then compare pairs of clips that
differ in one property. A pre-registered rule selects up to four properties on which people hold stable, different
preferences, and fixes everything else. A follow-up preference optimisation tunes only those.

<p align="center">
  <img src="docs/figures/display.gif" width="640" alt="The default display in Valencia: the planned path on the road and markers above the pedestrians the car reacts to">
  <br><em>The default display in one of the 20 scenes: the car's planned path, and markers above the pedestrians it
  reacts to.</em>
</p>

The crowdsourcing setup follows [bazilinskyy/ehmi-vehicles](https://github.com/bazilinskyy/ehmi-vehicles): a
[jsPsych](https://www.jspsych.org) 8 experiment served by Node.js (Express), with the analysis in Python.

**Contents:** [Quick start](#quick-start) · [How it works](#how-it-works) · [The properties](#the-properties) ·
[The scenes](#the-scenes) · [What participants do](#what-participants-do) · [Making the stimuli](#making-the-stimuli) ·
[Running the experiment](#running-the-experiment) · [Analysis](#analysis) · [Data and privacy](#data-and-privacy) ·
[Repository layout](#repository-layout) · [Footage](#footage) · [License](#license)

## Quick start

Requirements: Node.js 22, Python 3.12 and [`uv`](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/Shaadalam9/display-properties.git
cd display-properties
npm install && uv sync

uv run pytest                                            # all tests, including the front end in a headless browser
uv run python simulate.py --n 150                        # synthetic participants with a known ground truth
uv run python analysis.py --data data/simulated/entries.jsonl --out _output/simulated
npm start                                                # the experiment at http://localhost:3000/?debug=true
```

The video clips are not in this repository (third-party footage, see [Footage](#footage)), so a fresh clone runs the
experiment without videos; [Making the stimuli](#making-the-stimuli) describes how they are produced.

## How it works

```mermaid
flowchart LR
    lit["Literature review<br/>~35 candidate properties"] --> screen["Screening<br/>14 properties that can be<br/>shown in a clip"]
    dash["Dashcam drives<br/>in many cities"] --> scan["scan_videos.py<br/>calm and risky stretches"]
    scan --> geo["Perception pipeline<br/>road users, path, depth,<br/>camera calibration"]
    geo --> render["render_stimuli.py<br/>low and high clip<br/>per property and scene"]
    screen --> render
    render --> exp["Online experiment<br/>which-version questions + A/B pairs"]
    exp --> ana["analysis.py<br/>pre-registered rules"]
    ana --> sel["~4 properties<br/>to personalise"]
```

1. The literature review (`reports/AV display property literature.md`) lists the candidate properties and the
   evidence for each. Properties with consensus are fixed; those that can be shown in a video clip are screened in.
2. Scenes are cut from long dashcam drives in many cities (the CROWD dataset): one calm and one risky stretch per city.
3. A perception pipeline extracts, per frame, the road users, the car's planned path, distances and the camera
   calibration. The renderer draws the display from that geometry, once per property level, so the two clips of a
   pair differ in that one property only.
4. Participants choose, for each property, the version they prefer or that they don't mind, and compare A/B clips;
   the analysis applies the selection rules.

## The properties

`study/properties.json` lists every candidate property with its source, its levels and why it was screened in or out.
These are the 14 configurations the study checks. Each one is a single setting of the display; its two clips
(low and high) differ only in that setting, everything else stays at the default. The clips below are the ones
participants see with each property on the importance pages; in the A/B pairs they see the two levels as full
videos instead.

**Planned path**

| Property | What changes | Low (left) vs high (right) |
|---|---|---|
| **Path visibility**<br>`trajectory_alpha` | How clearly the car's planned path is drawn on the road.<br><br>Low: Faint<br>High: Solid | <img src="docs/figures/properties/trajectory_alpha.gif" width="420" alt="Path visibility: Faint vs Solid"> |
| **Path width**<br>`path_width` | How wide the planned path is drawn.<br><br>Low: Thin line<br>High: As wide as the car | <img src="docs/figures/properties/path_width.gif" width="420" alt="Path width: Thin line vs As wide as the car"> |
| **Path length**<br>`path_length` | How far ahead the planned path is shown.<br><br>Low: Short (about 8 m)<br>High: Long (about 35 m) | <img src="docs/figures/properties/path_length.gif" width="420" alt="Path length: Short (about 8 m) vs Long (about 35 m)"> |
| **Path style**<br>`path_style` | Whether the path is a plain band or has moving arrows on it.<br><br>Low: Plain band<br>High: Moving arrows | <img src="docs/figures/properties/path_style.gif" width="420" alt="Path style: Plain band vs Moving arrows"> |

**Planned manoeuvre**

| Property | What changes | Low (left) vs high (right) |
|---|---|---|
| **Action message**<br>`manoeuvre_cue` | An icon and a short text that say what the car is doing.<br><br>Low: No message<br>High: Message, e.g. 'Waiting at crossing' | <img src="docs/figures/properties/manoeuvre_cue.gif" width="420" alt="Action message: No message vs Message, e.g. 'Waiting at crossing'"> |

**Road users**

| Property | What changes | Low (left) vs high (right) |
|---|---|---|
| **Highlight strength**<br>`mask_alpha` | How strongly the display colours the road users.<br><br>Low: Weak<br>High: Strong | <img src="docs/figures/properties/mask_alpha.gif" width="420" alt="Highlight strength: Weak vs Strong"> |
| **Which road users are highlighted**<br>`highlight_scope` | Whether the display highlights only the road users that the car reacts to, or all the road users it has detected.<br><br>Low: Only those the car reacts to<br>High: All road users | <img src="docs/figures/properties/highlight_scope.gif" width="420" alt="Which road users are highlighted: Only those the car reacts to vs All road users"> |
| **Highlight style**<br>`highlight_style` | How the display marks road users.<br><br>Low: Outline<br>High: Filled shape | <img src="docs/figures/properties/highlight_style.gif" width="420" alt="Highlight style: Outline vs Filled shape"> |
| **Colour by road-user type**<br>`class_colours` | Whether people and vehicles are highlighted in different colours.<br><br>Low: One colour for all<br>High: People yellow, vehicles violet | <img src="docs/figures/properties/class_colours.gif" width="420" alt="Colour by road-user type: One colour for all vs People yellow, vehicles violet"> |
| **Size of the pedestrian marker**<br>`marker_size` | The size of the dot above each pedestrian.<br><br>Low: Small<br>High: Large | <img src="docs/figures/properties/marker_size.gif" width="420" alt="Size of the pedestrian marker: Small vs Large"> |
| **Other road users' paths**<br>`predicted_paths` | Arrows that show where moving road users are going.<br><br>Low: No arrows<br>High: Arrows | <img src="docs/figures/properties/predicted_paths.gif" width="420" alt="Other road users' paths: No arrows vs Arrows"> |

**Text**

| Property | What changes | Low (left) vs high (right) |
|---|---|---|
| **Explanation text**<br>`explanation_detail` | A short text that says what the car is doing and why.<br><br>Low: No text<br>High: Text, e.g. 'Waiting: pedestrians crossing' | <img src="docs/figures/properties/explanation_detail.gif" width="420" alt="Explanation text: No text vs Text, e.g. 'Waiting: pedestrians crossing'"> |

**Vehicle state**

| Property | What changes | Low (left) vs high (right) |
|---|---|---|
| **Confidence bar**<br>`confidence_indicator` | A bar that shows how sure the car is that it has seen the road users around it correctly, such as the people and vehicles it is reacting to. The fuller the bar, the surer the car; when the car is unsure, the bar is short and grey.<br><br>Low: No bar<br>High: Bar | <img src="docs/figures/properties/confidence_indicator.gif" width="420" alt="Confidence bar: No bar vs Bar"> |

**Context**

| Property | What changes | Low (left) vs high (right) |
|---|---|---|
| **Background dimming**<br>`background_dim_alpha` | Whether the background is darkened, so that the path and the road users stand out.<br><br>Low: Not darkened<br>High: Darkened | <img src="docs/figures/properties/background_dim_alpha.gif" width="420" alt="Background dimming: Not darkened vs Darkened"> |

Eight of the properties are tunable (continuous: path visibility, width and length, highlight
strength, marker size, background dimming; ordinal: explanation text, confidence bar) and can be selected for
the optimisation. The other six are categorical (on/off or a choice between styles) and are settled by the majority
preference. Each is tested at two levels, so the study shows whether a property is worth tuning, not where within its
range people's preferences lie.

Three of these are also parameters of the follow-up preference study: highlight strength, path visibility and
background dimming (its fourth, the colour palette, is not tested here). Their ranges lie inside that study's, with
the lowest path visibility and highlight strength raised so that both stay visible on the footage. This lets that
study's choice of parameters be checked against the preferences found here.

**Not in the study.** Distance labels, a status panel and the panel position are kept as reserves. Placement, audio,
when the display is shown (always around the event), path certainty colour (the path in a recorded clip is known
exactly), colour palette (too many things change at once to judge in one question), on-demand display, explanation
timing, path shape and text size are fixed or excluded. `properties.json` gives the reason for each.

## The scenes

Twenty 14-second scenes: one calm and one risky stretch from each of nine cities on five continents (Mexico City
calm only: its risky clip has a cut in the footage and was dropped), plus three earlier scenes from the USA and Egypt.
Kigali (Rwanda) was added so that Sub-Saharan Africa has both a clip country and a recruitment campaign. Each scene
records its country (to compare clips from a participant's own country with clips from elsewhere) and its criticality
(to compare calm and risky situations).

<p align="center">
  <img src="docs/figures/scenes.jpg" alt="A frame of each of the scenes during its event, with the default display">
</p>

| Scene | City | Country | Risk | Source (start) |
|---|---|---|---|---|
| `pedestrian_crossing` | – | USA | risky | [TuCsyBF3nHU at 77:11](https://www.youtube.com/watch?v=TuCsyBF3nHU&t=4631s) |
| `braking_in_traffic` | – | Egypt | calm | [Esyp2P0uJu4 at 4:48](https://www.youtube.com/watch?v=Esyp2P0uJu4&t=288s) |
| `unexpected_obstacle` | – | Egypt | risky | [Esyp2P0uJu4 at 4:36](https://www.youtube.com/watch?v=Esyp2P0uJu4&t=276s) |
| `rotterdam_calm` | Rotterdam | Netherlands | calm | [m9M4MYI_tAY at 16:22](https://www.youtube.com/watch?v=m9M4MYI_tAY&t=982s) |
| `rotterdam_risky` | Rotterdam | Netherlands | risky | [m9M4MYI_tAY at 42:27](https://www.youtube.com/watch?v=m9M4MYI_tAY&t=2547s) |
| `valencia_calm` | Valencia | Spain | calm | [G7wQRZ3nopk at 40:18](https://www.youtube.com/watch?v=G7wQRZ3nopk&t=2418s) |
| `valencia_risky` | Valencia | Spain | risky | [G7wQRZ3nopk at 44:19](https://www.youtube.com/watch?v=G7wQRZ3nopk&t=2659s) |
| `chicago_calm` | Chicago | USA | calm | [XzwI2rGmf04 at 11:56](https://www.youtube.com/watch?v=XzwI2rGmf04&t=716s) |
| `chicago_risky` | Chicago | USA | risky | [XzwI2rGmf04 at 59:19](https://www.youtube.com/watch?v=XzwI2rGmf04&t=3559s) |
| `mexico_city_calm` | Mexico City | Mexico | calm | [MpA3FHZ3yZc at 39:34](https://www.youtube.com/watch?v=MpA3FHZ3yZc&t=2374s) |
| `jaipur_calm` | Jaipur | India | calm | [jwZV8i60Sbs at 14:14](https://www.youtube.com/watch?v=jwZV8i60Sbs&t=854s) |
| `jaipur_risky` | Jaipur | India | risky | [jwZV8i60Sbs at 1:34](https://www.youtube.com/watch?v=jwZV8i60Sbs&t=94s) |
| `hanoi_calm` | Hanoi | Vietnam | calm | [AKaJkDqrOjU at 6:08](https://www.youtube.com/watch?v=AKaJkDqrOjU&t=368s) |
| `hanoi_risky` | Hanoi | Vietnam | risky | [AKaJkDqrOjU at 8:17](https://www.youtube.com/watch?v=AKaJkDqrOjU&t=497s) |
| `kobe_calm` | Kobe | Japan | calm | [TJjqYeYyIoE at 10:36](https://www.youtube.com/watch?v=TJjqYeYyIoE&t=636s) |
| `kobe_risky` | Kobe | Japan | risky | [TJjqYeYyIoE at 24:16](https://www.youtube.com/watch?v=TJjqYeYyIoE&t=1456s) |
| `sydney_calm` | Sydney | Australia | calm | [wMu6Va5PhGY at 4:06](https://www.youtube.com/watch?v=wMu6Va5PhGY&t=246s) |
| `sydney_risky` | Sydney | Australia | risky | [wMu6Va5PhGY at 31:46](https://www.youtube.com/watch?v=wMu6Va5PhGY&t=1906s) |
| `kigali_calm` | Kigali | Rwanda | calm | [aNnhVomWrRg at 7:28](https://www.youtube.com/watch?v=aNnhVomWrRg&t=448s) |
| `kigali_risky` | Kigali | Rwanda | risky | [aNnhVomWrRg at 10:28](https://www.youtube.com/watch?v=aNnhVomWrRg&t=628s) |

`study/scenes.json` also holds each scene's explanation texts and event window (`event_s`: when the car reacts; the
display appears around it). `texts_verified` and `event_checked` stay false until someone has checked them against the
clip. `propose_events.py` proposes the event windows from the geometry (closest pedestrian ahead, strongest braking,
or the middle of the clip for routine driving) and writes a sheet per scene with speed, pedestrian distance and frames
(`data/review/events/`) to check them by eye.

## What participants do

The study takes about 30 minutes, on a computer (phones, tablets and screens below 1280 × 720 px cannot take part).

```mermaid
flowchart TD
    A[Consent and demographics] --> B[Questionnaires:<br/>trust in automation, affinity for technology]
    B --> K[Eye-tracker calibration]
    K --> C[Comprehension:<br/>clip stops, 'what will the car do next?']
    C --> D[Baseline clip + open question]
    D --> E[Task A: which version, or don't mind?<br/>14 properties, one per page]
    E --> F[Task B: 17 A/B pairs<br/>6 tunable properties in 2 scenes each,<br/>2 categorical, 2 catch pairs,<br/>display vs no display]
    F --> G[Wanted information:<br/>10 kinds of information, no to all the time]
    G --> H[Final comment, completion code]
```

1. **Consent and demographics:** age, nationality and country of residence, gender, driving licence, car use,
   experience with driver assistance and self-driving cars, familiarity with head-up displays, and colour vision, which
   is health data and so is asked only after its own consent question on the consent page (optional; without it colour
   vision is unknown).
2. **Questionnaires** (`study/questionnaires.json`): propensity to trust automation (Körber 2019, 3 items) and
   affinity for technology interaction (ATI, Franke et al. 2019, 9 items), to test whether preferences split by user
   type.
3. **Comprehension:** one clip per scene with a question, at a random level of one property. The clip stops before the
   car acts and the participant answers "What will the car do next?", before any property is named. Properties whose
   high level names the action in words (explanation text, action message) are left out here, as they would give the
   answer away. With two scenes and about 10–20 answers per level, this measure is exploratory.
4. **Open question (Task C):** a baseline clip, then "What should this display show, or show differently?"
   with ten examples to tick (the path, the next action, why, road users, danger, how sure it is, speed, distance,
   less information, something else) and a text box.
5. **Importance (Task A):** the 14 properties one by one, one per page. Each page shows a large looping video of the
   property's two levels side by side, so that it is judged by what it looks like and not only by its name, and asks
   one question: "Which version would you like the car to show?" (the low version, the high version, or "I don't
   mind"). Choosing a version counts as "it matters": the share who do is the property's importance, and the version
   chosen gives the direction of the preference.
6. **A/B pairs (Task B):** the same situation with a property at its low and high level (sides randomised): did you
   see a difference, which video shows the display they would rather have as a passenger (much prefer A, slightly prefer
   A, equally good, slightly prefer B, much prefer B), and how much the difference matters (1–7). Each participant
   compares 6 of the 8 tunable properties,
   **each in two different scenes**, so that their two answers show whether they hold a stable preference or do not
   care; and 2 of the 6 categorical properties in one scene. Mixed in: **2 catch pairs** with the same clip on both
   sides (reporting a difference there is a false alarm) and the display vs the same clip without a display.
   "Continue" works only once the clips have played through (`ab_min_view_s`, 14 s).
7. **Wanted information:** whether the display should show ten kinds of information (the path, the next action,
   why, road users, where they are going, warnings, how sure the car is about what it sees, speed, traffic lights and
   signs, the route), each answered no, maybe, yes or yes, all the time.
8. Six attention checks between the trials, one about the videos themselves; three wrong answers end the study, with a
   partial payment.

The importance questions always come before the A/B pairs, so they may shape how the pairs are judged; this is a limitation
of the design. The analysis of user types (preference by trust and affinity for technology) is exploratory: at the
planned sample size it can only find large effects.

<table>
  <tr>
    <td width="45%"><img src="docs/figures/screen_importance.jpg" alt="An importance page: one property, a video of its two levels and the question which version the car should show"></td>
    <td width="55%"><img src="docs/figures/screen_pair.jpg" alt="An A/B pair: the same scene with and without the action message, and the questions below"></td>
  </tr>
  <tr>
    <td><em>Task A: the importance of one property.</em></td>
    <td><em>Task B: an A/B pair (here: the action message in Hanoi).</em></td>
  </tr>
</table>

<p align="center">
  <img src="docs/figures/preview.gif" width="640" alt="A property example: highlight strength at its low and high level">
  <br><em>A property example: highlight strength, weak (left) and strong (right).</em>
</p>

Data is saved after every trial, so the answers of participants who stop early are kept. Every random assignment of a
session (the order of the importance questions, which properties are compared in which scenes, the sides, the
catch pairs, the order of the pairs and the comprehension clips) comes from one of 500
**participant plans** made in Python (`avprops/design.py`, `build_plans`) and stored in `public/design.json`. The
server hands the plans out in turn (a counter in the database), so every run of consecutive participants is
counterbalanced: in each block of 14 plans every property is asked about at each position once, properties, scenes and sides
are spread evenly, a property is high on A in one of its scenes and on B in the other, and catch pairs never come first
or back to back. The experiment logs the plan in its first row; `simulate.py` uses the same plans, so
the experiment and the simulation cannot drift apart, and `plan_mismatches` checks a session against the plan it
logged.

## Making the stimuli

The clips are made, not filmed: a real dashcam clip with the display drawn on top by `avprops/clip_render.py`. Every
property is a parameter of that renderer, and each property in `properties.json` has a `render` block with the
settings of its low and high clip; everything else stays at the `baseline`. Source clips (`data/clips/`), geometry and
rendered clips (`public/stimuli/`) are not in git.

**Finding scenes.** `scan_videos.py` decodes each long drive at 2 frames per second, detects road users with YOLO and
scores every 14 s window by how close and central the road users ahead are (pedestrians, cyclists and motorcyclists
weigh 1.5 times as much). It leaves out windows with a cut, dark windows and, with `--segments`, anything outside the
stretches the dataset's mapping lists as car driving in the locality, and writes the calmest and riskiest windows
with a strip of frames to review. The score is a screen, not a measure of danger, so every scene is chosen by eye.

```bash
uv run --extra extract python scan_videos.py VIDEOS... --segments segments.csv --device cuda:0
```

**Geometry.** The renderer draws from per-frame overlay geometry: the planned path, the road users with outlines,
boxes, distances and track ids, an occlusion map and the explanation ramp (format documented in
`avprops/clip_render.py`). The geometry comes from a perception pipeline (`data/geometry_pipeline/`): YOLO26x
segmentation with ByteTrack, SegFormer road segmentation, Depth Anything V2 distances, a camera auto-calibration per
clip, and the travelled distance per frame (visual odometry). `repair_geometry.py` then makes the version the scenes
use (`data/geometry_repaired/`): the pipeline's outlines of vehicles that fill much of the picture stop part-way, so
these are taken from a second pass of the same model at a smaller input size; detections on burnt-in maps, on the car's
own bonnet and on a statue are dropped; and only road users and the bonnet hide the path. The **planned path is the path the car really drove
next**: the clips are recorded drives, so its future positions are known. `extract_trajectory.py` rebuilds it per clip
(`avprops/trajectory.py`: forward distance from the geometry, heading change from the sideways flow of the far field
in the video, with road users, the bonnet and logos left out, and no turning while the car stands still) into
`data/trajectory/<clip>.json`; the renderer draws the next metres of it in each frame. Vehicles within 2.5 m of that
path are the ones the car reacts to, highlighted from 3 s before they come near it (used only by the low level of
`highlight_scope`; every other clip colours all road users). A scene's `camera` is
only given where the auto-calibration found none. `extract_geometry.py` is a simpler fallback (YOLO segmentation,
ByteTrack and a straight path in the car's lane).

**Rendering.**

```bash
uv sync --extra extract                                  # detection and tracking dependencies
uv run python extract_geometry.py --device mps           # fallback geometry (cuda:0 on a GPU host)
uv run --extra extract python repair_geometry.py         # whole outlines for large vehicles (needs data/models/yolo26x-seg.pt)
uv run python render_stimuli.py --calibrate              # check each scene's camera constants
uv run python render_stimuli.py --preview                # a still of every clip, as a contact sheet
uv run python propose_events.py                          # event windows to check by eye (--apply writes them)
uv run python render_stimuli.py                          # the clips, as H.264, into public/stimuli/
uv run python render_stimuli.py --check --delivered      # how much each pair differs, on the delivered clips
uv run python render_stimuli.py --previews               # the property examples, from the rendered clips
uv run python make_design.py                             # uses the check to pick scenes per property
uv run python make_figures.py                            # the figures in this README
```

**The rendered files.** `public/stimuli/` (not in git) has 21 folders: one per scene (20) and `previews/`.

```
public/stimuli/
├── hanoi_risky/                         one folder per scene, 30 clips each
│   ├── baseline.mp4                     the default display
│   ├── none.mp4                         the same clip without a display
│   ├── trajectory_alpha_low.mp4         low and high clip of each property
│   ├── trajectory_alpha_high.mp4
│   └── ...                              (14 properties x 2)
├── valencia_calm/ ... (18 more scenes)
└── previews/                            14 short side-by-side clips for the importance pages
```

Each scene folder holds 1 baseline + 1 no-display clip + 14 properties × 2 levels = 30
clips, so every property can be shown in every scene. The study uses fewer: each property's A/B pair uses 4 scenes
(below), so participants see 152 of the 600 clips, and only those are deployed. Clips are drawn at 1280 × 720 and
delivered at 960 × 540 (about 35 MB per participant); `render_stimuli.py --reencode` shrinks clips rendered before
that.

**Which scenes a property uses.** A property can only differ in a scene that has what it acts on: other road users'
paths need people moving sideways, colour by type needs vehicles. `--check --delivered` measures, per scene, the share of pixels that differ between the low and high clip
as participants get them (encoded, 960 px; lightly blurred so compression noise does not count) and flags pairs below
0.2% as `WEAK` (`--check` alone does the same on fresh renders). The result is `study/stimulus_check.json`, in git,
since it decides the design; `make_design.py` then lets each property's A/B pair use only the scenes where it passed,
at most 4 per property (`ab_max_scenes_per_property`), chosen to mix calm and risky scenes and countries.
Because the pipeline's path covers only where the car actually drives, the path properties pass mostly in scenes
where the car moves; the highlight properties act on pedestrians and pass mostly in the risky scenes. Both limit how
far the calm vs risky comparison can be read for those properties.

After any change to the properties, scenes or settings, regenerate the design (`public/design.json`):

```bash
uv run python make_design.py
```

## Running the experiment

```bash
npm install
npm start                                                # http://localhost:3000
```

Responses are appended to `data/entries.jsonl`, or to the file named by `DATA_FILE`. With `CONNECTION` set to a
MongoDB connection string they go to MongoDB instead, as in ehmi-vehicles.

URL parameters:
* `debug=true`: log to the browser console, skip the device check, allow continuing before a video ends, show the
  names of missing clips, and mark the data as debug (excluded from the analysis).
* `skip_to=tasks` (with `debug=true`): start at the importance questions and A/B tasks.
* `save_data=false`: do not send data to the server.
* `worker_code=<code>`: participant code to store with the data and show on the finish page. `PROLIFIC_PID` is used
  when present; otherwise a random 14-character code is made.
* `platform=<name>`: recruitment platform, stored with the data (e.g. `platform=microworkers`).
* `eye_tracking=false` (with `debug=true`): skip the camera, the calibration and the gaze recording.
* `campaign=<id>`: recruitment campaign, one per participant region (`campaigns` in `default.config`). The server
  keeps one plan counter per campaign, so each region's participants get plans 0, 1, 2, ... and are balanced on their
  own; links without a known campaign share one counter. Stored with the data.

**Eye tracking.** During the A/B pairs a webcam eye tracker (WebGazer, through jsPsych's WebGazer extension, as in
[trust-crowdsourced](https://github.com/bazilinskyy/trust-crowdsourced)) estimates where on the screen the
participant looks, once every 100 ms. A webcam is required (`eye_tracking` in `default.config`): the device check
asks for one, the camera is checked right after consent, and the tracker is calibrated (9 points, clicked twice) and
validated (5 points) before the first video, with one recalibration if needed. Gaze is recorded on every video from
then on; right before the A/B pairs a validation (and recalibration if needed) checks it again, and a second one
runs halfway through the pairs.
Each pair stores the gaze samples, the screen rectangles of both videos, a scroll log and when each video started,
so `avprops/gaze.py` can place each sample on video A or B, at a position in it and a moment of the clip. WebGazer
runs in the browser; no camera image is recorded or sent, and the camera is switched off after the last video. Its
error is about 100-200 px: enough to tell the two videos apart and give coarse positions within one. The
validation plugin is a copy (`public/js/vendor/`) with one fix: it froze when a validation point got no gaze samples.

**Hosting.** The live study runs on Heroku with a MongoDB database, as
[ehmi-vehicles](https://github.com/bazilinskyy/ehmi-vehicles) does. `app.js` serves the experiment and the clips and
stores the responses in MongoDB. The clips are not in git (third-party footage): `deploy/heroku.sh <app>` pushes the
committed code plus the clips the design needs (about 260 MB) straight to the Heroku app. Setup and steps are in
[`deploy/README.md`](deploy/README.md).

**Recruitment on Microworkers.** The campaign text and settings are in
[docs/microworkers_campaign.md](docs/microworkers_campaign.md); the draft pre-registration, written from the code
and settings, is [docs/preregistration.md](docs/preregistration.md). Run one campaign per participant region and give each the link `https://<app>.herokuapp.com/?platform=microworkers&campaign=<id>` (ids in the table in that file), and ask for the
completion code as proof. The link carries no worker ID: every participant gets a random code, which the finish page
shows (and the attention-fail page too, for the partial payment), so only Microworkers can link a code to a worker. To
approve submissions:

```bash
uv run python payments.py --data data/heroku_0.json --check CODE1 CODE2 ...
```

`payments.csv` lists every code as `full` (reached the end), `partial` (stopped by the attention checks) or `none`,
with a `review` column of quality flags (answered too fast, same IP address as an earlier participant, incomplete
data) for the researcher to decide on by hand; no payment is refused automatically. `incomplete data` on a `full`
code means the record lacks trials: rows lost on the way, or rows sent to the server by hand to fake a completion.
Delete `payments.csv` once everyone is paid.

**Sample.** To compare regions, run one campaign per region with the platform's country targeting and its own quota,
and keep the groups roughly equal. Leave out countries where the data may not be processed (see the data management
plan).

## Analysis

The analysis is in the `avprops` package, started by `analysis.py`. Tested with Python 3.12.13 and
[`uv`](https://docs.astral.sh/uv/):

```bash
uv sync
uv run python analysis.py --data data/entries.jsonl
```

### Outputs
Outputs go to `_output/` (not in git, as they hold personal data):
* `participants.csv`: every participant: finished, attention answers, questionnaire scores, false alarms in the catch
  pairs, whether they preferred no display, comprehension, excluded and why. IP addresses appear only as placeholders
  (0.0.0.1, 0.0.0.2, ...).
* `summary.csv`: per property its type, the share of participants to whom it matters with bootstrap CI, the share
  who chose the high level in Task A (`part1_high_share`), noticing (raw and minus the false-alarm rate), the preference split (high, low, none) and majority, importance, the heterogeneity H, the score, the
  probability of being selected, comprehension after the low vs the high clip (Fisher's exact test), the correlation
  of choosing the high level with each questionnaire score, and its status.
* `subgroups.csv`: per property, noticing and preference in calm vs risky scenes, in clips from the participant's own
  country vs elsewhere, and (colour-dependent properties) with vs without a colour vision deficiency.
* `wanted_info.csv`: per kind of information, how many want the display to show it.
* `open_answers.csv` (for thematic coding of Task C) and `report.md`, with the selected properties and where every
  other one stopped.
* `gaze.csv`: per property, for participants whose eye-tracking calibration passed: time on the videos, switches
  between them, and the share of on-video gaze on the version they then preferred.
* `figures/`: importance and direction (Task A), noticing against heterogeneity with the selection thresholds, the
  A/B preference split, subgroups (calm vs risky scenes, own region vs elsewhere), wanted information and gaze, each
  as interactive HTML (Plotly embedded), PDF and PNG.
* `tables/`: LaTeX tables (booktabs) of the participants per region, the per-property results and the subgroups.

The log prints every value shown in these figures and tables. `make_tables.py` writes the tables of the display
properties and the scenes (`docs/tables/`) from the study files.

### Selection rule
The rule follows the review by Mark Colley (2026-11-09). A property worth personalising is one that people notice,
consider important, and on which they hold **stable, different** preferences: a 50/50 split alone cannot tell that
from people who do not care.

1. **Tunable only.** Continuous and ordinal properties (`type` in `properties.json`) can be tuned by the follow-up
   optimisation. Categorical ones (on/off, a choice between styles) are settled by the majority preference instead.
2. **Noticed.** The share who noticed the difference, minus the false-alarm rate from the catch pairs, is at least
   `noticed_min_share` (70%).
3. **People differ.** The heterogeneity H is the intraclass correlation of a participant's choices in the two scenes
   (participants who chose a level in both). It is about 0 when people do not care or all prefer the same level, and
   about 1 when they hold stable, opposite preferences. It must be at least `heterogeneity_min` (0.30).
4. **Ranked.** Among the remaining properties, importance (the share of participants to whom it matters) × H ranks them, and the top
   `select_n` (4) are selected; fewer if fewer qualify. A bootstrap over participants gives each property's
   probability of being selected, reported next to the choice.

Every property gets a status: `selected`, `eligible, below cut-off`, `people agree: fix at low/high`, `categorical:
settle at low/high` or `not noticed`.

**Error rates and sample size.** `simulate.py` builds populations with properties of three kinds (consensus, two
stable user types, indifference), indifferent responders, a redundant pair and false alarms, and computes the right
answer from a large virtual population. Across 80 simulated studies per size, each with a new population:

| Usable participants | Picked a wrong property | Clearly wrong (far from every cut-off) | Missed a right one | Exactly right |
|---|---|---|---|---|
| 300 | 35% | 11% | 22% | 48% |
| 450 | 18% | 4% | 9% | 74% |
| 600 | 28% | 10% | 10% | 65% |
| 800 | 22% | 1% | 11% | 69% |
| 1000 | 18% | 2% | 11% | 71% |

The errors level off at about 450 usable participants (600 is the target, as a margin); what remains are properties close to a cut-off. Fix the
thresholds on the pilot (under its own `study_id`), then pre-register the rule, these error rates and N.

### Configuration
Settings are read from `config`, secrets from `secret`; create them from `default.config` and `default.secret` (if
there is no `config`, `default.config` is used).
* `path_data`, `files_heroku`, `download_data`: where the data is (and, with MongoDB, whether to export it first;
  needs `mongoexport` and `mongodb_uri` in `secret`).
* `design_seed`: the seed of the participant plans. `rating_scale_points` (7): the scale of "how much does the difference matter" in the A/B pairs.
* `ab_tunable_per_participant` (6), `ab_scenes_per_property` (2), `ab_categorical_per_participant` (2),
  `ab_catch_pairs` (2), `ab_no_display`, `ab_collect_ratings` (the three per-clip ratings; off), `comprehension`,
  `questionnaires`: the parts of the study.
* `ab_max_scenes_per_property` (4): scenes each property's A/B pair can use, picked to mix calm and risky scenes and
  countries (0 = every scene where it passed the check). Fewer scenes means fewer clips to host.
* `attention_fail_at`: wrong attention answers that end the study.
* `colour_properties_without_cvd`: leave participants with a colour vision deficiency out of the main results of
  `colour_dependent` properties (they are still compared in `subgroups.csv`).
* Exclusions: `exclude_debug`, `exclude_unfinished`, `exclude_incomplete` (a finished record must hold the consent,
  every importance answer and every A/B pair), `attention_max_wrong`, `min_median_rating_rt_ms`, `max_catch_noticed` (off),
  `max_hidden_ab_share`, and `exclude_duplicate_ip` (keep only the first participant from each IP address, as in
  [Bazilinskyy et al., 2022](https://doi.org/10.54941/ahfe1002444); only a session that ended, finished or stopped by
  the attention checks, counts as first, so a participant who reloads the page and finishes under a new code is kept).
* Server checks (session token, see `app.js`): the server only stores rows sent with a token it issued when the
  study page opened, and stores each batch with the session's start and arrival time by its own clock. Records whose
  rows came from more than one session, and finished records that took less than `min_server_minutes` (8) from
  opening the study to the last save, are excluded and flagged in `payments.csv` for review.
* `study_id` and `design_versions`: records with another `study_id` are left out. When the kept participants saw more
  than one version of `design.json` (its `generated_at`), the analysis stops until `design_versions` lists the
  version(s) to analyse. Give the pilot its own `study_id`, so its data stay out of the main analysis.
* Selection rule: `select_n`, `noticed_min_share`, `heterogeneity_min`, `selection_bootstrap`.

### Testing without real data
`simulate.py` writes synthetic participants with a known truth in the same format as the server:

```bash
uv run python simulate.py --n 150
uv run python analysis.py --data data/simulated/entries.jsonl --out _output/simulated
```

### Tests
`uv run pytest` runs every test, including the front-end tests in `tests/test_frontend.py`, which make sure the front
end and the Python side agree:

* a **golden trace** (`tests/fixtures/golden_trace.jsonl`): one real session of the experiment, recorded in a headless
  browser, must parse into a complete record that matches the plan it logged, contains every field `simulate.py`
  writes, and goes through the analysis;
* a **live session**: the current front end is run again by an automatic responder in a headless browser (Playwright),
  with the same checks, so a change to the experiment is tested at once;
* a **fault test**: the first save fails three times and the last one is slow; every trial must still be stored.

The browser tests need Node.js (`npm install`) and Playwright's browser (`uv run playwright install chromium`); without
them they are skipped. After a deliberate change to the experiment, record a new golden trace with
`uv run python tests/frontend.py`. GitHub Actions (`.github/workflows/tests.yml`) runs all of it on every push.

## Data and privacy

* **Collected:** answers and response times, age, gender, nationality, country of residence, driving experience,
  colour vision (optional), browser and screen type, and the IP address. No names, email addresses or exact locations.
* **IP addresses** are stored with the responses only to find people who take part more than once. The analysis keeps
  the first participant per address and then replaces the addresses with placeholders, as in
  [Bazilinskyy et al., 2022](https://doi.org/10.54941/ahfe1002444) ([data](https://doi.org/10.4121/19102133)).
  When collection and payment are finished, `scrub_ips.py --data <file> --in-place` replaces them in the data
  exported from MongoDB, before it is archived and the database is emptied; the same address keeps the same placeholder, so the duplicate check gives the
  same result.
* **Published:** `export_public.py` writes the anonymised dataset (new random participant numbers instead of the
  codes, no IP addresses, age in bands, open answers in a separate file to redact by hand), with each participant's
  exclusion flag and reasons, so the analysed N can be reproduced from the public data. `report.md` names the settings
  file and a hash of the settings it used, since a local `config` silently replaces `default.config`:

  ```bash
  uv run python export_public.py --data data/heroku_0.json --out _output/public
  ```

  Anyone can rerun the analysis on the published files: `uv run python analysis.py --public _output/public` rebuilds
  the records of the participants the original analysis kept (`avprops/publish.py`, `load_public`) and gives the same
  N and results; a test checks this.

* The participant information sheet and consent text are in `public/js/study-text.js`.

## Repository layout

| Path | What |
|---|---|
| `study/` | properties, scenes and questionnaires (the study's content) |
| `reports/` | literature review behind the properties |
| `public/` | the experiment (`views/`, `js/`, `css/`), `design.json`, and the clips in `stimuli/` (not in git) |
| `app.js` | the server: serves the experiment and clips, stores the responses |
| `deploy/` | deployment to Heroku: `heroku.sh` and its steps (`README.md`) |
| `avprops/` | Python package: scanning, geometry, rendering, design, data reading, analysis, publication |
| `scan_videos.py`, `extract_geometry.py`, `render_stimuli.py`, `make_design.py` | making the stimuli and the design |
| `analysis.py`, `payments.py`, `scrub_ips.py`, `export_public.py`, `simulate.py` | analysis, payments, removing the IP addresses, publication, simulation |
| `propose_events.py` | event windows proposed from the geometry, with sheets to check them |
| `make_figures.py`, `docs/figures/` | the figures in this README |
| `tests/` | tests (`uv run pytest`); `tests/frontend.py` runs the experiment in a headless browser |
| `.github/workflows/` | the tests on every push (GitHub Actions) |

## Footage

The scenes are short segments of public dashcam videos on YouTube (linked in [the scenes table](#the-scenes)); the
rights stay with their owners. The clips are used for research only and are not redistributed: this repository holds
the code to make them, and the figures above are small stills for illustration. The scene selection builds on the
CROWD dataset of dashcam drives.

## License

Code under the [MIT License](LICENSE). The footage is not covered by it (see above).
