export interface DemoSegment {
  id: string;
  startLabel: string;
  endLabel: string;
  progressPct: number;
  srtRange: string;
  vttRange: string;
  speaker: string;
  speakerColorVar: string;
  original: string;
  translated: string;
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

export interface PipelineStage {
  id: string;
  stepNumber: string;
  title: string;
  summary: string;
  heading: string;
  description: string;
  details: { label: string; value: string }[];
}

export const DEMO_SEGMENTS: DemoSegment[] = [
  {
    id: 'seg-1',
    startLabel: '01:15',
    endLabel: '01:28',
    progressPct: 22,
    srtRange: '00:01:15,120 --> 00:01:28,480',
    vttRange: '00:01:15.120 --> 00:01:28.480',
    speaker: 'Flight Director',
    speakerColorVar: 'var(--sp-1)',
    original: "À toutes les stations, faites un dernier contrôle d'état dans la salle avant le décompte.",
    translated: 'All stations, run a final status check across the room before terminal count.',
    imageSrc: '/landing/apollo-control-room.jpg',
    imageAlt: 'NASA Mission Control floor in Houston during Apollo 11, with flight controllers monitoring console displays',
  },
  {
    id: 'seg-2',
    startLabel: '01:48',
    endLabel: '02:02',
    progressPct: 44,
    srtRange: '00:01:48,040 --> 00:02:02,900',
    vttRange: '00:01:48.040 --> 00:02:02.900',
    speaker: 'Guidance',
    speakerColorVar: 'var(--sp-2)',
    original: 'Guidage au vert, directeur. Les tables de trajectoire sont verrouillées sur la console.',
    translated: 'Guidance is go, Flight. Trajectory tables are locked on the console.',
    imageSrc: '/landing/apollo-console.jpg',
    imageAlt: 'Apollo 11 flight controller logging telemetry beside glowing CRT displays in Houston Mission Control',
    audioCue: 'Radio tone',
  },
  {
    id: 'seg-3',
    startLabel: '02:30',
    endLabel: '02:48',
    progressPct: 68,
    srtRange: '00:02:30,300 --> 00:02:48,760',
    vttRange: '00:02:30.300 --> 00:02:48.760',
    speaker: 'CAPCOM',
    speakerColorVar: 'var(--sp-1)',
    original: "Le bras ombilical du pas 39A est dégagé sur la caméra extérieure, prêts pour l'allumage.",
    translated: 'Pad 39A umbilical arm is clear on the exterior camera — standing by for ignition.',
    imageSrc: '/landing/apollo-pad39a.jpg',
    imageAlt: 'Red umbilical swing arm attached to the Saturn V rocket at Launch Pad 39A with the Florida coast behind it',
  },
  {
    id: 'seg-4',
    startLabel: '03:50',
    endLabel: '04:04',
    progressPct: 88,
    srtRange: '00:03:50,150 --> 00:04:04,800',
    vttRange: '00:03:50.150 --> 00:04:04.800',
    speaker: 'Flight Director',
    speakerColorVar: 'var(--sp-3)',
    original: 'Bien reçu, décollage confirmé et tour dégagée. Gardez un œil sur la télémétrie.',
    translated: 'Roger, liftoff confirmed and tower clear. Keep eyes on downrange telemetry.',
    imageSrc: '/landing/apollo-console.jpg',
    imageAlt: 'Flight controller recording downrange telemetry notes at a Houston Mission Control console',
    audioCue: 'Applause',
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
    prompt: 'When is liftoff confirmed in Mission Control?',
    answer:
      'At 03:50, the Flight Director confirms liftoff and tower clear as controllers monitor downrange telemetry.',
    citedSegmentId: 'seg-4',
    citedTime: '03:50',
    citedLabel: '03:50',
  },
  {
    id: 'q-pad',
    prompt: 'Where does the Saturn V launch tower appear on screen?',
    answer:
      'The exterior camera cuts to the red umbilical swing arm against the Saturn V hull at Launch Pad 39A.',
    citedSegmentId: 'seg-3',
    citedTime: '02:30',
    citedLabel: '02:30',
  },
  {
    id: 'q-guidance',
    prompt: 'What status does Guidance report before launch?',
    answer:
      'Guidance reports go for launch and confirms the trajectory tables are locked on the console.',
    citedSegmentId: 'seg-2',
    citedTime: '01:48',
    citedLabel: '01:48',
  },
];

export const PIPELINE_STAGES: PipelineStage[] = [
  {
    id: 'upload',
    stepNumber: '1',
    title: 'Upload long files',
    summary: 'Upload video or audio to Cloud Storage with resumable transfers.',
    heading: 'Built for multi-hour recordings without timeouts',
    description:
      'Media uploads to Cloud Storage and starts a Cloud Run L4 GPU job. The worker checkpoints every five minutes so multi-hour files resume across executions.',
    details: [
      { label: 'Model selection', value: 'Whisper large-v3 or large-v3-turbo' },
      { label: 'Long-file resilience', value: '5-minute chunk checkpoints' },
      { label: 'Live progress', value: 'Realtime status pushed to browser' },
    ],
  },
  {
    id: 'diarize',
    stepNumber: '2',
    title: 'Separate speakers and remember voices',
    summary: 'Assign lines to speakers and enroll recurring voices.',
    heading: 'Speaker diarization with voiceprint recognition',
    description:
      'Pyannote separates speakers on the audio track. Enroll a voiceprint once so later uploads match that speaker by name.',
    details: [
      { label: 'Diarization engine', value: 'Pyannote speaker alignment' },
      { label: 'Voiceprint library', value: 'Speaker matching across jobs' },
      { label: 'Translation', value: 'MarianMT non-English to English' },
    ],
  },
  {
    id: 'index',
    stepNumber: '3',
    title: 'Index faces, frames, and sound cues',
    summary: 'Add visual context and non-speech audio alongside the transcript.',
    heading: 'Faces, frames, and non-speech audio',
    description:
      'InsightFace groups detected faces so you can assign speaker names. CLIP embeddings and vision captions index keyframes, and PANNs tags laughter, applause, and music.',
    details: [
      { label: 'Face detection', value: 'InsightFace tagging by speaker' },
      { label: 'Visual search', value: 'CLIP embeddings and keyframe captions' },
      { label: 'Audio events', value: 'PANNs laughter, music, and applause' },
    ],
  },
  {
    id: 'query',
    stepNumber: '4',
    title: 'Query the video and export subtitles',
    summary: 'Stream chat answers with timestamp links, or download SRT and WebVTT files.',
    heading: 'Streaming chat and subtitle export',
    description:
      'Chat retrieves matching transcript lines and keyframes from pgvector. Click any timestamp to jump the player to that second, export SRT or WebVTT, or create a read-only share link.',
    details: [
      { label: 'Subtitle formats', value: 'SRT and WebVTT, original or English' },
      { label: 'Sharing', value: 'Read-only job links' },
      { label: 'Retrieval store', value: 'Supabase Postgres with pgvector' },
    ],
  },
];

export const MULTIMODAL_CAPABILITIES = [
  {
    title: 'Speaker recognition across episodes',
    description:
      'Separate voices automatically and enroll recurring speakers so future uploads match them by name.',
  },
  {
    title: 'Visual and face search',
    description:
      'Link faces to speakers and jump to objects, slides, or silent moments by describing what appeared on screen.',
  },
  {
    title: 'Non-speech audio events',
    description:
      'Surface laughter, applause, and music cues on the timeline so you can locate reactions without scrubbing.',
  },
  {
    title: 'Translation and subtitle export',
    description:
      'Translate non-English speech to English and export clean SRT or WebVTT files in either language.',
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
  { id: 'grok', name: 'Grok', role: 'Default provider' },
  { id: 'anthropic', name: 'Anthropic', role: 'Claude models' },
  { id: 'openai', name: 'OpenAI', role: 'GPT models' },
  { id: 'groq', name: 'Groq', role: 'Hosted fast inference' },
  { id: 'deepseek', name: 'DeepSeek', role: 'DeepSeek API' },
  { id: 'ollama', name: 'Ollama', role: 'Local self-hosted' },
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
    label: 'Mission Control floor',
    imageSrc: '/landing/apollo-control-room.jpg',
    imageAlt: 'Apollo 11 flight controllers seated along console rows in Houston Mission Control',
    caption: 'Wide 16mm view of Houston Mission Control as flight controllers run pre-launch checks.',
    dialogue: 'Flight Director: "All stations, run a final status check across the room before terminal count."',
  },
  {
    id: 'frame-0230',
    time: '02:30',
    label: 'Pad 39A umbilical arm',
    imageSrc: '/landing/apollo-pad39a.jpg',
    imageAlt: 'Red launch gantry umbilical swing arm attached to the Saturn V hull at Launch Pad 39A',
    caption: 'Visual caption: Exterior camera on the red umbilical swing arm against the Saturn V hull with the Florida coast behind it.',
    dialogue: 'Silent exterior pad footage — no spoken radio traffic between 02:30 and 02:48.',
  },
  {
    id: 'frame-0350',
    time: '03:50',
    label: 'Console telemetry log',
    imageSrc: '/landing/apollo-console.jpg',
    imageAlt: 'Flight controller writing telemetry notes beside live CRT displays in Mission Control',
    caption: 'Close-up of a flight controller logging downrange readings beside glowing CRT telemetry tables.',
    dialogue: 'Flight Director: "Roger, liftoff confirmed and tower clear. Keep eyes on downrange telemetry."',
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
        text: 'Timestamp window and CLIP visual match retrieved',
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
      'This 1969 NASA archival reel follows Houston Mission Control through Apollo 11 pre-launch checks, cuts to exterior pad footage of the Saturn V umbilical tower at Pad 39A, and returns to flight controllers logging live CRT telemetry after liftoff.',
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
