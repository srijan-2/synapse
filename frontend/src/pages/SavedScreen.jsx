import { useEffect, useState } from "react";
import { getReels } from "../api";
import AuthCard from "../components/AuthCard";
import ErrorMessage from "../components/ErrorMessage";

function BookmarkIcon() {
  return (
    <svg className="saved-card-icon" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M6 3.5h12a1 1 0 0 1 1 1V21l-7-4.2L5 21V4.5a1 1 0 0 1 1-1Z"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export default function SavedScreen({ token, onAsk, onOpenSaved, onShowCategories, onShowSettings, onLogout }) {
  const [reels, setReels] = useState(null);
  const [total, setTotal] = useState(0);
  const [error, setError] = useState("");

  useEffect(() => {
    getReels(token, { limit: 6, offset: 0 })
      .then((data) => {
        setReels(data.items);
        setTotal(data.total);
      })
      .catch((err) => setError(err.message));
  }, [token]);

  const preview = reels || [];

  return (
    <AuthCard title="Your Instagram">
      <div className="feed">
        <div className="feed-toolbar">
          <button type="button" className="button-secondary" onClick={onAsk}>
            Ask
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

        {error && <ErrorMessage>{error}</ErrorMessage>}

        <button
          type="button"
          className="saved-card"
          onClick={onOpenSaved}
          disabled={!reels}
          aria-label={`Open saved reels, ${total} items`}
        >
          <span className="saved-card-header">
            <BookmarkIcon />
            <span className="saved-card-text">
              <span className="saved-card-title">Saved</span>
              <span className="saved-card-count">
                {reels === null ? "Loading…" : `${total} reel${total === 1 ? "" : "s"}`}
              </span>
            </span>
          </span>
          <span className="saved-card-grid" aria-hidden="true">
            {Array.from({ length: 6 }).map((_, i) => {
              const reel = preview[i];
              return (
                <span className="saved-card-tile" key={reel?.id ?? i}>
                  {reel?.thumbnail_url ? (
                    <img src={reel.thumbnail_url} alt="" loading="lazy" />
                  ) : (
                    <span className="thumb-placeholder">{reel ? "▶" : ""}</span>
                  )}
                </span>
              );
            })}
          </span>
        </button>
      </div>
    </AuthCard>
  );
}
