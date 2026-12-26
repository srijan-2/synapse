import { useEffect, useMemo, useState } from "react";
import { getCategories, getReels } from "../api";
import AuthCard from "../components/AuthCard";
import ErrorMessage from "../components/ErrorMessage";

function buildCoverStats(categories, reels) {
  const stats = new Map(categories.map((c) => [c.id, { count: 0, thumbnail_url: null }]));
  for (const reel of reels) {
    for (const cat of reel.categories || []) {
      const entry = stats.get(cat.id);
      if (!entry) continue;
      entry.count += 1;
      if (!entry.thumbnail_url && reel.thumbnail_url) entry.thumbnail_url = reel.thumbnail_url;
    }
  }
  return stats;
}

function CategoryCard({ category, stats, onOpen }) {
  const info = stats.get(category.id) || { count: 0, thumbnail_url: null };
  return (
    <button type="button" className="category-card" onClick={() => onOpen(category.name)}>
      <span className="thumb category-card-thumb">
        {info.thumbnail_url ? (
          <img src={info.thumbnail_url} alt="" loading="lazy" />
        ) : (
          <span className="thumb-placeholder" aria-hidden="true">
            ▶
          </span>
        )}
      </span>
      <span className="category-card-name">{category.name}</span>
      <span className="category-card-count">{info.count} reel{info.count === 1 ? "" : "s"}</span>
    </button>
  );
}

export default function CategoriesScreen({ token, onOpenCategory, onShowFeed, onLogout }) {
  const [categories, setCategories] = useState(null);
  const [reels, setReels] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    // Covers only the most recent 100 reels for cover art/counts — a lean bound
    // instead of fetching every reel; large libraries will show a partial count here.
    Promise.all([getCategories(token), getReels(token, { limit: 100, offset: 0 })])
      .then(([cats, reelData]) => {
        setCategories(cats);
        setReels(reelData.items);
      })
      .catch((err) => setError(err.message));
  }, [token]);

  const stats = useMemo(
    () => (categories && reels ? buildCoverStats(categories, reels) : null),
    [categories, reels],
  );

  const topLevel = categories?.filter((c) => c.parent_id === null) || [];
  const subByParent = useMemo(() => {
    const map = new Map();
    for (const c of categories || []) {
      if (c.parent_id === null) continue;
      if (!map.has(c.parent_id)) map.set(c.parent_id, []);
      map.get(c.parent_id).push(c);
    }
    return map;
  }, [categories]);

  return (
    <AuthCard title="Categories" wide>
      <div className="feed">
        <div className="feed-toolbar">
          <button type="button" className="button-secondary" onClick={onShowFeed}>
            Reels
          </button>
          <button type="button" className="button-secondary" onClick={onLogout}>
            Log Out
          </button>
        </div>
        {error && <ErrorMessage>{error}</ErrorMessage>}
        {!error && categories === null && <p className="feed-status">Loading categories…</p>}
        {stats &&
          topLevel.map((category) => (
            <section className="category-section" key={category.id}>
              <div className="category-grid">
                <CategoryCard category={category} stats={stats} onOpen={onOpenCategory} />
                {(subByParent.get(category.id) || []).map((sub) => (
                  <CategoryCard key={sub.id} category={sub} stats={stats} onOpen={onOpenCategory} />
                ))}
              </div>
            </section>
          ))}
      </div>
    </AuthCard>
  );
}
