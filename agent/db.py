import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(db_path):
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def init_db(db_path):
    con = connect(db_path)
    con.executescript(SCHEMA.read_text())
    con.commit()
    return con


def upsert_posting(con, p, update=False):
    """Insert a posting. If its URL exists: ignore (default) or refresh the extracted fields
    and reset the filter result (update=True). Returns True if a new row was inserted."""
    row = {
        "source": p["source"], "url": p["url"], "title": p.get("title"),
        "university": p.get("university"), "country": p.get("country"),
        "term": p.get("term"), "deadline": p.get("deadline"),
        "gre_required": p.get("gre_required"), "min_gpa": p.get("min_gpa"),
        "funding": p.get("funding"), "description": p.get("description"),
        "evidence": p.get("evidence"), "rejected_fields": p.get("rejected_fields"),
        "first_seen": now(),
    }
    existed = con.execute("SELECT 1 FROM postings WHERE url=?", (row["url"],)).fetchone() is not None
    if existed and not update:
        return False
    sql = """INSERT INTO postings
             (source,url,title,university,country,term,deadline,gre_required,min_gpa,funding,description,evidence,rejected_fields,first_seen)
             VALUES (:source,:url,:title,:university,:country,:term,:deadline,:gre_required,:min_gpa,:funding,:description,:evidence,:rejected_fields,:first_seen)
             ON CONFLICT(url) DO UPDATE SET
               title=excluded.title, university=excluded.university, country=excluded.country,
               term=excluded.term, deadline=excluded.deadline, gre_required=excluded.gre_required,
               min_gpa=excluded.min_gpa, funding=excluded.funding, description=excluded.description,
               evidence=excluded.evidence, rejected_fields=excluded.rejected_fields,
               hard_passed=NULL, hard_reasons=NULL, hard_flags=NULL"""
    con.execute(sql, row)
    con.commit()
    return not existed
