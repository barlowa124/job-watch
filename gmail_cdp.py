"""Read-only Gmail access via the user's signed-in Chromium session.

Uses Chrome DevTools Protocol on 127.0.0.1:9222. Two data paths:

- inbox list: rows scraped from a temporary background tab navigated to
  #inbox — covers read AND unread mail. Gmail's list is virtualized, so
  only the newest ~50 rows are in the DOM; the atom feed is merged in to
  catch unread entries that scrolled past the window.
- bodies: the same kind of temp tab navigated to #all/<thread-hex> — the
  rendered conversation's div.a3s text is the real message body, not the
  ~160-char atom snippet.

Background tabs never take focus, and opening a conversation in one does
not mark it read. Requires: Chromium running with a remote debugging
port — the dedicated headless instance (job-watch-browser.service,
profile ~/.local/share/job-watch/chromium-profile) or any signed-in
Chromium — and an active Gmail login. JOB_WATCH_CDP_PORT overrides the
default 9222.
"""
import datetime
import json
import os
import re
import time
import urllib.request
import xml.etree.ElementTree as ET

CDP_BASE = "http://127.0.0.1:" + os.environ.get("JOB_WATCH_CDP_PORT", "9222")
FEED_URL = "https://mail.google.com/mail/u/0/feed/atom"
GMAIL_HOME = "https://mail.google.com/mail/u/0/"
ATOM_NS = "{http://purl.org/atom/ns#}"

ROW_JS = """JSON.stringify([...document.querySelectorAll('tr.zA')].map(r => {
  const senders = [...r.querySelectorAll('.zF')].map(z => ({
    email: z.getAttribute('email') || '',
    name: z.getAttribute('name') || z.textContent.trim()}));
  const sub = r.querySelector('.bqe') || r.querySelector('.bog');
  const snip = r.querySelector('.y2');
  const d = r.querySelector('td.xW.xY span') || r.querySelector('.bq3');
  const tid = r.querySelector('[data-legacy-thread-id]');
  return {
    id: tid ? tid.getAttribute('data-legacy-thread-id') : '',
    unread: r.classList.contains('zE'),
    senders,
    subject: sub ? sub.textContent.trim() : '',
    snippet: snip ? snip.textContent.trim().replace(/^-\\s*/, '') : '',
    date_title: d ? (d.getAttribute('title') || d.textContent.trim()) : '',
  };
}).filter(r => r.id))"""


def _get_ws():
    import websocket
    tabs = json.load(urllib.request.urlopen(f"{CDP_BASE}/json", timeout=5))
    for t in tabs:
        if t.get("type") == "page" and t.get("url", "").startswith(
                "https://mail.google.com/mail"):
            return websocket.create_connection(
                t["webSocketDebuggerUrl"], timeout=30, suppress_origin=True)
    # no gmail tab open — spawn one on the gmail origin
    req = urllib.request.Request(
        f"{CDP_BASE}/json/new?url={urllib.parse.quote(GMAIL_HOME, safe='')}",
        method="PUT")
    tab = json.load(urllib.request.urlopen(req, timeout=5))
    return websocket.create_connection(
        tab["webSocketDebuggerUrl"], timeout=30, suppress_origin=True)


def _eval_fetch(url):
    ws = _get_ws()
    try:
        expr = f'fetch({json.dumps(url)}).then(r=>r.text())'
        ws.send(json.dumps({
            "id": 1, "method": "Runtime.evaluate",
            "params": {"expression": expr, "awaitPromise": True,
                       "returnByValue": True}}))
        for _ in range(200):
            msg = json.loads(ws.recv())
            if msg.get("id") == 1:
                return msg["result"]["result"].get("value", "")
        return ""
    finally:
        ws.close()


