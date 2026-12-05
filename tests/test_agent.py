import json, os, sys, tempfile, unittest
from datetime import date
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent import db, filters, github_sync, ingest, outreach

SETTINGS = {"targets": {"terms": ["Spring 2027", "Fall 2027"], "countries": ["USA", "Germany"]}}
PROFILE = {"constraints": {"no_gre": True}, "academics": {"gpa_best": 3.0, "gpa_lowest": 2.64}}
TODAY = date(2026, 10, 16)


class Filters(unittest.TestCase):
    def f(self, **p): return filters.hard_filter(p, PROFILE, SETTINGS, TODAY)

    def test_all_good(self):
        r = self.f(term="Fall 2027", deadline="2026-12-01", gre_required=0, min_gpa=2.5, country="USA")
        self.assertTrue(r["passed"]); self.assertEqual(r["flags"], [])
    def test_gre_rejects(self):
        self.assertIn("GRE required", self.f(term="Fall 2027", gre_required=1)["reasons"])
    def test_gpa_rejects(self):
        self.assertFalse(self.f(term="Fall 2027", min_gpa=3.5)["passed"])
    def test_gpa_basis_unclear_is_flagged_not_rejected(self):
        r = self.f(term="Fall 2027", min_gpa=2.8)
        self.assertTrue(r["passed"]); self.assertTrue(any(x.startswith("min_gpa(basis") for x in r["flags"]))
    def test_past_deadline(self):
        self.assertFalse(self.f(term="Fall 2027", deadline="2026-01-01")["passed"])
    def test_wrong_country_and_term(self):
        r = self.f(term="Fall 2028", country="France")
        self.assertEqual(len(r["reasons"]), 2)
    def test_unknowns_are_flagged_not_hidden(self):
        r = self.f(term="Fall 2027")
        self.assertTrue(r["passed"])
        self.assertEqual(set(r["flags"]), {"deadline", "gre_required", "min_gpa", "country"})


