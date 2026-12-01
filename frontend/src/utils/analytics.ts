export type DemoAnalyticsEvent =
  | 'demo_viewed'
  | 'demo_try_free_click'
  | 'demo_signup_modal_open';

export interface DemoAnalyticsProps {
  source?: string;
  trigger?: string;
}

interface AnalyticsWindow extends Window {
  plausible?: (event: string, options?: { props?: DemoAnalyticsProps }) => void;
  gtag?: (command: string, event: string, params?: DemoAnalyticsProps) => void;
}

const STORAGE_KEY = 'aisubs_demo_metrics';

export function trackDemoEvent(
  event: DemoAnalyticsEvent,
  props: DemoAnalyticsProps = {}
): void {
  if (typeof window === 'undefined') return;

  const win = window as AnalyticsWindow;
  if (typeof win.plausible === 'function') {
    win.plausible(event, { props });
  }
  if (typeof win.gtag === 'function') {
    win.gtag('event', event, props);
  }

  try {
    window.dispatchEvent(
      new CustomEvent('aisubs:analytics', { detail: { event, props } })
    );
  } catch {
    // Ignore CustomEvent failures in constrained environments
  }

  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    const parsed: Record<string, number> = raw ? JSON.parse(raw) : {};
    parsed[event] = (parsed[event] ?? 0) + 1;
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(parsed));
  } catch {
    // Ignore storage quota or private-mode errors
  }
}
