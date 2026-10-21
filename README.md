# job-watch

Watches the public job-board APIs of a company watchlist and reports new
postings. Built for tracking small numbers of targeted companies where a
general job aggregator misses the niche.

## What it does

- Probes Greenhouse, Lever and Ashby public JSON APIs for each company
  in `watchlist.json`. Board slugs do not need to be exact: the script
  tries each candidate slug against all three ATS endpoints and keeps the
  first that answers. Run `--probe` to see what resolved.
- Deduplicates against `seen.json`. Each run reports only new postings.
- Flags probable reposts: a new URL closely matching a just-closed
  posting at the same company is annotated `possible repost of <url>`
  instead of silently counting as new. Token similarity by default.
  E5 embeddings via `vector-db-mcp[embed]` when installed.
- Flags seniority in titles and preferred-location matches, sorts
  attainable roles first.
- Tracks postings that disappeared since the last run, so closed roles
  do not sit silently in the backlog.
- Aggregators: ORISE/Zintellect fellowship catalog (no key needed),
  Adzuna (free tier) and SerpApi Google Jobs via env vars.
- Annotates each posting with domain-keyword hits found in the body and
  a level hint parsed from the text (`N+ yrs`, `PhD` vs `PhD preferred`).
- Optional macOS notification via `osascript`, plus `JOB_WATCH_WEBHOOK`
  for a generic JSON webhook (Slack, Discord, Zapier, etc.).

No third-party dependencies. Python 3.9+.

## Usage

Copy the neutral example to create a local watchlist:

```sh
cp watchlist.example.json watchlist.json
```

Edit `watchlist.json` with the companies and filters you want. This file is
ignored by Git. Without it, the watcher loads `watchlist.example.json`,
which has no companies or aggregator queries configured.

```
python3 check_jobs.py            # digest of new postings
python3 check_jobs.py --all      # everything currently open
python3 check_jobs.py --probe    # which ATS answered per company
python3 check_jobs.py --quiet    # write digest file only
python3 check_jobs.py --since 2026-09-01   # postings first seen after a date
```

Discover boards for new companies:

```
python3 resolve_boards.py believermeats.com meatable.com
```

It fetches each domain's careers page, extracts ATS links
(Greenhouse/Lever/Ashby/Workable/SmartRecruiters/BambooHR/Workday), and
verifies candidates against the APIs. Paste verified slugs into
`watchlist.json`.

Output: `digest-YYYY-MM-DD.md`. State: `seen.json`.

Generated digests and tracking state stay local and are ignored by Git.
Keep application notes and other personal records out of this public repository.

## Configuration

`watchlist.json`:

| field | purpose |
|---|---|
| `companies` | name, candidate board `slugs`, optional pinned `ats` |
| `relevance_keywords` | title keywords that mark a posting relevant |
| `exclude_title_keywords` | title keywords that drop a posting (e.g. `finance`, `clinical`) |
| `seniority_flags` | title words that push a posting to the bottom |
| `preferred_locations` | location keywords to highlight |
| `adzuna_queries` / `serpapi_queries` / `zintellect_queries` | aggregator search terms |
| `domain_keywords` | body keywords counted per posting and shown in the digest |
| `manual_check_urls` | boards with no public API, listed at the digest bottom |

Optional env vars: export them, or drop them in
`~/.config/job-watch/env` (one `KEY=value` per line, loaded at startup
and by the launchd job):

```
ADZUNA_APP_ID=...        # developer.adzuna.com, free tier
ADZUNA_APP_KEY=...
SERPAPI_KEY=...          # serpapi.com, google_jobs engine
JOB_WATCH_NOTIFY=0       # disable desktop notification
JOB_WATCH_WEBHOOK=...    # POST digest summary as JSON
```

## Reply monitor

