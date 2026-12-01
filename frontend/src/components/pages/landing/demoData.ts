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
    startLabel: '00:46',
    endLabel: '00:58',
    progressPct: 18,
    srtRange: '00:00:46,120 --> 00:00:58,480',
    vttRange: '00:00:46.120 --> 00:00:58.480',
    speaker: 'Thom',
    speakerColorVar: 'var(--sp-1)',
    text: 'Look Celia, we have to follow our passions. You have your robotics, and I just want to be awesome in space.',
    imageSrc: '/landing/tos-bridge.jpg',
    imageAlt:
      'Thom and Celia arguing on an Amsterdam canal bridge as Celia extends her bionic robotic hand',
  },
  {
    id: 'seg-2',
    startLabel: '01:02',
    endLabel: '01:12',
    progressPct: 38,
    srtRange: '00:01:02,040 --> 00:01:12,900',
    vttRange: '00:01:02.040 --> 00:01:12.900',
    speaker: 'Celia',
    speakerColorVar: 'var(--sp-2)',
    text: "Why don't you just admit that you're freaked out by my robot hand?",
    imageSrc: '/landing/tos-bridge.jpg',
    imageAlt:
      'Celia gesturing with her bionic arm toward Thom across the Amsterdam bridge railing',
    audioCue: 'Traffic & wind',
  },
  {
    id: 'seg-3',
    startLabel: '03:12',
    endLabel: '03:28',
    progressPct: 62,
    srtRange: '00:03:12,300 --> 00:03:28,760',
    vttRange: '00:03:12.300 --> 00:03:28.760',
    speaker: 'Thom',
    speakerColorVar: 'var(--sp-1)',
    text: "Forty years later, the dome over the Oude Kerk is all that's left of old Amsterdam.",
    imageSrc: '/landing/tos-amsterdam.jpg',
    imageAlt:
      'Futuristic Amsterdam skyline with a massive industrial dome beside the Oude Kerk spire and a hovering ship in the clouds',
    audioCue: 'Synth score',
  },
  {
    id: 'seg-4',
    startLabel: '07:24',
    endLabel: '07:36',
    progressPct: 86,
    srtRange: '00:07:24,150 --> 00:07:36,800',
    vttRange: '00:07:24.150 --> 00:07:36.800',
    speaker: 'Barley',
    speakerColorVar: 'var(--sp-3)',
    text: 'Hold the perimeter inside the church — keep the memory simulation running!',
    imageSrc: '/landing/tos-lab.jpg',
    imageAlt:
      'Barley swinging down on a rope inside the ruined Oude Kerk hall during the robot attack',
    audioCue: 'Explosion',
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
    id: 'q-hand',
    prompt: 'Why do Thom and Celia argue on the bridge?',
    answer:
      "At 00:46 and 01:02, Thom says they need to follow separate passions — robotics versus space — and Celia confronts him about being freaked out by her robot hand.",
    citedSegmentId: 'seg-2',
    citedTime: '01:02',
    citedLabel: '01:02',
  },
  {
    id: 'q-skyline',
    prompt: 'Where does the hovering ship appear over Amsterdam?',
    answer:
      'At 03:12, the wide shot cuts to the foggy future Amsterdam skyline, showing the massive dome beside the Oude Kerk spire with a hovering craft above the rooftops.',
    citedSegmentId: 'seg-3',
    citedTime: '03:12',
    citedLabel: '03:12',
  },
  {
    id: 'q-barley',
    prompt: 'When does Barley drop in to defend the simulation?',
    answer:
      'At 07:24, Barley swings down on a rope inside the church hall and shouts to hold the perimeter so the memory simulation stays online.',
    citedSegmentId: 'seg-4',
    citedTime: '07:24',
    citedLabel: '07:24',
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
  { id: 'grok', name: 'Grok', role: 'xAI models' },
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
      'Free while in beta. For video chat, you bring your own AI provider key (or connect a local Ollama server) and only pay your provider for what you use.',
  },
  {
    id: 'api-key',
    question: 'Do I need my own AI key?',
    answer:
      'Yes, for chat. Add your own key for Grok, Anthropic, OpenAI, Groq, or DeepSeek — stored encrypted per user — or connect a local Ollama server. Transcription, speaker separation, and subtitle export need no key.',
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
    answer: 'Ugur Ertas, a developer in Rotterdam.',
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
    time: '01:02',
    label: 'Canal bridge argument',
    imageSrc: '/landing/tos-bridge.jpg',
    imageAlt:
      'Thom and Celia arguing on an Amsterdam canal bridge as Celia extends her bionic robotic hand',
    caption:
      'Daylight two-shot on an Amsterdam canal bridge with Celia holding out her bionic arm toward Thom.',
    dialogue:
      'Celia: "Why don\'t you just admit that you\'re freaked out by my robot hand?"',
  },
  {
    id: 'frame-0230',
    time: '03:12',
    label: 'Future Amsterdam skyline',
    imageSrc: '/landing/tos-amsterdam.jpg',
    imageAlt:
      'Foggy future Amsterdam rooftops with a massive dome beside the Oude Kerk spire and a hovering ship',
    caption:
      'Visual caption: Wide establishing shot of future Amsterdam under blue mist, with an industrial dome beside the Oude Kerk tower and a hovering craft overhead.',
    dialogue:
      'Silent establishing sequence — atmospheric synth score with no spoken dialogue between 03:12 and 03:28.',
  },
  {
    id: 'frame-0350',
    time: '07:24',
    label: 'Oude Kerk defense',
    imageSrc: '/landing/tos-lab.jpg',
    imageAlt:
      'Barley swinging down on a rope inside the ruined Oude Kerk hall during the battle',
    caption:
      'Action close-up of Barley swinging down on a rope through sparks inside the ruined church hall.',
    dialogue:
      'Barley: "Hold the perimeter inside the church — keep the memory simulation running!"',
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
        text: 'Surrounding dialogue retrieved around 01:02 and 07:24',
        detail: 'Transcript & scene boundaries',
      },
      {
        stage: 'investigate',
        text: 'Audio gap noticed — establishing skyline frame captions inspected',
        detail: 'read_visuals · 03:12–03:28',
        isAgentic: true,
      },
      {
        stage: 'connect',
        text: 'Selected keyframes attached for grounded synthesis',
        detail: '3 cited moments',
      },
    ],
    answer:
      'During the quiet stretch between 03:12 and 03:28, the film cuts from the canal bridge flashback to a wide shot of future Amsterdam shrouded in blue mist, revealing a massive industrial dome built beside the Oude Kerk spire and a hovering ship above the rooftops.',
    citations: [
      { frameId: 'frame-0115', time: '01:02' },
      { frameId: 'frame-0230', time: '03:12' },
      { frameId: 'frame-0350', time: '07:24' },
    ],
  },
  {
    id: 'specific-moment',
    question: 'What happens at 03:12?',
    strategyLabel: 'Timestamp & visual retrieval',
    waveformMode: 'timestamp-focus',
    highlightedFrameIds: ['frame-0230'],
    investigatedFrameId: 'frame-0230',
    traceSteps: [
      {
        stage: 'retrieve',
        text: 'Timestamp window and visual match retrieved',
        detail: '03:12–03:28',
      },
      {
        stage: 'investigate',
        text: 'Direct evidence sufficient — no extra tool loop needed',
        detail: 'Single-pass lookup',
      },
      {
        stage: 'connect',
        text: 'Frame caption and surrounding audio cue aligned',
        detail: '1 cited moment',
      },
    ],
    answer:
      'At 03:12, an elevated wide shot looks across historic Amsterdam canal houses toward a towering metal dome flanking the Oude Kerk bell tower, with a hovering craft suspended in the fog above.',
    citations: [{ frameId: 'frame-0230', time: '03:12' }],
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
        text: 'Film, act, and scene summaries retrieved',
        detail: 'Hierarchical index',
      },
      {
        stage: 'investigate',
        text: 'Summary coverage complete — raw footage untouched',
        detail: 'No extra lookup',
      },
      {
        stage: 'connect',
        text: 'Key narrative chapters linked back to the timeline',
        detail: '3 cited moments',
      },
    ],
    answer:
      'Tears of Steel opens with Thom and Celia breaking up on an Amsterdam canal bridge over her bionic hand, jumps forty years ahead to a dome-covered future Amsterdam, and follows Barley and the team defending the Oude Kerk while they try to rewrite Celia’s memory.',
    citations: [
      { frameId: 'frame-0115', time: '01:02' },
      { frameId: 'frame-0230', time: '03:12' },
      { frameId: 'frame-0350', time: '07:24' },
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
