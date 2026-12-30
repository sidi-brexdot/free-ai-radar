#!/usr/bin/env python3
"""Build the radar dashboard (index.html) from reports/*.md in the drive folder.

Usage: python3 render.py [--drive ~/.capy/drive/project-freeaidayli]
"""
import argparse
import html
import os
import re
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DRIVE = os.path.join(os.path.expanduser("~"), ".capy", "drive", "project-freeaidayli")


def inline(t):
    t = html.escape(t)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2" target="_blank" rel="noopener">\1</a>', t)
    t = re.sub(r"(?<![=\"(>])(https?://[^\s<)]+)(?![^<]*>)", r'<a href="\1" target="_blank" rel="noopener">\1</a>', t)
    return t


def md_to_html(md):
    out, lines, i = [], md.split("\n"), 0
    while i < len(lines):
        ln = lines[i]
        if re.match(r"^\s*\|", ln) and i + 1 < len(lines) and re.match(r"^\s*\|[\s:|-]+\|?\s*$", lines[i + 1]):
            header = [c.strip() for c in ln.strip().strip("|").split("|")]
            i += 2
            rows = []
            while i < len(lines) and re.match(r"^\s*\|", lines[i]):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            t = ['<div class="tw"><table><thead><tr>']
            t += [f"<th>{inline(h)}</th>" for h in header]
            t.append("</tr></thead><tbody>")
            for r in rows:
                t.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>")
            t.append("</tbody></table></div>")
            out.append("".join(t))
            continue
        m = re.match(r"(#{1,4})\s+(.*)", ln)
        if m:
            lvl = min(len(m.group(1)) + 1, 5)
            out.append(f"<h{lvl}>{inline(m.group(2))}</h{lvl}>")
            i += 1
            continue
        if re.match(r"^\s*([-*]|\d+\.)\s+", ln):
            ordered = bool(re.match(r"^\s*\d+\.", ln))
            tag = "ol" if ordered else "ul"
            items = []
            while i < len(lines) and re.match(r"^\s*([-*]|\d+\.)\s+", lines[i]):
                items.append(re.sub(r"^\s*([-*]|\d+\.)\s+", "", lines[i]))
                i += 1
            out.append(f"<{tag}>" + "".join(f"<li>{inline(x)}</li>" for x in items) + f"</{tag}>")
            continue
        if re.match(r"^\s*(-{3,}|\*{3,})\s*$", ln):
            out.append("<hr>")
            i += 1
            continue
        if ln.startswith(">"):
            buf = []
            while i < len(lines) and lines[i].startswith(">"):
                buf.append(lines[i].lstrip(">").strip())
                i += 1
            out.append("<blockquote>" + inline(" ".join(buf)) + "</blockquote>")
            continue
        if not ln.strip():
            i += 1
            continue
        buf = []
        while i < len(lines) and lines[i].strip() and not re.match(r"^(#{1,4}\s|\s*\||\s*([-*]|\d+\.)\s|>|\s*(-{3,})\s*$)", lines[i]):
            buf.append(lines[i])
            i += 1
        out.append("<p>" + inline(" ".join(buf)) + "</p>")
    return "\n".join(out)


