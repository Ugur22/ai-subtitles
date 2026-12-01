import React from 'react';
import { SITE_CONFIG } from '../landing/demoData';
import { LegalLayout } from './LegalLayout';

export const PrivacyPage: React.FC = () => {
  return (
    <LegalLayout title="Privacy Policy" updatedLabel="Last updated: December 2026">
      <section className="space-y-3">
        <h2
          className="text-lg font-semibold"
          style={{ color: 'var(--text-primary)' }}
        >
          1. Who is responsible for your data
        </h2>
        <p>
          AI Subs is operated by Ugur Ertas, based in Rotterdam, the
          Netherlands. For privacy questions or data requests, email{' '}
          <a
            href={`mailto:${SITE_CONFIG.contactEmail}`}
            className="text-text-primary underline underline-offset-[3px] decoration-border-default hover:decoration-accent transition-colors"
          >
            {SITE_CONFIG.contactEmail}
          </a>
          .
        </p>
      </section>

      <section className="space-y-3">
        <h2
          className="text-lg font-semibold"
          style={{ color: 'var(--text-primary)' }}
        >
          2. What data we process
        </h2>
        <ul className="list-disc pl-5 space-y-2">
          <li>
            <strong style={{ color: 'var(--text-primary)' }}>Account data:</strong>{' '}
            Your email address and authentication credentials managed via
            Supabase Auth.
          </li>
          <li>
            <strong style={{ color: 'var(--text-primary)' }}>
              Uploaded media and derived outputs:
            </strong>{' '}
            Video and audio files you upload, along with generated transcripts,
            speaker labels, timestamps, extracted keyframes, visual captions,
            and audio event tags.
          </li>
          <li>
            <strong style={{ color: 'var(--text-primary)' }}>
              Optional voiceprints and face embeddings (biometric data):
            </strong>{' '}
            Only created when you actively use speaker voice enrollment or face
            tagging. These embeddings are scoped strictly to your account, never
            shared with other users, and can be deleted at any time.
          </li>
          <li>
            <strong style={{ color: 'var(--text-primary)' }}>
              Bring-your-own API keys:
            </strong>{' '}
            Your API key for Grok, Anthropic, OpenAI, Groq, or DeepSeek is
            stored encrypted at rest per user and only used to answer your chat
            requests.
          </li>
        </ul>
      </section>

      <section className="space-y-3">
        <h2
          className="text-lg font-semibold"
          style={{ color: 'var(--text-primary)' }}
        >
          3. Biometric features and your responsibilities (GDPR)
        </h2>
        <p>
          Voice recognition (speaker enrollment) and face tagging may constitute
          biometric data under Article 9 of the GDPR. We never enable voice
          enrollment automatically across accounts, and we never use your media
          or embeddings to train AI models. If you upload recordings of other
          people and enable face tagging or voice enrollment, you are
          responsible for having an appropriate legal basis or consent from
          those individuals.
        </p>
      </section>

      <section className="space-y-3">
        <h2
          className="text-lg font-semibold"
          style={{ color: 'var(--text-primary)' }}
        >
          4. Where data is stored and processed
        </h2>
        <p>
          Uploaded files and keyframes are stored in Google Cloud Storage and
          processed on Google Cloud Run (currently region{' '}
          <code className="text-sm">us-central1</code>). Transcripts, metadata,
          and embeddings are stored in Supabase Postgres. The web interface is
          served via Netlify. When you ask a question in chat, the relevant
          transcript snippets or frames are sent to the AI provider you
          configured (Grok, Anthropic, OpenAI, Groq, DeepSeek, or local Ollama).
        </p>
      </section>

      <section className="space-y-3">
        <h2
          className="text-lg font-semibold"
          style={{ color: 'var(--text-primary)' }}
        >
          5. Retention and deletion
        </h2>
        <p>
          Signed media playback links are refreshed for 30 days after a job
          completes. When you delete a project, its stored media, keyframes,
          transcript, and embeddings are queued for deletion. You can also
          delete enrolled voiceprints or your entire account at any time by
          contacting{' '}
          <a
            href={`mailto:${SITE_CONFIG.contactEmail}`}
            className="text-text-primary underline underline-offset-[3px] decoration-border-default hover:decoration-accent transition-colors"
          >
            {SITE_CONFIG.contactEmail}
          </a>
          .
        </p>
      </section>

      <section className="space-y-3">
        <h2
          className="text-lg font-semibold"
          style={{ color: 'var(--text-primary)' }}
        >
          6. Your rights
        </h2>
        <p>
          Under the GDPR, you have the right to access, correct, export, or
          erase your personal data, to restrict or object to processing, and to
          lodge a complaint with your supervisory authority (in the Netherlands,
          the Autoriteit Persoonsgegevens).
        </p>
      </section>
    </LegalLayout>
  );
};
