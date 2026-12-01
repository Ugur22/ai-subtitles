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
    startLabel: '08:14',
    endLabel: '08:26',
    progressPct: 22,
    srtRange: '00:08:14,120 --> 00:08:26,480',
    vttRange: '00:08:14.120 --> 00:08:26.480',
    speaker: 'Maya Lin',
    speakerColorVar: 'var(--sp-1)',
    original: 'Nous avons tourné trois heures en atelier avant de passer au montage.',
    translated: 'We shot three hours in the workshop before moving into the edit.',
  },
  {
    id: 'seg-2',
    startLabel: '08:28',
    endLabel: '08:40',
    progressPct: 44,
    srtRange: '00:08:28,040 --> 00:08:40,900',
    vttRange: '00:08:28.040 --> 00:08:40.900',
    speaker: 'Jonas Weber',
    speakerColorVar: 'var(--sp-2)',
    original: 'La détection des voix a réduit notre recherche de deux jours à quelques secondes.',
    translated: 'Speaker sync cut our footage search from two days to a few seconds.',
    audioCue: 'Laughter',
  },
  {
    id: 'seg-3',
    startLabel: '08:41',
    endLabel: '08:58',
    progressPct: 68,
    srtRange: '00:08:41,300 --> 00:08:58,760',
    vttRange: '00:08:41.300 --> 00:08:58.760',
    speaker: 'Maya Lin',
    speakerColorVar: 'var(--sp-1)',
    original: 'Regardez le boîtier en aluminium brossé sous la lumière chaude.',
    translated: 'Look at the brushed aluminum housing catching the warm light.',
  },
  {
    id: 'seg-4',
    startLabel: '09:02',
    endLabel: '09:16',
    progressPct: 88,
    srtRange: '00:09:02,150 --> 00:09:16,800',
    vttRange: '00:09:02.150 --> 00:09:16.800',
    speaker: 'Elena Rossi',
    speakerColorVar: 'var(--sp-3)',
    original: "On publie l'épisode jeudi avec les sous-titres anglais et français prêts.",
    translated: 'We publish Thursday with both English and French subtitles ready.',
    audioCue: 'Music',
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
    prompt: 'When does the team plan to publish the episode?',
    answer:
      'Elena Rossi confirms the episode goes live on Thursday with both English and French subtitle files ready for export.',
    citedSegmentId: 'seg-4',
    citedTime: '09:02',
    citedLabel: '09:02',
  },
  {
    id: 'q-prototype',
    prompt: 'Where does the hardware prototype appear on screen?',
    answer:
      'Maya Lin points to the brushed aluminum prototype on the workbench and describes the lighting.',
    citedSegmentId: 'seg-3',
    citedTime: '08:41',
    citedLabel: '08:41',
  },
  {
    id: 'q-impact',
    prompt: 'How did speaker diarization change their editing workflow?',
    answer:
      'Jonas Weber notes that speaker separation cut their footage search from two days to a few seconds.',
    citedSegmentId: 'seg-2',
    citedTime: '08:28',
    citedLabel: '08:28',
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
      'Pyannote separates speakers in multi-person recordings. Enroll voiceprints so new uploads match returning guests by name.',
  },
  {
    title: 'Visual and face search',
    description:
      'Detect faces with InsightFace, link them to speaker names, and retrieve exact frames through CLIP embeddings and vision captions.',
  },
  {
    title: 'Non-speech audio events',
    description:
      'PANNs tags laughter, applause, and music on the timeline so you can locate reactions and sound cues without scrubbing.',
  },
  {
    title: 'Translation and subtitle export',
    description:
      'MarianMT translates non-English speech to English. Export original or translated subtitles as SRT or WebVTT.',
  },
];

export const LLM_PROVIDERS = [
  { name: 'Grok', role: 'Default provider' },
  { name: 'Anthropic', role: 'Claude models' },
  { name: 'OpenAI', role: 'GPT models' },
  { name: 'Groq', role: 'Hosted fast inference' },
  { name: 'DeepSeek', role: 'DeepSeek API' },
  { name: 'Ollama', role: 'Local self-hosted' },
];
