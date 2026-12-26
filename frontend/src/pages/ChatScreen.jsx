import { useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import { chat, getConversation, getConversations, getLibraryStatus } from "../api";
import ErrorMessage from "../components/ErrorMessage";

const SUGGESTIONS = [
  "What was that tool I saved for making diagrams?",
  "Give me the recipe from a reel I saved",
  "What have I saved about fitness, and what should I try first?",
  "Summarize what I've been saving lately",
];

function MarkdownLink({ href, children }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  );
}

function withCitationLinks(text, sources) {
  const index = new Map(sources.map((s, i) => [s.id, i]));
  return text.replace(/\[R(\d+)\]/g, (marker, id) => {
    const i = index.get(Number(id));
    return i === undefined ? "" : `[[${i + 1}]](${sources[i].url})`;
  });
}

function StatusLine({ status }) {
  if (!status) return null;
  const ready = status.done || 0;
  const queued = (status.pending || 0) + (status.processing || 0);
  const failed = status.failed || 0;
  if (ready + queued + failed === 0) {
    return (
      <p className="chat-status">
        No reels saved yet. Share a reel from Instagram to get started — you can still ask general questions now.
      </p>
    );
  }
  return (
    <p className="chat-status">
      {ready} reel{ready !== 1 ? "s" : ""} ready
      {queued > 0 && ` · ${queued} processing`}
      {failed > 0 && ` · ${failed} failed`}
    </p>
  );
}

function Message({ message }) {
  if (message.role === "user") {
    return <p className="chat-user">{message.content}</p>;
  }
  const sources = message.sources || [];
  return (
    <div className="ask-answer">
      <div className="ask-markdown">
        <Markdown components={{ a: MarkdownLink }}>{withCitationLinks(message.content, sources)}</Markdown>
      </div>
      {sources.length > 0 ? (
        <ol className="chat-sources">
          {sources.map((s) => (
            <li key={s.id}>
              <a href={s.url} target="_blank" rel="noreferrer">
                {s.summary || s.url}
              </a>
            </li>
          ))}
        </ol>
      ) : (
        <p className="ask-label">No saved reel cited</p>
      )}
    </div>
  );
}

export default function ChatScreen({ token, onShowLibrary, onShowSettings, onLogout }) {
  const [status, setStatus] = useState(null);
  const [conversations, setConversations] = useState([]);
  const [conversationId, setConversationId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const endRef = useRef(null);

  useEffect(() => {
    getLibraryStatus(token).then(setStatus).catch(() => {});
    getConversations(token).then(setConversations).catch(() => {});
  }, [token]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, sending]);

  function startNew() {
    setConversationId(null);
    setMessages([]);
    setError("");
    getConversations(token).then(setConversations).catch(() => {});
  }

  async function openConversation(id) {
    setError("");
    try {
      const convo = await getConversation(token, id);
      setConversationId(convo.id);
      setMessages(convo.messages);
    } catch (err) {
      setError(err.message);
    }
  }

  async function send(text) {
    const message = text.trim();
    if (!message || sending) return;
    setSending(true);
    setError("");
    setDraft("");
    setMessages((prev) => [...prev, { role: "user", content: message }]);
    try {
      const res = await chat(token, message, conversationId);
      setConversationId(res.conversation_id);
      setMessages((prev) => [...prev, { role: "assistant", content: res.answer, sources: res.sources }]);
    } catch (err) {
      setError(err.message);
      setDraft(message);
      setMessages((prev) => prev.slice(0, -1));
    } finally {
      setSending(false);
    }
  }

  const empty = messages.length === 0;

  return (
    <div className="chat-view">
      <header className="chat-header">
        <span className="chat-header-brand">SYNAPSE</span>
        <nav className="chat-header-nav">
          {!empty && <button type="button" onClick={startNew}>New</button>}
          <button type="button" onClick={onShowLibrary}>Library</button>
          <button type="button" onClick={onShowSettings}>Settings</button>
        </nav>
      </header>

      <div className="chat-body">
        {empty ? (
          <div className="chat-welcome">
            <div>
              <h1>Ask Synapse</h1>
              <StatusLine status={status} />
            </div>
            <div className="chat-suggestions">
              {SUGGESTIONS.map((s) => (
                <button type="button" className="chat-suggestion" key={s} onClick={() => send(s)}>
                  {s}
                </button>
              ))}
            </div>
            {conversations.length > 0 && (
              <section className="category-section">
                <h2 className="category-title">Recent</h2>
                <div className="reel-list">
                  {conversations.map((c) => (
                    <button type="button" className="chat-history-item" key={c.id} onClick={() => openConversation(c.id)}>
                      {c.title}
                    </button>
                  ))}
                </div>
              </section>
            )}
          </div>
        ) : (
          <div className="chat-log" aria-live="polite">
            {messages.map((m, i) => (
              <Message message={m} key={m.id ?? i} />
            ))}
            {sending && <p className="feed-status">Looking through your reels…</p>}
            <div ref={endRef} />
          </div>
        )}
      </div>

      {error && (
        <div style={{ padding: "0 var(--space-md)" }}>
          <ErrorMessage>{error}</ErrorMessage>
        </div>
      )}

      <footer className="chat-footer">
        <form
          className="ask-form"
          onSubmit={(e) => {
            e.preventDefault();
            send(draft);
          }}
        >
          <input
            type="text"
            className="search-input"
            placeholder={empty ? "Ask anything about what you've saved…" : "Ask a follow-up…"}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            maxLength={1000}
            aria-label="Message Synapse"
          />
          <button type="submit" className="button-primary" disabled={sending || !draft.trim()}>
            {sending ? "…" : "Send"}
          </button>
        </form>
      </footer>
    </div>
  );
}
