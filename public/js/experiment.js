// Experiment for the AV display property study, built with jsPsych 8 in the same way
// as bazilinskyy/ehmi-vehicles: URL parameters, a worker code, full screen and a device
// check, attention checks that end the study after too many mistakes, and data sent to
// the server after every trial.
//
// Timeline: preload -> full screen -> device check -> welcome and consent -> camera check ->
// demographics -> questionnaires -> eye-tracker calibration -> comprehension clips ("what will
// the car do next?") -> baseline video + open question with hints (Task C) -> importance
// (Task A: which version, or I don't mind; one property per page) -> check of the eye tracker (calibrated again if needed) -> A/B video pairs
// (Task B: each property in two scenes, catch pairs and one display vs no display pair) -> what
// people want the display to show -> final comment -> finish page with the worker code.
// Gaze is recorded on every video and importance page, from the first video to the last pair.
//
// URL parameters:
//   debug=true          log to the console, skip the device check, allow continuing
//                       before a video ends, and mark every row debug = true
//   save_data=false     do not send data to the server
//   skip_to=tasks       with debug=true: start at the importance ratings and A/B tasks (for testing)
//   worker_code=<code>  code of the participant (PROLIFIC_PID is used when present;
//                       otherwise a random one is made and shown on the finish page)
//   platform=<name>     recruitment platform, stored with the data (e.g. microworkers)
//   eye_tracking=false  with debug=true: skip the camera, calibration and gaze recording
//   campaign=<id>       recruitment campaign = participant region (design.json "campaigns"); the
//                       server keeps one plan counter per campaign, stored with the data
//
// On Microworkers the link carries no worker ID: each participant gets a random code, shows
// it as the completion code at the end (also after failing the attention checks, for the
// partial payment) and pastes it into Microworkers as proof. payments.py lists every code
// with what it earns, so the study's data never holds the Microworkers ID.
'use strict';

var SAVE_DATA = true;  // save data or not

function getUrlParameter(name) {
    return new URLSearchParams(window.location.search).get(name);
}

var debug = /^true$/i.test(getUrlParameter('debug') || '');
var save_data = getUrlParameter('save_data') === null ? SAVE_DATA : /^true$/i.test(getUrlParameter('save_data'));

/**
 * Code of the participant: worker_code or PROLIFIC_PID from the URL, or a new random one
 * that cannot be guessed (it is the completion code that earns the payment).
 */
function getWorkerCode() {
    var code = getUrlParameter('worker_code') || getUrlParameter('PROLIFIC_PID');
    if (code && /^[A-Za-z0-9_-]{1,64}$/.test(code)) {
        return code;
    }
    var alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';  // no 0/O, 1/I: easy to copy by hand
    var bytes = new Uint8Array(12);
    window.crypto.getRandomValues(bytes);
    return 'AV' + Array.from(bytes, function(b) { return alphabet[b % alphabet.length]; }).join('');
}
var worker_code = getWorkerCode();
if (debug) {
    console.log('worker_code', worker_code, 'save_data', save_data);
}

var excluded = false;  // set when the participant cannot or does not continue
var blurred_trials = new Set();  // trial indices during which the tab or window lost focus

var jsPsych = initJsPsych({
    on_finish: function() {
        if (excluded) return;  // keep the message on screen
        window.location = 'finish?work=' + encodeURIComponent(worker_code);
    },
    on_interaction_data_update: function(data) {
        if (data.event === 'blur') blurred_trials.add(data.trial);
    },
    // eye tracking during the A/B pairs (WebGazer, as in bazilinskyy/trust-crowdsourced): one gaze
    // estimate every 100 ms, in screen pixels, with the position of both videos on the screen
    extensions: window.webgazer ? [{ type: jsPsychExtensionWebgazer, params: { sampling_interval: 100 } }] : []
});
if (window.webgazer) webgazer.params.faceMeshSolutionPath = 'webgazer/mediapipe/face_mesh';

// Same participant code, same order of trials and stimuli.
jsPsych.randomization.setSeed(worker_code);

var last_saved_index = -1;  // trial_index of the last row sent to the server
var session_token = '';     // from the server when the page opens (GET /session), sent with every save

/**
 * Save data. Sends only rows not sent before. The optional callback runs once the data is
 * stored, or after the last failed attempt, so the study never waits forever on a save.
 */
function saveData(on_done) {
    var done = on_done || function() {};
    if (!save_data) {
        done();
        return;
    }
    var new_rows = jsPsych.data.get().filterCustom(function(row) { return row.trial_index > last_saved_index; });
    if (new_rows.count() === 0) {
        done();
        return;
    }
    var first_index = new_rows.values()[0].trial_index;
    // the next save sends only newer rows, unless this one fails (see below)
    last_saved_index = new_rows.last(1).values()[0].trial_index;
    var body = new_rows.json();
    var send = function(attempt) {
        // keepalive lets the request finish when the page is left meanwhile; browsers allow it
        // only for small bodies (64 kB)
        fetch('experiment-data', { method: 'POST', body: body,
                                   headers: { 'Content-Type': 'application/json', 'X-Session': session_token },
                                   keepalive: new Blob([body]).size < 60000 })
            .then(function(response) {
                if (!response.ok) throw new Error('HTTP ' + response.status);
                if (debug) console.log('data saved', new_rows.count(), 'rows');
                done();
            })
            .catch(function(err) {
                if (attempt < 3) {
                    setTimeout(function() { send(attempt + 1); }, 2000 * attempt);
                } else {
                    // send these rows again with the next save (the analysis keeps one copy of a row)
                    last_saved_index = Math.min(last_saved_index, first_index - 1);
                    alert('A problem occurred while saving your answers. Please contact the researcher.');
                    done();
                }
            });
    };
    send(1);
}

