-- Tenant isolation for categories, plus the top-level uniqueness gap:
-- UNIQUE(user_id, parent_id, name) never caught duplicate top-level rows because
-- Postgres treats every NULL parent_id as distinct in a unique constraint.

-- 1. Dedupe existing duplicate top-level categories (same user_id, name, parent_id IS NULL),
--    keeping the lowest id and moving any reel/sub-category references onto it first.
WITH dupes AS (
    SELECT id, user_id, name,
           first_value(id) OVER (PARTITION BY user_id, name ORDER BY id) AS keep_id
    FROM categories
    WHERE parent_id IS NULL
),
to_merge AS (
    SELECT id, keep_id FROM dupes WHERE id <> keep_id
)
UPDATE categories c SET parent_id = m.keep_id
FROM to_merge m
WHERE c.parent_id = m.id;

WITH dupes AS (
    SELECT id, user_id, name,
           first_value(id) OVER (PARTITION BY user_id, name ORDER BY id) AS keep_id
    FROM categories
    WHERE parent_id IS NULL
),
to_merge AS (
    SELECT id, keep_id FROM dupes WHERE id <> keep_id
)
UPDATE reel_categories rc SET category_id = m.keep_id
FROM to_merge m
WHERE rc.category_id = m.id
  AND NOT EXISTS (
      SELECT 1 FROM reel_categories rc2 WHERE rc2.reel_id = rc.reel_id AND rc2.category_id = m.keep_id
  );

WITH dupes AS (
    SELECT id, user_id, name,
           first_value(id) OVER (PARTITION BY user_id, name ORDER BY id) AS keep_id
    FROM categories
    WHERE parent_id IS NULL
)
DELETE FROM categories WHERE id IN (SELECT id FROM dupes WHERE id <> keep_id);

-- 2. Enforce it going forward with a partial unique index (NULLs collapse here, unlike a plain UNIQUE).
CREATE UNIQUE INDEX categories_user_name_top_unique ON categories (user_id, name) WHERE parent_id IS NULL;

-- 3. A category's parent must belong to the same user.
CREATE OR REPLACE FUNCTION categories_parent_same_user() RETURNS trigger AS $$
BEGIN
    IF NEW.parent_id IS NOT NULL THEN
        IF NOT EXISTS (SELECT 1 FROM categories WHERE id = NEW.parent_id AND user_id = NEW.user_id) THEN
            RAISE EXCEPTION 'category parent must belong to the same user';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER categories_parent_same_user_trg
    BEFORE INSERT OR UPDATE ON categories
    FOR EACH ROW EXECUTE FUNCTION categories_parent_same_user();

-- 4. A reel's assigned category must belong to the reel's own user.
CREATE OR REPLACE FUNCTION reel_categories_same_user() RETURNS trigger AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM reels r JOIN categories c ON c.id = NEW.category_id
        WHERE r.id = NEW.reel_id AND r.user_id = c.user_id
    ) THEN
        RAISE EXCEPTION 'category does not belong to the reel''s user';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER reel_categories_same_user_trg
    BEFORE INSERT OR UPDATE ON reel_categories
    FOR EACH ROW EXECUTE FUNCTION reel_categories_same_user();
