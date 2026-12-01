// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { DemoWorkspacePage } from './DemoWorkspacePage';

afterEach(() => {
  cleanup();
  window.localStorage.clear();
});

describe('DemoWorkspacePage', () => {
  it('renders static Apollo 11 workspace, filters transcript, and opens signup modal for account actions', () => {
    const events: { event: string; props: Record<string, unknown> }[] = [];
    const onAnalytics = vi.fn((e: Event) => {
      const detail = (e as CustomEvent).detail;
      events.push(detail);
    });
    window.addEventListener('aisubs:analytics', onAnalytics);

    render(
      <MemoryRouter>
        <DemoWorkspacePage />
      </MemoryRouter>
    );

    expect(
      screen.getByRole('heading', { level: 1, name: /apollo 11 launch/i })
    ).toBeTruthy();
    expect(screen.getByText(/Interactive demo · No account required/i)).toBeTruthy();

    // Search transcript
    const searchInput = screen.getByLabelText(/search demo transcript/i);
    fireEvent.change(searchInput, { target: { value: 'Houston' } });
    const transcriptPanel = screen.getByRole('tabpanel');
    expect(within(transcriptPanel).getByText(/Houston now controlling/i)).toBeTruthy();
    expect(within(transcriptPanel).queryByText(/T-minus 15 seconds/i)).toBeNull();

    // Clear search and test Enroll voice signup modal
    fireEvent.change(searchInput, { target: { value: '' } });
    fireEvent.click(screen.getByRole('button', { name: /enroll voice/i }));
    expect(screen.getByRole('dialog')).toBeTruthy();
    expect(screen.getByText(/Remember speakers across uploads/i)).toBeTruthy();

    // Click Try it free inside modal and verify analytics event fires
    const modalTryFree = screen.getAllByRole('link', { name: /try it free/i });
    fireEvent.click(modalTryFree[modalTryFree.length - 1]);
    expect(
      events.some(
        (ev) =>
          ev.event === 'demo_try_free_click' &&
          ev.props.source === 'demo_modal' &&
          ev.props.trigger === 'enroll'
      )
    ).toBe(true);

    window.removeEventListener('aisubs:analytics', onAnalytics);
  });

  it('shows cached answers in Ask video and opens signup modal on free-form question', () => {
    render(
      <MemoryRouter>
        <DemoWorkspacePage />
      </MemoryRouter>
    );

    fireEvent.click(screen.getByRole('tab', { name: 'Ask video' }));
    expect(screen.getByText(/Cached answers for instant preview/i)).toBeTruthy();
    expect(screen.getByText(/Houston confirms the roll maneuver/i)).toBeTruthy();

    const input = screen.getByLabelText(/ask your own question/i);
    fireEvent.change(input, { target: { value: 'Who speaks first?' } });
    fireEvent.click(screen.getByRole('button', { name: /ask question/i }));
    expect(screen.getByRole('dialog')).toBeTruthy();
    expect(
      screen.getByText(/Ask free-form questions about any video/i)
    ).toBeTruthy();
  });
});
