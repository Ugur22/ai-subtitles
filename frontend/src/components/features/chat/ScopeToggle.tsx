import type { ChatScope } from "./hooks/useChatConversation";

const OPTIONS: Array<{ value: ChatScope; label: string }> = [
  { value: "video", label: "This video" },
  { value: "workspace", label: "All videos" },
];

export const ScopeToggle: React.FC<{ scope: ChatScope; onChange: (scope: ChatScope) => void }> = ({ scope, onChange }) => (
  <div
    role="group"
    aria-label="Chat scope"
    className="mx-4 mt-3 inline-flex self-start rounded-lg border p-0.5 text-xs font-medium"
    style={{ borderColor: "var(--border-subtle)", background: "var(--bg-subtle)" }}
  >
    {OPTIONS.map(({ value, label }) => (
      <button
        key={value}
        type="button"
        aria-pressed={scope === value}
        onClick={() => onChange(value)}
        className="rounded-md px-3 py-1 transition-colors"
        style={scope === value
          ? { background: "var(--bg-surface)", color: "var(--text-primary)" }
          : { color: "var(--text-tertiary)" }}
      >
        {label}
      </button>
    ))}
  </div>
);
