-- Production SQLite schema for Fútbol Libre automated football data pipeline.
-- Compatible with PostgreSQL/D1/Turso with minor type mapping if scaling beyond static export.

PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS competitions (
  id              TEXT PRIMARY KEY,          -- Internal canonical ID (e.g. "premier-league")
  provider        TEXT NOT NULL,             -- "api-football"
  provider_id     INTEGER NOT NULL,          -- Provider league ID (e.g. 39 for Premier League)
  name            TEXT NOT NULL,
  country         TEXT NOT NULL,
  season          INTEGER NOT NULL,
  enabled         INTEGER NOT NULL DEFAULT 1,
  official_url    TEXT NOT NULL,
  default_channel TEXT NOT NULL,
  updated_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fixtures (
  id              TEXT PRIMARY KEY,          -- Canonical ID (e.g. "pl-2026-mw17-cov-che" or "af-123456")
  provider        TEXT NOT NULL,
  provider_id     TEXT,                      -- Provider fixture ID (nullable for seeded manual snapshots)
  competition_id  TEXT NOT NULL REFERENCES competitions(id),
  competition     TEXT NOT NULL,
  round           TEXT,
  kickoff_utc     TEXT NOT NULL,             -- ISO 8601 UTC (YYYY-MM-DDTHH:MM:SSZ)
  home_team       TEXT NOT NULL,
  away_team       TEXT NOT NULL,
  status_code     TEXT NOT NULL DEFAULT 'NS',-- NS, TBD, 1H, HT, 2H, ET, BT, P, FT, AET, PEN, PST, CANC, ABD, SUSP, INT, AWD, WO
  status_label    TEXT NOT NULL DEFAULT 'Programado',
  elapsed_min     INTEGER,
  home_score      INTEGER,                   -- NULL until verified by provider/admin (never fabricated)
  away_score      INTEGER,
  home_et_score   INTEGER,
  away_et_score   INTEGER,
  home_pen_score  INTEGER,
  away_pen_score  INTEGER,
  venue           TEXT,
  channel_hint    TEXT,
  official_url    TEXT NOT NULL,
  watch_url       TEXT,
  embed_url       TEXT,
  allow_embed     INTEGER NOT NULL DEFAULT 0,
  source_name     TEXT NOT NULL,
  source_url      TEXT NOT NULL,
  is_overridden   INTEGER NOT NULL DEFAULT 0,
  notes           TEXT,
  first_seen_at   TEXT NOT NULL,
  last_synced_at  TEXT NOT NULL,
  UNIQUE(provider, provider_id)
);

CREATE INDEX IF NOT EXISTS idx_fixtures_kickoff ON fixtures(kickoff_utc);
CREATE INDEX IF NOT EXISTS idx_fixtures_status  ON fixtures(status_code);
CREATE INDEX IF NOT EXISTS idx_fixtures_comp    ON fixtures(competition_id);

CREATE TABLE IF NOT EXISTS fixture_changes (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  fixture_id  TEXT NOT NULL REFERENCES fixtures(id) ON DELETE CASCADE,
  field_name  TEXT NOT NULL,
  old_value   TEXT,
  new_value   TEXT,
  changed_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS admin_overrides (
  fixture_id   TEXT PRIMARY KEY,
  reason       TEXT NOT NULL,
  updated_by   TEXT NOT NULL,
  updated_at   TEXT NOT NULL,
  patch_json   TEXT NOT NULL                 -- JSON object of authoritative overrides
);

CREATE TABLE IF NOT EXISTS sync_runs (
  id                INTEGER PRIMARY KEY AUTOINCREMENT,
  provider          TEXT NOT NULL,
  started_at        TEXT NOT NULL,
  finished_at       TEXT NOT NULL,
  status            TEXT NOT NULL,           -- ok, skipped_no_key, partial, failed
  requests_used     INTEGER NOT NULL DEFAULT 0,
  fixtures_upserted INTEGER NOT NULL DEFAULT 0,
  fixtures_changed  INTEGER NOT NULL DEFAULT 0,
  error_message     TEXT
);
