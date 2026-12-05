"""Draft professor emails and VERIFY them. Drafts are saved for human review;
this module never sends mail."""
import json
import re

from . import ollama

PROMPT = """You are drafting a short, honest PhD inquiry email.
Sender profile (use ONLY these facts):
{profile}

Professor: {name}, {university}
Their recent papers (cite at most ONE, by exact title, in double quotes):
{papers}

Rules: under 170 words. No flattery. Do not invent facts, results, or papers.
Mention one specific, true connection between the sender's work and the cited paper.
End by asking whether the professor expects to take PhD students for the target term.
Output only the email body."""


def build_prompt(profile_summary, faculty):
    papers = json.loads(faculty["papers_json"] or "[]")
    lines = "\n".join("- %s (%s)" % (p["title"], p.get("year", "?")) for p in papers)
    return PROMPT.format(profile=profile_summary, name=faculty["name"],
                         university=faculty["university"], papers=lines or "(none found)")


def draft(profile_summary, faculty, model, host):
    return ollama.generate(build_prompt(profile_summary, faculty), model=model, host=host)


def verify_draft(text, faculty):
    """Deterministic checks. Returns {ok, problems}. A draft with problems must not be sent."""
    problems = []
    papers = [p["title"].strip().lower() for p in json.loads(faculty["papers_json"] or "[]")]
    quoted = re.findall(r'"([^"]{8,})"', text)
    if not quoted:
        problems.append("no cited paper title found")
    for q in quoted:
        if q.strip().lower() not in papers:
            problems.append("quoted title not in verified paper list: %r" % q)
    if len(text.split()) > 200:
        problems.append("longer than 200 words")
    if faculty["name"].split()[-1].lower() not in text.lower():
        problems.append("professor's surname not mentioned")
    return {"ok": not problems, "problems": problems}
