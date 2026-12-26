-- Durable job processing: bound claims, recover stale "processing" rows, bound retries.
ALTER TABLE reels ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0;
ALTER TABLE reels ADD COLUMN claimed_at TIMESTAMPTZ;
