#!/usr/bin/env python3
"""Job board watcher for impact-aligned roles.

Probes the public job-board APIs (Greenhouse, Lever, Ashby) of a company
watchlist, plus optional aggregator APIs (Adzuna, SerpApi Google Jobs).
Deduplicates against seen.json so each run reports only new or reopened
postings, and flags postings that disappeared since the last run.

No third-party dependencies. macOS notifications via osascript when new
relevant postings appear.

Usage:
    python3 check_jobs.py              # digest of new postings
    python3 check_jobs.py --all        # re-report all currently open postings
    python3 check_jobs.py --probe      # print which ATS responded per company
    python3 check_jobs.py --quiet      # write digest file only, no stdout

Config: watchlist.json (companies, keywords, aggregator queries).
State:  seen.json (url -> {first_seen, last_seen}).
Output: digest-YYYY-MM-DD.md in this directory.

Env vars (optional):
    ADZUNA_APP_ID, ADZUNA_APP_KEY   free tier at developer.adzuna.com
    SERPAPI_KEY                   serpapi.com, google_jobs engine
    JOB_WATCH_NOTIFY=0            disable macOS notification
"""

import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent

_env_file = Path.home() / ".config" / "job-watch" / "env"
if _env_file.exists():
    for _line in _env_file.read_text().splitlines():
        if "=" in _line and not _line.lstrip().startswith("#"):
            _k, _, _v = _line.partition("=")
            os.environ.setdefault(_k.strip(), _v.strip())

def load_watchlist(root):
    path = root / "watchlist.json"
    if not path.exists():
        path = root / "watchlist.example.json"
    return json.loads(path.read_text())


WATCHLIST = load_watchlist(HERE)
SEEN_PATH = HERE / "seen.json"
_raw_seen = json.loads(SEEN_PATH.read_text()) if SEEN_PATH.exists() else {}
SEEN = {url: (meta if isinstance(meta, dict)
              else {"first_seen": meta, "last_seen": meta})
        for url, meta in _raw_seen.items()}

TIMEOUT = 15

# Drop closed postings from seen.json once they have been gone this long,
# to bound the state file size.
STALE_SEEN_DAYS = 60

# Cap the "Closed since last check" digest section so a mass delisting
# does not flood the digest.
MAX_CLOSED_SHOWN = 20


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "job-watch/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read())
    except Exception:
        return None


def _loc(v):
    if isinstance(v, dict):
        return v.get("name", "")
    return v or ""


