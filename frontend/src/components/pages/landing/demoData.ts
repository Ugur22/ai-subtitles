export const SITE_CONFIG = {
  githubRepoUrl: 'https://github.com/Ugur22/ai-subtitles',
  githubRepoSlug: 'Ugur22/ai-subtitles',
  selfHostingGuideUrl: 'https://github.com/Ugur22/ai-subtitles#quick-start',
  reportIssueUrl: 'https://github.com/Ugur22/ai-subtitles/issues',
  authorSiteUrl: 'https://ugurertas.nl',
  linkedinUrl: 'https://www.linkedin.com/in/ugurertas/',
  contactEmail: 'hello@ai-subs.app',
  betaMaxFileHours: 3,
} as const;

export interface DemoSegment {
  id: string;
  startLabel: string;
  endLabel: string;
  progressPct: number;
  srtRange: string;
  vttRange: string;
  speaker: string;
  speakerColorVar: string;
  text: string;
  imageSrc: string;
  imageAlt: string;
  audioCue?: string;
  isVisualScene?: boolean;
}

export interface DemoQuestion {
  id: string;
  prompt: string;
  answer: string;
  citedSegmentId: string;
  citedTime: string;
  citedLabel: string;
}

export interface AudienceUseCase {
  audience: string;
  useCase: string;
}

export interface PipelineStage {
  id: string;
  stepNumber: string;
  title: string;
  summary: string;
  heading: string;
  description: string;
  details: { label: string; value: string }[];
}

export interface FaqItem {
  id: string;
  question: string;
  answer: string;
}

export const AUDIENCE_USE_CASES: AudienceUseCase[] = [
  {
    audience: 'Podcasters',
    useCase: 'Find the quote you half-remember and export subtitles for clips',
  },
  {
    audience: 'Researchers',
    useCase: 'Search interviews by what was said or shown, with timestamps to cite',
  },
  {
    audience: 'Journalists',
    useCase: 'Check who said what in a long press conference',
  },
  {
    audience: 'Archivists',
    useCase: 'Make old footage searchable by faces, scenes and sound',
  },
];

export const DEMO_SEGMENTS: DemoSegment[] = [
  {
    id: 'seg-1',
    startLabel: '01:15',
    endLabel: '01:28',
    progressPct: 22,
    srtRange: '00:01:15,120 --> 00:01:28,480',
    vttRange: '00:01:15.120 --> 00:01:28.480',
    speaker: 'Launch Control',
    speakerColorVar: 'var(--sp-1)',
    text: 'T-minus 15 seconds, guidance is internal. Twelve, eleven, ten, nine, ignition sequence start.',
    imageSrc: '/landing/apollo-control-room.jpg',
    imageAlt:
      'NASA flight controllers monitoring console displays during the Apollo 11 launch',
  },
  {
    id: 'seg-2',
    startLabel: '01:48',
    endLabel: '02:02',
    progressPct: 44,
    srtRange: '00:01:48,040 --> 00:02:02,900',
    vttRange: '00:01:48.040 --> 00:02:02.900',
    speaker: 'Public Affairs',
    speakerColorVar: 'var(--sp-2)',
    text: 'Six, five, four, three, two, one, zero, all engines running. Liftoff! We have a liftoff, 32 minutes past the hour.',
    imageSrc: '/landing/apollo-console.jpg',
    imageAlt:
      'Apollo 11 flight controller logging telemetry beside glowing CRT displays in Mission Control',
    audioCue: 'Engine roar',
  },
  {
    id: 'seg-3',
    startLabel: '02:30',
    endLabel: '02:48',
    progressPct: 68,
    srtRange: '00:02:30,300 --> 00:02:48,760',
    vttRange: '00:02:30.300 --> 00:02:48.760',
    speaker: 'Launch Control',
    speakerColorVar: 'var(--sp-1)',
    text: 'Liftoff on Apollo 11. Tower cleared — Saturn V clears the umbilical arm at Launch Pad 39A.',
    imageSrc: '/landing/apollo-pad39a.jpg',
    imageAlt:
      'Red umbilical swing arm attached to the Saturn V rocket at Launch Pad 39A with the Florida coast behind it',
  },
  {
    id: 'seg-4',
    startLabel: '03:50',
    endLabel: '04:04',
    progressPct: 88,
    srtRange: '00:03:50,150 --> 00:04:04,800',
    vttRange: '00:03:50.150 --> 00:04:04.800',
    speaker: 'Houston',
    speakerColorVar: 'var(--sp-3)',
    text: 'Roger, roll. Houston now controlling — downrange telemetry is nominal across the room.',
    imageSrc: '/landing/apollo-console.jpg',
    imageAlt:
      'Flight controller recording downrange telemetry notes at a Houston Mission Control console',
    audioCue: 'Radio tone',
  },
];

