#!/usr/bin/env python3
import argparse
import json
import sys
from pathlib import Path

import yaml

from agent import db, discover, extract, fetch, filters, github_sync, ingest, ollama, outreach, send

ROOT = Path(__file__).parent


def load_yaml(p):
    return yaml.safe_load(open(ROOT / p, encoding="utf-8"))


def settings():
    p = ROOT / "config/settings.yaml"
    if not p.exists():
        sys.exit("Missing config/settings.yaml - copy config/settings.example.yaml first.")
    return load_yaml("config/settings.yaml")


def con_for(s):
    import os
    return db.init_db(os.environ.get("AGENT_DB") or ROOT / s["paths"]["db"])


def cmd_init(a):
    s = settings()
    con = con_for(s)
    print("DB ready:", con.execute("PRAGMA database_list").fetchone()[2])


def cmd_ingest(a):
    s = settings()
    con = con_for(s)
    items = ingest.load_json(a.location, a.source) if a.location.endswith(".json") else ingest.load_feed(a.location, a.source)
    new = sum(db.upsert_posting(con, i) for i in items)
    print("read %d postings, %d new" % (len(items), new))


def cmd_filter(a):
    s = settings()
    con = con_for(s)
    prof = load_yaml("config/%s.yaml" % a.profile)
    rows = con.execute("SELECT * FROM postings").fetchall()
    for r in rows:
        res = filters.hard_filter(dict(r), prof, s)
        con.execute("UPDATE postings SET hard_passed=?, hard_reasons=?, hard_flags=?, profile=? WHERE id=?",
                    (int(res["passed"]), json.dumps(res["reasons"]), json.dumps(res["flags"]), a.profile, r["id"]))
    con.commit()
    ok = con.execute("SELECT COUNT(*) FROM postings WHERE hard_passed=1").fetchone()[0]
    print("evaluated %d, %d pass hard rules (check 'flags' for unverified fields)" % (len(rows), ok))


def cmd_digest(a):
    con = con_for(settings())
    for r in con.execute("SELECT * FROM postings WHERE hard_passed=1 ORDER BY deadline IS NULL, deadline"):
        ev = json.loads(r["evidence"] or "{}")
        dl = r["deadline"] or ("text only: " + " ".join(ev["deadline_text"].split())[:80] if "deadline_text" in ev else None)
        print("- %s | %s | term=%s deadline=%s | UNVERIFIED: %s\n  %s" % (
            r["title"], r["university"] or "?", r["term"], dl, r["hard_flags"], r["url"]))


def cmd_gh_scan(a):
    s = settings()
    f = github_sync.scan(Path(a.path).expanduser(), s["github"]["blocked_paths"])
    print(json.dumps(f, indent=2) if f else "clean: nothing risky found")
    sys.exit(1 if f else 0)


def cmd_gh_sync(a):
    s = settings()
    root = Path(s["paths"]["projects_root"]).expanduser()
    for d in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
        res = github_sync.sync_project(d, s["github"]["blocked_paths"], apply=a.apply,
                                       visibility=s["github"]["visibility"])
        print(d.name, "->", json.dumps(res))


def cmd_verify(a):
    f = {"name": a.name, "papers_json": a.papers_json}
    print(json.dumps(outreach.verify_draft(open(a.draft).read(), f), indent=2))


def cmd_crawl(a):
    s = settings()
    con = con_for(s)
    programs = load_yaml("config/programs.yaml")["programs"]
    dp = ROOT / "config/programs.discovered.yaml"
    if dp.exists():
        programs += (yaml.safe_load(open(dp)) or {}).get("programs", [])
    ua = "PersonalAgent/0.1 (PhD research; contact: %s)" % load_yaml("config/profile.yaml")["email"]
    llm = lambda prompt: ollama.generate(prompt, model=s["ollama"]["model"], host=s["ollama"]["host"])
    for pr in programs:
        ok, text = fetch.get_text(pr["url"], ua)
        if not ok:
            print("SKIP %s: %s" % (pr["university"], text))
            continue
        try:
            post = extract.extract_posting(text, llm)
        except Exception as e:
            print("SKIP %s: extraction failed (is Ollama running?) %s" % (pr["university"], e))
            continue
        post.update(source="department-site", url=pr["url"], university=pr["university"],
                    title=pr["program"], country=pr.get("country", "USA"), description=text[:2000])
        db.upsert_posting(con, post, update=True)
        print("OK   %s: kept %s, rejected %s" % (pr["university"], sorted(json.loads(post["evidence"])), post["rejected_fields"]))


def cmd_discover(a):
    s = settings()
    dp = ROOT / "config/programs.discovered.yaml"
    known = {p["url"] for p in load_yaml("config/programs.yaml")["programs"]}
    old = (yaml.safe_load(open(dp)) or {}).get("programs", []) if dp.exists() else []
    known |= {p["url"] for p in old}
    try:
        new = discover.discover(s["discovery"]["fields"], known_urls=known, max_new=s["discovery"].get("max_new", 40))
    except RuntimeError as e:
        sys.exit(str(e))
    yaml.safe_dump({"programs": old + new}, open(dp, "w"), sort_keys=False)
    print("found %d new candidate pages -> config/programs.discovered.yaml (run `crawl` next)" % len(new))


def cmd_approve(a):
    con = con_for(settings())
    try:
        send.approve(con, a.contact_id)
        print("approved contact", a.contact_id)
    except ValueError as e:
        sys.exit("NOT approved: %s" % e)


def cmd_send(a):
    s = settings()
    con = con_for(s)
    profiles = {n: load_yaml("config/%s.yaml" % n) for n in ("profile", "profile_nafisha") if (ROOT / ("config/%s.yaml" % n)).exists()}
    transport, sender = (send.smtp_transport() if a.apply else (None, "dry-run"))
    for cid, outcome in send.send_approved(con, profiles, sender, transport, s["outreach"]["max_drafts_per_day"], apply=a.apply):
        print(cid, outcome)


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(required=True)
    sp.add_parser("init-db").set_defaults(fn=cmd_init)
    p = sp.add_parser("ingest"); p.add_argument("location"); p.add_argument("--source", required=True); p.set_defaults(fn=cmd_ingest)
    p = sp.add_parser("filter"); p.add_argument("--profile", default="profile"); p.set_defaults(fn=cmd_filter)
    sp.add_parser("digest").set_defaults(fn=cmd_digest)
    p = sp.add_parser("gh-scan"); p.add_argument("path"); p.set_defaults(fn=cmd_gh_scan)
    p = sp.add_parser("gh-sync"); p.add_argument("--apply", action="store_true", help="actually commit/push (default: dry run)"); p.set_defaults(fn=cmd_gh_sync)
    sp.add_parser("crawl").set_defaults(fn=cmd_crawl)
    sp.add_parser("discover").set_defaults(fn=cmd_discover)
    p = sp.add_parser("approve"); p.add_argument("contact_id", type=int); p.set_defaults(fn=cmd_approve)
    p = sp.add_parser("send"); p.add_argument("--apply", action="store_true", help="actually send (default: dry run)"); p.set_defaults(fn=cmd_send)
    p = sp.add_parser("verify"); p.add_argument("draft"); p.add_argument("--name", required=True); p.add_argument("--papers-json", required=True); p.set_defaults(fn=cmd_verify)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
