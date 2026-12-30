---
name: free-ai-radar
description: Daily radar scan for genuinely free AI / dev-infrastructure offers (no bank card): free AI API credits, free coding agents, free hosting, free databases, free GPUs. Multilingual sweep (EN/ZH/JA/FR/ES) over X, Reddit, Discord, Telegram, HN, GitHub, Dev.to, Qiita, Zenn, V2EX, Mastodon; writes the Arabic daily report and updates the dashboard.
---

# Free AI Radar — daily run

Everything lives in the project drive folder `~/.capy/drive/project-freeaidayli` (call it `$RADAR`).
If that path is missing, locate it with `ls ~/.capy/drive/` and pick the folder that contains `radar/collect.py`.

Hard rules:
- Only report what you found evidence for. Every claim (free amount, no-card, expiry) must come from the provider page or a cited post; otherwise mark it **غير مؤكد**.
- "بدون بطاقة" is only written as ✅ when the source says so (e.g. "no credit card required", "无需信用卡", "カード登録不要", "sans carte bancaire", "sin tarjeta"). Otherwise write **💳 مطلوبة** or **❓ غير مؤكد**.
- Never invent offers, amounts, expiry dates or links. Prefer fewer, verified offers over many shaky ones.
- Report in Arabic (the report body), with the original source language noted.

## Step 1 — collect (deterministic, fast)

```bash
mkdir -p ~/.capy/work/radar
python3 "$RADAR/radar/collect.py" --hours 32 --seen "$RADAR/radar/seen.json" --out ~/.capy/work/radar/candidates.json
python3 - <<'PY'
import json,os
d=json.load(open(os.path.expanduser('~/.capy/work/radar/candidates.json')))
print({s['name']: s['found'] if s['ok'] else 'ERR' for s in d['sources']})
for c in d['candidates'][:80]:
    print(c['score'], c['source'], c['lang'], '|', c['title'][:110], '|', c['url'])
PY
```

The collector already drops URLs in `seen.json`. If a source errors, continue — note it in the report footer.
Curated lists (free-for-dev, awesome-free-ai-apis, free-llm-api-resources, free-ai-bible…) change rarely; treat their output as a **baseline catalogue**, and only promote to the report the entries that are new, changed, or explicitly mentioned in fresh posts.

## Step 2 — web sweep in 5 languages (this is where X / Reddit / Discord are covered)

Use `web_search` with `count: 10`, batching independent searches in one `execute` call with `Promise.allSettled`. Pick ~16–24 queries per run, rotating which ones you use so the run stays fast. Use `web_search` + `web_fetch` for anything you include.

English: `free AI API credits no credit card`, `free LLM API key free tier 2026 no card`, `free hosting no credit card`, `free postgres database free tier no card`, `free VPS trial no card`, `free coding agent CLI free credits`, `site:x.com free API credits`, `site:x.com "free tier" AI no credit card`, `site:reddit.com free llm api no credit card`, `site:discord.com free credits AI`, `free GPU credits giveaway`
Chinese: `免费 API 额度 无需信用卡`, `免费 大模型 API 领取`, `免费 云服务器 无需绑卡`, `免费 数据库 免费额度`, `免费 AI 编程 工具 额度`
Japanese: `無料 AI API クレジット カード不要`, `無料 クラウド サーバー 試用`, `無料 データベース クラウド`, `無料 コーディング AI ツール`
French: `API IA gratuite sans carte bancaire`, `crédits gratuits IA offre`, `hébergement gratuit sans carte bancaire`, `base de données gratuite sans carte`
Spanish: `API de IA gratis sin tarjeta`, `créditos gratis inteligencia artificial`, `hosting gratis sin tarjeta`, `base de datos gratis sin tarjeta`

X/Twitter, Discord, Reddit notes:
- X has no free API for reading; reach it through search-engine indexing (`site:x.com ...`) and through posts that quote tweets. Say "المصدر: X (عبر البحث)" and link the tweet when you have it.
- Discord servers are not indexable; cover them through the official announcement/blog/changelog pages the server also publishes, and through `site:discord.com` searches for public announcement posts.
- Reddit: `site:reddit.com` searches; direct JSON is blocked.

## Step 3 — verify and rank

For the top 8–15 candidates fetch the provider page (`web_fetch` on the pricing/free page) and confirm: what you get, whether a card is required, region limits, end date, how to claim.
Rank: verified no-card + generous + live now first; region-restricted second; card-required/unknown last.

Categories: `واجهات الذكاء الاصطناعي` · `وكلاء البرمجة` · `الاستضافة` · `قواعد البيانات` · `وحدات GPU ودفاتر` · `أدوات المطورين`.

## Step 4 — write the report

Save to `$RADAR/reports/YYYY-MM-DD.md` (the run date in Africa/Nouakchott, UTC). Arabic, right-to-left, Markdown with tables:

```markdown
# تقرير العروض المجانية — YYYY-MM-DD

> نافذة الرصد: آخر 32 ساعة · المرشحون الذين فُحصوا: N · المضافون: M · المصادر: 10/10 · اللغة: ar

## الخلاصة
- 2–4 سطور: أهم ما يخصه اليوم (أفضل عرض، ما انتهى، ما يحتاج بطاقة).

## أفضل العروض الجديدة
| العرض | ما تحصل عليه | بطاقة بنكية | كيف تحصل عليه | ينتهي | المصدر | اللغة |
|---|---|---|---|---|---|---|
| [الاسم](https://...) | ~/رصيد | ✅ لا | رابط + خطوة | تاريخ أو دائم | X / HN / GitHub | en/zh/ja/fr/es |

## واجهات الذكاء الاصطناعي والأرصدة
(same table)
## وكلاء البرمجة
## الاستضافة وقواعد البيانات
## عروض تنتهي قريباً
- ...
## تغييرات في قوائم المراجع
- Repo: عدد المدخلات الجديدة اليوم (من `radar/state.json` / collector stderr)
## ملاحظات
- مصادر فشلت، تحذيرات الثقة، قيود إقليمية.
```

Every row must carry a working link. Do not repeat rows from previous reports unless something material changed (new amount, new expiry) — put those in a short `تحديثات` bullet list.

## Step 5 — ledger, dashboard, delivery

```bash
# append reported items (url + title + category) to the ledger
cat > ~/.capy/work/radar/items.json <<'JSON'
[{"url":"https://example.com","title":"Example","category":"ai-api"}]
JSON
python3 "$RADAR/radar/mark_seen.py" --seen "$RADAR/radar/seen.json" --items ~/.capy/work/radar/items.json
python3 "$RADAR/radar/render.py" --drive "$RADAR"
```

Then deliver with one `message_user` (`state: final`): a short Arabic summary (top 3–5 items, one line each, with the no-card flag and link), attach `$RADAR/reports/YYYY-MM-DD.md` and `$RADAR/index.html` in the same call's `files`. If nothing genuinely new was found, say so in two lines and still update the dashboard — never pad the report with stale offers.