RSS = """<rss><channel>
<item><title>PhD in Biomedical AI - Autumn 2027 start</title><link>http://x/1</link><description>Funded.</description></item>
<item><title>Postdoc</title><link>http://x/2</link><description>no term here</description></item>
</channel></rss>"""
ATOM = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>PhD Spring 2027</title><link href="http://y/1"/><summary>s</summary></entry></feed>"""


class Ingest(unittest.TestCase):
    def test_rss_term_detection(self):
        it = ingest.parse_feed(RSS, "t")
        self.assertEqual([i["term"] for i in it], ["Fall 2027", None])
    def test_atom(self):
        it = ingest.parse_feed(ATOM, "t")
        self.assertEqual((it[0]["url"], it[0]["term"]), ("http://y/1", "Spring 2027"))
    def test_db_dedup(self):
        with tempfile.TemporaryDirectory() as d:
            con = db.init_db(Path(d) / "a.db")
            p = ingest.parse_feed(RSS, "t")[0]
            self.assertTrue(db.upsert_posting(con, p))
            self.assertFalse(db.upsert_posting(con, p))


class GitScan(unittest.TestCase):
    def mk(self, d, files):
        for rel, content in files.items():
            p = Path(d) / rel; p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(content if isinstance(content, bytes) else content.encode())

    def test_clean_project(self):
        with tempfile.TemporaryDirectory() as d:
            self.mk(d, {"main.py": "print('hi')\n", "README.md": "x"})
            self.assertEqual(github_sync.scan(d), [])
    def test_ignored_files_not_flagged(self):
        with tempfile.TemporaryDirectory() as d:
            self.mk(d, {"main.py": "x=1", ".env": "SECRET=abc", "data/big.npy": b"\x93NUMPY" + b"0" * 100, "w.pt": b"\x00\x01"})
            self.assertEqual(github_sync.scan(d), [])   # default ignore keeps them out of the commit
    def test_secret_in_code_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            self.mk(d, {"a.py": 'KEY = "AKIA' + 'ABCDEFGHIJKLMNOP"\n'})
            f = github_sync.scan(d)
            self.assertEqual((f[0]["rule"], f[0]["detail"]), ("secret_in_content", "aws_access_key"))
    def test_hardcoded_password_and_github_token(self):
        with tempfile.TemporaryDirectory() as d:
            self.mk(d, {"b.py": 'password = "hunter2hunter2hunter2"\n', "c.txt": "ghp_" + "a" * 36})
            rules = {x["detail"] for x in github_sync.scan(d)}
            self.assertEqual(rules, {"hardcoded_secret", "github_token"})
    def test_unpublished_path_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            self.mk(d, {"manuscript_v3.tex": "text", "ok.py": "1"})
            f = github_sync.scan(d, ["*manuscript*"])
            self.assertEqual([x["file"] for x in f], ["manuscript_v3.tex"])
    def test_force_tracked_data_blocked_in_real_repo(self):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            self.mk(d, {"model.pt": b"\x00\x01", "a.py": "1"})
            run = lambda *c: subprocess.run(c, cwd=d, capture_output=True, text=True, check=True)
            run("git", "init", "-q"); run("git", "add", "-f", "model.pt", "a.py")
            f = github_sync.scan(d)
            self.assertEqual([(x["file"], x["rule"]) for x in f], [("model.pt", "data_or_weights")])
    def test_sync_dry_run_and_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            self.mk(d, {"a.py": "1"})
            self.assertEqual(github_sync.sync_project(d)["status"], "dry_run")
            self.assertFalse((Path(d) / ".git").exists())      # dry run must not touch the folder
            self.mk(d, {"k.py": 'x="AKIA' + 'ABCDEFGHIJKLMNOP"'})
            self.assertEqual(github_sync.sync_project(d, apply=True)["status"], "blocked")
            import subprocess   # blocked => nothing was committed
            r = subprocess.run(["git", "rev-parse", "--verify", "HEAD"], cwd=d, capture_output=True)
            self.assertNotEqual(r.returncode, 0)

    def test_apply_pushes_and_leaves_env_out(self):
        import subprocess
        with tempfile.TemporaryDirectory() as t:
            remote, proj = Path(t) / "r.git", Path(t) / "proj"
            proj.mkdir()
            sh = lambda *c, cwd=t: subprocess.run(c, cwd=cwd, capture_output=True, text=True, check=True)
            sh("git", "init", "-q", "--bare", "-b", "main", str(remote))
            self.mk(proj, {"a.py": "print(1)", ".env": "SECRET=1"})
            sh("git", "init", "-q", "-b", "main", cwd=proj); sh("git", "remote", "add", "origin", str(remote), cwd=proj)
            sh("git", "config", "user.email", "t@t", cwd=proj); sh("git", "config", "user.name", "t", cwd=proj)
            self.assertEqual(github_sync.sync_project(proj, apply=True)["status"], "pushed")
            files = set(sh("git", "--git-dir", str(remote), "ls-tree", "-r", "main", "--name-only").stdout.split())
            self.assertEqual(files, {"a.py", ".gitignore", "README.md"})


FAC = {"name": "Jane Smith", "papers_json": json.dumps([{"title": "Robust Federated Learning for ICU Data", "year": 2025}])}


class Verify(unittest.TestCase):
    def test_good(self):
        t = 'Dear Prof. Smith, I read "Robust Federated Learning for ICU Data" with interest. Do you expect to take students for Fall 2027?'
        self.assertTrue(outreach.verify_draft(t, FAC)["ok"])
    def test_hallucinated_title(self):
        t = 'Dear Prof. Smith, I loved "Quantum Federated Miracles in Medicine".'
        r = outreach.verify_draft(t, FAC)
        self.assertFalse(r["ok"]); self.assertTrue(any("not in verified" in p for p in r["problems"]))
    def test_no_citation_and_wrong_name(self):
        r = outreach.verify_draft("Dear Professor Jones, I want a PhD.", FAC)
        self.assertEqual(len(r["problems"]), 2)

if __name__ == "__main__":
    unittest.main(verbosity=2)