PAGE = """<!doctype html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>مركز مراقبة العروض المجانية</title>
<style>
:root{--bg:#0b1020;--card:#121a2e;--line:#22304d;--txt:#e6ecf7;--dim:#9fb0cc;--acc:#4ade80;--gold:#fbbf24;--red:#f87171}
*{box-sizing:border-box}
body{margin:0;background:radial-gradient(1200px 600px at 80% -10%,#1a2748 0%,var(--bg) 55%);color:var(--txt);font:16px/1.7 system-ui,"Segoe UI",Tahoma,sans-serif;padding:24px}
.wrap{max-width:1100px;margin:0 auto}
header{display:flex;flex-wrap:wrap;gap:12px;align-items:baseline;justify-content:space-between;margin-bottom:18px}
h1{font-size:26px;margin:0;letter-spacing:-.3px}
.sub{color:var(--dim);font-size:14px}
nav{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0 22px}
nav button{background:var(--card);color:var(--dim);border:1px solid var(--line);border-radius:999px;padding:6px 14px;cursor:pointer;font:inherit;font-size:14px}
nav button.on{background:#16324a;color:#fff;border-color:#2c5f8a}
.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:22px 24px;margin-bottom:22px;box-shadow:0 10px 30px rgba(0,0,0,.25)}
.card h2{font-size:20px;margin:0 0 4px}
.card .date{color:var(--dim);font-size:13px;margin-bottom:12px}
h3,h4,h5{margin:18px 0 8px;color:#cfe0ff}
h3{font-size:18px;border-right:3px solid var(--acc);padding-right:10px}
a{color:#7dd3fc;text-decoration:none}a:hover{text-decoration:underline}
ul,ol{padding-right:22px;margin:8px 0}
code{background:#0d1424;border:1px solid var(--line);border-radius:6px;padding:1px 6px;font-size:13px}
blockquote{margin:12px 0;padding:10px 14px;border-right:3px solid var(--gold);background:#181f33;border-radius:8px;color:#e9dcb6}
.tw{overflow-x:auto;margin:10px 0 6px;border:1px solid var(--line);border-radius:12px}
table{border-collapse:collapse;width:100%;font-size:14.5px;min-width:680px}
th{background:#16203a;color:#bcd0f0;text-align:right;padding:10px 12px;font-weight:600;white-space:nowrap}
td{padding:10px 12px;border-top:1px solid var(--line);vertical-align:top}
tr:hover td{background:#141d33}
footer{color:var(--dim);font-size:13px;text-align:center;margin:30px 0 10px}
</style></head><body><div class="wrap">
<header><div><h1>مركز مراقبة العروض المجانية</h1><div class="sub">ذكاء اصطناعي · استضافة · قواعد بيانات · أدوات برمجة — بدون بطاقة بنكية</div></div>
<div class="sub">__UPDATED__</div></header>
<nav id="nav"></nav>
<main id="main">__CARDS__</main>
<footer>تحديث تلقائي يومي · كل الادعاءات مأخوذة من المصدر ومذكورة بجانبها</footer>
</div><script>
const cards=[...document.querySelectorAll('.card')];
const nav=document.getElementById('nav');
const all=document.createElement('button');all.textContent='الكل ('+cards.length+')';all.className='on';nav.appendChild(all);
all.onclick=()=>{cards.forEach(c=>c.style.display='');setOn(all)};
cards.forEach((c,i)=>{const b=document.createElement('button');b.textContent=c.dataset.date;b.onclick=()=>{cards.forEach(x=>x.style.display=x===c?'':'none');setOn(b)};nav.appendChild(b)});
function setOn(b){nav.querySelectorAll('button').forEach(x=>x.classList.remove('on'));b.classList.add('on')}
</script></body></html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--drive", default=DEFAULT_DRIVE)
    a = ap.parse_args()
    rdir = os.path.join(a.drive, "reports")
    reports = []
    if os.path.isdir(rdir):
        for f in sorted(os.listdir(rdir), reverse=True):
            if f.endswith(".md") and not f.startswith("_"):
                reports.append((f[:-3], open(os.path.join(rdir, f), encoding="utf-8").read()))
    cards = []
    for name, md in reports:
        body = md_to_html(re.sub(r"^#\s+.*\n", "", md, count=1))
        cards.append(f'<article class="card" data-date="{html.escape(name)}"><div class="date">{html.escape(name)}</div>{body}</article>')
    page = PAGE.replace("__CARDS__", "\n".join(cards) or "<div class='card'>لا توجد تقارير بعد.</div>")
    page = page.replace("__UPDATED__", "آخر تحديث: " + time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()))
    out = os.path.join(a.drive, "index.html")
    open(out, "w", encoding="utf-8").write(page)
    print(f"[render] {len(reports)} reports -> {out}")


if __name__ == "__main__":
    main()
