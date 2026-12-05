"""Ingest postings from RSS/Atom feeds or JSON. Only fields that can be read
reliably are filled; everything else stays NULL and is flagged by the filter.
Per-site adapters (EURAXESS, Academic Positions, ...) should be added here,
each tested against a saved sample page before being trusted."""
import json
import re
import urllib.request
import xml.etree.ElementTree as ET

TERM_RE = re.compile(r"\b(Spring|Fall|Autumn|Summer|Winter)\s+(20\d\d)\b", re.I)


def detect_term(text):
    m = TERM_RE.search(text or "")
    if not m:
        return None
    season = m.group(1).title()
    return "Fall %s" % m.group(2) if season == "Autumn" else "%s %s" % (season, m.group(2))


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def parse_feed(xml_text, source):
    root = ET.fromstring(xml_text)
    out = []
    for el in root.iter():
        if _local(el.tag) not in ("item", "entry"):
            continue
        f = {}
        for ch in el:
            name = _local(ch.tag)
            if name == "link":
                f["link"] = (ch.text or "").strip() or ch.attrib.get("href", "")
            elif name in ("title", "description", "summary", "content"):
                f[name] = (ch.text or "").strip()
        url = f.get("link")
        if not url:
            continue
        desc = f.get("description") or f.get("summary") or f.get("content") or ""
        title = f.get("title", "")
        out.append({"source": source, "url": url, "title": title,
                    "description": desc, "term": detect_term(title + " " + desc)})
    return out


def load_feed(location, source):
    if location.startswith(("http://", "https://")):
        with urllib.request.urlopen(location, timeout=30) as r:
            text = r.read().decode("utf-8", "replace")
    else:
        text = open(location, encoding="utf-8").read()
    return parse_feed(text, source)


def load_json(path, source):
    items = json.load(open(path, encoding="utf-8"))
    for it in items:
        it.setdefault("source", source)
    return items
