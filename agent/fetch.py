"""Polite page fetching: obeys robots.txt, identifies itself, rate-limits, never logs in.
If robots.txt cannot be read (other than a clean 404) the page is treated as NOT allowed."""
import time
import urllib.error
import urllib.request
from html.parser import HTMLParser
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

_last_hit = {}


def allowed_by(robots_txt, url, user_agent):
    rp = RobotFileParser()
    rp.parse(robots_txt.splitlines())
    return rp.can_fetch(user_agent, url)


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg"}

    def __init__(self):
        super().__init__()
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in ("p", "br", "li", "tr", "h1", "h2", "h3", "h4", "div"):
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(html):
    p = _Text()
    p.feed(html)
    return "\n".join(l.strip() for l in "".join(p.out).splitlines() if l.strip())


def _get(url, user_agent, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def get_text(url, user_agent, delay=5.0):
    """Returns (ok, text_or_reason)."""
    u = urlparse(url)
    host = u.netloc
    robots_url = "%s://%s/robots.txt" % (u.scheme, host)
    try:
        robots = _get(robots_url, user_agent)
    except urllib.error.HTTPError as e:
        robots = "" if e.code == 404 else None
    except Exception:
        robots = None
    if robots is None:
        return False, "could not read robots.txt - skipped to be safe"
    if not allowed_by(robots, url, user_agent):
        return False, "disallowed by robots.txt"
    wait = delay - (time.time() - _last_hit.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    _last_hit[host] = time.time()
    try:
        return True, html_to_text(_get(url, user_agent))
    except Exception as e:
        return False, "fetch failed: %s" % e
