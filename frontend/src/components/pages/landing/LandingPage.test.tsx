// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { LandingPage } from './LandingPage';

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
        name: /every word, voice, and frame, searchable/i,
      })
    ).toBeTruthy();

    expect(screen.getAllByRole('link', { name: /sign in/i }).length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole('tab', { name: 'Ask video' }));
    expect(
      screen.getByText(/Elena Rossi confirms the episode goes live on Thursday/i)
    ).toBeTruthy();

    fireEvent.click(screen.getByRole('tab', { name: 'Export' }));
    fireEvent.click(screen.getByRole('tab', { name: 'WebVTT' }));
    expect(screen.getByText(/WEBVTT/)).toBeTruthy();
  });
});
