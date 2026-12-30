#!/usr/bin/env python3
"""FreeAI Radar collector — public, no-auth sources for free AI / dev-infra offers.

Usage:
  python3 collect.py [--config sources.json] [--hours 30] [--seen seen.json] [--out candidates.json]
"""
import argparse
import gzip
import html as htmllib
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36")

STRONG = re.compile(r"free|gratis|gratuito|gratuit|gr[aá]tis|無料|免费|免費|무료|kostenlos|бесплатн", re.I)
OFFER = re.compile(r"credit|token|trial|giveaway|coupon|promo|student|hackathon|upgrade|waitlist|launch|"
                   r"tier|plan|额度|クレジット|试用|試用|お試し|essai|beca|استضافة|مجان|حصة", re.I)
NOCARD = re.compile(r"no\s*(credit\s*)?card|without\s*(a\s*)?(credit\s*)?card|card\s*(is\s*)?not\s*required|"
                    r"no\s*billing|无需信用卡|不用信用卡|免绑卡|無需信用卡|カード.{0,6}(不要|登録不要|なし)|"
                    r"sans\s*carte|sin\s*tarjeta|sem\s*cart[aã]o|بدون\s*بطاقة", re.I)


def score(text):
    s = 0
    if STRONG.search(text):
        s += 2
    if OFFER.search(text):
        s += 2
    if NOCARD.search(text):
        s += 3
    return s


def norm(u):
    try:
        u = str(u).strip()
        u = re.sub(r"^https?://(www\.)?", "", u, flags=re.I)
        u = re.sub(r"[?&](utm_[^=&]+|ref|fbclid|gclid)=[^&#]*", "", u)
        u = re.sub(r"\.html?$", "", u)
        return u.lower().rstrip("/")
    except Exception:
        return str(u).lower()


def decode(s):
    t = re.sub(r"<[^>]+>", " ", s or "")
    t = htmllib.unescape(t)
    return re.sub(r"\s+", " ", t).strip()


def lang_of(t):
    if re.search(r"[\u3040-\u30ff]", t):
        return "ja"
    if re.search(r"[\uac00-\ud7af]", t):
        return "ko"
    if re.search(r"[\u4e00-\u9fff]", t):
        return "zh"
    if re.search(r"[\u0600-\u06ff]", t):
        return "ar"
    return "en"


def fetch(url, timeout=15, headers=None):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "*/*",
        "Accept-Encoding": "gzip",
        **(headers or {}),
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        return raw.decode("utf-8", "replace")


def fetch_json(url, timeout=15, headers=None):
    return json.loads(fetch(url, timeout, headers))


class Sink:
    def __init__(self, seen):
        self.seen = seen
        self.items = {}
        self.dropped_seen = 0

    def add(self, title, url, source, published_at=None, snippet="", meta=None, lang=None):
        if not url:
            return
        key = norm(url)
        if not key:
            return
        if key in self.seen:
            self.dropped_seen += 1
            return
        text = f"{title} {snippet}"
        sc = score(text)
        if sc < 2:
            return
        prev = self.items.get(key)
        cand = {
            "key": key, "title": decode(title)[:200], "url": url, "source": source,
            "lang": lang or lang_of(text), "published_at": published_at,
            "snippet": decode(snippet)[:320], "score": sc, "meta": meta or {},
        }
        if prev is None or prev["score"] < sc:
            self.items[key] = cand


