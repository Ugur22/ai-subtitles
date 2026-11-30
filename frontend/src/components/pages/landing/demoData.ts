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
    original: 'On publie l’épisode jeudi avec les sous-titres anglais et français prêts.',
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
      'Maya Lin points out the brushed aluminum prototype resting on the workbench while discussing how it catches the afternoon light.',
    citedSegmentId: 'seg-3',
    citedTime: '08:41',
    citedLabel: '08:41',
  },
  {
    id: 'q-impact',
    prompt: 'How did speaker diarization change their editing workflow?',
    answer:
      'Jonas Weber notes that automatic speaker separation cut their footage search from two days down to a few seconds.',
    citedSegmentId: 'seg-2',
    citedTime: '08:28',
    citedLabel: '08:28',
  },
];

export const PIPELINE_STAGES: PipelineStage[] = [
  {
    id: 'upload',
    stepNumber: '1',
    title: 'Upload once, process long files reliably',
    summary: 'Drop video or audio files directly to cloud storage with resumable uploads.',
    heading: 'Built for multi-hour recordings without timeouts',
    description:
      'Media streams straight to Cloud Storage and dispatches an isolated L4 GPU worker. Long interviews checkpoint every five minutes so jobs resume cleanly across runs.',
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
    summary: 'Assign every line to the right person and enroll recurring voices.',
    heading: 'Speaker diarization with voiceprint recognition',
    description:
      'Pyannote separates overlapping dialogue automatically. Enroll a speaker voiceprint once and future episodes recognise that person without manual relabelling.',
    details: [
      { label: 'Diarization engine', value: 'Pyannote speaker alignment' },
      { label: 'Voiceprint library', value: 'Automatic recognition across jobs' },
      { label: 'Translation', value: 'MarianMT non-English to English' },
    ],
  },
  {
    id: 'index',
    stepNumber: '3',
    title: 'Index faces, frames, and sound cues',
    summary: 'Capture visual context and non-speech audio alongside the transcript.',
    heading: 'Multimodal retrieval grounded in what you see and hear',
    description:
      'InsightFace clusters appearances so you can tag faces with speaker names. CLIP embeddings, frame captions, and PANNs audio tags index visual moments, laughter, applause, and music.',
    details: [
      { label: 'Face detection', value: 'InsightFace tagging by speaker' },
      { label: 'Visual search', value: 'CLIP embeddings and keyframe captions' },
      { label: 'Audio events', value: 'PANNs laughter, music, and applause' },
    ],
  },
  {
    id: 'query',
    stepNumber: '4',
    title: 'Ask questions and export clean subtitles',
    summary: 'Stream grounded answers with timestamps or download publish-ready files.',
    heading: 'Grounded chat with frame citations and instant export',
    description:
      'Ask questions against the full transcript and visual index via pgvector retrieval. Every citation jumps straight to that second in the player, and finished jobs export to SRT, WebVTT, or read-only share links.',
    details: [
      { label: 'Subtitle formats', value: 'SRT and WebVTT, original or English' },
      { label: 'Sharing', value: 'Read-only job links for collaborators' },
      { label: 'Retrieval store', value: 'Supabase Postgres with pgvector' },
    ],
  },
];

export const MULTIMODAL_CAPABILITIES = [
  {
    title: 'Speaker recognition across episodes',
    description:
      'Diarize multi-person panels with pyannote and enroll voiceprints so returning guests and hosts are labelled automatically on new uploads.',
  },
  {
    title: 'Visual and face-aware search',
    description:
      'Detect faces with InsightFace, link them to speaker names, and retrieve exact frames through CLIP embeddings and vision captions.',
  },
  {
    title: 'Audio events beyond dialogue',
    description:
      'PANNs acoustic tagging surfaces laughter, applause, and music cues directly on the timeline so editors find moments by energy as well as words.',
  },
  {
    title: 'Translation and clean subtitle export',
    description:
      'Translate non-English recordings into English with MarianMT and download properly timed SRT or WebVTT tracks with one click.',
  },
];

export const LLM_PROVIDERS = [
  { name: 'Grok', role: 'Default fast chat' },
  { name: 'Anthropic', role: 'Deep synthesis' },
  { name: 'OpenAI', role: 'General analysis' },
  { name: 'Groq', role: 'Low-latency inference' },
  { name: 'DeepSeek', role: 'Cost-efficient reasoning' },
  { name: 'Ollama', role: 'Local private models' },
];