class _Tab:
    """A temporary background tab plus a session for Runtime.evaluate."""

    def __init__(self, url):
        import websocket
        ver = json.load(
            urllib.request.urlopen(f"{CDP_BASE}/json/version", timeout=5))
        self.ws = websocket.create_connection(
            ver["webSocketDebuggerUrl"], timeout=30, suppress_origin=True)
        self._next = 0
        resp = self._call("Target.createTarget",
                          {"url": url, "background": True})
        self.tid = resp["targetId"]
        resp = self._call("Target.attachToTarget",
                          {"targetId": self.tid, "flatten": True})
        self.sid = resp["sessionId"]

    def _call(self, method, params):
        self._next += 1
        self.ws.send(json.dumps(
            {"id": self._next, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == self._next:
                return msg.get("result", {})

    def eval(self, expr):
        self._next += 1
        self.ws.send(json.dumps({
            "id": self._next, "sessionId": self.sid,
            "method": "Runtime.evaluate",
            "params": {"expression": expr, "awaitPromise": True,
                       "returnByValue": True}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == self._next:
                result = msg.get("result", {})
                if result.get("exceptionDetails"):
                    raise RuntimeError(
                        result["exceptionDetails"].get("text", "eval failed"))
                return result.get("result", {}).get("value")

    def wait_for(self, expr, timeout=10.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                if self.eval(expr):
                    return True
            except Exception:
                pass
            time.sleep(0.5)
        return False

    def close(self):
        try:
            self._call("Target.closeTarget", {"targetId": self.tid})
        finally:
            self.ws.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def available():
    try:
        tabs = json.load(urllib.request.urlopen(f"{CDP_BASE}/json", timeout=3))
        return any("mail.google.com" in t.get("url", "") for t in tabs)
    except Exception:
        return False


def _unescape(s):
    return (s or "").replace("&#39;", "'").replace("&quot;", '"') \
        .replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")


def _atom_entries(max_entries=50):
    """Unread inbox entries from the atom feed, newest-first."""
    xml = _eval_fetch(FEED_URL)
    if not xml or "<feed" not in xml:
        return []
    root = ET.fromstring(xml)
    msgs = []
    for e in root.findall(f"{ATOM_NS}entry")[:max_entries]:
        title = _unescape(e.findtext(f"{ATOM_NS}title", ""))
        summary = _unescape(e.findtext(f"{ATOM_NS}summary", ""))
        issued = e.findtext(f"{ATOM_NS}issued", "")
        author = e.find(f"{ATOM_NS}author")
        sender_name = _unescape(author.findtext(f"{ATOM_NS}name", "")) if author is not None else ""
        sender_email = author.findtext(f"{ATOM_NS}email", "") if author is not None else ""
        link = e.find(f"{ATOM_NS}link")
        href = link.get("href", "") if link is not None else ""
        mid = re.search(r"message_id=([0-9a-f]+)", href)
        ts = None
        if issued:
            try:
                ts = datetime.datetime.fromisoformat(
                    issued.replace("Z", "+00:00")).astimezone() \
                    .replace(tzinfo=None)
            except ValueError:
                pass
        msgs.append({
            "id": mid.group(1) if mid else "",
            "ts": ts,
            "sender": f"{sender_name} <{sender_email}>" if sender_email else sender_name,
            "subject": title,
            "body": summary,
        })
    return msgs


def _parse_row_date(title):
    """'Wed, Oct 21, 2026, 7:10 PM' -> datetime, or None when unparseable."""
    for fmt in ("%a, %b %d, %Y, %I:%M %p", "%b %d, %Y, %I:%M %p"):
        try:
            return datetime.datetime.strptime(title, fmt)
        except ValueError:
            continue
    return None


def _row_to_msg(row):
    senders = row.get("senders", [])
    parts = [
        f"{s['name']} <{s['email']}>" if s.get("email") else s.get("name", "")
        for s in senders
    ]
    return {
        "id": row["id"],
        "ts": _parse_row_date(row.get("date_title", "")),
        "sender": ", ".join(dict.fromkeys(p for p in parts if p)),
        "subject": row.get("subject", ""),
        "body": row.get("snippet", ""),
    }


def _inbox_rows():
    """Scrape the rendered inbox list in a temp background tab."""
    with _Tab(GMAIL_HOME + "#inbox") as tab:
        if not tab.wait_for("document.querySelectorAll('tr.zA').length > 0"):
            return []
        return json.loads(tab.eval(ROW_JS) or "[]")


def fetch_messages(hours=72):
    """Inbox entries (read and unread) within the lookback window.

    Sources: DOM rows from a temp #inbox tab plus the atom feed, merged by
    thread id. Entries with an unparseable date are kept — dropping a real
    reply is worse than an extra entry.
    """
    cutoff = datetime.datetime.now() - datetime.timedelta(hours=hours)
    by_id = {}
    try:
        for row in _inbox_rows():
            m = _row_to_msg(row)
            if m["id"]:
                by_id[m["id"]] = m
    except Exception:
        pass
    try:
        for m in _atom_entries():
            by_id.setdefault(m["id"], m)
    except Exception:
        pass
    out = []
    for m in by_id.values():
        if m["ts"] is None or m["ts"] >= cutoff:
            m["date"] = (
                m["ts"].strftime("%Y-%m-%d %H:%M") if m["ts"] else "")
            out.append(m)
    out.sort(key=lambda m: m["date"], reverse=True)
    return out


def fetch_bodies(msgs):
    """Fill msg['body'] with the real message text via a temp background tab.

    Opens each thread at #all/<thread-hex> and extracts div.a3s text.
    Read state is untouched (background tabs never gain focus). Failures
    leave the atom/DOM snippet in place.
    """
    todo = [m for m in msgs if m.get("id")]
    if not todo:
        return
    try:
        tab = _Tab(GMAIL_HOME)
    except Exception:
        return
    try:
        for m in todo:
            try:
                tab.eval(f'location.hash = "#all/{m["id"]}"')
                landed = tab.wait_for(
                    f'!location.hash.includes("{m["id"]}")'
                    ' && document.querySelectorAll("div.a3s").length > 0',
                    timeout=8)
                if not landed:
                    landed = tab.wait_for(
                        'document.querySelectorAll("div.a3s").length > 0',
                        timeout=4)
                if not landed:
                    continue
                text = tab.eval(
                    '[...document.querySelectorAll("div.a3s")]'
                    '.map(d => d.textContent).join("\\n")')
                if text:
                    m["body"] = " ".join(text.split())[:4000]
            except Exception:
                continue
    finally:
        tab.close()


if __name__ == "__main__":
    import sys
    for m in fetch_messages(int(sys.argv[1]) if len(sys.argv) > 1 else 72):
        print(f"{m['date']}  {m['sender'][:35]:35}  {m['subject'][:70]}")