def src_hackernews(cfg, sink, since_ms):
    n = 0
    for q in cfg.get("hn_queries", []):
        try:
            d = fetch_json("https://hn.algolia.com/api/v1/search_by_date?query=%s&tags=story&hitsPerPage=15"
                           "&numericFilters=created_at_i>%d" % (urllib.parse.quote(q), since_ms // 1000), 12)
        except Exception:
            continue
        for h in d.get("hits", []):
            sink.add(h.get("title") or "", h.get("url") or "https://news.ycombinator.com/item?id=%s" % h.get("objectID"),
                     "hackernews", h.get("created_at"), h.get("story_text") or "",
                     {"points": h.get("points"), "comments": h.get("num_comments"), "query": q})
            n += 1
    return n


def src_github(cfg, sink, since_ms):
    n = 0
    since = time.strftime("%Y-%m-%d", time.gmtime(since_ms / 1000))
    for q in cfg.get("github_queries", []):
        url = ("https://api.github.com/search/repositories?q=%s&sort=stars&order=desc&per_page=8"
               % urllib.parse.quote(f"{q} pushed:>={since}"))
        try:
            d = fetch_json(url, 12, {"Accept": "application/vnd.github+json"})
        except Exception:
            continue
        for r in d.get("items", []):
            sink.add("%s — %s" % (r.get("full_name"), r.get("description") or ""), r.get("html_url"), "github",
                     r.get("pushed_at"), "%s ★%s lang:%s" % (r.get("description") or "", r.get("stargazers_count"), r.get("language")),
                     {"stars": r.get("stargazers_count"), "query": q})
            n += 1
        time.sleep(0.7)
    return n


def src_curated(cfg, sink, since_ms, state_file):
    n = 0
    state = {}
    if os.path.exists(state_file):
        try:
            state = json.load(open(state_file))
        except Exception:
            state = {}
    changed = []
    new_state = dict(state)
    for item in cfg.get("curated", []):
        repo = item if isinstance(item, str) else item.get("repo")
        fname = (item.get("file") if isinstance(item, dict) else None) or "README.md"
        body = None
        for br in ("main", "master"):
            try:
                body = fetch("https://raw.githubusercontent.com/%s/%s/%s" % (repo, br, fname), 20)
                break
            except Exception:
                continue
        if not body:
            changed.append({"repo": repo, "error": "not fetched"})
            continue
        h = "%d:%s" % (len(body), hex(sum((i + 1) * ord(c) for i, c in enumerate(body[:5000])) & 0xFFFFFFFF))
        new_state[repo] = h
        if state.get(repo) != h:
            changed.append({"repo": repo, "changed": True, "bytes": len(body)})
        count = 0
        for line in body.split("\n"):
            if count >= 25:
                break
            if not re.search(r"free|no credit card|无需|無料|gratuit|gratis", line, re.I):
                continue
            m = re.search(r"\[([^\]]{2,90})\]\((https?://[^)\s]+)\)", line)
            if not m or score(line) < 4:
                continue
            sink.add(m.group(1), m.group(2), "curated:" + repo, None, line, {"list": repo})
            count += 1
            n += 1
    try:
        json.dump(new_state, open(state_file, "w"), indent=1)
    except Exception:
        pass
    if changed:
        sys.stderr.write("curated-changed: %s\n" % json.dumps(changed, ensure_ascii=False))
    return n


def src_devto(cfg, sink, since_ms):
    n = 0
    for tag in cfg.get("devto_tags", []):
        try:
            d = fetch_json("https://dev.to/api/articles?tag=%s&per_page=20" % urllib.parse.quote(tag), 12)
        except Exception:
            continue
        for a in d or []:
            sink.add(a.get("title"), a.get("url"), "dev.to", a.get("published_at"), a.get("description") or "",
                     {"reactions": a.get("public_reactions_count"), "tags": a.get("tag_list")})
            n += 1
    return n


def src_producthunt(cfg, sink, since_ms):
    try:
        xml = fetch("https://www.producthunt.com/feed", 12)
    except Exception:
        return 0
    n = 0
    for e in xml.split("<entry>")[1:]:
        title = decode((re.search(r"<title>(.*?)</title>", e, re.S) or [None, ""])[1])
        link = (re.search(r'<link[^>]*href="([^"]+)"', e) or [None, ""])[1].strip()
        summary = decode((re.search(r"<content[^>]*>(.*?)</content>", e, re.S) or [None, ""])[1])
        pub = (re.search(r"<published>(.*?)</published>", e) or [None, None])[1]
        if not link:
            continue
        sink.add(title, link, "producthunt", pub, summary, {})
        n += 1
    return n


def src_qiita(cfg, sink, since_ms):
    n = 0
    for q in cfg.get("qiita_queries", []):
        try:
            d = fetch_json("https://qiita.com/api/v2/items?query=%s&per_page=10&sort=created"
                           % urllib.parse.quote(q), 12)
        except Exception:
            continue
        for a in d or []:
            sink.add(a.get("title"), a.get("url"), "qiita", a.get("created_at"), (a.get("body") or "")[:300],
                     {"tags": [t.get("name") for t in a.get("tags", [])], "query": q})
            n += 1
    return n


def src_zenn(cfg, sink, since_ms):
    try:
        d = fetch_json("https://zenn.dev/api/articles?order=daily&count=40", 12)
    except Exception:
        return 0
    n = 0
    for a in d.get("articles", []):
        url = a.get("path") or "/%s/articles/%s" % ((a.get("user") or {}).get("username", ""), a.get("slug"))
        sink.add(a.get("title"), "https://zenn.dev" + url, "zenn", a.get("published_at"),
                 ",".join([(t.get("display_name") or t.get("name") or "") for t in a.get("topics", [])]), {})
        n += 1
    return n


def src_v2ex(cfg, sink, since_ms):
    try:
        d = fetch_json("https://www.v2ex.com/api/topics/latest.json", 12)
    except Exception:
        return 0
    n = 0
    for t in d or []:
        pub = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t.get("created", 0))) if t.get("created") else None
        sink.add(t.get("title"), t.get("url"), "v2ex", pub, t.get("content") or "", {"node": (t.get("node") or {}).get("title")})
        n += 1
    return n