def probe_greenhouse(slug):
    data = get_json(
        f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")
    if not isinstance(data, dict) or not isinstance(
            data.get("jobs"), list):
        return None
    return [{"title": j["title"], "url": j.get("absolute_url") or "",
             "location": _loc(j.get("location")),
             "body": j.get("content", "")}
            for j in data["jobs"] if isinstance(j, dict) and j.get("title")]


def probe_lever(slug):
    data = get_json(f"https://api.lever.co/v0/postings/{slug}?mode=json")
    if not isinstance(data, list):
        return None
    return [{"title": j["text"], "url": j.get("hostedUrl") or "",
             "location": _loc((j.get("categories") or {}).get("location")),
             "body": j.get("descriptionPlain", "")}
            for j in data if isinstance(j, dict) and j.get("text")]


def probe_ashby(slug):
    data = get_json(
        f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
        "?includeCompensation=true")
    if not isinstance(data, dict) or not isinstance(
            data.get("jobs"), list):
        return None
    return [{"title": j["title"], "url": j.get("jobUrl") or "",
             "location": _loc(j.get("location")),
             "body": j.get("descriptionPlain") or j.get("descriptionHtml", "")}
            for j in data["jobs"] if isinstance(j, dict) and j.get("title")]


PROBES = {"greenhouse": probe_greenhouse,
          "lever": probe_lever,
          "ashby": probe_ashby}


def discover_company(company):
    """Probe ATS endpoints for each slug. Keep the first that answers.

    If watchlist.json pins an "ats" field for the company, try that probe
    first to skip needless requests.
    """
    order = list(PROBES)
    if company.get("ats") in PROBES:
        order.remove(company["ats"])
        order.insert(0, company["ats"])
    for slug in company["slugs"]:
        for ats in order:
            jobs = PROBES[ats](slug)
            # [] means the board exists but is empty (all three ATSs
            # 404 on bad slugs); None means no such board.
            if jobs is not None:
                for j in jobs:
                    j["company"] = company["name"]
                    j["ats"] = ats
                return {"name": company["name"], "ats": ats,
                        "slug": slug, "jobs": jobs}
    return {"name": company["name"], "ats": None, "slug": None, "jobs": []}


def zintellect():
    """ORISE fellowship catalog (EPA/NIH/USDA research appointments).

    Uses the site's public DataTables endpoint. No key required.
    """
    out = []
    for q in WATCHLIST.get("zintellect_queries", []):
        data = urllib.parse.urlencode({
            "draw": "1", "start": "0", "length": "25",
            "search[value]": q, "search[regex]": "false",
        }).encode()
        req = urllib.request.Request(
            "https://www.zintellect.com/Catalog/Index_DataTableResult",
            data=data, headers={
                "User-Agent": "job-watch/1.0",
                "Content-Type": "application/x-www-form-urlencoded",
                "X-Requested-With": "XMLHttpRequest"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                payload = json.loads(r.read())
        except Exception:
            continue
        for j in payload.get("data", []):
            ref = j.get("referenceCode", "")
            if not ref:
                continue
            out.append({
                "title": j.get("title", ""), "ats": "zintellect",
                "url": f"https://www.zintellect.com/Opportunity/Details/{ref}",
                "location": j.get("location", ""),
                "company": f"ORISE ({j.get('posted', '')})",
                "body": ""})
    return out


def adzuna():
    app_id = os.environ.get("ADZUNA_APP_ID", "")
    app_key = os.environ.get("ADZUNA_APP_KEY", "")
    if not app_id or not app_key:
        return None
    out = []
    for q in WATCHLIST["adzuna_queries"]:
        url = (f"https://api.adzuna.com/v1/api/jobs/us/search/1"
               f"?app_id={app_id}&app_key={app_key}&results_per_page=30"
               f"&what={urllib.parse.quote_plus(q)}"
               f"&max_days_old=30&content-type=application/json")
        data = get_json(url)
        for j in (data or {}).get("results", []):
            out.append({"title": j["title"], "url": j["redirect_url"],
                        "location": _loc(j.get("location", {}).get("display_name")
                                         if isinstance(j.get("location"), dict)
                                         else j.get("location")),
                        "company": (j.get("company") or {}).get("display_name", "Adzuna"),
                        "body": j.get("description", ""), "ats": "adzuna"})
    return out


def serpapi():
    key = os.environ.get("SERPAPI_KEY", "")
    if not key:
        return None
    out = []
    for q in WATCHLIST["serpapi_queries"]:
        url = ("https://serpapi.com/search.json?engine=google_jobs"
               f"&q={urllib.parse.quote_plus(q)}&location=United+States"
               f"&api_key={key}")
        data = get_json(url)
        for j in (data or {}).get("jobs_results", []):
            link = (j.get("share_link")
                    or (j.get("related_links") or [{}])[0].get("link", ""))
            out.append({"title": j.get("title", ""), "url": link,
                        "location": j.get("location", ""),
                        "company": j.get("company_name", "Google Jobs"),
                        "body": j.get("description", ""), "ats": "serpapi"})
    return out


def eawork():
    """80,000 Hours job board (backend.eawork.org public JSON API).

    ~1000 EA-aligned listings incl. AI safety, biosecurity, alt protein.
    """
    # ~1000 records, slower than the shared TIMEOUT — fetch with its own.
    try:
        req = urllib.request.Request(
            "https://backend.eawork.org/api/jobs/",
            headers={"User-Agent": "job-watch/1.0"})
        with urllib.request.urlopen(req, timeout=45) as r:
            data = json.loads(r.read())
    except Exception:
        return None
    out = []
    for j in (data or []):
        locs = j.get("tags_region_country") or j.get("tags_city") or []
        body = " | ".join(filter(None, [
            re.sub(r"<[^>]+>", " ", j.get("description", "")),
            " ".join(j.get("tags_area", [])),
            " ".join(j.get("tags_skill", [])),
            " ".join(j.get("tags_exp_required", [])),
            " ".join(j.get("tags_role_type", [])),
            " ".join(j.get("tags_degree_required", [])),
        ]))
        out.append({
            "title": j.get("title", ""), "ats": "eawork",
            "url": j.get("url_external", ""),
            "location": "; ".join(locs),
            "company": (j.get("company") or {}).get("name", ""),
            "body": body})
    return out


def altprotein():
    """AltProtein.Jobs board (Bubble app; listings render client-side).

    No public data API exposes the listing type, so scrape the rendered DOM
    via headless Chrome. Returns the ~20 newest cards, newest first.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None
    out = []
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True,
                              args=["--disable-blink-features=AutomationControlled"])
        ctx = b.new_context(
            user_agent=("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/130.0.0.0 Safari/537.36"),
            viewport={"width": 1440, "height": 900}, locale="en-US")
        pg = ctx.new_page()
        pg.goto("https://altprotein.jobs/", wait_until="domcontentloaded",
                timeout=40000)
        pg.wait_for_timeout(15000)
        try:
            pg.locator("text=Open Job Board").first.click(timeout=5000)
            pg.wait_for_timeout(10000)
        except Exception:
            pass
        cards = pg.locator(".bubble-r-container[class*=entry-]")
        for i in range(cards.count()):
            c = cards.nth(i)
            try:
                lines = [x.strip() for x in (c.inner_text() or "").split("\n")
                         if x.strip() and x.strip() != "."]
            except Exception:
                continue
            if not any(l.startswith("Posting date:") for l in lines):
                continue
            di = next(k for k, l in enumerate(lines)
                      if l.startswith("Posting date:"))
            title = lines[di - 1] if di >= 1 else "?"
            company = lines[0] if lines else "?"
            location = lines[di + 1] if di + 1 < len(lines) else ""
            level = lines[di + 2] if di + 2 < len(lines) else ""
            url, apply_url = "", ""
            for a in c.locator("a").all():
                try:
                    h = a.get_attribute("href") or ""
                except Exception:
                    continue
                if "/job-details/" in h and not url:
                    url = h.split("?")[0]
                elif (a.inner_text() or "").strip() == "Apply" and not apply_url:
                    apply_url = h
            out.append({"title": title, "company": company,
                        "location": location, "url": url or apply_url,
                        "body": f"{lines[di]} | {level} | "
                                f"{' | '.join(lines[di+1:])} | apply: {apply_url}",
                        "ats": "altprotein"})
        b.close()
    return out


KEY_RE = re.compile("|".join(re.escape(k)
                    for k in WATCHLIST["relevance_keywords"]), re.I)
EXCLUDE_RE = re.compile("|".join(re.escape(k) for k in
                        WATCHLIST.get("exclude_title_keywords", [])), re.I) \
    if WATCHLIST.get("exclude_title_keywords") else None
def _keyword_pat(k):
    """Boundary-aware pattern. \b fails after non-word chars, so a flag like
    'sr.' never matched 'Sr. ' under \b(...)\b. Use lookarounds instead."""
    pat = re.escape(k)
    pre = r"\b" if k[0].isalnum() else r"(?<!\w)"
    post = r"\b" if k[-1].isalnum() else r"(?!\w)"
    return pre + pat + post


SEN_RE = re.compile("|".join(
    _keyword_pat(k) for k in WATCHLIST["seniority_flags"]), re.I)
LOC_RE = re.compile("|".join(
    r"\b" + re.escape(k) + r"\b"
    for k in WATCHLIST.get("preferred_locations", [])), re.I) \
    if WATCHLIST.get("preferred_locations") else None


DOMAIN_RE = re.compile("|".join(re.escape(k) for k in
                       WATCHLIST.get("domain_keywords", [])), re.I) \
    if WATCHLIST.get("domain_keywords") else None
ANIMAL_RE = re.compile("|".join(re.escape(k) for k in
                       WATCHLIST.get("animal_keywords", [])), re.I) \
    if WATCHLIST.get("animal_keywords") else None
INTENSITY_RE = re.compile("|".join(re.escape(k) for k in
                          WATCHLIST.get("intensity_keywords", [])), re.I) \
    if WATCHLIST.get("intensity_keywords") else None
ETHICS = {k.lower(): v for k, v in WATCHLIST.get("ethics", {}).items()}
YEARS_RE = re.compile(r"(\d+)\+?\s*(?:or more\s+)?years?", re.I)
PHD_RE = re.compile(r"ph\.?d\.?", re.I)
TAG_RE = re.compile(r"<[^>]+>")


def score(job):
    """Return (relevant, senior, loc_match, domain_hits, level_hint)."""
    title = job["title"]
    relevant = bool(KEY_RE.search(title)) and not (
        EXCLUDE_RE and EXCLUDE_RE.search(title))
    senior = bool(SEN_RE.search(title))
    loc_match = bool(LOC_RE and LOC_RE.search(job.get("location", "")))

    body = TAG_RE.sub(" ", job.get("body", ""))
    hits = sorted({m.lower() for m in DOMAIN_RE.findall(body)})[:6] \
        if DOMAIN_RE else []

    years = [int(y) for y in YEARS_RE.findall(body) if int(y) <= 15]
    level = []
    if years:
        level.append(f"{max(years)}+ yrs")
    if PHD_RE.search(body):
        phd_ctx = body[max(0, PHD_RE.search(body).start() - 100):
                       PHD_RE.search(body).end() + 100].lower()
        level.append("PhD preferred" if "prefer" in phd_ctx or
                     "or equivalent" in phd_ctx else "PhD")
    return relevant, senior, loc_match, hits, level


def flags_for(job):
    """Ethics and intensity annotation flags shown in the digest.

    Ethics comes from a per-company classification in watchlist.json
    (aligned/clean/gray/red on animal-testing exposure). Body regexes
    catch in-vivo language and grind-culture tells per posting.
    """
    fl = []
    comp = job.get("company", "").lower()
    for key, v in ETHICS.items():
        if key in comp:
            fl.append(f"ethics:{v.split('|')[0].strip()}")
            break
    body = TAG_RE.sub(" ", job.get("body", ""))
    if ANIMAL_RE and ANIMAL_RE.search(body):
        fl.append("in vivo in JD")
    if INTENSITY_RE and INTENSITY_RE.search(body):
        fl.append("intensity tells")
    return fl


def notify(count, new_relevant_titles, digest_path):
    hook = os.environ.get("JOB_WATCH_WEBHOOK", "")
    if hook and count:
        payload = json.dumps({
            "text": f"job-watch: {count} new relevant posting(s)",
            "digest": str(digest_path),
            "titles": new_relevant_titles[:10]}).encode()
        try:
            urllib.request.urlopen(urllib.request.Request(
                hook, data=payload,
                headers={"Content-Type": "application/json"}),
                timeout=TIMEOUT)
        except Exception:
            pass
    if os.environ.get("JOB_WATCH_NOTIFY", "1") == "0" or count == 0:
        return
    if sys.platform == "darwin":
        subprocess.run(
            ["osascript", "-e",
             f'display notification "{count} new relevant posting(s)" '
             f'with title "job-watch"'], check=False)
    else:
        cmd = (["omarchy", "notification", "send", "job-watch",
                f"{count} new relevant posting(s)"]
               if shutil.which("omarchy")
               else ["notify-send", "job-watch",
                     f"{count} new relevant posting(s)"])
        subprocess.run(cmd, check=False)


def main():
    show_all = "--all" in sys.argv
    quiet = "--quiet" in sys.argv
    if "--probe" in sys.argv:
        with ThreadPoolExecutor(max_workers=10) as ex:
            for fut in as_completed(
                    {ex.submit(discover_company, c): c
                     for c in WATCHLIST["companies"]}):
                r = fut.result()
                board = (f"{r['ats']}:{r['slug']} ({len(r['jobs'])} jobs)"
                         if r["ats"] else "no board found")
                print(f"{r['name']:25} {board}")
        return

    all_jobs, probed = [], set()
    with ThreadPoolExecutor(max_workers=10) as ex:
        futs = {ex.submit(discover_company, c): c
                for c in WATCHLIST["companies"]}
        for fut in as_completed(futs):
            r = fut.result()
            all_jobs.extend(r["jobs"])
            if r["ats"]:
                probed.add(r["name"])

    for source, fn in (("zintellect", zintellect),
                       ("adzuna", adzuna), ("serpapi", serpapi),
                       ("altprotein", altprotein), ("eawork", eawork)):
        try:
            jobs = fn()
            if jobs:
                all_jobs.extend(jobs)
            elif jobs is None and not quiet:
                print(f"[{source}] skipped (no API key)", file=sys.stderr)
        except Exception as e:
            print(f"[{source}] error: {e}", file=sys.stderr)

    today = date.today().isoformat()
    current_urls = {j["url"] for j in all_jobs if j["url"]}
    new_jobs = []
    for j in all_jobs:
        if not j["url"]:
            continue
        if j["url"] in SEEN:
            SEEN[j["url"]]["last_seen"] = today
        else:
            SEEN[j["url"]] = {"first_seen": today, "last_seen": today}
            new_jobs.append(j)

    # A posting is closed if its company's board answered this run and
    # the posting is absent. Boards that failed to answer are skipped to
    # avoid mass false-closures on transient errors.
    closed = [{"title": m.get("title", url), "url": url,
               "company": m.get("company", "?")}
              for url, m in SEEN.items()
              if url not in current_urls
              and m.get("source") == "watchlist"
              and m.get("company") in probed]
    for url, m in list(SEEN.items()):
        if url not in current_urls and m.get("last_seen", today) < today \
                and (date.today() - date.fromisoformat(m["last_seen"])).days > STALE_SEEN_DAYS:
            del SEEN[url]

    for j in all_jobs:
        if j["url"] in SEEN and "title" not in SEEN[j["url"]]:
            SEEN[j["url"]].update({"title": j["title"], "company": j["company"],
                                   "source": "watchlist" if j["ats"] in PROBES else j["ats"]})

    # New URLs that closely match a just-closed posting at the same
    # company are probable relists, not new roles.
    try:
        from repost import find_reposts
        reposts = find_reposts(new_jobs, closed)
    except Exception:
        reposts = {}

    tmp = SEEN_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(SEEN, indent=1, sort_keys=True))
    os.replace(tmp, SEEN_PATH)

    since = None
    for i, a in enumerate(sys.argv):
        if a == "--since" and i + 1 < len(sys.argv):
            since = sys.argv[i + 1]
    if since:
        report = [j for j in all_jobs
                  if SEEN.get(j["url"], {}).get("first_seen", "") >= since]
    elif show_all:
        report = all_jobs
    else:
        report = new_jobs
    relevant = [(j, *score(j)) for j in report]
    relevant = [x for x in relevant if x[1]]
    # Ordering: attainable first (no seniority flag), local/remote first,
    # then most domain-keyword overlap, then alpha by company.
    relevant.sort(key=lambda x: (x[2], not x[3], -len(x[4]),
                                 x[0]["company"], x[0]["title"]))

    n_new_relevant = sum(1 for j in new_jobs if score(j)[0])

    lines = [f"# Job digest {today}",
             f"New: {len(new_jobs)} ({n_new_relevant} relevant) | "
             f"Open across boards: {len(all_jobs)} | "
             f"Closed since last seen: {len(closed)}", ""]
    lines.append("## New relevant postings\n")
    for j, _, senior, loc_match, hits, level in relevant:
        flags = flags_for(j)
        if j["url"] in reposts:
            flags.insert(0, f"possible repost of {reposts[j['url']][0]}")
        if senior:
            flags.insert(0, "seniority")
        if loc_match:
            flags.insert(0, "location match")
        flag = f" *({', '.join(flags)})*" if flags else ""
        meta = ""
        if level or hits:
            meta = " `" + " · ".join(
                ([", ".join(level)] if level else []) + hits) + "`"
        lines.append(f"- [{j['company']}] [{j['title']}]"
                     f"({j['url']}) | {j.get('location', '')}{flag}{meta}")
    if closed:
        lines += ["", "## Closed since last check\n"]
        lines += [f"- [{c['company']}] {c['title']}" for c in closed[:MAX_CLOSED_SHOWN]]
    lines += ["", "## Manual checks\n"]
    lines += [f"- {u}" for u in WATCHLIST["manual_check_urls"]]

    digest = "\n".join(lines)
    out = HERE / f"digest-{today}.md"
    out.write_text(digest)
    notify(n_new_relevant, [j["title"] for j, *_ in relevant], out)
    if not quiet:
        print(digest)


if __name__ == "__main__":
    main()
