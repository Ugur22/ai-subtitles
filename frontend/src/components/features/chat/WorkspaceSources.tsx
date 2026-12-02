import { LuFileText } from "react-icons/lu";
import { EvidenceDisclosure } from "./EvidenceDisclosure";
import type { Source } from "./types";

interface SourceGroup {
  key: string;
  label?: string;
  filename: string;
  sources: Source[];
}

export function groupSourcesByVideo(sources: Source[]): SourceGroup[] {
  const groups = new Map<string, SourceGroup>();
  for (const source of sources) {
    const key = source.video_hash ?? source.job_id ?? source.filename ?? "unknown";
    const group = groups.get(key) ?? { key, label: source.video_label, filename: source.filename ?? "Unknown video", sources: [] };
    group.sources.push(source);
    groups.set(key, group);
  }
  return [...groups.values()];
}

interface WorkspaceSourcesProps {
  sources: Source[];
  onCitation: (source: Source, seconds: number) => void;
}

export const WorkspaceSources: React.FC<WorkspaceSourcesProps> = ({ sources, onCitation }) => {
  const groups = groupSourcesByVideo(sources);
  return (
    <EvidenceDisclosure
      title="From your videos"
      count={sources.length}
      icon={<span className="inline-flex" style={{ color: "var(--text-tertiary)" }}><LuFileText size={16} strokeWidth={1.5} /></span>}
    >
      <div className="space-y-3">
        {groups.map((group) => (
          <div key={group.key} className="space-y-1.5">
            <div className="flex items-center gap-1.5 text-xs font-medium" style={{ color: "var(--text-secondary)" }}>
              {group.label && <span className="mono" style={{ color: "var(--text-tertiary)" }}>{group.label}</span>}
              <span className="truncate" title={group.filename}>{group.filename}</span>
            </div>
            {group.sources.map((source, idx) => (
              <button
                key={idx}
                type="button"
                onClick={() => onCitation(source, source.start)}
                className="block w-full text-left text-xs px-3 py-2 rounded-lg border transition-colors hover:border-[var(--border-default)] group"
                style={{ background: "var(--bg-overlay)", borderColor: "var(--border-subtle)", color: "var(--text-primary)" }}
                title={`Open ${group.filename} at ${source.start_time}`}
              >
                <div className="flex items-center justify-between mb-1">
                  <span className="tc group-hover:text-[var(--accent)]">
                    {source.start_time} – {source.end_time}
                  </span>
                  <span className="font-medium" style={{ color: "var(--text-secondary)" }}>{source.speaker}</span>
                </div>
                {source.text && (
                  <p className="line-clamp-2 leading-relaxed" style={{ color: "var(--text-secondary)" }}>{source.text}</p>
                )}
              </button>
            ))}
          </div>
        ))}
      </div>
    </EvidenceDisclosure>
  );
};
