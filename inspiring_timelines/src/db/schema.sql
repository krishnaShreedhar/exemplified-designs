-- Inspiring Timelines — SQLite Schema
-- Each table uses INTEGER PRIMARY KEY (rowid alias) for fast joins.
-- All dates stored as ISO-8601 TEXT (YYYY-MM-DD) for portability.

PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

-- ── Persons ───────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS persons (
    id         INTEGER PRIMARY KEY,
    name       TEXT    NOT NULL UNIQUE,
    color      TEXT    NOT NULL DEFAULT '#4A90D9',  -- hex for visualization
    created_at TEXT    NOT NULL DEFAULT (date('now'))
);

-- ── Timelines ─────────────────────────────────────────────────────────────────
-- type: 'individual' | 'combined'
CREATE TABLE IF NOT EXISTS timelines (
    id           INTEGER PRIMARY KEY,
    name         TEXT    NOT NULL UNIQUE,
    type         TEXT    NOT NULL DEFAULT 'individual',
    description  TEXT,
    file_path    TEXT,
    created_at   TEXT    NOT NULL DEFAULT (date('now')),
    updated_at   TEXT    NOT NULL DEFAULT (date('now'))
);

-- ── Timeline ↔ Person (many-to-many) ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS timeline_persons (
    timeline_id INTEGER NOT NULL REFERENCES timelines(id) ON DELETE CASCADE,
    person_id   INTEGER NOT NULL REFERENCES persons(id)   ON DELETE CASCADE,
    PRIMARY KEY (timeline_id, person_id)
);

-- ── Combined timeline sources ─────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS combined_sources (
    combined_id INTEGER NOT NULL REFERENCES timelines(id) ON DELETE CASCADE,
    source_id   INTEGER NOT NULL REFERENCES timelines(id) ON DELETE CASCADE,
    PRIMARY KEY (combined_id, source_id)
);

-- ── Goals ─────────────────────────────────────────────────────────────────────
-- goal_type: 'linear' | 'financial' | 'habit' | 'countdown'
-- recurrence: 'daily' | 'weekly' | 'monthly' | 'yearly'
-- formula_params: JSON blob for type-specific parameters (e.g. annual_rate)
CREATE TABLE IF NOT EXISTS goals (
    id             INTEGER PRIMARY KEY,
    timeline_id    INTEGER NOT NULL REFERENCES timelines(id) ON DELETE CASCADE,
    name           TEXT    NOT NULL,
    category       TEXT    NOT NULL DEFAULT 'general',
    goal_type      TEXT    NOT NULL DEFAULT 'linear',
    start_date     TEXT    NOT NULL,
    end_date       TEXT    NOT NULL,
    target_value   REAL    NOT NULL,
    current_value  REAL    NOT NULL DEFAULT 0,
    unit           TEXT    NOT NULL DEFAULT 'units',
    recurrence     TEXT    NOT NULL DEFAULT 'daily',
    formula_params TEXT    NOT NULL DEFAULT '{}',  -- JSON
    notes          TEXT,
    created_at     TEXT    NOT NULL DEFAULT (date('now')),
    updated_at     TEXT    NOT NULL DEFAULT (date('now')),
    UNIQUE (timeline_id, name)
);

-- ── Goal progress history ─────────────────────────────────────────────────────
-- Append-only log. current_value on goals is just a cache of the latest entry.
CREATE TABLE IF NOT EXISTS goal_progress (
    id            INTEGER PRIMARY KEY,
    goal_id       INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
    recorded_date TEXT    NOT NULL DEFAULT (date('now')),
    value         REAL    NOT NULL,
    delta         REAL,           -- change from previous entry
    notes         TEXT,
    created_at    TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_goal_progress_goal_date
    ON goal_progress (goal_id, recorded_date);

-- ── Events ────────────────────────────────────────────────────────────────────
-- event_type: 'one_time' | 'duration' | 'recurring'
-- recurrence_rule: iCal-style string or simple 'weekly|monthly' for recurring
CREATE TABLE IF NOT EXISTS events (
    id               INTEGER PRIMARY KEY,
    timeline_id      INTEGER NOT NULL REFERENCES timelines(id) ON DELETE CASCADE,
    name             TEXT    NOT NULL,
    category         TEXT    NOT NULL DEFAULT 'general',
    event_type       TEXT    NOT NULL DEFAULT 'one_time',
    start_date       TEXT    NOT NULL,
    end_date         TEXT,           -- NULL for point events
    duration_hours   REAL,
    recurrence_rule  TEXT,           -- NULL for non-recurring
    linked_goal_id   INTEGER REFERENCES goals(id) ON DELETE SET NULL,
    notes            TEXT,
    created_at       TEXT    NOT NULL DEFAULT (date('now'))
);

-- ── Event ↔ Person (many-to-many) ────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS event_persons (
    event_id  INTEGER NOT NULL REFERENCES events(id)   ON DELETE CASCADE,
    person_id INTEGER NOT NULL REFERENCES persons(id)  ON DELETE CASCADE,
    PRIMARY KEY (event_id, person_id)
);

-- ── Milestones ────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS milestones (
    id           INTEGER PRIMARY KEY,
    timeline_id  INTEGER NOT NULL REFERENCES timelines(id) ON DELETE CASCADE,
    goal_id      INTEGER          REFERENCES goals(id)     ON DELETE SET NULL,
    name         TEXT    NOT NULL,
    target_date  TEXT    NOT NULL,
    achieved     INTEGER NOT NULL DEFAULT 0,  -- boolean 0/1
    achieved_at  TEXT,
    notes        TEXT,
    created_at   TEXT    NOT NULL DEFAULT (date('now'))
);

-- ── Calculated short-term targets cache ──────────────────────────────────────
-- Recomputed on demand; cleared when goal params change.
CREATE TABLE IF NOT EXISTS short_term_targets (
    id           INTEGER PRIMARY KEY,
    goal_id      INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
    period_type  TEXT    NOT NULL,   -- 'daily' | 'weekly' | 'monthly'
    period_label TEXT    NOT NULL,   -- e.g. '2025-W12', '2025-03'
    target_value REAL    NOT NULL,
    actual_value REAL,
    computed_at  TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_stt_goal_period
    ON short_term_targets (goal_id, period_type, period_label);
