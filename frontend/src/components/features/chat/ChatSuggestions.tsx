const quickQuestions = [
  "Summarize the key points",
  "What are the main topics discussed?",
  "Who are the speakers?",
  "What decisions were made?",
];

const workspaceQuestions = [
  "Which videos mention pricing, and what was said?",
  "Compare what different videos say about the same topic",
  "Where did anyone talk about deadlines or next steps?",
];

const SUGGESTION_ICONS = [
  "M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z",
  "M7 8h10M7 12h4m1 8l-4-4H5a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v8a2 2 0 01-2 2h-3l-4 4z",
  "M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0z",
  "M5 13l4 4L19 7",
];

interface ChatSuggestionsProps {
  sendMessage: (question: string) => void;
  workspace?: boolean;
}

export const ChatSuggestions: React.FC<ChatSuggestionsProps> = ({ sendMessage, workspace = false }) => (
  <div className="chat-empty">
    <div className="chat-empty-intro">
      <div className="chat-empty-title">
        <span className="chat-empty-spark" aria-hidden="true">
          <svg fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth={2}>
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              d="M12 2v4m6.364.636l-2.828 2.828M22 12h-4m-.636 6.364l-2.828-2.828M12 22v-4m-6.364-.636l2.828-2.828M2 12h4m.636-6.364l2.828 2.828"
            />
          </svg>
        </span>
        <h3>{workspace ? "Ask all your videos" : "Ask this transcript"}</h3>
      </div>
      <p>
        {workspace
          ? "Answers cite moments across your library — click a citation to open that video at that time."
          : "Answers cite exact moments in the video — click any timestamp to jump."}
      </p>
    </div>

    <div className="sug-list">
      <div className="sug-list-label">Try asking</div>
      {(workspace ? workspaceQuestions : quickQuestions).map((question, index) => (
        <button
          key={index}
          type="button"
          onClick={() => sendMessage(question)}
          className="sug"
        >
          <svg className="sug-icon" fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth={1.8} aria-hidden="true">
            <path strokeLinecap="round" strokeLinejoin="round" d={SUGGESTION_ICONS[index % SUGGESTION_ICONS.length]} />
          </svg>
          <span className="flex-1 min-w-0">{question}</span>
          <svg className="sug-arrow" fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth={2} aria-hidden="true">
            <path strokeLinecap="round" strokeLinejoin="round" d="M5 12h14m-6-6l6 6-6 6" />
          </svg>
        </button>
      ))}
    </div>
  </div>
);
