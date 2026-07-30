#!/usr/bin/env python3
"""Validate HUMAN-SCRIPT.html: structure, timing budget, factual agreement with
the deck, and agreement with what the demo actually does."""
import html
import json
import re
import subprocess
import urllib.request
from datetime import date

BASE = "/Users/rajareddy/hybrid_apps/agent-governance-demo/"
FAIL, WARN = [], []


def txt(s):
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s))).strip()


hs = open(BASE + "HUMAN-SCRIPT.html").read()
sl = open(BASE + "SLIDES.html").read()

# ---------------------------------------------------------------- structure
beats = re.findall(r'<div class="beat">(.*?)\n</div>', hs, re.S)
times = re.findall(r'class="hdr">(\d+):(\d\d)', hs)
refs = [int(x) for x in re.findall(r"SLIDE (\d+)", hs)]
deck = re.findall(r"<section[^>]*>(.*?)</section>", sl, re.S)

# Demo beats carry their own command time; find them by their click cues so that
# cutting a slide cannot desync this mapping.
CMD = {}
_demo = [i + 1 for i, b in enumerate(beats) if "CLICK ❶" in b or "CLICK ❻" in b or "CLICK ❼" in b]
for _n, _secs in zip(_demo, [8, 19, 1]):
    CMD[_n] = _secs

print("=" * 72)
print("STRUCTURE")
print("=" * 72)
print(f"  beats in script      {len(beats)}")
print(f"  slide refs           1..{max(refs)}  (count {len(refs)})")
print(f"  slides in deck       {len(deck)}")
if max(refs) != len(deck):
    FAIL.append(f"script references SLIDE {max(refs)} but deck has {len(deck)} slides")
if refs != sorted(refs):
    FAIL.append("slide references are not in ascending order")
if len(refs) != len(deck):
    WARN.append(f"{len(refs)} referenced vs {len(deck)} slides — some slide has no beat")
secs = [int(a) * 60 + int(b) for a, b in times]
if secs != sorted(secs):
    FAIL.append("cue times are not monotonic")
print(f"  cue times            {'monotonic' if secs == sorted(secs) else 'OUT OF ORDER'}"
      f"  first {times[0][0]}:{times[0][1]}  last {times[-1][0]}:{times[-1][1]}")
n_do = hs.count(chr(39).join(['class=', 'do', '']).replace(chr(39), chr(34)))
n_do = hs.count('class="do"'); n_fill = hs.count('class="fill"')
print(f"  click cues           {n_do}")
print(f"  fill narrations      {n_fill}")
print(f"  pause beats          {hs.count('beatmark')}")

# ---------------------------------------------------------------- timing budget
print()
print("=" * 72)
print("TIMING BUDGET   (spoken at 150 wpm, + measured command time)")
print("=" * 72)
bounds = secs + [25 * 60]
for i, b in enumerate(beats):
    words = len(" ".join(txt(m) for m in re.findall(r"<p[^>]*>(.*?)</p>", b, re.S)).split())
    words += len(" ".join(txt(m) for m in
                          re.findall(r'class="fill">(.*?)</div>', b, re.S)).split())
    need = words / 150 * 60 + CMD.get(i + 1, 0)
    have = bounds[i + 1] - bounds[i]
    title = txt(re.search(r"<h2>(.*?)</h2>", b, re.S).group(1))[:26]
    slack = have - need
    mark = "ok " if slack >= -5 else "OVER"
    if slack < -5:
        FAIL.append(f"beat {i+1} ({title}) needs ~{need:.0f}s but has {have}s")
    elif slack > 40 and i + 1 not in CMD:
        WARN.append(f"beat {i+1} ({title}) has {slack:.0f}s of slack")
    print(f"  {mark} {i+1:2}. {title:28} {words:4}w  need {need:5.0f}s  have {have:4}s"
          f"  slack {slack:+5.0f}s")

