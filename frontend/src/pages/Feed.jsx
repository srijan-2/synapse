import { useEffect, useMemo, useState } from "react";
import Markdown from "react-markdown";
import { ask, getReels } from "../api";
import AuthCard from "../components/AuthCard";
import ErrorMessage from "../components/ErrorMessage";

function matchesQuery(reel, q) {
  if (!q) return true;
  if (reel.categories?.some((c) => c.name.toLowerCase().includes(q))) return true;
  const text = `${reel.raw_caption || ""} ${reel.summary || ""} ${reel.transcript_text || ""}`;
  return text.toLowerCase().includes(q);
}

function groupByCategory(reels) {
  const groups = new Map();
  for (const reel of reels) {
    const top = reel.categories?.find((c) => c.parent_id === null);
    const key = top ? top.name : reel.status === "failed" ? "Couldn't process" : "Processing";
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(reel);
  }
  return groups;
}

function Thumbnail({ reel }) {
  return (
    <a
      className="thumb"
      href={reel.url}
      target="_blank"
      rel="noreferrer"
      aria-label={reel.summary || reel.raw_caption || "Open reel"}
    >
      {reel.thumbnail_url ? (
        <img src={reel.thumbnail_url} alt="" loading="lazy" />
      ) : (
        <div className="thumb-placeholder" aria-hidden="true">
          ▶
        </div>
      )}
      {reel.status === "failed" && (
        <span className="thumb-badge" title="Couldn't process this reel" aria-hidden="true">
          !
        </span>
      )}
    </a>
  );
}

function ReelRow({ reel }) {
  const line = reel.summary || reel.raw_caption || (reel.status === "failed" ? "Couldn't process this reel" : "Processing…");
  return (
    <a className="reel-row" href={reel.url} target="_blank" rel="noreferrer">
      <span className="reel-row-thumb">
        {reel.thumbnail_url ? (
          <img src={reel.thumbnail_url} alt="" loading="lazy" />
        ) : (
          <span className="thumb-placeholder" aria-hidden="true">
            ▶
          </span>
        )}
        {reel.status === "failed" && (
          <span className="thumb-badge" title="Couldn't process this reel" aria-hidden="true">
            !
          </span>
        )}
      </span>
      <span className="reel-row-summary">{line}</span>
    </a>
  );
}

function MarkdownLink({ href, children }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  );
}

const PAGE_SIZE = 30;

export default function Feed({ token, initialQuery = "", onBack, onShowCategories, onShowSettings, onLogout }) {
  const [reels, setReels] = useState(null);
  const [total, setTotal] = useState(0);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState("");
  const [query, setQuery] = useState(initialQuery);

  const [askResult, setAskResult] = useState(null);
  const [askError, setAskError] = useState("");
  const [asking, setAsking] = useState(false);

  useEffect(() => {
    getReels(token, { limit: PAGE_SIZE, offset: 0 })
      .then((data) => {
        setReels(data.items);
        setTotal(data.total);
      })
      .catch((err) => setError(err.message));
  }, [token]);

  async function handleLoadMore() {
    setLoadingMore(true);
    try {
      const data = await getReels(token, { limit: PAGE_SIZE, offset: reels.length });
      setReels((prev) => [...prev, ...data.items]);
      setTotal(data.total);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingMore(false);
    }
  }

  function handleQueryChange(value) {
    setQuery(value);
    setAskResult(null);
    setAskError("");
  }

  async function handleAsk(e) {
    e.preventDefault();
    if (!query.trim()) return;
    setAsking(true);
    setAskError("");
    setAskResult(null);
    try {
      setAskResult(await ask(token, query));
    } catch (err) {
      setAskError(err.message);
    } finally {
      setAsking(false);
    }
  }

  const filteredGroups = useMemo(() => {
    if (!reels) return null;
    const q = query.trim().toLowerCase();
    const matched = reels.filter((reel) => matchesQuery(reel, q));
    return groupByCategory(matched);
  }, [reels, query]);

  return (
    <AuthCard title="Saved" wide>
      <div className="feed">
        <div className="feed-toolbar">
          <button type="button" className="button-secondary" onClick={onBack}>
            ← Back
          </button>
          <button type="button" className="button-secondary" onClick={onShowCategories}>
            Categories
          </button>
          <button type="button" className="button-secondary" onClick={onShowSettings}>
            Settings
          </button>
          <button type="button" className="button-secondary" onClick={onLogout}>
            Log Out
          </button>
        </div>
        <form className="ask-form" onSubmit={handleAsk}>
          <input
            type="search"
            className="search-input"
            placeholder="Search or ask about your reels…"
            value={query}
            onChange={(e) => handleQueryChange(e.target.value)}
            aria-label="Search or ask about your reels"
          />
          <button type="submit" className="button-secondary" disabled={asking}>
            {asking ? "Asking…" : "Ask"}
          </button>
        </form>
        {askError && <ErrorMessage>{askError}</ErrorMessage>}
        {askResult && (
          <div className="ask-answer" aria-live="polite">
            <p className="ask-label">Answer</p>
            <div className="ask-markdown">
              <Markdown components={{ a: MarkdownLink }}>{askResult.answer}</Markdown>
            </div>
            {askResult.matches?.length > 0 && (
              <>
                <p className="ask-label">Sources · {askResult.matches.length}</p>
                <div className="thumb-grid thumb-grid--compact">
                  {askResult.matches.map((reel) => (
                    <Thumbnail reel={reel} key={reel.id} />
                  ))}
                </div>
              </>
            )}
          </div>
        )}

        {error && <ErrorMessage>{error}</ErrorMessage>}
        {!error && reels === null && <p className="feed-status">Loading your reels…</p>}
        {reels?.length === 0 && (
          <p className="feed-status">
            No reels yet. Share one from Instagram to get started.
          </p>
        )}
        {filteredGroups && filteredGroups.size === 0 && query && (
          <p className="feed-status">No reels match "{query}".</p>
        )}
        {filteredGroups &&
          Array.from(filteredGroups.entries()).map(([category, items]) => (
            <section className="category-section" key={category}>
              <h2 className="category-title">{category}</h2>
              <div className="reel-list">
                {items.map((reel) => (
                  <ReelRow reel={reel} key={reel.id} />
                ))}
              </div>
            </section>
          ))}
        {reels && !query && reels.length < total && (
          <button
            type="button"
            className="button-secondary"
            onClick={handleLoadMore}
            disabled={loadingMore}
          >
            {loadingMore ? "Loading…" : `Load more (${total - reels.length} left)`}
          </button>
        )}
      </div>
    </AuthCard>
  );
}