export const TIMELINE_SLICES = [
  'var(--sp-1)', 'var(--sp-1)', 'var(--sp-2)', 'var(--sp-1)', 'var(--sp-3)',
  'var(--sp-2)', 'var(--sp-2)', 'var(--sp-1)', 'var(--sp-4)', 'var(--sp-2)',
  'var(--sp-1)', 'var(--sp-1)', 'var(--sp-3)', 'var(--sp-2)', 'var(--sp-1)',
  'var(--sp-5)', 'var(--sp-3)', 'var(--sp-1)', 'var(--sp-2)', 'var(--sp-4)',
  'var(--sp-3)', 'var(--sp-3)', 'var(--sp-1)', 'var(--sp-2)',
];

export const DEMO_QUESTIONS: DemoQuestion[] = [
  {
    id: 'q-timeline',
    prompt: 'When does Houston take over from Launch Control?',
    answer:
      'At 03:50, after tower clear, Houston confirms the roll maneuver and takes over mission control as controllers monitor downrange telemetry.',
    citedSegmentId: 'seg-4',
    citedTime: '03:50',
    citedLabel: '03:50',
  },
  {
    id: 'q-pad',
    prompt: 'Where does the Saturn V launch tower appear on screen?',
    answer:
      'The exterior camera cuts to the red umbilical swing arm against the Saturn V hull at Launch Pad 39A as the rocket clears the tower.',
    citedSegmentId: 'seg-3',
    citedTime: '02:30',
    citedLabel: '02:30',
  },
  {
    id: 'q-liftoff',
    prompt: 'When is liftoff called during the countdown?',
    answer:
      'At 01:48, Public Affairs counts down to zero, confirms all engines running, and announces liftoff at 32 minutes past the hour.',
    citedSegmentId: 'seg-2',
    citedTime: '01:48',
    citedLabel: '01:48',
  },
];

