CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE settings (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    allow_llm_subcategories BOOLEAN NOT NULL DEFAULT false
);

CREATE TABLE categories (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    parent_id INTEGER REFERENCES categories(id) ON DELETE CASCADE,
    is_auto BOOLEAN NOT NULL DEFAULT false,
    UNIQUE (user_id, parent_id, name)
);

CREATE TABLE reels (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    url TEXT NOT NULL,
    raw_caption TEXT,
    hashtags TEXT,
    audio_title TEXT,
    author TEXT,
    tags TEXT,
    summary TEXT,
    transcript_text TEXT,
    transcript_path TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (user_id, url),
    search_vector tsvector GENERATED ALWAYS AS (
        to_tsvector('english',
            coalesce(raw_caption, '') || ' ' ||
            coalesce(hashtags, '') || ' ' ||
            coalesce(summary, '') || ' ' ||
            coalesce(tags, '') || ' ' ||
            coalesce(transcript_text, '')
        )
    ) STORED
);

CREATE INDEX reels_search_vector_idx ON reels USING GIN (search_vector);
CREATE INDEX reels_user_id_idx ON reels (user_id);
CREATE INDEX reels_status_idx ON reels (status);

CREATE TABLE reel_categories (
    reel_id INTEGER NOT NULL REFERENCES reels(id) ON DELETE CASCADE,
    category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    PRIMARY KEY (reel_id, category_id)
);