var save_data_block = {
    type: jsPsychCallFunction,
    func: function() { saveData(); }
};

/** Mark whether the participant left the page during this trial. */
function markHidden(data) {
    data.hidden = blurred_trials.has(data.trial_index);
}

function videoTag(src, id) {
    return '<div class="video-wrap"><video' + (id ? ' id="' + id + '"' : '') + ' src="' + src +
        '" autoplay muted loop playsinline controls></video></div>';
}

var replay_count = 0;  // how often the participant replayed the video(s) of the current trial

/** A button that plays the given videos again from the start, together (not a .jspsych-btn). */
function replayButton(label, videos) {
    var button = document.createElement('button');
    button.type = 'button';
    button.className = 'replay';
    button.textContent = '\u21BB ' + label;
    button.addEventListener('click', function() {
        replay_count++;
        videos.forEach(function(v) {
            v.currentTime = 0;
            var playing = v.play();
            if (playing && playing.catch) playing.catch(function() { /* autoplay refused: the user can press play */ });
        });
    });
    return button;
}

/**
 * For a video-button-response trial: move its description (.trial-description, given as the
 * prompt, which the plugin puts below the buttons) above the video, and add a Replay button.
 */
function setUpVideoTrial() {
    flagMissingVideos();
    replay_count = 0;
    var content = document.querySelector('#jspsych-content');
    var description = content && content.querySelector('.trial-description');
    if (description) content.insertBefore(description, content.firstChild);
    var video = document.querySelector('#jspsych-video-button-response-stimulus');
    if (video) {
        var row = document.createElement('div');
        row.className = 'replay-row';
        row.appendChild(replayButton('Replay video', [video]));
        video.parentNode.insertAdjacentElement('afterend', row);
    }
}

/** In debug mode, name a missing clip on screen instead of showing a black box. */
function flagMissingVideos() {
    document.querySelectorAll('video').forEach(function(video) {
        var source = video.querySelector('source');
        // the error fires on <source> when the video uses one (video-button-response does)
        (source || video).addEventListener('error', function() {
            var note = document.createElement('div');
            note.className = 'video-missing';
            note.textContent = debug ? 'Clip not available yet: ' + (source || video).getAttribute('src')
                : 'This video could not be loaded. Please reload the page.';
            video.parentNode.style.position = 'relative';
            video.parentNode.appendChild(note);
        });
    });
}

function scaleHtml(name, points, low, high) {
    var html = '<div class="scale"><span class="anchor">' + low + '</span>';
    for (var i = 1; i <= points; i++) {
        html += '<label><input type="radio" name="' + name + '" value="' + i + '"' + (i === 1 ? ' required' : '') + '>' + i + '</label>';
    }
    return html + '<span class="anchor">' + high + '</span></div>';
}

function choiceHtml(name, options) {
    return '<div class="scale scale-' + name + '">' + options.map(function(o, i) {
        return '<label><input type="radio" name="' + name + '" value="' + o[0] + '"' + (i === 0 ? ' required' : '') + '>' + o[1] + '</label>';
    }).join('') + '</div>';
}

/**
 * Build the timeline from design.json (written by make_design.py).
 */