export const PIPELINE_STAGES: PipelineStage[] = [
  {
    id: 'upload',
    stepNumber: '1',
    title: 'Upload hours, not minutes',
    summary: "Resumable uploads, so a dropped connection doesn't start over.",
    heading: 'Built for multi-hour recordings without timeouts',
    description:
      'Drop in a multi-hour recording and close the tab. Progress is saved every five minutes, so long files pick up where they left off instead of starting over.',
    details: [
      {
        label: 'Accuracy or speed',
        value: "Whisper large-v3, or turbo when you're in a hurry",
      },
      {
        label: 'Never starts over',
        value: 'Progress saved every 5 minutes',
      },
      {
        label: 'Live progress',
        value: 'Watch it update in your browser',
      },
    ],
  },
  {
    id: 'diarize',
    stepNumber: '2',
    title: 'Know who said what',
    summary: "Name a voice once and it's recognised in later uploads.",
    heading: 'Automatic speaker separation with voice memory',
    description:
      'Every line is assigned to a speaker automatically. Enroll a recurring voice once so future interviews, podcasts, or meetings recognise that person by name.',
    details: [
      { label: 'Speaker separation', value: 'Automatic speaker labels on every line' },
      { label: 'Voice memory', value: 'Recognise returning speakers across uploads' },
      { label: 'English translation', value: 'Translate non-English speech to English' },
    ],
  },
  {
    id: 'index',
    stepNumber: '3',
    title: 'Search what you saw and heard',
    summary: 'Faces, scenes, laughter and applause sit on the timeline.',
    heading: 'Every frame, face, and sound cue indexed',
    description:
      'Tag detected faces with speaker names, jump to a slide or visual moment by describing it, and spot laughter, applause, or music directly on the timeline.',
    details: [
      { label: 'Face search', value: 'Group detected faces and link them to speakers' },
      { label: 'Visual search', value: 'Describe a slide, object, or silent moment' },
      { label: 'Sound cues', value: 'Spot laughter, applause, and music on the timeline' },
    ],
  },
  {
    id: 'query',
    stepNumber: '4',
    title: 'Ask, then export',
    summary: 'Answers link to the exact moment. Download SRT or WebVTT.',
    heading: 'Grounded answers and ready-to-use subtitles',
    description:
      'Ask a question across speech, visuals, and sound and click any citation to jump straight to that second. Export clean SRT or WebVTT subtitles or share a read-only link.',
    details: [
      { label: 'Subtitle export', value: 'SRT and WebVTT, original or English' },
      { label: 'Sharing', value: 'Read-only links to your workspace' },
      { label: 'Instant citations', value: 'Click any timestamp to jump to that second' },
    ],
  },
];

export const MULTIMODAL_CAPABILITIES = [
  {
    title: 'Speaker recognition across episodes',
    description:
      'Separate voices automatically and enroll recurring speakers so later uploads match them by name.',
  },
  {
    title: 'Visual and face search',
    description:
      'Link faces to speakers and jump to objects, slides, or silent moments by describing what appeared on screen.',
  },
  {
    title: 'Non-speech audio events',
    description:
      'Surface laughter, applause, and music cues on the timeline so you can find reactions without scrubbing.',
  },
  {
    title: 'Translation and subtitle export',
    description:
      'Translate non-English speech into English and export clean SRT or WebVTT subtitles in either language.',
  },
];

export type LandingProviderId =
  | 'grok'
  | 'anthropic'
  | 'openai'
  | 'groq'
  | 'deepseek'
  | 'ollama';

export interface LandingProvider {
  id: LandingProviderId;
  name: string;
  role: string;
}

export const LLM_PROVIDERS: LandingProvider[] = [
  { id: 'grok', name: 'Grok', role: 'Included default' },
  { id: 'anthropic', name: 'Anthropic', role: 'Claude models' },
  { id: 'openai', name: 'OpenAI', role: 'GPT models' },
  { id: 'groq', name: 'Groq', role: 'Fast hosted models' },
  { id: 'deepseek', name: 'DeepSeek', role: 'DeepSeek models' },
  { id: 'ollama', name: 'Ollama', role: 'Run locally' },
];

