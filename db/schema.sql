-- diettracker schema — 3 tables total

CREATE TABLE IF NOT EXISTS users (
    id              SERIAL PRIMARY KEY,
    telegram_id     BIGINT UNIQUE NOT NULL,
    name            TEXT,
    awaiting_name   BOOLEAN NOT NULL DEFAULT TRUE,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- migration for pre-existing installs: add the column if it's missing,
-- and don't re-prompt users who already have a name on file
ALTER TABLE users ADD COLUMN IF NOT EXISTS awaiting_name BOOLEAN NOT NULL DEFAULT TRUE;
UPDATE users SET awaiting_name = FALSE WHERE name IS NOT NULL;

CREATE TABLE IF NOT EXISTS entries (
    id                SERIAL PRIMARY KEY,
    user_id           INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    entry_date        DATE NOT NULL,
    status            TEXT NOT NULL DEFAULT 'pending',
        -- pending -> reminded -> responded -> processed  (or 'skipped')
    prompt_sent_at    TIMESTAMPTZ,
    reminder_sent_at  TIMESTAMPTZ,
    user_message      TEXT,
    ai_response       TEXT,
    responded_at      TIMESTAMPTZ,
    processed_at      TIMESTAMPTZ,
    UNIQUE (user_id, entry_date)
);
CREATE INDEX IF NOT EXISTS idx_entries_date_status ON entries (entry_date, status);

CREATE TABLE IF NOT EXISTS settings (
    key         TEXT PRIMARY KEY,
    value       TEXT,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- seed defaults (admin can edit these from the website)
INSERT INTO settings (key, value) VALUES
    ('ai_model', 'gpt-4o-mini'),
    ('ai_api_base', 'https://api.openai.com/v1/chat/completions'),
    ('ai_api_key', ''),
    ('ai_prompt_template',
     'You are a nutrition and fitness coach. A user logged the following for today:\n\n{message}\n\nGive a short (under 120 words) friendly summary of what they ate/did, flag anything notably unhealthy, and one actionable tip for tomorrow.'),
    ('prompt_hour_ist', '21'),
    ('prompt_minute_ist', '0'),
    ('reminder_hour_ist', '22'),
    ('reminder_minute_ist', '0')
ON CONFLICT (key) DO NOTHING;