def src_mastodon(cfg, sink, since_ms):
    n = 0
    for tag in cfg.get("mastodon_tags", []):
        try:
            d = fetch_json("https://mastodon.social/api/v1/timelines/tag/%s?limit=15" % urllib.parse.quote(tag), 12)
        except Exception:
            continue
        for s in d or []:
            acct = (s.get("account") or {}).get("acct", "")
            text = decode(s.get("content") or "")
            sink.add(("@" + acct + ": " if acct else "") + text[:140], s.get("url"), "mastodon", s.get("created_at"),
                     text[:300], {"tag": tag})
            n += 1
    return n


def src_telegram(cfg, sink, since_ms):
    n = 0
    for ch in cfg.get("telegram_channels", []):
        try:
            page = fetch("https://t.me/s/%s" % urllib.parse.quote(ch), 12)
        except Exception:
            continue
        for b in page.split('class="tgme_widget_message_wrap')[1:]:
            m = re.search(r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', b, re.S)
            text = decode(m.group(1)) if m else ""
            dt = (re.search(r'datetime="([^"]+)"', b) or [None, None])[1]
            post = (re.search(r'data-post="([^"]+)"', b) or [None, None])[1]
            if not text or not post:
                continue
            if dt and time.mktime(time.strptime(dt[:19], "%Y-%m-%dT%H:%M:%S")) * 1000 < since_ms:
                continue
            sink.add(text[:140], "https://t.me/%s" % post, "telegram", dt, text[:300], {"channel": ch})
            n += 1
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(HERE, "sources.json"))
    ap.add_argument("--hours", type=float, default=None)
    ap.add_argument("--seen", default=None)
    ap.add_argument("--state", default=os.path.join(HERE, "state.json"))
    ap.add_argument("--out", default=None)
    ap.add_argument("--limit", type=int, default=180)
    a = ap.parse_args()

    cfg = json.load(open(a.config))
    hours = a.hours if a.hours is not None else float(cfg.get("window_hours", 30))
    since_ms = time.time() * 1000 - hours * 3600_000

    seen = set()
    if a.seen and os.path.exists(a.seen):
        try:
            for e in json.load(open(a.seen)):
                if isinstance(e, dict) and e.get("key"):
                    seen.add(e["key"])
                elif isinstance(e, str):
                    seen.add(norm(e))
        except Exception:
            pass

    sink = Sink(seen)
    jobs = [
        ("hackernews", lambda: src_hackernews(cfg, sink, since_ms)),
        ("github", lambda: src_github(cfg, sink, since_ms)),
        ("curated", lambda: src_curated(cfg, sink, since_ms, a.state)),
        ("dev.to", lambda: src_devto(cfg, sink, since_ms)),
        ("producthunt", lambda: src_producthunt(cfg, sink, since_ms)),
        ("qiita", lambda: src_qiita(cfg, sink, since_ms)),
        ("zenn", lambda: src_zenn(cfg, sink, since_ms)),
        ("v2ex", lambda: src_v2ex(cfg, sink, since_ms)),
        ("mastodon", lambda: src_mastodon(cfg, sink, since_ms)),
        ("telegram", lambda: src_telegram(cfg, sink, since_ms)),
    ]
    sources = []
    with ThreadPoolExecutor(max_workers=10) as ex:
        futs = [(name, ex.submit(fn)) for name, fn in jobs]
        for name, fut in futs:
            t0 = time.time()
            try:
                found = fut.result()
                sources.append({"name": name, "ok": True, "found": found})
            except Exception as e:
                sources.append({"name": name, "ok": False, "error": str(e)[:160]})

    cands = sorted(sink.items.values(), key=lambda c: (-c["score"], str(c.get("published_at") or ""), ), reverse=False)
    cands.sort(key=lambda c: str(c.get("published_at") or ""), reverse=True)
    cands.sort(key=lambda c: c["score"], reverse=True)
    payload = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "window_hours": hours,
        "sources": sources,
        "dropped_already_seen": sink.dropped_seen,
        "total_scored": len(sink.items),
        "candidates": cands[: a.limit],
    }
    out = json.dumps(payload, ensure_ascii=False, indent=1)
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        open(a.out, "w").write(out)
    else:
        print(out)
    sys.stderr.write("\n[collect] %d/%d candidates | %s\n" % (
        len(payload["candidates"]), payload["total_scored"],
        " ".join("%s:%s" % (s["name"], s["found"] if s["ok"] else "ERR") for s in sources)))


if __name__ == "__main__":
    import urllib.parse
    main()
