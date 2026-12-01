// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { LandingPage } from './LandingPage';

afterEach(cleanup);

vi.mock('../../../hooks/useAuth', () => ({
  useAuth: () => ({
    isAuthenticated: false,
    user: null,
    isLoading: false,
  }),
}));

vi.mock('../../../hooks/useTheme', () => ({
  useTheme: () => ({
    theme: 'dark',
    toggleTheme: vi.fn(),
  }),
}));

describe('LandingPage', () => {
  it('renders revised hero, unified Try it free CTAs, demo link, and English Apollo 11 workbench', () => {
    render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>
    );

    expect(
      screen.getByRole('heading', {
        level: 1,
        name: /video that remembers everything/i,
      })
    ).toBeTruthy();

    // Primary nav labels
    expect(screen.getAllByRole('link', { name: 'How it works' }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole('link', { name: 'Features' }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole('link', { name: 'FAQ' }).length).toBeGreaterThan(0);

    // Unified primary CTA in nav, hero, and closing section
    expect(screen.getAllByRole('link', { name: /try it free/i }).length).toBe(3);

    // Secondary demo links
    expect(
      screen.getAllByRole('link', { name: /explore the apollo 11 demo/i }).length
    ).toBe(2);

    // Reassurance line + audience strip
    expect(screen.getByText(/Free to try · No credit card/i)).toBeTruthy();
    expect(screen.getByText('Podcasters')).toBeTruthy();
    expect(screen.getByText('Researchers')).toBeTruthy();
    expect(screen.getByText('Journalists')).toBeTruthy();
    expect(screen.getByText('Archivists')).toBeTruthy();

    // English-only Apollo 11 transcript (no French original)
    expect(screen.queryByText(/À toutes les stations/i)).toBeNull();
    expect(screen.getByText(/T-minus 15 seconds, guidance is internal/i)).toBeTruthy();

    fireEvent.click(screen.getByRole('tab', { name: 'Ask video' }));
    expect(screen.getAllByText(/Illustrative walkthrough/i).length).toBeGreaterThanOrEqual(2);
    expect(
      screen.getByText(/Houston confirms the roll maneuver/i)
    ).toBeTruthy();

    fireEvent.click(screen.getByRole('tab', { name: 'Export' }));
    fireEvent.click(screen.getByRole('tab', { name: 'WebVTT' }));
    expect(screen.getByText(/WEBVTT/)).toBeTruthy();
  });

  it('renders benefit-led sections, FAQ accordion, and 4-column footer', () => {
    render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>
    );

    expect(
      screen.getByRole('heading', { level: 2, name: /upload once\. walk away\./i })
    ).toBeTruthy();
    expect(
      screen.getByText(/Under the hood: Cloud Run L4 GPUs, Supabase Realtime/i)
    ).toBeTruthy();
    expect(
      screen.getByRole('heading', {
        level: 2,
        name: /find any moment by what was said, shown or heard\./i,
      })
    ).toBeTruthy();
    expect(
      screen.getByRole('heading', {
        level: 2,
        name: /choose the ai that answers your questions\./i,
      })
    ).toBeTruthy();

    // FAQ accordion toggle
    const keyQuestion = screen.getByRole('button', {
      name: /do i need my own ai key\?/i,
    });
    expect(keyQuestion.getAttribute('aria-expanded')).toBe('false');
    fireEvent.click(keyQuestion);
    expect(keyQuestion.getAttribute('aria-expanded')).toBe('true');

    // Footer links and sign-off
    expect(screen.getByRole('link', { name: /privacy policy/i })).toBeTruthy();
    expect(screen.getByRole('link', { name: /^terms$/i })).toBeTruthy();
    expect(screen.getByText(/Built in Rotterdam by Ugur Ertas/i)).toBeTruthy();
  });

  it('renders the agentic multimodal retrieval showcase between capabilities and models', () => {
    render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>
    );

    const heading = screen.getByRole('heading', {
      level: 2,
      name: /it knows where to look\./i,
    });
    expect(heading).toBeTruthy();

    expect(screen.getByText(/Agentic visual investigation/i)).toBeTruthy();
    expect(screen.getByText(/read_visuals · 02:30–02:48/i)).toBeTruthy();

    fireEvent.click(screen.getByRole('tab', { name: 'What is this video about?' }));
    expect(screen.getByText(/Hierarchical summaries/i)).toBeTruthy();

    fireEvent.click(screen.getByRole('tab', { name: 'What happens at 02:30?' }));
    expect(screen.getByText(/Timestamp & visual retrieval/i)).toBeTruthy();

    const connectStage = screen.getByRole('button', { name: /03\s*Connect\./i });
    fireEvent.click(connectStage);
    expect(connectStage.getAttribute('aria-pressed')).toBe('true');

    const citeButton = screen.getByRole('button', { name: '02:30' });
    fireEvent.click(citeButton);
    expect(citeButton.getAttribute('aria-pressed')).toBe('true');
  });
});
