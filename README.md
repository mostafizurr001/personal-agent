# Personal_Agent

A local, human-in-the-loop assistant for (1) finding PhD openings you are eligible for,
(2) drafting verified emails to matching professors, (3) safely auto-uploading projects to GitHub.

## What works today (tested: `python3 -m unittest discover -s tests`, 40 tests)
| Part | Status |
|---|---|
| SQLite schema (postings, faculty, contacts, repos) | working |
| Hard eligibility filter (term, deadline, GRE, GPA, country). Unknown fields are **flagged, never guessed**. GPA: rejected only if below the minimum on *both* degrees; flagged if below on one (pages rarely say which degree) | working |
| Department-page crawler: obeys robots.txt, identifies itself, 5 s delay per host, never logs in | logic tested; **not run against live sites from this build** |
| Extraction: model must give a verbatim quote for every field; quotes not found on the page are dropped | verification logic tested with a stub model; **the real Ollama model has not been run** |
| Email drafts -> verification -> `approve` -> capped `send` (dry run by default, re-verified at send time, never twice to one professor) | tested with a fake mail transport; **real Gmail sending untested** |
| Program discovery via the Brave Search API (fields in settings; keeps only .edu admissions-like pages) | logic tested with a stub; **live API not called** |
| GitHub safety scan + sync (private repos only, dry-run by default) | working incl. push to a local test remote |

## Deliberately NOT built
- **Facebook, LinkedIn and other social platforms are not scraped.** Their terms prohibit automated access and it risks banning your accounts. Instead: turn on their own job/post alerts and forward the emails, or paste posts into a text file (an `inbox` reader can be added).
- **No fully automatic sending.** You run `approve <id>` per email; the agent only sends what you approved.

## Not built yet
- Faculty discovery (OpenAlex / Semantic Scholar) to fill the `faculty` table with names, emails and papers.
- LLM fit scoring; writing the actual email text (`agent/outreach.py` prompt exists, untested on a model).
- Scheduling (cron/launchd).

## Setup on your Mac
```bash
cd ~/Personal_Agent            # your Personal_Agent folder
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
brew install gh ollama && gh auth login      # GitHub CLI + local LLM runtime
ollama pull qwen2.5:14b                      # use qwen2.5:7b if you have <16 GB RAM
cp config/settings.example.yaml config/settings.yaml   # then edit paths.projects_root
cp config/programs.example.yaml config/programs.yaml
# edit config/profile.yaml and config/profile_nafisha.yaml (fix the TODOs); list programs in config/programs.yaml
python3 run.py init-db
```

## Commands
```bash
python3 run.py gh-scan ~/Projects/some-project     # exits 1 and lists problems if unsafe
python3 run.py gh-sync                             # DRY RUN over every folder in projects_root
python3 run.py gh-sync --apply                     # git init/commit and create PRIVATE repos via gh
python3 run.py discover                            # find new .edu admissions pages via Brave Search API (needs BRAVE_API_KEY)
python3 run.py crawl                               # read tracked department pages (needs Ollama running)
python3 run.py ingest feed.xml --source name       # or a .json list of postings
python3 run.py filter --profile profile            # or --profile profile_nafisha
python3 run.py digest                              # eligible-so-far list, with UNVERIFIED fields shown
python3 run.py approve 12                          # approve contact 12 (re-verifies the draft file first)
GMAIL_USER=you@gmail.com GMAIL_APP_PASSWORD=xxxx python3 run.py send --apply   # omit --apply for a dry run
python3 run.py verify draft.txt --name "Jane Smith" --papers-json '[{"title":"..."}]'
```
Safety rules: a project with any finding is never pushed; new repos are private; `config/profile*.yaml`,
`data/`, `drafts/` are gitignored in this project itself.
