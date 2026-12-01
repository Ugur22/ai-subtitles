import React from 'react';
import { SITE_CONFIG } from '../landing/demoData';
import { LegalLayout } from './LegalLayout';

export const TermsPage: React.FC = () => {
  return (
    <LegalLayout title="Terms of Service" updatedLabel="Last updated: December 2026">
      <section className="space-y-3">
        <h2
          className="text-lg font-semibold"
          style={{ color: 'var(--text-primary)' }}
        >
          1. Beta service
        </h2>
        <p>
          AI Subs is currently offered as a beta service by Ugur Ertas
          (Rotterdam, the Netherlands). Features, usage limits, and pricing may
          change as the service evolves. We aim for reliable operation but
          provide the hosted beta on an &ldquo;as is&rdquo; basis without uptime
          guarantees.
        </p>
      </section>

      <section className="space-y-3">
        <h2
          className="text-lg font-semibold"
          style={{ color: 'var(--text-primary)' }}
        >
          2. Your content and rights
        </h2>
        <p>
          You retain full ownership of the video, audio, transcripts, and
          subtitles you upload or generate. You grant AI Subs only the limited
          right to store and process your files to provide transcription,
          indexing, search, and chat features to you. We never use your content
          to train models.
        </p>
      </section>

      <section className="space-y-3">
        <h2
          className="text-lg font-semibold"
          style={{ color: 'var(--text-primary)' }}
        >
          3. Acceptable use
        </h2>
        <p>
          You are responsible for ensuring you have the legal right to upload
          and process your recordings, including any consent required for
          identifying speakers or faces. Do not upload unlawful content, attempt
          to bypass usage limits, or interfere with the service or other users.
        </p>
      </section>

      <section className="space-y-3">
        <h2
          className="text-lg font-semibold"
          style={{ color: 'var(--text-primary)' }}
        >
          4. Third-party AI providers and self-hosting
        </h2>
        <p>
          When you supply your own API key (Grok, Anthropic, OpenAI, Groq,
          DeepSeek) or connect Ollama, your usage of those providers is governed by their
          respective terms. AI Subs is also{' '}
          <a
            href={SITE_CONFIG.githubRepoUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="text-text-primary underline underline-offset-[3px] decoration-border-default hover:decoration-accent transition-colors"
          >
            open source on GitHub
          </a>{' '}
          if you prefer to self-host on your own infrastructure.
        </p>
      </section>

      <section className="space-y-3">
        <h2
          className="text-lg font-semibold"
          style={{ color: 'var(--text-primary)' }}
        >
          5. Contact and governing law
        </h2>
        <p>
          These terms are governed by the laws of the Netherlands. Questions?
          Reach out at{' '}
          <a
            href={`mailto:${SITE_CONFIG.contactEmail}`}
            className="text-text-primary underline underline-offset-[3px] decoration-border-default hover:decoration-accent transition-colors"
          >
            {SITE_CONFIG.contactEmail}
          </a>
          .
        </p>
      </section>
    </LegalLayout>
  );
};