# ---------------------------------------------------------------- facts vs deck
print()
print("=" * 72)
print("FACTUAL AGREEMENT WITH THE DECK")
print("=" * 72)
spoken = " ".join(txt(m) for m in re.findall(r"<p[^>]*>(.*?)</p>", hs, re.S))
deck_txt = txt(re.sub(r"<div data-notes.*?></div>", "", sl, flags=re.S))
CLAIMS = [
    ("eighty percent",              r"\b80%",        "CSA: 80% use unapproved AI"),
    ("eighty-nine percent",         r"\b89%",        "CSA: 89% invisible"),
    ("one in five",                 r"20%|1 in 5",   "IBM: shadow AI in breaches"),
    ("six hundred and seventy",     r"670",          "IBM: added cost"),
    ("seventy-four percent",        r"\b74%",        "Deloitte: will deploy"),
    ("twenty-one percent",          r"\b21%",        "Deloitte: can govern"),
    ("seventy percent",             r"70%",          "Wiz: tool catalogue to anon"),
    ("Four hundred million",        r"400 ?million|400M", "MCP SDK downloads/month"),
    ("ten thousand",                r"10,000|ten thousand", "public MCP servers"),
    ("November twenty-twenty-four", r"Nov(ember)? 2024", "MCP release"),
    ("March twenty-twenty-five",    r"2025-03-26|March 2025", "OAuth revision"),
    ("hundred and fifty",           r"150",          "A2A organisations"),
]
for phrase, deck_pat, label in CLAIMS:
    in_s = phrase.lower() in spoken.lower()
    in_d = re.search(deck_pat, deck_txt, re.I) is not None
    status = "ok " if (in_s and in_d) else ("script only" if in_s else "deck only")
    if in_s and not in_d:
        WARN.append(f"'{label}' is spoken but not on any slide")
    print(f"  {status:12} {label}")

# ---------------------------------------------------------------- date drift
print()
print("=" * 72)
print("DATE ARITHMETIC")
print("=" * 72)
m = re.search(r"(\w+) days ago", spoken)
incident = date(2026, 7, 16)
actual = (date.today() - incident).days
said = {"Thirteen": 13, "Fourteen": 14, "Twelve": 12}.get(m.group(1) if m else "", None)
print(f"  incident date        {incident}   (per the slide citation)")
print(f"  today                {date.today()}")
print(f"  actual gap           {actual} days")
print(f"  script says          {m.group(0) if m else '(none)'}")
if said is not None and said != actual:
    FAIL.append(f"script says '{m.group(0)}' but the real gap is now {actual} days")
if re.search(r"\d+ days ago", deck_txt):
    d = re.search(r"(\d+) days ago", deck_txt)
    print(f"  slide says           {d.group(0)}")
    if int(d.group(1)) != actual:
        FAIL.append(f"slide says '{d.group(0)}' but the real gap is now {actual} days")

# ---------------------------------------------------------------- demo agreement
print()
print("=" * 72)
print("AGREEMENT WITH THE LIVE DEMO")
print("=" * 72)
try:
    steps = json.load(urllib.request.urlopen("http://localhost:8888/api/steps"))
    order = [s["id"] for s in steps if s["id"] != "reset"]
    cues = re.findall(r"CLICK ❶|CLICK ❷|CLICK ❸|CLICK ❹|CLICK ❺|CLICK ❻|CLICK ❼", hs)
    nums = "❶❷❸❹❺❻❼"
    got = [nums.index(c[-1]) for c in cues]
    print(f"  acts on the server   {len(order)}  {', '.join(order)}")
    print(f"  click cues in script {len(cues)}  order {'correct' if got == sorted(got) else 'WRONG'}")
    if len(cues) != len(order):
        FAIL.append(f"{len(cues)} click cues but {len(order)} acts")
    if got != sorted(got):
        FAIL.append("click cues are out of order")
except Exception as e:                                     # dashboard not running
    WARN.append(f"could not reach the dashboard to cross-check acts ({e})")
    print(f"  (dashboard unreachable: {e})")

# ---------------------------------------------------------------- terminology
print()
print("=" * 72)
print("TERMINOLOGY")
print("=" * 72)
bad = re.findall(r"(approved agent|shadow agent|that agent again|This agent has been)", spoken)
print(f"  workloads called 'agent'   {len(bad)}  {set(bad) or ''}")
if bad:
    FAIL.append(f"workloads still described as agents: {set(bad)}")
sents = [s for s in re.split(r"(?<=[.!?])\s+", spoken) if s.strip()]
L = [len(s.split()) for s in sents]
print(f"  sentences                  {len(sents)}  avg {sum(L)/len(L):.1f}w  "
      f"longest {max(L)}w  over 25w: {sum(1 for x in L if x > 25)}")

# ---------------------------------------------------------------- verdict
print()
print("=" * 72)
for f in FAIL:
    print(f"  FAIL   {f}")
for w in WARN:
    print(f"  warn   {w}")
print(f"\n  {len(FAIL)} failure(s), {len(WARN)} warning(s)")
print("=" * 72)