export const FAQ_ITEMS: FaqItem[] = [
  {
    id: 'cost',
    question: 'What does it cost?',
    answer:
      'Free while in beta. You only pay your AI provider if you choose to bring your own key.',
  },
  {
    id: 'api-key',
    question: 'Do I need my own AI key?',
    answer:
      'No. Chat works right away with Grok as the default provider. If you prefer another model, you can add a key for Anthropic, OpenAI, Groq, or DeepSeek, or connect a local Ollama server. Keys are stored encrypted per user.',
  },
  {
    id: 'file-length',
    question: 'How long can my files be?',
    answer: `Multi-hour recordings are fine — up to ${SITE_CONFIG.betaMaxFileHours} hours per file (max 4 GB). Progress is saved every 5 minutes, so long jobs resume instead of restarting.`,
  },
  {
    id: 'processing-time',
    question: 'How long does processing take?',
    answer:
      'About 20 minutes for a 1-hour file on an L4 GPU, or faster if you pick Whisper turbo. You can close the tab and come back when it finishes.',
  },
  {
    id: 'formats-languages',
    question: 'Which formats and languages are supported?',
    answer:
      'MP4, MOV, MKV, WebM, MP3, WAV, and M4A. Speech recognition uses Whisper large-v3, which handles about 100 languages, with built-in translation from non-English speech into English.',
  },
  {
    id: 'uploads-privacy',
    question: 'What happens to my uploads?',
    answer:
      'Files are stored in Google Cloud Storage (us-central1). Playback links stay active for 30 days, and your media is removed when you delete a project. We never use your files to train models.',
  },
  {
    id: 'faces-voices',
    question: 'Do you store faces and voices?',
    answer:
      'Only if you use speaker enrollment or face tagging. Voiceprints and face embeddings are stored per account, never shared with anyone else, and deleted when you remove your project or enrolled voices.',
  },
  {
    id: 'self-host',
    question: 'Can I self-host it?',
    answer:
      'Yes. AI Subs is open source on GitHub. You will need a Google Cloud project with L4 GPU quota and a Supabase project — setup steps are in the repository README.',
  },
  {
    id: 'who',
    question: "Who's behind this?",
    answer: `Ugur Ertas, a developer in Rotterdam. Questions or feedback: ${SITE_CONFIG.contactEmail}.`,
  },
];

export type RagStageId = 'retrieve' | 'investigate' | 'connect';

export interface RagFrame {
  id: string;
  time: string;
  label: string;
  imageSrc: string;
  imageAlt: string;
  caption: string;
  dialogue: string;
}

export interface RagTraceItem {
  stage: RagStageId;
  text: string;
  detail: string;
  isAgentic?: boolean;
}

export interface RagScenario {
  id: string;
  question: string;
  strategyLabel: string;
  waveformMode: 'silent-gap' | 'timestamp-focus' | 'full-arc';
  highlightedFrameIds: string[];
  investigatedFrameId: string | null;
  traceSteps: RagTraceItem[];
  answer: string;
  citations: { frameId: string; time: string }[];
}

export interface RagStageMeta {
  id: RagStageId;
  num: string;
  title: string;
  description: string;
}

export const RAG_FRAMES: RagFrame[] = [
  {
    id: 'frame-0115',
    time: '01:15',
    label: 'Launch Control countdown',
    imageSrc: '/landing/apollo-control-room.jpg',
    imageAlt:
      'Apollo 11 flight controllers seated along console rows during pre-launch checks',
    caption:
      'Wide 16mm view of the launch control floor as controllers run terminal count checks.',
    dialogue:
      'Launch Control: "T-minus 15 seconds, guidance is internal. Twelve, eleven, ten, nine, ignition sequence start."',
  },
  {
    id: 'frame-0230',
    time: '02:30',
    label: 'Pad 39A umbilical arm',
    imageSrc: '/landing/apollo-pad39a.jpg',
    imageAlt:
      'Red launch gantry umbilical swing arm attached to the Saturn V hull at Launch Pad 39A',
    caption:
      'Visual caption: Exterior camera on the red umbilical swing arm against the Saturn V hull with the Florida coast behind it.',
    dialogue:
      'Silent exterior pad footage — no spoken radio traffic between 02:30 and 02:48.',
  },
  {
    id: 'frame-0350',
    time: '03:50',
    label: 'Houston telemetry log',
    imageSrc: '/landing/apollo-console.jpg',
    imageAlt:
      'Flight controller writing telemetry notes beside live CRT displays in Houston Mission Control',
    caption:
      'Close-up of a Houston flight controller logging downrange readings beside glowing CRT telemetry tables.',
    dialogue:
      'Houston: "Roger, roll. Houston now controlling — downrange telemetry is nominal across the room."',
  },
];

