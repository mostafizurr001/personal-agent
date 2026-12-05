"""Draft records -> verification -> explicit human approval -> capped sending.
Nothing is sent unless a contact is 'approved' AND still passes verification AND `apply` is set."""
import json
import os
import smtplib
from datetime import date
from email.message import EmailMessage
from pathlib import Path

from . import db, outreach


def read_draft(path):
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    if not lines or not lines[0].lower().startswith("subject:"):
        raise ValueError("draft must start with a 'Subject: ...' line")
    return lines[0][8:].strip(), "\n".join(lines[1:]).strip()


def create_draft(con, faculty_id, profile, subject, body, drafts_dir):
    fac = con.execute("SELECT * FROM faculty WHERE id=?", (faculty_id,)).fetchone()
    if fac is None:
        raise ValueError("unknown faculty id %s" % faculty_id)
    v = outreach.verify_draft(body, fac)
    path = Path(drafts_dir) / ("%s_%s_%s.txt" % (profile, faculty_id, fac["name"].replace(" ", "-")))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("Subject: %s\n%s\n" % (subject, body), encoding="utf-8")
    try:
        cur = con.execute(
            "INSERT INTO contacts (faculty_id, profile, draft_path, status, verification, created) VALUES (?,?,?,?,?,?)",
            (faculty_id, profile, str(path), "draft", json.dumps(v), db.now()))
    except Exception as e:  # UNIQUE(faculty_id, profile)
        raise ValueError("this professor already has a contact record for profile %r" % profile) from e
    con.commit()
    return cur.lastrowid, v


def approve(con, contact_id):
    """Re-reads the draft file (you may have edited it) and re-verifies before approving."""
    c = con.execute("SELECT * FROM contacts WHERE id=?", (contact_id,)).fetchone()
    if c is None or c["status"] not in ("draft", "approved"):
        raise ValueError("contact %s is not an unsent draft" % contact_id)
    fac = con.execute("SELECT * FROM faculty WHERE id=?", (c["faculty_id"],)).fetchone()
    if not fac["email"]:
        raise ValueError("no email address on file for %s" % fac["name"])
    _, body = read_draft(c["draft_path"])
    v = outreach.verify_draft(body, fac)
    con.execute("UPDATE contacts SET verification=? WHERE id=?", (json.dumps(v), contact_id))
    if not v["ok"]:
        con.commit()
        raise ValueError("verification failed: %s" % "; ".join(v["problems"]))
    con.execute("UPDATE contacts SET status='approved' WHERE id=?", (contact_id,))
    con.commit()


def smtp_transport(user=None, password=None, host="smtp.gmail.com", port=465):
    user = user or os.environ["GMAIL_USER"]
    password = password or os.environ["GMAIL_APP_PASSWORD"]   # Gmail app password, never your real password

    def send(msg):
        with smtplib.SMTP_SSL(host, port) as s:
            s.login(user, password)
            s.send_message(msg)
    return send, user


def send_approved(con, profiles, sender, transport, daily_cap, apply=False, today=None):
    """profiles: {profile_name: profile_dict}. Returns list of (contact_id, outcome)."""
    today = (today or date.today()).isoformat()
    sent_today = con.execute("SELECT COUNT(*) FROM contacts WHERE status='sent' AND sent_at LIKE ?",
                             (today + "%",)).fetchone()[0]
    results = []
    for c in con.execute("SELECT * FROM contacts WHERE status='approved' ORDER BY id").fetchall():
        if sent_today >= daily_cap:
            results.append((c["id"], "deferred: daily cap reached"))
            continue
        fac = con.execute("SELECT * FROM faculty WHERE id=?", (c["faculty_id"],)).fetchone()
        subject, body = read_draft(c["draft_path"])
        v = outreach.verify_draft(body, fac)
        if not v["ok"] or not fac["email"]:
            con.execute("UPDATE contacts SET status='draft', verification=? WHERE id=?", (json.dumps(v), c["id"]))
            con.commit()
            results.append((c["id"], "blocked: " + ("; ".join(v["problems"]) or "no email")))
            continue
        if not apply:
            results.append((c["id"], "dry-run: would send to %s" % fac["email"]))
            continue
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = sender, fac["email"], subject
        reply_to = profiles.get(c["profile"], {}).get("email")
        if reply_to:
            msg["Reply-To"] = reply_to
        msg.set_content(body)
        try:
            transport(msg)
        except Exception as e:
            results.append((c["id"], "error: %s" % e))
            continue
        con.execute("UPDATE contacts SET status='sent', sent_at=? WHERE id=?", (db.now(), c["id"]))
        con.commit()
        sent_today += 1
        results.append((c["id"], "sent to %s" % fac["email"]))
    return results
