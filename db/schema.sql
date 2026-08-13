-- diettracker schema — 3 tables total

CREATE TABLE IF NOT EXISTS users (
    id              SERIAL PRIMARY KEY,
    telegram_id     BIGINT UNIQUE NOT NULL,
    name            TEXT,
    age             INTEGER,
    weight          FLOAT,
    height          FLOAT,
    awaiting_state  TEXT,
    awaiting_name   BOOLEAN NOT NULL DEFAULT TRUE,
    is_active       BOOLEAN NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- migration for pre-existing installs: add the column if it's missing,
-- and don't re-prompt users who already have a name on file
ALTER TABLE users ADD COLUMN IF NOT EXISTS awaiting_name BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE users ADD COLUMN IF NOT EXISTS age INTEGER;
ALTER TABLE users ADD COLUMN IF NOT EXISTS weight FLOAT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS height FLOAT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS awaiting_state TEXT;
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
    ('ai_model', 'gemini-1.5-flash'),
    ('ai_api_key', ''),
    ('ai_prompt_template',
     'You are a nutrition and fitness coach.
Give a short (under 120 words) friendly summary of what the user ate/did, flag anything notably unhealthy, and one actionable tip for tomorrow.'),
    ('prompt_hour_ist', '21'),
    ('prompt_minute_ist', '0'),
    ('reminder_hour_ist', '22'),
    ('reminder_minute_ist', '0'),
    ('msg_daily_prompt', 'Evening! What did you eat today, any exercise, and other activities? Reply with one message covering all of it.'),
    ('msg_reminder', 'Reminder: haven''t heard from you today — what did you eat / any exercise or activities?'),
    ('msg_welcome', 'Welcome back, {name}! Every evening I''ll ask what you ate, any exercise, and other activities — just reply in one message and I''ll log + summarize it for you.\n\nUse /today anytime to see today''s summary.'),
    ('msg_first_welcome', 'Welcome! Please reply with your Name, Age (years), Weight (kg), and Height (feet) separated by spaces. Example: John 25 70 5.8'),
    ('msg_inactive', 'Your account is pending activation by an admin.'),
    ('msg_already_logged', 'You''ve already submitted your log for today.'),
    ('msg_help', 'Available commands:
/start - Register with the bot
/today - Get today''s summary
/date YYYY-MM-DD - Get summary for a specific date
/help - Show this message')
ON CONFLICT (key) DO NOTHING;