function buildTimeline(design, assigned_plan) {
    jsPsych.data.addProperties({
        worker_code: worker_code,
        study_id: design.study_id,
        design_generated_at: design.generated_at,
        debug: debug,
        platform: getUrlParameter('platform') || (getUrlParameter('PROLIFIC_PID') ? 'prolific' : ''),
        campaign: getUrlParameter('campaign') || '',
        prolific_study_id: getUrlParameter('STUDY_ID') || '',
        prolific_session_id: getUrlParameter('SESSION_ID') || ''
    });

    var props = {};
    design.properties.forEach(function(p) { props[p.id] = p; });
    var levelFile = function(prop, level, variant) {
        return prop + '_' + level + (level === 'high' && variant ? '_' + variant : '');
    };

    // --- per-participant assignment: one of the plans made in Python (design.plans, see
    // avprops/design.py build_plans), picked from the participant's code, so the experiment
    // and simulate.py share every random assignment. A plan holds the order of the importance ratings, the A/B
    // pairs in order (each tunable property in two scenes, categorical ones in one, catch
    // pairs of one clip on both sides, display vs no display; sides and palette variants
    // drawn) and the comprehension clips. It is logged in the first instructions row.
    var LEVELS = ['low', 'high', 'none', 'baseline'];
    // the server hands the plans out in turn (balanced); a random one only if it gave none (debug)
    var plan_index = Number.isInteger(assigned_plan) && assigned_plan >= 0 && assigned_plan < design.plans.length
        ? assigned_plan : Math.floor(Math.random() * design.plans.length);
    var plan = design.plans[plan_index];
    var variantName = function(k, v) { return k >= 0 && v >= 0 ? design.properties[k].variants[v] : null; };
    var rating_plan = plan.ratings.map(function(k) { return design.properties[k].id; });
    var pair_plan = plan.pairs.map(function(p) {
        return { property: p[0] < 0 ? 'no_display' : design.properties[p[0]].id, scene: design.scenes[p[1]].id,
                 a_level: LEVELS[p[2]], b_level: LEVELS[p[3]], high_variant: variantName(p[0], p[4]), catch: !!p[5] };
    });

    // stimulus_url (config): stimuli/ when the server has the clips, or the URL where they are hosted
    // the design's version is part of the address: browsers keep clips for a day, and without it a
    // returning visitor saw the old clips after an update (2026-12-15)
    var stimulus = function(path) { return design.stimulus_url + path + '?v=' + design.generated_at.replace(/\D/g, ''); };
    var clip = function(scene, name) { return stimulus(scene + '/' + name + '.mp4'); };
    var pairClip = function(plan, level) {
        return plan.property === 'no_display' ? clip(plan.scene, level)
            : clip(plan.scene, levelFile(plan.property, level, plan.high_variant));
    };
    var baseline_clip = clip(design.baseline_scene, 'baseline');

    // comprehension: one clip per scene with a question, at the plan's level of one property
    // that visibly differs in that scene; the clip stops before the car acts
    var comprehension_plan = design.comprehension.map(function(c, k) {
        var drawn = plan.comprehension[k];
        return { scene: c.scene, property: design.properties[drawn[0]].id, level: LEVELS[drawn[1]], spec: c,
                 high_variant: variantName(drawn[0], drawn[2]), options: jsPsych.randomization.shuffle(c.options) };
    });

    // the comprehension clips vary one feature of the display; say which version this clip shows, so
    // that, for example, road users left uncoloured on purpose do not look like a fault (Shadab, 2026-12-26)
    var displayNote = function(c) {
        var p = props[c.property];
        return '<p class="display-note">' + STUDY_TEXT.displayNote + ' <strong>' + p.name + ': ' +
            (c.level === 'low' ? p.low : p.high) + '</strong>.</p>';
    };

    var timeline = [];

    // --- preload, full screen, device check
    var videos = [baseline_clip];
    pair_plan.forEach(function(p) { videos.push(pairClip(p, p.a_level), pairClip(p, p.b_level)); });
    comprehension_plan.forEach(function(c) { videos.push(clip(c.scene, levelFile(c.property, c.level, c.high_variant))); });
    design.properties.forEach(function(p) { if (p.preview) videos.push(stimulus(p.preview)); });
    timeline.push({
        type: jsPsychPreload,
        video: videos,
        show_progress_bar: true,
        continue_after_error: true,
        max_load_time: 300000,
        data: { task: 'preload' }
    });
    // eye tracking is part of the study (Shadab, 2026-12-07: required, as in trust-crowdsourced);
    // only a debug session can switch it off, with eye_tracking=false
    var eye_tracking = !!design.eye_tracking && !!window.webgazer &&
        !(debug && /^false$/i.test(getUrlParameter('eye_tracking') || ''));
    timeline.push({ type: jsPsychFullscreen, fullscreen_mode: true });
    if (!debug) {
        timeline.push({
            type: jsPsychBrowserCheck,
            // only what the device check needs: browser type, screen size and (for the eye
            // tracking) whether there is a camera
            features: ['width', 'height', 'browser', 'mobile'].concat(eye_tracking ? ['webcam'] : []),
            minimum_width: 1280,
            minimum_height: 720,
            inclusion_function: function(data) { return !data.mobile && (!eye_tracking || data.webcam); },
            exclusion_message: function(data) {
                excluded = true;
                return '<h1>Unable to participate</h1><p>' +
                    (data.mobile ? STUDY_TEXT.mobile : (eye_tracking && !data.webcam ? STUDY_TEXT.noCamera : STUDY_TEXT.tooSmall)) + '</p>';
            },
            data: { task: 'browser_check' }
        });
    }

    // --- welcome and consent
    timeline.push({
        type: jsPsychInstructions,
        pages: [STUDY_TEXT.welcome, STUDY_TEXT.consent],
        show_clickable_nav: true,
        data: { task: 'instructions', plan_index: plan_index, rating_plan: rating_plan, ab_plan: pair_plan,
                comprehension_plan: comprehension_plan.map(function(c) {
                    return { scene: c.scene, property: c.property, level: c.level, high_variant: c.high_variant };
                }),
                window_width_init: window.innerWidth, window_height_init: window.innerHeight }
    });
    timeline.push({
        type: jsPsychSurveyMultiChoice,
        questions: [{ prompt: STUDY_TEXT.consentQuestion, name: 'consent', options: ['Yes', 'No'], required: true },
                    { prompt: STUDY_TEXT.healthConsentQuestion, name: 'consent_colour_vision', options: ['Yes', 'No'],
                      required: true }],
        data: { task: 'consent' },
        on_finish: function(data) {
            if (data.response.consent !== 'Yes') {
                excluded = true;
                saveData(function() { jsPsych.abortExperiment(STUDY_TEXT.declined); });
            }
        }
    });

    // --- camera: checked right after consent, so that people whose camera does not work leave early
    if (eye_tracking) {
        timeline.push({ type: jsPsychInstructions, pages: [STUDY_TEXT.cameraIntro], show_clickable_nav: true,
                        data: { task: 'camera_intro' } });
        timeline.push({
            type: jsPsychCallFunction,
            async: true,
            func: function(done) {
                var fail = function(reason) {
                    excluded = true;
                    jsPsych.data.write({ task: 'camera', camera_ok: false, reason: String(reason) });
                    saveData(function() { jsPsych.abortExperiment('<h1>Unable to participate</h1><p>' + STUDY_TEXT.cameraFailed + '</p>'); });
                };
                if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) { fail('no getUserMedia'); return; }
                navigator.mediaDevices.getUserMedia({ video: true }).then(function(stream) {
                    stream.getTracks().forEach(function(track) { track.stop(); });
                    done({ camera_ok: true });
                }).catch(function(err) { fail(err && err.name); });
            },
            data: { task: 'camera' }
        });
        timeline.push({
            type: jsPsychWebgazerInitCamera,
            instructions: STUDY_TEXT.cameraPosition,
            button_text: 'Continue',
            data: { task: 'camera_init' }
        });
        // nothing is tracked until the calibration before the first video
        timeline.push({ type: jsPsychCallFunction, func: function() { jsPsych.extensions.webgazer.pause(); } });
    }

    // --- demographics
    timeline.push({
        type: jsPsychSurveyText,
        preamble: '<h1>About you</h1>',
        questions: [
            { prompt: 'Age', name: 'age', required: true }
        ],
        data: { task: 'demographics' },
        on_load: function() {
            // native form validation: the browser blocks submitting until the age is valid
            var age = document.querySelector('input[data-name="age"]');
            age.type = 'number';
            age.min = 18;
            age.max = 99;
            age.step = 1;
        }
    });
    // countries as ISO codes (countries.js), so the analysis can match them with each scene's country
    var countrySelect = function(name) {
        return '<select name="' + name + '" required><option value="">Choose…</option>' +
            COUNTRIES.map(function(c) { return '<option value="' + c[0] + '">' + c[1] + '</option>'; }).join('') +
            '</select>';
    };
    timeline.push({
        type: jsPsychSurveyHtmlForm,
        preamble: '<h1>About you</h1>',
        html: '<div class="questions"><p class="q">Nationality</p>' + countrySelect('nationality') +
            '<p class="q">Country you currently live in</p>' + countrySelect('country_residence') +
            '<p class="q">Country you have lived in longest</p>' + countrySelect('country_longest') + '</div>',
        button_label: 'Continue',
        data: { task: 'demographics' }
    });
    timeline.push({
        type: jsPsychSurveyMultiChoice,
        preamble: '<h1>About you</h1>',
        questions: [
            { prompt: 'Gender', name: 'gender', options: ['Female', 'Male', 'Other', 'Prefer not to say'], required: true },
            { prompt: 'Do you have a driving licence?', name: 'licence', options: ['Yes', 'No'], required: true },
            { prompt: 'How often do you travel by car (as driver or passenger)?', name: 'car_frequency', options: ['Daily', 'A few times a week', 'A few times a month', 'Rarely or never'], required: true },
            { prompt: 'How much experience do you have with driver-assistance or self-driving features (for example adaptive cruise control or lane keeping)?', name: 'automation_experience', options: ['None', 'A little', 'Some', 'A lot'], required: true },
            { prompt: 'Have you ever been a passenger in a self-driving car?', name: 'av_ride', options: ['Yes', 'No'], required: true },
            { prompt: 'How familiar are you with head-up or augmented-reality displays in cars (displays that show information on the windscreen)?', name: 'ar_familiarity', options: ['Not at all', 'Slightly', 'Moderately', 'Very'], required: true }
        ],
        data: { task: 'demographics' }
    });
    // colour vision is health data: asked only after the separate, explicit consent for it
    timeline.push({
        timeline: [{
            type: jsPsychSurveyMultiChoice,
            preamble: '<h1>About you</h1>',
            questions: [{ prompt: 'Do you have any form of colour vision deficiency (colour blindness)?', name: 'colour_vision_deficiency', options: ['Yes', 'No', 'Not sure', 'Prefer not to say'], required: true }],
            data: { task: 'demographics' }
        }],
        conditional_function: function() {
            var consent = jsPsych.data.get().filter({ task: 'consent' }).last(1).values()[0];
            return Boolean(consent && consent.response.consent_colour_vision === 'Yes');
        }
    });

    // --- questionnaires (study/questionnaires.json); answers are stored as 1..n
    design.questionnaires.forEach(function(q) {
        timeline.push({
            type: jsPsychSurveyLikert,
            preamble: '<p>' + q.preamble + '</p>',
            questions: q.items.map(function(item) {
                return { prompt: item.text, name: item.id, labels: q.labels, required: true };
            }),
            data: { task: 'questionnaire', questionnaire: q.id }
        });
    });
    timeline.push(save_data_block);

    // --- eye tracking: calibrated before the first video, then gaze is recorded on every video and
    // importance page up to the last A/B pair (the supervisor's request, 2026-12-11: from the start)
    var note = function(page) { return { type: jsPsychInstructions, pages: [page], show_clickable_nav: true }; };
    var validation = function(phase) {
        return {
            type: jsPsychWebgazerValidate,
            validation_points: [[25, 25], [75, 25], [50, 50], [25, 75], [75, 75]],
            roi_radius: 200,
            time_to_saccade: 1000,
            validation_duration: 2000,
            data: { task: 'validate', phase: phase }
        };
    };
    var calibration = {
        type: jsPsychWebgazerCalibrate,
        calibration_points: [[10, 10], [50, 10], [90, 10], [10, 50], [50, 50], [90, 50], [10, 90], [50, 90], [90, 90]],
        repetitions_per_point: 2,
        randomize_calibration_order: true,
        data: { task: 'calibrate' }
    };
    var resume = { type: jsPsychCallFunction, func: function() { jsPsych.extensions.webgazer.resume(); } };
    // one more calibration if, at any validation point, less than half of the gaze samples were within 200 px
    var lastValidationFailed = function() {
        var last = jsPsych.data.get().filter({ task: 'validate' }).last(1).values()[0];
        // (a point without gaze samples gives NaN, which counts as failed)
        return !last || last.percent_in_roi.some(function(x) { return !(x >= 50); });
    };
    var recalibration = function(phase) {
        return {
            timeline: [note(STUDY_TEXT.recalibrationIntro), calibration, note(STUDY_TEXT.validationIntro), validation(phase)],
            conditional_function: lastValidationFailed
        };
    };
    // the gaze extension, for a trial with these videos on screen
    var gaze = function(targets) {
        return eye_tracking ? [{ type: jsPsychExtensionWebgazer, params: { targets: targets } }] : [];
    };
    if (eye_tracking) {
        timeline.push(note(STUDY_TEXT.calibrationIntro), calibration, note(STUDY_TEXT.validationIntro), validation('initial'));
        timeline.push(recalibration('recalibration'));
        timeline.push(note(STUDY_TEXT.calibrationDone), resume);
    }

    // --- comprehension: what will the car do next? (before the participant sees the
    // baseline clip or any property names, so nothing tells them the answer)
    if (comprehension_plan.length) {
        timeline.push({ type: jsPsychInstructions, pages: [STUDY_TEXT.comprehensionIntro], show_clickable_nav: true });
    }
    // shown in random order; index is the clip's place in the plan
    var comprehension_order = jsPsych.randomization.shuffle(comprehension_plan.map(function(_, k) { return k; }));
    comprehension_order.forEach(function(k) {
        var c = comprehension_plan[k];
        timeline.push({
            type: jsPsychVideoButtonResponse,
            stimulus: [clip(c.scene, levelFile(c.property, c.level, c.high_variant))],
            prompt: '<div class="trial-description"><p>You are sitting in this car as a passenger, and the car drives itself. ' +
                'The video stops before the end; you can replay it.</p>' + displayNote(c) +
                '<p><strong>' + c.spec.question + '</strong></p></div>',
            choices: c.options,
            stop: c.spec.stop_s,
            response_allowed_while_playing: debug,
            width: 960,
            data: { task: 'comprehension', index: k, scene: c.scene, property: c.property, level: c.level,
                    high_variant: c.high_variant,
                    options: c.options, expected: c.spec.correct },
            extensions: gaze(['#jspsych-video-button-response-stimulus']),
            on_load: setUpVideoTrial,
            on_finish: function(data) {
                data.answer = c.options[data.response];
                data.correct = data.answer === c.spec.correct;
                data.replays = replay_count;
                markHidden(data);
            }
        });
        timeline.push(save_data_block);
    });

    // --- Task C: baseline video and open question
    timeline.push({
        type: jsPsychVideoButtonResponse,
        stimulus: [baseline_clip],
        prompt: '<div class="trial-description"><p>' + STUDY_TEXT.baselineIntro + '</p></div>',
        choices: ['Continue'],
        response_allowed_while_playing: debug,
        width: 960,
        data: { task: 'baseline', scene: design.baseline_scene },
        extensions: gaze(['#jspsych-video-button-response-stimulus']),
        on_load: setUpVideoTrial,
        on_finish: function(data) { data.replays = replay_count; markHidden(data); }
    });
    // the open question, with examples to tick (hints) and room for anything else
    timeline.push({
        type: jsPsychSurveyHtmlForm,
        preamble: '<h2>' + STUDY_TEXT.openQuestion + '</h2><p>' + STUDY_TEXT.openHints + '</p>',
        html: '<div class="open-hints">' + STUDY_TEXT.openOptions.map(function(o) {
                return '<label><input type="checkbox" name="hint_' + o[0] + '" value="1"> ' + o[1] + '</label>';
            }).join('') + '</div>' +
            '<p class="q">' + STUDY_TEXT.openText + '</p><textarea name="open" rows="5" cols="80"></textarea>',
        button_label: 'Continue',
        data: { task: 'open_question', scene: design.baseline_scene },
        on_load: function() {
            // at least one box or some text; "Something else" needs the text
            var form = document.querySelector('#jspsych-survey-html-form');
            var text = form.querySelector('textarea[name="open"]');
            var check = function() {
                var ticked = form.querySelectorAll('.open-hints input:checked');
                var other = form.querySelector('input[name="hint_other"]').checked;
                var typed = text.value.trim().length > 0;
                text.setCustomValidity(other && !typed ? 'Please describe what else you would like to see.'
                    : (!ticked.length && !typed ? 'Please tick at least one box or write a few words.' : ''));
            };
            form.addEventListener('change', check);
            text.addEventListener('input', check);
            check();
        },
        on_finish: function(data) {
            var r = data.response;
            data.response = {
                open: (r.open || '').trim(),
                hints: STUDY_TEXT.openOptions.map(function(o) { return o[0]; }).filter(function(id) { return r['hint_' + id]; })
            };
            markHidden(data);
        }
    });
    timeline.push(save_data_block);
    var tasks_start = timeline.length;

    // --- Task A and Task B trials, with the attention checks between them
    // Task A: one property per page (the supervisor's request, 2026-12-15): which of the two versions
    // would you like the car to show, or don't you mind? (Shadab, 2026-12-27; yes/no before)
    var rating_blocks = rating_plan.map(function(id, k) {
        var p = props[id];
        // a short looping example of the property (render_stimuli.py --previews): low on the
        // left, high on the right (the palettes: all four)
        var example = !p.preview ? '<p>' + p.low + ' &hellip; ' + p.high + '</p>' :
            '<video class="preview' + (p.variants ? ' four' : '') + '" id="preview" src="' + stimulus(p.preview) +
            '" autoplay muted loop playsinline></video>' +
            (p.variants ? '<p class="levels">The same moment in four versions</p>'
                : '<div class="preview-levels"><span>' + p.low + '</span><span>' + p.high + '</span></div>') +
            '<div class="replay-row" id="replay-row"></div>';
        return {
            type: jsPsychSurveyHtmlForm,
            html: '<div class="rate-property"><h2>' + STUDY_TEXT.mattersTitle + ' (' + (k + 1) + ' of ' + rating_plan.length + ')</h2>' +
                '<p class="trial-description"><strong>' + p.name + '.</strong> ' + p.description + '</p>' + example +
                '<div class="questions"><p class="q">' + STUDY_TEXT.mattersQuestion + '</p>' +
                // the two versions in the order they appear in the video (low left), then "I don't mind"
                choiceHtml('choice', [['low', p.low], ['high', p.high], ['none', STUDY_TEXT.noPreference]]) +
                '</div></div>',
            button_label: 'Continue',
            data: { task: 'importance', index: k, property: id },
            extensions: gaze(p.preview ? ['#preview'] : []),
            on_load: function() {
                replay_count = 0;
                var video = document.querySelector('#preview');
                if (video) document.querySelector('#replay-row').appendChild(replayButton('Replay video', [video]));
            },
            on_finish: function(data) {
                // which version the participant wants the car to show (low / high / none); rating 1 when
                // they want one of them, 0 when they do not mind, as the yes/no answer before (Shadab, 2026-12-27)
                data.preferred_level = data.response.choice;
                data.rating = data.preferred_level === 'none' ? 0 : 1;
                data.replays = replay_count;
                markHidden(data);
            }
        };
    });

    var points = design.ab.scale_points;
    var video_timing = {}, scroll_log = [];
    var ab_blocks = pair_plan.map(function(plan, i) {
        var html =
            '<h2>Compare the videos (' + (i + 1) + ' of ' + pair_plan.length + ')</h2>' +
            '<p class="trial-description">Both videos show the same moment, seen from your seat in a car that drives ' +
            'itself. Each video is ' + Math.round(design.ab.min_view_s) + ' seconds long and repeats. The displays may ' +
            'differ in one feature.</p>' +
            '<div class="pair"><div><h3>Video A</h3>' + videoTag(pairClip(plan, plan.a_level), 'video-a') + '</div>' +
            '<div><h3>Video B</h3>' + videoTag(pairClip(plan, plan.b_level), 'video-b') + '</div></div>' +
            '<div class="replay-row" id="replay-row"></div>' +
            '<div class="questions">' +
            '<p class="q">' + STUDY_TEXT.abNoticed + '</p>' + choiceHtml('noticed', [['yes', 'Yes'], ['no', 'No']]) +
            '<p class="q">' + STUDY_TEXT.abPreferred + '</p>' + choiceHtml('preferred', STUDY_TEXT.abPreferredAnswers) +
            '<p class="q">' + STUDY_TEXT.abMatters + '</p>' + scaleHtml('importance', points, 'Not at all', 'Very much');
        if (design.ab.collect_ratings) {
            var items = [['understanding', 'I understood what the car was doing and why.'],
                         ['safety', 'The car felt safe.'],
                         ['load', 'The display was distracting or hard to process.']];
            html += '<div class="ratings">' + ['A', 'B'].map(function(option) {
                return '<div><h3>Video ' + option + '</h3>' + items.map(function(item) {
                    return '<p class="q">' + item[1] + '</p>' + scaleHtml(option + '_' + item[0], points, 'Strongly disagree', 'Strongly agree');
                }).join('') + '</div>';
            }).join('') + '</div>';
        }
        html += '</div>';
        return {
            type: jsPsychSurveyHtmlForm,
            html: html,
            button_label: 'Continue',
            data: { task: 'ab', index: i, property: plan.property, scene: plan.scene, a_level: plan.a_level,
                    b_level: plan.b_level, high_variant: plan.high_variant, catch: !!plan.catch },
            // gaze samples (webgazer_data: x, y in screen pixels, t in ms since the trial started) and
            // the screen position of both videos (webgazer_targets)
            extensions: gaze(['#video-a', '#video-b']),
            on_load: function() {
                flagMissingVideos();
                replay_count = 0;
                var both = [document.querySelector('#video-a'), document.querySelector('#video-b')].filter(Boolean);
                document.querySelector('#replay-row').appendChild(replayButton('Replay both from the start', both));
                // when each video started playing (ms since the trial started) and its length, so a
                // gaze sample can be placed in the clip: clip time = (t - start) modulo duration
                var loaded_at = performance.now();
                video_timing = {};
                // the videos' screen positions are taken once; scrolling moves them, so log it
                scroll_log = [[0, Math.round(window.scrollY)]];
                window.onscroll = function() {
                    var t = Math.round(performance.now() - loaded_at), y = Math.round(window.scrollY);
                    var last = scroll_log[scroll_log.length - 1];
                    if (y !== last[1]) { if (t - last[0] < 50) last[1] = y; else scroll_log.push([t, y]); }
                };
                [['A', '#video-a'], ['B', '#video-b']].forEach(function(v) {
                    var el = document.querySelector(v[1]);
                    if (!el) return;
                    el.addEventListener('playing', function() {
                        if (!(v[0] in video_timing)) {
                            video_timing[v[0]] = { start_ms: Math.round(performance.now() - loaded_at),
                                                   duration_s: el.duration, width: el.videoWidth, height: el.videoHeight };
                        }
                    });
                });
                // Continue only once the clips have played through once (not in debug mode)
                // with the seconds left on the button
                var button = document.querySelector('#jspsych-survey-html-form-next');
                if (!debug && button && design.ab.min_view_s > 0) {
                    var label = button.value || button.textContent, left = Math.ceil(design.ab.min_view_s);
                    var show = function() {
                        var text = left > 0 ? label + ' (in ' + left + ' s)' : label;
                        if (button.tagName === 'INPUT') button.value = text; else button.textContent = text;
                    };
                    button.disabled = true;
                    show();
                    var tick = setInterval(function() {
                        left--;
                        show();
                        if (left <= 0) { clearInterval(tick); button.disabled = false; }
                    }, 1000);
                }
            },
            on_finish: function(data) {
                var r = data.response;
                data.noticed = r.noticed === 'yes';
                // -2 (much prefer A) .. 2 (much prefer B); preference: the same towards the high level
                // (towards the display, for the no-display pair), 0 = no preference
                var towards_b = Number(r.preferred);
                data.preferred_option = towards_b < 0 ? 'A' : (towards_b > 0 ? 'B' : 'none');
                data.preferred_level = towards_b < 0 ? plan.a_level : (towards_b > 0 ? plan.b_level : 'none');
                var b_up = plan.property === 'no_display' ? plan.b_level === 'baseline' : plan.b_level === 'high';
                data.preference = plan.catch ? null : (b_up ? towards_b : -towards_b);
                data.importance = Number(r.importance);
                data.video_timing = video_timing;
                data.scroll_log = scroll_log;
                data.replays = replay_count;
                window.onscroll = null;
                if (design.ab.collect_ratings) {
                    var ratings = {};
                    [['A', plan.a_level], ['B', plan.b_level]].forEach(function(pair) {
                        ratings[pair[1]] = {
                            understanding: Number(r[pair[0] + '_understanding']),
                            safety: Number(r[pair[0] + '_safety']),
                            load: Number(r[pair[0] + '_load'])
                        };
                    });
                    data.ratings = ratings;
                }
                markHidden(data);
            }
        };
    });

    // attention checks go before randomly chosen trials of either part
    var attention_wrong = 0;
    var questions = jsPsych.randomization.shuffle(ATTENTION_QUESTIONS);
    var n_trials = rating_blocks.length + ab_blocks.length;
    // spread out: the trials are cut into as many equal parts as there are checks, and each check
    // goes before a random trial of its part (never before the very first trial)
    var n_checks = Math.min(questions.length, n_trials);
    var slots = Array.from({ length: n_checks }, function(_, q) {
        var first = Math.max(1, Math.floor(q * n_trials / n_checks)), last = Math.floor((q + 1) * n_trials / n_checks) - 1;
        return first + Math.floor(Math.random() * Math.max(1, last - first + 1));
    });
    var attentionBlock = function(q, k) {
        return {
            type: jsPsychSurveyMultiChoice,
            questions: [{ prompt: q.question, name: 'attention', options: q.options, required: true }],
            data: { task: 'attention', question: q.question, expected: q.correct },
            on_finish: function(data) {
                data.correct = data.response.attention === q.correct;
                if (!data.correct) {
                    attention_wrong++;
                    if (debug) console.log('wrong attention answer, total', attention_wrong);
                    if (attention_wrong >= design.attention_fail_at) {
                        excluded = true;
                        saveData(function() { window.location = 'finish_fail?work=' + encodeURIComponent(worker_code); });
                    }
                }
            }
        };
    };
    var pushTrial = function(block, k) {
        var slot = slots.indexOf(k);
        if (slot !== -1) timeline.push(attentionBlock(questions[slot], k));
        timeline.push(block);
        timeline.push(save_data_block);
    };

    timeline.push({ type: jsPsychInstructions, pages: [STUDY_TEXT.importanceIntro], show_clickable_nav: true });
    rating_blocks.forEach(function(block, k) { pushTrial(block, k); });
    // a check of the eye tracker before the pairs (calibrated again if it drifted), and one halfway
    if (eye_tracking) {
        timeline.push(note(STUDY_TEXT.validationIntro), validation('before_pairs'), recalibration('recalibration_pairs'), resume);
    }
    timeline.push({ type: jsPsychInstructions, pages: [STUDY_TEXT.abIntro], show_clickable_nav: true });
    var half = Math.floor(ab_blocks.length / 2);
    ab_blocks.forEach(function(block, k) {
        if (eye_tracking && k === half && k > 0) {   // how far the calibration drifted halfway through
            timeline.push(note(STUDY_TEXT.validationIntro), validation('midway'), resume);
        }
        pushTrial(block, rating_blocks.length + k);
    });
    if (eye_tracking) {   // the camera is switched off as soon as the last video is done
        timeline.push({ type: jsPsychCallFunction, func: function() { try { webgazer.end(); } catch (e) { /* already off */ } } });
    }

    // --- what people want the display to show (the supervisor's request, 2026-12-11)
    timeline.push({
        type: jsPsychSurveyHtmlForm,
        preamble: STUDY_TEXT.wantedIntro,
        html: '<table class="wanted-info"><tr><th></th>' + STUDY_TEXT.wantedLevels.map(function(l) {
                return '<th>' + l[1] + '</th>';
            }).join('') + '</tr>' + STUDY_TEXT.wantedItems.map(function(item) {
                return '<tr><td>' + item[1] + '</td>' + STUDY_TEXT.wantedLevels.map(function(l, j) {
                    return '<td><input type="radio" name="' + item[0] + '" value="' + l[0] + '"' + (j === 0 ? ' required' : '') +
                        ' aria-label="' + item[1] + ': ' + l[1] + '"></td>';
                }).join('') + '</tr>';
            }).join('') + '</table>',
        button_label: 'Continue',
        data: { task: 'wanted_info' },
        on_finish: markHidden
    });
    timeline.push(save_data_block);

    // --- end
    timeline.push({
        type: jsPsychSurveyText,
        questions: [{ prompt: STUDY_TEXT.finalComment, name: 'comment', rows: 5, columns: 80, required: false }],
        data: { task: 'final' }
    });
    // wait until the last rows are stored: the finish page follows right after, and leaving
    // the page cancels a request still on its way (the last row marks the study as finished)
    timeline.push({
        type: jsPsychCallFunction,
        async: true,
        func: function(finish) { saveData(function() { finish(); }); }
    });
    timeline.push({ type: jsPsychFullscreen, fullscreen_mode: false });

    if (debug) {
        console.log('rating order', rating_plan, 'A/B plan', pair_plan, 'comprehension', comprehension_plan,
                    'attention before trials', slots);
    }
    if (debug && getUrlParameter('skip_to') === 'tasks') {
        timeline.splice(2, tasks_start - 2);  // keep the preload and full screen
    }
    return timeline;
}

function getJson(url) {
    return fetch(url, { cache: 'no-store' }).then(function(response) {
        if (!response.ok) throw new Error(url + ': HTTP ' + response.status);
        return response.json();
    });
}

Promise.all([getJson('design.json'), getJson('session?' + new URLSearchParams({ debug: debug ? 'true' : '', campaign: getUrlParameter('campaign') || '' }))])
    .then(function(loaded) {
        session_token = loaded[1].token;
        jsPsych.run(buildTimeline(loaded[0], loaded[1].plan));
    })
    .catch(function(err) {
        document.body.innerHTML = '<p>The study could not be loaded. Please reload the page.</p>';
        console.error(err);
    });
