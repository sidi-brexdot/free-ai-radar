#!/usr/bin/env python3
"""FreeAI Radar — self-contained daily pipeline (no LLM, no Capy credits needed).

collect -> filter -> verify (fetch provider page, look for no-card wording) -> report -> ledger -> dashboard
Optional delivery: Telegram, when TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are set.

Usage: python3 pipeline.py --drive ~/.capy/drive/project-freeaidayli [--hours 32] [--verify 25] [--out report.md]
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import collect as C  # noqa: E402

NOCARD_PAT = re.compile(
    r"no\s+credit\s*card(\s+required)?|without\s+(a\s+)?credit\s*card|credit\s*card\s+(is\s+)?not\s+required|"
    r"no\s+card\s+(required|needed)|无需信用卡|无需绑定信用卡|不用信用卡|免绑卡|無需信用卡|"
    r"カード(情報)?(の)?(登録|入力)?(不要|なし|は不要)|クレジットカード不要|sans\s+carte\s+bancaire|"
    r"sin\s+tarjeta|sem\s+cart[aã]o|بدون\s+بطاقة", re.I)

CATEGORY_RULES = [
    ("coding", r"cline|codex|copilot|cursor|windsurf|aider|code\s*assist|coding|vibe\s*cod|ide|agent|devin|"
               r"lovable|bolt\.new|replit|codewhisperer|continue\.dev|qodo|tabnine|sourcegraph|openhands|"
               r"وكلاء|编程|コーディング"),
    ("gpu", r"\bgpu\b|colab|kaggle|notebook|\bh200\b|\ba100\b|\bh100\b|\bt4\b|cuda|vram|inference\s+endpoint|"
            r"hugging\s*face\s*spaces|modded\s*nanogpt"),
    ("database", r"postgres|mysql|mongo|redis|supabase|neon\b|turso|database|\bdb\b|sqlite|\bkv\b|object\s*storage|"
                 r"upstash|planetscale|cockroach|aiven|数据|数据库|データベース|base\s+de\s+donn"),
    ("hosting", r"\bhost\w*|deploy|\bpages\b|workers|vercel|netlify|railway|\brender\b|fly\.io|deno\s*deploy|"
                r"serverless|\bvps\b|cloud\s*run|digitalocean|linode|static\s*site|استضافة|托管|ホスティング|hébergement|alojamiento"),
    ("ai-api", r"\bapi\b|\bllm\b|tokens?|credits?|gemini|groq|openrouter|cerebras|mistral|cohere|deepgram|"
               r"assemblyai|elevenlabs|\btts\b|\bstt\b|whisper|embedding|openai|anthropic|claude|\bgpt\b|"
               r"qwen|deepseek|zhipu|glm|siliconflow|接口|额度|クレジット|额度|créditos"),
]
CAT_AR = {"ai-api": "واجهات الذكاء الاصطناعي والأرصدة", "coding": "وكلاء البرمجة", "hosting": "الاستضافة",
          "database": "قواعد البيانات", "gpu": "وحدات GPU ودفاتر", "devtools": "أدوات المطورين"}
BLOCK = re.compile(r"privacy policy|terms of (service|use)|^live terms$|^terms$|^pricing$|^login$|^sign\s*in$|"
                   r"^docs?$|^documentation$|^github$|^readme$|^license$|^contribut|^back to top$|^source$|"
                   r"^website$|^link$|^tiers?$|^models?$|^requirements?$|^status$|^searchable directory$|"
                   r"^free-tier rules$|^check each model|^cheapllm|changelog", re.I)


def category(text):
    for name, pat in CATEGORY_RULES:
        if re.search(pat, text, re.I):
            return name
    return "devtools"


def clean(s):
    s = re.sub(r"\*\*|__|\*|~~", "", s or "")
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", s)
    s = re.sub(r"\s{2,}", " ", s).strip(" -|·")
    return s


_ar_cache_path = None
_ar_cache = {}


def to_ar(text):
    """Translate a short description to Arabic (free Google endpoint), cached on disk."""
    if not text or text == "—":
        return text
    key = hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]
    if key in _ar_cache and _ar_cache[key]:
        return _ar_cache[key]
    out = ""
    for attempt in range(3):
        try:
            url = "https://translate.googleapis.com/translate_a/single?" + urllib.parse.urlencode(
                {"client": "gtx", "sl": "auto", "tl": "ar", "dt": "t", "q": text})
            res = json.loads(C.fetch(url, 12))
            out = "".join(seg[0] for seg in res[0] if seg and seg[0]).strip()
            if out:
                break
        except Exception:
            pass
        time.sleep(1.5 * (attempt + 1))
    if out:
        _ar_cache[key] = out
    return out or text


MODEL_RE = re.compile(
    r"(?:[\w.\-]+/)?(gpt-[0-9o][\w.\-]*|o[1-4]-(?:mini|pro|preview)|claude-[\w.\-]+|gemini-[\w.\-]+|"
    r"gemma-[\w.\-]+|llama-?[0-9][\w.\-]*|qwen[0-9][\w.\-]*|qwen-?[a-z0-9][\w.\-]*|"
    r"deepseek-[\w.\-]+|mistral-[\w.\-]+|mixtral[\w.\-]*|phi-[0-9][\w.\-]*|grok-[\w.\-]+|"
    r"kimi-[\w.\-]+|glm-[0-9][\w.\-]*|command-[\w.\-]+|nova-[\w.\-]+|sonar[\w.\-]*|"
    r"whisper[\w.\-]*|flux[\w.\-]*|stable-diffusion[\w.\-]*|text-embedding-[\w.\-]+|"
    r"deepgram-[\w.\-]+|eleven[\w.\-]*|llama-[\w.\-]+|cerebras-[\w.\-]+)", re.I)


KNOWN_ORGS = {"meta-llama", "x-ai", "mistralai", "deepseek", "openai", "google", "qwen", "nvidia", "moonshotai",
              "cohere", "anthropic", "microsoft", "amazon", "perplexity", "nousresearch", "liquid", "z-ai", "thudm",
              "baichuan", "01-ai", "ai21", "alibaba", "ibm-granite", "sambanova", "groq", "together", "zhipu"}
FAMILY_WORDS = ("gpt", "claude", "gemini", "gemma", "llama", "qwen", "deepseek", "mistral", "mixtral", "phi", "grok",
                "kimi", "glm", "command", "nova", "sonar", "whisper", "flux", "stable-diffusion", "text-embedding",
                "minimax", "ernie", "hunyuan", "doubao", "seed", "coder", "embed", "rerank")


def extract_models(text):
    found, order = {}, []
    for m in MODEL_RE.finditer(text or ""):
        raw = m.group(0).strip(".,;:`)\"'")
        raw = raw.split(":")[0].rstrip("-")
        if "/" in raw:
            org, _, name = raw.partition("/")
            if org.lower() not in KNOWN_ORGS:
                raw = name
        low = raw.lower()
        if len(raw) < 4 or len(raw) > 48:
            continue
        fam = next((f for f in FAMILY_WORDS if low.startswith(f)), None)
        if not fam:
            continue
        rest = low[len(fam):]
        if rest and rest[0] not in "-.0123456789":
            continue
        if rest or fam in ("gpt", "o1", "o3", "o4"):
            if not any(ch.isdigit() for ch in raw) and fam not in ("whisper", "flux", "sonar"):
                continue
        if "_" in low or re.search(r"\.(svg|png|jpe?g|js|css|json|woff2?)$", low) or re.search(r"[a-z]{2,}[0-9a-f]{6,}", low):
            continue
        if any(b in low for b in ("how-", "alternative", "compare", "models/", "docs/", "blog/")):
            continue
        if low.endswith("-for-free") or low.startswith(("eleven", "deepgram")):
            continue
        ikey = re.sub(r"[^a-z0-9]", "", low)
        if ikey in found:
            prev = found[ikey]
            if ("." in raw and "." not in prev) or sum(c.isupper() for c in raw) > sum(c.isupper() for c in prev):
                found[ikey] = raw
            continue
        found[ikey] = raw
        order.append(ikey)
    return [found[k] for k in order][:6]


def verify(url):
    """Fetch the provider page, check for a no-card statement and list the free models it names."""
    try:
        page = C.fetch(url, 10)[:400000]
    except Exception:
        return {"card": "❓", "models": []}
    card = "❓"
    if NOCARD_PAT.search(page):
        card = "✅"
    elif re.search(r"credit\s*card\s+(is\s+)?required|card\s+required|يجب.*بطاقة|要信用卡|カードが必要", page, re.I):
        card = "💳"
    return {"card": card, "models": extract_models(page)}


OFFER_PHRASE = re.compile(
    r"(free|gratis|gratuito|gratuit|無料|免费|免費|무료|kostenlos)[^.|]{0,55}"
    r"(credit|token|tier|trial|plan|\bapi\b|hosting|database|gpu|server|quota|usage|limit|额度|クレジット|試用|offer|giveaway|forever|always)"
    r"|(credit|token|tier|trial|api key)[^.|]{0,45}(free|gratis|gratuito|gratuit|無料|免费|免費|무료)", re.I)

SOURCE_AR = {"curated": "قائمة مرجعية", "github": "GitHub", "hackernews": "Hacker News", "dev.to": "Dev.to",
            "producthunt": "Product Hunt", "qiita": "Qiita (يابان)", "zenn": "Zenn (يابان)", "v2ex": "V2EX (الصين)",
            "mastodon": "Mastodon", "telegram": "تيليجرام"}

NOISE = re.compile(r"free game|game codes?|genshin|promo code|giveaway|discount|coupon|voucher|referral|"
                   r"\.gam(e|ing)\b|magical kitties|CDK|住宅 IP|送 10 个", re.I)


def pretty_title(t):
    t = clean(t)
    if " — " in t:
        t = t.split(" — ")[0]
    t = re.sub(r"^(Show HN|Tell HN):\s*", "", t).strip()
    return t[:70]


def describe(c):
    s = clean(c.get("snippet") or "")
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    if " - " in s:
        s = s.split(" - ", 1)[1]
    s = s.replace(" / ", " · ").replace("`", "").strip(" ·-")
    return (s[:150] + "…") if len(s) > 150 else s


def keep(c):
    src = c["source"].split(":")[0]
    text = clean(c["title"]) + " " + clean(c.get("snippet") or "")
    if len(clean(c["title"])) < 3 or "](" in c["title"]:
        return False
    if NOISE.search(text):
        return False
    if src == "curated":
        if c["source"] == "curated:ripienaar/free-for-dev" and c["cat"] == "devtools":
            return False
        return True
    need = {"v2ex": 5, "mastodon": 5, "hackernews": 4, "dev.to": 4, "producthunt": 4, "qiita": 4, "zenn": 4, "github": 4}.get(src, 4)
    if c["score"] < need:
        return False
    return bool(OFFER_PHRASE.search(text))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--drive", default=os.path.join(os.path.expanduser("~"), ".capy", "drive", "project-freeaidayli"))
    ap.add_argument("--hours", type=float, default=32)
    ap.add_argument("--verify", type=int, default=20, help="how many candidates to open for a no-card check")
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    drive = os.path.expanduser(a.drive)
    work = os.path.join(os.path.expanduser("~"), ".capy", "work", "radar")
    os.makedirs(work, exist_ok=True)
    cand_path = os.path.join(work, "candidates.json")
    seen_path = os.path.join(drive, "radar", "seen.json")
    state_path = os.path.join(drive, "radar", "state.json")

    cmd = [sys.executable, os.path.join(HERE, "collect.py"), "--hours", str(a.hours), "--seen", seen_path,
           "--state", state_path, "--out", cand_path, "--limit", "150"]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    sys.stderr.write(proc.stderr[-800:])
    data = json.load(open(cand_path))
    cands = [c for c in data["candidates"] if not BLOCK.search(clean(c["title"]))]
    for c in cands:
        c["cat"] = category(f"{c['title']} {c['snippet']} {c['url']}")
    cands = [c for c in cands if keep(c)]
    # prefer fresh + high score, at most 6 per category
    cands.sort(key=lambda c: (c["score"], str(c.get("published_at") or "")), reverse=True)
    picked, percat = [], {}
    for c in cands:
        if percat.get(c["cat"], 0) >= 8:
            continue
        picked.append(c)
        percat[c["cat"]] = percat.get(c["cat"], 0) + 1
        if len(picked) >= a.limit:
            break

    with ThreadPoolExecutor(max_workers=8) as ex:
        verdicts = list(ex.map(lambda c: verify(c["url"]), picked[: a.verify]))
    for c, v in zip(picked[: a.verify], verdicts):
        c["card"] = v["card"]
        c["models"] = v["models"]
    for c in picked[a.verify:]:
        c["card"] = "❓"
        c["models"] = []
    for c in picked:
        if not c.get("models"):
            c["models"] = extract_models(c.get("snippet") or "")

    global _ar_cache, _ar_cache_path
    _ar_cache_path = os.path.join(drive, "radar", "ar_cache.json")
    if os.path.exists(_ar_cache_path):
        try:
            _ar_cache = json.load(open(_ar_cache_path, encoding="utf-8"))
        except Exception:
            _ar_cache = {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        descs = list(ex.map(lambda c: to_ar(describe(c) or "—"), picked))
    for c, d in zip(picked, descs):
        c["desc_ar"] = d
    try:
        json.dump(_ar_cache, open(_ar_cache_path, "w", encoding="utf-8"), ensure_ascii=False)
    except Exception:
        pass

    today = time.strftime("%Y-%m-%d", time.gmtime())
    lines = [f"# تقرير العروض المجانية — {today}", "",
             f"> جولة آلية · نافذة {int(a.hours)} ساعة · {data['total_scored']} مرشحاً مُقيّماً · {len(picked)} عرضاً "
             f"بعد التصفية · تم فتح {min(a.verify, len(picked))} صفحة مزوّد للتحقق من شرط البطاقة",
             "",
             "## الخلاصة", ""]
    for cat in ["ai-api", "coding", "hosting", "database", "gpu", "devtools"]:
        n = sum(1 for c in picked if c["cat"] == cat)
        if n:
            lines.append(f"- **{CAT_AR[cat]}**: {n} عرضاً")
    verified = sum(1 for c in picked if c.get("card") == "✅")
    lines += [f"- بطاقة: ✅ بلا بطاقة (مؤكد من صفحة المزوّد) = {verified} · ❓ غير مؤكد = {len(picked) - verified}", ""]

    for cat in ["ai-api", "coding", "hosting", "database", "gpu", "devtools"]:
        rows = [c for c in picked if c["cat"] == cat]
        if not rows:
            continue
        lines += [f"## {CAT_AR[cat]}", "",
                  "| العرض | ما تحصل عليه | النماذج المتاحة | بطاقة بنكية | المصدر | اللغة |",
                  "|---|---|---|---|---|---|"]
        for c in rows:
            title = pretty_title(c["title"])
            snippet = (c.get("desc_ar") or describe(c) or "—").replace("|", "/")
            if len(snippet) > 170:
                snippet = snippet[:170].rsplit(" ", 1)[0] + "…"
            models = "، ".join(f"`{m}`" for m in c.get("models", [])[:6]) or "غير مذكورة في الصفحة"
            src = c["source"].split(":")[0]
            lines.append(f"| [{title}]({c['url']}) | {snippet} | {models} | {c.get('card', '❓')} | {SOURCE_AR.get(src, src)} | {c.get('lang', 'en')} |")
        lines.append("")

    lines += ["## ملاحظات", "",
              "- ✅ تعني أن صفحة المزوّد نفسها تقول «لا حاجة إلى بطاقة»؛ ❓ تعني أن ذلك لم يُعثر عليه في الصفحة (راجعها قبل التسجيل).",
              "- المصادر الآلية: Hacker News، GitHub، قوائم مرجعية، Dev.to، Product Hunt، Qiita، Zenn، V2EX، Mastodon، تيليجرام.",
              "- عمود «ما تحصل عليه» مترجم آلياً إلى العربية من وصف المزوّد؛ عند الشك افتح الرابط الأصلي.",
              "- عمود «النماذج المتاحة» يستخرج أسماء النماذج المذكورة في صفحة المزوّد أو المصدر؛ «غير مذكورة في الصفحة» تعني أن الصفحة لم تُسمِّ نماذج (راجع الصفحة فقد تتغير القائمة)."]
    failed = [s["name"] for s in data.get("sources", []) if not s.get("ok")]
    if failed:
        lines.append("- مصادر فشلت في هذه الجولة: " + "، ".join(failed))
    report = "\n".join(lines) + "\n"

    if a.out:
        out_path = os.path.expanduser(a.out)
    else:
        rdir = os.path.join(drive, "reports")
        os.makedirs(rdir, exist_ok=True)
        out_path = os.path.join(rdir, f"{today}.md")
        if os.path.exists(out_path):
            out_path = os.path.join(rdir, f"{today}-auto.md")
    open(out_path, "w", encoding="utf-8").write(report)
    print(f"[pipeline] report -> {out_path}")

    items = [{"url": c["url"], "title": pretty_title(c["title"]), "category": c["cat"]} for c in picked]
    json.dump(items, open(os.path.join(work, "items.json"), "w"), ensure_ascii=False)
    subprocess.run([sys.executable, os.path.join(HERE, "mark_seen.py"), "--seen", seen_path,
                    "--items", os.path.join(work, "items.json")], check=False)
    subprocess.run([sys.executable, os.path.join(HERE, "render.py"), "--drive", drive], check=False)

    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if tok and chat:
        head = "\n".join(lines[:3] + lines[5:12])[:3500]
        body = urllib.parse.urlencode({"chat_id": chat, "text": head, "disable_web_page_preview": "true"}).encode()
        try:
            urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage", data=body, timeout=15).read()
            print("[pipeline] telegram sent")
        except Exception as e:
            print("[pipeline] telegram failed:", e)


if __name__ == "__main__":
    main()
