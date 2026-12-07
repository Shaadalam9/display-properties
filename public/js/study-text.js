// Participant-facing text. Data removal deadline: 31 March 2027.
// Consent wording follows Mark Colley's UCL approval (UCLIC, project ID 1165).
// Strings may contain HTML.
var STUDY_TEXT = {
    welcome:
        '<h1>Welcome</h1>' +
        '<p>Thank you for taking part.</p>' +
        '<p>In this study you will watch short videos of real traffic, filmed from cars driven by people. We have ' +
        'added a display on top of the videos, like one that a car that drives itself could show its passengers.</p>' +
        '<p>While you watch, <strong>imagine that you are a passenger and the car drives itself</strong>: the ' +
        'display explains what the car is doing and why. You will tell us which parts of such a display matter to you.</p>' +
        '<p>The study takes about 30 minutes. Please stay on this page until the end and do not switch to other tabs.</p>',
    consent:
        '<h1>Information and consent</h1>' +
        '<div class="info-sheet">' +
        '<p><strong>Who we are.</strong> This study is run by Dr Mark Colley and colleagues at the UCL Interaction ' +
        'Centre, University College London (UCL), United Kingdom. It is part of the project "User research, design, ' +
        'evaluation and data collection of and for user interfaces for enhancing mobility user interfaces". ' +
        'It was approved by the UCL Interaction Centre (UCLIC) Departmental Ethics Committee, chair Prof. Nadia ' +
        'Berthouze; project ID number 1165.</p>' +
        '<p><strong>Purpose.</strong> We want to find out which parts of a display in a future self-driving car ' +
        'would help passengers understand what the car does and why.</p>' +
        '<p><strong>What you will do.</strong> Answer a few questions about yourself, watch short videos of traffic ' +
        'and say which display features matter to you and which of two videos you prefer. The videos were filmed ' +
        'by people driving ordinary cars and are publicly available; the researchers added the display. You are ' +
        'asked to imagine that the car drives itself. ' +
        'This takes about 30 minutes. Some videos show busy traffic and pedestrians close to the car.</p>' +
        '<p><strong>Eye tracking.</strong> While you compare videos, your webcam is used to estimate where on the ' +
        'screen you are looking. This runs only in your browser: <strong>no video or image from your camera is ' +
        'recorded or sent</strong>, only the estimated screen positions you looked at. You need a webcam to take ' +
        'part. The camera is switched off when the video comparisons are done.</p>' +
        '<p><strong>Payment.</strong> You are paid through the crowdsourcing platform with the code shown at the end. ' +
        'If the study is ended early because of incorrect answers to the screening questions, you receive a ' +
        'partial payment.</p>' +
        '<p><strong>Your data.</strong> We record your answers, response times, age, gender, nationality, country of ' +
        'residence, the country you have lived in the longest, driving experience, the type of browser and screen, ' +
        'and the screen positions you looked at during the video comparisons. ' +
        '<strong>Colour vision</strong> is health data, so we ask about it only if you agree separately below; ' +
        'you can take part without it, and you may still choose "prefer not to say". We use it only to check ' +
        'whether people with a colour vision deficiency see the colours of the display differently. We do not ask for your name, email address or exact location. Your IP address is stored ' +
        'with your answers only to detect people who take part more than once; it is then replaced by a ' +
        'placeholder and never published. During the study your answers are stored in an online database ' +
        '(MongoDB Atlas) behind the study website (Heroku), run by companies in the USA; afterwards they are moved ' +
        'to UCL storage and deleted from the database. An anonymised version of the data ' +
        '(without codes or IP addresses, with age in ranges) will be published in an open research repository ' +
        'and used in scientific publications, and will be archived at UCL for 20 years in line with UCL guidelines. ' +
        'Please do not type your name or other personal details into any answer.</p>' +
        '<p><strong>Data protection.</strong> UCL is the controller of your data. Under data protection law (GDPR ' +
        'and the UK Data Protection Act 2018), the lawful basis for using your data is "public task", and for ' +
        'your colour vision answer "research purposes". Your data may be reviewed by responsible people at UCL ' +
        '(the study sponsor) for monitoring and audit. More about how UCL uses participant data: ' +
        '<a href="https://www.ucl.ac.uk/legal-services/privacy/ucl-general-privacy-notice-participants-and-researchers-health-and-care-research-studies" ' +
        'target="_blank" rel="noopener">UCL general privacy notice</a>.</p>' +
        '<p><strong>Voluntary.</strong> Taking part is voluntary. You can stop at any time by closing this page, ' +
        'without giving a reason. To have your data removed afterwards, send your completion code to ' +
        'm.colley@ucl.ac.uk before 31 March 2027; after that, the data can no longer be linked to you.</p>' +
        '<p><strong>Questions or complaints.</strong> Dr Mark Colley, UCL Interaction Centre, 66-72 Gower Street, ' +
        'London WC1E 6EA, United Kingdom, m.colley@ucl.ac.uk. If your concern is not resolved, contact the UCL ' +
        'Ethics Committee at ethics@ucl.ac.uk. About how your data are handled or your rights: the UCL Data ' +
        'Protection Officer, data-protection@ucl.ac.uk.</p>' +
        '</div>' +
        '<p>By continuing you confirm that:</p>' +
        '<ul class="consent-list">' +
        '<li>you are 18 years or older;</li>' +
        '<li>you have read and understood the information above;</li>' +
        '<li>you agree that your answers are used as described, including publication of the anonymised data;</li>' +
        '<li>you take part voluntarily and know you can stop at any time.</li>' +
        '</ul>',
    consentQuestion: 'I am 18 years or older and agree to take part in this study as described above.',
    // explicit, separate consent for the one health-data item (GDPR special category, as the data steward asked)
    healthConsentQuestion: 'I agree that you ask me about my colour vision and use my answer as described above. ' +
        '(Optional: you can take part without agreeing.)',
    declined: '<h1>Thank you</h1><p>You chose not to take part. You may now close this tab.</p>',
    comprehensionIntro:
        '<h1>What happens next?</h1>' +
        '<p>You will see a few short videos with the display. Imagine that the car drives itself. Each video stops ' +
        'before the end.</p>' +
        '<p>After each video, choose what you think the car will do next.</p>',
    baselineIntro: 'Watch this video and imagine that the car drives itself. The coloured overlay is its display.',
    openQuestion: 'What would you want this display to show, or show differently? Write anything that comes to mind. ' +
        '(Please do not include your name or other details that could identify you.)',
    bwsIntro:
        '<h1>Part 1: what matters most</h1>' +
        '<p>Next you will see groups of display properties.</p>' +
        '<p>In each group, choose the property that is <strong>most</strong> important for you to understand what ' +
        'the car is doing and why, and the one that is <strong>least</strong> important.</p>' +
        '<p>Each property has a short example video: the left side shows one end of it, the right side the other.</p>',
    abIntro:
        '<h1>Part 2: comparing videos</h1>' +
        '<p>Next you will see pairs of videos, A and B, of the same situation.</p>' +
        '<p>The displays in the two videos may differ in one property. Watch both, then answer the questions below them.</p>',
    finalComment: 'Is there anything else you would like to tell us about the display? (optional; please do not ' +
        'include your name or other details that could identify you)',
    tooSmall: 'Your screen is too small for this study. Please open the link on a computer with a screen of at least 1280 by 720 pixels.',
    mobile: 'This study cannot be completed on a phone or tablet. Please open the link on a computer.',
    noCamera: 'This study needs a webcam, and none was found. Please open the link on a computer with a webcam.',
    cameraFailed: 'The camera could not be started, so the study cannot continue. This happens when the camera is ' +
        'used by another program or when the browser was not allowed to use it. You may close this tab.',
    cameraIntro:
        '<h1>Camera</h1>' +
        '<p>Next, your browser will ask whether this page may use your camera. Please click <strong>Allow</strong>.</p>' +
        '<p>The camera is only used to estimate where on the screen you look while you compare videos. ' +
        'No video or image is recorded or sent. If you do not allow the camera, you cannot take part.</p>',
    cameraPosition:
        '<p>Position your head so that your face is in the box and the box turns <strong>green</strong>. ' +
        'Sit about an arm\'s length from the screen, with light on your face and not behind you. ' +
        'Try to keep your head in this position during the study.</p>',
    calibrationIntro:
        '<h1>Calibrating the eye tracker</h1>' +
        '<p>Before the video comparisons, the eye tracker learns how your eyes move. Dots will appear on the screen ' +
        'one at a time: <strong>look at each dot and click on it</strong>.</p>' +
        '<p>Keep your head still, in the same position as before.</p>',
    validationIntro:
        '<h1>Checking the eye tracker</h1>' +
        '<p>Dots will appear on the screen again. <strong>Look at each dot until it disappears.</strong> ' +
        'You do not need to click this time.</p>',
    recalibrationIntro:
        '<h1>One more calibration</h1>' +
        '<p>The eye tracker is not yet accurate enough. Please do the calibration once more: look at each dot and ' +
        'click on it. Check that your face is well lit and that you sit as before.</p>',
    calibrationDone:
        '<h1>Ready</h1>' +
        '<p>The eye tracker is set up. Please keep your head in about the same position while you compare the videos.</p>'
};

// Attention checks, as in ehmi-vehicles: shown between trials in random order; the study
// ends when attention_fail_at answers are wrong (setting in the config / design.json).
var ATTENTION_QUESTIONS = [
    { question: 'What is 2+2?', options: ['22', '4', '12'], correct: '4' },
    // about the videos themselves, not general knowledge
    { question: 'Where were the videos in this study filmed?', options: ['From a car in traffic', 'From a boat at sea', 'From a train in a tunnel'], correct: 'From a car in traffic' },
    { question: 'What are you doing in this study?', options: ['Watching videos of traffic with a display', 'Listening to music', 'Drawing patterns on the screen'], correct: 'Watching videos of traffic with a display' },
    { question: 'Select the true statement.', options: ['Paris is the capital of Germany', 'Water is wet', 'The sun is purple'], correct: 'Water is wet' },
    { question: 'What do the videos in this study show?', options: ['Traffic seen from a car', 'Paintings', 'Supermarket products'], correct: 'Traffic seen from a car' },
    { question: 'Please select "Bus" to confirm you are reading carefully.', options: ['Car', 'Truck', 'Bus'], correct: 'Bus' }
];
