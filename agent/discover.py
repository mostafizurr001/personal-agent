"""Automatic program discovery through an OFFICIAL search API (Brave Search API; key in env
BRAVE_API_KEY). Search-engine result pages are never scraped. Only .edu pages that look like
admissions pages are kept; the crawler still checks robots.txt before reading any of them."""
import json
import os
import re
import urllib.parse
import urllib.request
from urllib.parse import urlparse

ADMISSIONS_HINT = re.compile(r"admission|apply|applying|prospective|requirements|phd|doctoral|graduate", re.I)
TEMPLATES = ["{f} PhD admissions requirements GRE deadline", "{f} doctoral program how to apply"]


def make_queries(fields):
    return [t.format(f=f) + " site:edu" for f in fields for t in TEMPLATES]


def brave_search(query, key, count=10, urlopen=urllib.request.urlopen):
    url = "https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode({"q": query, "count": count})
    req = urllib.request.Request(url, headers={"Accept": "application/json", "X-Subscription-Token": key})
    with urlopen(req, timeout=30) as r:
        data = json.loads(r.read())
    return [{"url": x.get("url"), "title": x.get("title", "")} for x in data.get("web", {}).get("results", [])]


def keep(result):
    u = urlparse(result.get("url") or "")
    host = u.netloc.lower()
    if not (host.endswith(".edu") or ".edu." in host):
        return False
    return bool(ADMISSIONS_HINT.search(u.path + " " + (result.get("title") or "")))


def university_from_host(host):
    parts = host.lower().split(".")
    i = parts.index("edu") if "edu" in parts else len(parts) - 1
    return parts[i - 1].upper() if i > 0 else host


def discover(fields, key=None, search_fn=brave_search, known_urls=(), max_new=40):
    key = key or os.environ.get("BRAVE_API_KEY")
    if not key and search_fn is brave_search:
        raise RuntimeError("set BRAVE_API_KEY (free key from the Brave Search API) to enable discovery")
    seen, out = set(known_urls), []
    for q in make_queries(fields):
        for r in search_fn(q, key):
            url = (r.get("url") or "").split("#")[0]
            if url in seen or not keep(r):
                continue
            seen.add(url)
            out.append({"university": university_from_host(urlparse(url).netloc), "program": r.get("title", "")[:120],
                        "country": "USA", "url": url, "found_by": q})
            if len(out) >= max_new:
                return out
    return out
