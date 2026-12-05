CREATE TABLE IF NOT EXISTS postings (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source TEXT NOT NULL,
  url TEXT NOT NULL UNIQUE,
  title TEXT,
  university TEXT,
  country TEXT,
  term TEXT,                -- e.g. 'Fall 2027'; NULL = unknown, needs review
  deadline TEXT,            -- ISO date; NULL = unknown
  gre_required INTEGER,     -- 1/0; NULL = unknown
  min_gpa REAL,             -- NULL = unknown
  funding TEXT,
  description TEXT,
  first_seen TEXT NOT NULL,
  hard_passed INTEGER,      -- NULL = not evaluated yet
  hard_reasons TEXT,        -- JSON list of failure reasons
  hard_flags TEXT,          -- JSON list of fields that could not be verified
  llm_score REAL,
  llm_notes TEXT,
  evidence TEXT,            -- JSON {field: verbatim quote from the page}
  rejected_fields TEXT,     -- JSON list of fields the model claimed but whose quote was not on the page
  profile TEXT              -- which profile this was evaluated for
);
CREATE TABLE IF NOT EXISTS faculty (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  university TEXT,
  department TEXT,
  email TEXT,
  homepage TEXT,
  papers_json TEXT,         -- JSON list of {title, year, url} from OpenAlex/Semantic Scholar
  source_url TEXT,
  UNIQUE(name, university)
);
CREATE TABLE IF NOT EXISTS contacts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  faculty_id INTEGER NOT NULL REFERENCES faculty(id),
  profile TEXT NOT NULL,
  draft_path TEXT,
  status TEXT NOT NULL DEFAULT 'draft',   -- draft | approved | sent | rejected
  verification TEXT,                       -- JSON result of verify_draft
  created TEXT NOT NULL,
  sent_at TEXT,
  UNIQUE(faculty_id, profile)              -- never contact the same professor twice per profile
);
CREATE TABLE IF NOT EXISTS repos (
  path TEXT PRIMARY KEY,
  repo_name TEXT,
  remote_url TEXT,
  last_sync TEXT,
  last_status TEXT
);
