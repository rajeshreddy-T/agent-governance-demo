#!/usr/bin/env python3
"""Generate the spoken transcript from SCRIPT.html so the two can never disagree.

SCRIPT.html is the single source of truth for delivery. This extracts only the
words that are actually spoken (plus timing/slide markers and stage cues) into a
plain-text transcript for rehearsal and printing, and a matching HTML version.
"""
import html
import re
import sys

SRC = "/Users/rajareddy/hybrid_apps/agent-governance-demo/SCRIPT.html"
OUT_MD = "/Users/rajareddy/hybrid_apps/agent-governance-demo/TRANSCRIPT.md"
OUT_HTML = "/Users/rajareddy/hybrid_apps/agent-governance-demo/TRANSCRIPT.html"

src = open(SRC).read()


def strip_tags(s):
    s = re.sub(r"<br\s*/?>", " ", s)
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(re.sub(r"\s+", " ", s)).strip()


beats = re.findall(r'<div class="beat">(.*?)</div>\s*(?=<!--|<div class="warn"|</div></body>)',
                   src, re.S)

md = [
    "# The Invisible Backdoor — spoken transcript",
    "",
    "Governing AI Agent Traffic on Kubernetes · 25 minutes · solo.",
    "",
    "> Generated from SCRIPT.html, which is the single source of truth for delivery.",
    "> Timings are cumulative start times. `[DO]` = action, `[FILL]` = talk over a wait.",
    "",
    "**Three hard rules:** (1) never call the Hugging Face incident an MCP attack;",
    "(2) never cite any \"400 million records\" figure; (3) never debug live.",
    "",
    "---",
    "",
]
hblocks = []

for b in beats:
    tm = re.search(r'class="time">([^<]*)<', b)
    sl = re.search(r'class="sl">([^<]*)<', b)
    h2 = re.search(r"<h2[^>]*>(.*?)</h2>", b, re.S)
    dur = re.search(r'class="dur">([^<]*)<', b)
    if not h2:
        continue
    # The Q&A block is a table, not spoken prose - it belongs in SCRIPT.html only.
    if not re.search(r"<p>|class=\"q\"|class=\"do\"", b):
        continue
    title = strip_tags(h2.group(1)).replace("&amp;", "&")
    head = " · ".join(x for x in [
        tm.group(1) if tm else "",
        sl.group(1).replace("SLIDE ", "slide ") if sl else "",
        f"({strip_tags(dur.group(1))})" if dur else "",
    ] if x)

    md += [f"## {title}", f"*{head}*", ""]
    hb = [f"<h2>{html.escape(title)}</h2><div class='meta'>{html.escape(head)}</div>"]

    # Walk the beat in document order so cues stay in the right place.
    for m in re.finditer(
        r'<div class="do">(.*?)</div>'
        r'|<div class="fill">(.*?)</div>'
        r'|<div class="pause">(.*?)</div>'
        r'|<p class="q">(.*?)</p>'
        r'|<p[^>]*>(.*?)</p>', b, re.S,
    ):
        do, fill, pause, quote, para = m.groups()
        if do:
            t = strip_tags(do)
            md.append(f"**[DO]** {t}\n")
            hb.append(f"<div class='do'>[DO] {html.escape(t)}</div>")
        elif fill:
            t = strip_tags(re.sub(r'<span class="lbl">.*?</span>', "", fill, flags=re.S))
            md.append(f"**[FILL — talk over the wait]** {t}\n")
            hb.append(f"<div class='fill'>[FILL] {html.escape(t)}</div>")
        elif pause:
            t = strip_tags(pause)
            md.append(f"*{t}*\n")
            hb.append(f"<div class='pause'>{html.escape(t)}</div>")
        elif quote:
            t = strip_tags(quote)
            md.append(f"> **{t}**\n")
            hb.append(f"<blockquote>{html.escape(t)}</blockquote>")
        elif para:
            t = strip_tags(para)
            if t:
                md.append(t + "\n")
                hb.append(f"<p>{html.escape(t)}</p>")
    md.append("---\n")
    hblocks.append("<div class='beat'>" + "".join(hb) + "</div>")

open(OUT_MD, "w").write("\n".join(md))

CSS = """body{margin:0;background:#0d1117;color:#e8eff8;padding:32px 22px 90px;
font:18px/1.85 -apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif;}
.wrap{max-width:900px;margin:0 auto;} h1{font-size:29px;margin:0 0 6px;}
.sub{color:#8b98ad;font-size:15px;margin-bottom:24px;}
.beat{border-top:2px solid #2b3444;padding-top:18px;margin-top:30px;}
h2{font-size:20px;margin:0 0 4px;} .meta{font-family:ui-monospace,Menlo,monospace;
font-size:13px;color:#ffb020;margin-bottom:14px;}
p{margin:0 0 14px;} blockquote{margin:0 0 14px;padding-left:16px;
border-left:4px solid #ffb020;font-size:20px;font-weight:600;}
.do{font-family:ui-monospace,Menlo,monospace;font-size:14px;color:#25d07d;
background:#0f2a1e;border-left:3px solid #25d07d;padding:9px 14px;margin:14px 0;}
.fill{background:#241b0c;border-left:3px solid #ffb020;padding:11px 15px;
margin:14px 0;font-size:16.5px;}
.pause{color:#ffb020;font-family:ui-monospace,Menlo,monospace;font-size:14px;margin:10px 0;}
.warn{background:#2d1218;border:1px solid #ff4d5e;border-radius:9px;padding:14px 18px;
margin:20px 0;font-size:15px;} .warn b{color:#ff4d5e;}"""

open(OUT_HTML, "w").write(
    "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
    "<title>Transcript — The Invisible Backdoor</title>"
    f"<style>{CSS}</style></head><body><div class='wrap'>"
    "<h1>The Invisible Backdoor — spoken transcript</h1>"
    "<div class='sub'>Governing AI Agent Traffic on Kubernetes · 25 minutes · solo.<br>"
    "Generated from SCRIPT.html, the single source of truth for delivery.</div>"
    "<div class='warn'><b>Three hard rules.</b> 1 · Never call the Hugging Face incident an MCP "
    "attack. 2 · Never cite any &ldquo;400 million records&rdquo; figure. 3 · Never debug live.</div>"
    + "".join(hblocks) +
    "</div></body></html>"
)

words = len(re.sub(r"[^\w\s']", " ", "\n".join(md)).split())
print(f"TRANSCRIPT.md   {len(open(OUT_MD).read()):6} bytes")
print(f"TRANSCRIPT.html {len(open(OUT_HTML).read()):6} bytes")
print(f"beats: {len(hblocks)}  ~words: {words}  (~{words/140:.0f} min speaking at 140wpm)")
