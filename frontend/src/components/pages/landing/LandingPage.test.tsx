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
  it('renders public hero and interactive studio workbench controls', () => {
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

    expect(screen.getAllByRole('link', { name: /sign in/i }).length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole('tab', { name: 'Ask video' }));
    expect(
      screen.getByText(/Flight Director confirms liftoff and tower clear/i)
    ).toBeTruthy();

    fireEvent.click(screen.getByRole('tab', { name: 'Export' }));
    fireEvent.click(screen.getByRole('tab', { name: 'WebVTT' }));
    expect(screen.getByText(/WEBVTT/)).toBeTruthy();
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

    // Default silent scene scenario shows agentic visual investigation
    expect(screen.getByText(/Agentic visual investigation/i)).toBeTruthy();
    expect(screen.getByText(/read_visuals · 02:30–02:48/i)).toBeTruthy();

    // Switching to "What is this video about?" illustrates hierarchical summaries without extra lookup
    fireEvent.click(screen.getByRole('tab', { name: 'What is this video about?' }));
    expect(screen.getByText(/Hierarchical summaries/i)).toBeTruthy();
    expect(
      screen.getByText(/Summary coverage complete — raw footage untouched/i)
    ).toBeTruthy();

    // Switching to "What happens at 02:30?" illustrates direct timestamp retrieval
    fireEvent.click(screen.getByRole('tab', { name: 'What happens at 02:30?' }));
    expect(screen.getByText(/Timestamp & visual retrieval/i)).toBeTruthy();

    // Clicking a stage button selects that stage and clicking a citation focuses its frame
    const connectStage = screen.getByRole('button', { name: /03\s*Connect\./i });
    fireEvent.click(connectStage);
    expect(connectStage.getAttribute('aria-pressed')).toBe('true');

    const citeButton = screen.getByRole('button', { name: '02:30' });
    fireEvent.click(citeButton);
    expect(citeButton.getAttribute('aria-pressed')).toBe('true');
  });
});