export const RAG_SCENARIOS: RagScenario[] = [
  {
    id: 'silent-scene',
    question: 'What happens during the silent scene?',
    strategyLabel: 'Agentic visual investigation',
    waveformMode: 'silent-gap',
    highlightedFrameIds: ['frame-0115', 'frame-0230', 'frame-0350'],
    investigatedFrameId: 'frame-0230',
    traceSteps: [
      {
        stage: 'retrieve',
        text: 'Relevant radio dialogue retrieved around 01:15 and 03:50',
        detail: 'Transcript & scene boundaries',
      },
      {
        stage: 'investigate',
        text: 'Audio gap noticed — exterior pad frame captions inspected',
        detail: 'read_visuals · 02:30–02:48',
        isAgentic: true,
      },
      {
        stage: 'connect',
        text: 'Selected keyframes attached for grounded synthesis',
        detail: '3 cited moments',
      },
    ],
    answer:
      'During the quiet stretch between 02:30 and 02:48, the reel cuts outside to Launch Pad 39A, showing the red umbilical swing arm and fuel lines connected to the Saturn V hull against the Florida coastline before returning to Houston controllers logging telemetry.',
    citations: [
      { frameId: 'frame-0115', time: '01:15' },
      { frameId: 'frame-0230', time: '02:30' },
      { frameId: 'frame-0350', time: '03:50' },
    ],
  },
  {
    id: 'specific-moment',
    question: 'What happens at 02:30?',
    strategyLabel: 'Timestamp & visual retrieval',
    waveformMode: 'timestamp-focus',
    highlightedFrameIds: ['frame-0230'],
    investigatedFrameId: 'frame-0230',
    traceSteps: [
      {
        stage: 'retrieve',
        text: 'Timestamp window and visual match retrieved',
        detail: '02:30–02:48',
      },
      {
        stage: 'investigate',
        text: 'Direct evidence sufficient — no extra tool loop needed',
        detail: 'Single-pass lookup',
      },
      {
        stage: 'connect',
        text: 'Frame caption and surrounding radio cue aligned',
        detail: '1 cited moment',
      },
    ],
    answer:
      'At 02:30, an elevated 16mm camera frames the red umbilical gantry arm meeting the white Saturn V fuselage at Pad 39A, overlooking the coastal lagoons of Cape Kennedy.',
    citations: [{ frameId: 'frame-0230', time: '02:30' }],
  },
  {
    id: 'video-overview',
    question: 'What is this video about?',
    strategyLabel: 'Hierarchical summaries',
    waveformMode: 'full-arc',
    highlightedFrameIds: ['frame-0115', 'frame-0230', 'frame-0350'],
    investigatedFrameId: null,
    traceSteps: [
      {
        stage: 'retrieve',
        text: 'Episode, act, and scene summaries retrieved',
        detail: 'Hierarchical index',
      },
      {
        stage: 'investigate',
        text: 'Summary coverage complete — raw footage untouched',
        detail: 'No extra lookup',
      },
      {
        stage: 'connect',
        text: 'Key archival chapters linked back to the timeline',
        detail: '3 cited moments',
      },
    ],
    answer:
      'This 1969 NASA archival reel follows Launch Control through the Apollo 11 terminal countdown, cuts to exterior pad footage of the Saturn V at Pad 39A, and hands over to Houston controllers logging live telemetry after tower clear.',
    citations: [
      { frameId: 'frame-0115', time: '01:15' },
      { frameId: 'frame-0230', time: '02:30' },
      { frameId: 'frame-0350', time: '03:50' },
    ],
  },
];

export const RAG_STAGES: RagStageMeta[] = [
  {
    id: 'retrieve',
    num: '01',
    title: 'Retrieve.',
    description: 'Pull relevant dialogue, scene summaries, and visual matches.',
  },
  {
    id: 'investigate',
    num: '02',
    title: 'Investigate.',
    description: 'Look further only when spoken evidence leaves a gap.',
  },
  {
    id: 'connect',
    num: '03',
    title: 'Connect.',
    description: 'Bring the evidence together in one answer with clickable timestamps.',
  },
];