`check_replies.py` scans the inbox for employer replies: new messages are
matched against `reply_watchlist.json` sender domains and reply keywords,
classified REJECTION vs REPLY vs CONFIRMATION, appended to `replies.log`,
and surfaced as a desktop notification. Employer-domain messages get their
bodies fetched so rejections are caught even when the ATS reuses a
confirmation-style subject (subject lines alone cannot tell them apart).
Config and state stay local and are Git-ignored like `watchlist.json`.

Mail backend — first match wins, or force one with JOB_WATCH_MAIL_BACKEND:

- `JOB_WATCH_IMAP_HOST`/`_USER`/`_PASS` (plus optional `_FOLDERS`, default
  INBOX) in `~/.config/job-watch/env` — IMAP via the stdlib.
- a signed-in Gmail tab in any Chromium started with a remote debugging
  port — `gmail-cdp` loads `gmail_cdp.py` (the checkout copy, or
  `~/.local/share/job-watch/gmail_cdp.py`), merges the rendered inbox
  rows (read and unread) with the atom feed, and opens employer threads
  in a background tab for the real body. Threads that fail to render
  keep their inbox snippet. `JOB_WATCH_CDP_PORT` sets the port
  (default 9222). On Linux/Hyprland the recommended setup is
  `deploy/job-watch-browser.service`: a dedicated headed Chromium with
  its own profile on :9223, confined to a phantom compositor output so
  it renders like a normal browser (no headless anti-bot tells) yet can
  never appear on a monitor or take focus. That setup needs the
  workspace and window rules in deploy notes, plus a Gmail session in
  the profile — copy `Cookies` and `Local State` from a signed-in
  profile, or launch the same `--user-data-dir` once and sign in.
- macOS with neither of the above — Apple Mail via osascript, inbox + junk.

```
python3 check_replies.py              # check now
python3 check_replies.py --hours 24   # different lookback
JOB_REPLY_NOTIFY=0 python3 check_replies.py   # no notification
```

launchd: copy `deploy/com.user.jobreplywatch.plist` to `~/Library/LaunchAgents`
(set the two checkout paths inside it) and `launchctl load` it; it runs every
30 minutes. systemd: copy `deploy/job-reply-watch.{service,timer}` to
`~/.config/systemd/user/`, set the checkout path, and
`systemctl --user enable --now job-reply-watch.timer`. For the
gmail-cdp backend also install `deploy/job-watch-browser.service`
and `systemctl --user enable --now job-watch-browser.service`.

## Tests

```
python3 -m unittest test_check_jobs -v
```

Covers the ATS parsers, board discovery order, Zintellect mapping, and
the scoring and level heuristics. No network access required.

## Scheduled runs

A launchd plist for weekly Monday 9 AM runs is in
`deploy/com.user.jobwatch.plist`. Replace `/ABSOLUTE/PATH/TO/job-watch`
with your checkout path in all three locations before installing it.
The GitHub Actions workflow (`.github/workflows/watch.yml`) runs weekly
with read-only repository access. It does not commit outputs or upload
artifacts. The public workflow uses the empty example watchlist.
Each CI run starts with empty tracking state, so deduplication
across runs is available only when running locally. The configured webhook
can receive notifications without publishing files to GitHub.

Install launchd:

```
cp deploy/com.user.jobwatch.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.user.jobwatch.plist
```

## Notes

- This covers company boards directly, which is more complete for a
  targeted watchlist than scraping Indeed or LinkedIn. Neither has a
  public job-search API. Both block scraping. The aggregator integrations
  exist for the tail of the market.
- `watchlist.json`, `seen.json`, dated digests, manual-sweep notes and
  coverage logs are local-only. Ignore rules prevent ordinary Git adds
  from tracking them.
- Personal records were removed from the published branch history.
  Existing clones and cached commit pages can retain older copies.

## Related work

- [vector-db-mcp](https://github.com/barlowa124/vector-db-mcp) is the
  optional similarity backend: when `vector-db-mcp[embed]` is installed,
  repost detection scores postings by E5 embedding cosine instead of
  token overlap. The token scorer stays the default so the cron path
  remains dependency-free.
