"""Demand check - what Dragon Ball viewers watch and search for RIGHT NOW. Runs on the owner's PC before any cut.

Owner's standing rule (2026-12-10): nothing gets made unless people want it. Two kinds of demand, both count:
  FEED    what is going viral: recent Dragon Ball uploads (Shorts weighted up) and their views per day
  SEARCH  what people type: YouTube's own search suggestions for Dragon Ball seeds, ranked by suggestion order
Only public listings are read (titles, view counts, dates) - nothing is downloaded.

Each title or phrase becomes TOPICS: a character ("n:Goku"), a match-up ("vs:Goku|Jiren"), a form or event
("f:ultra instinct"). Each topic gets feed + search scores (each 0..1, so the two goals weigh the same).

    python scripts/demand.py OUT.json        # build the demand map
    python scripts/demand.py OUT.json --show # print the top topics too

find.py scores every official clip against this map; a clip that matches nothing people want is not cut.
"""
import json
import math
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from names import JP_NAMES, names_in

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"
SEARCH_SEEDS = ["dragon ball", "dragon ball z", "dragon ball super", "dragon ball daima", "dbz", "goku", "vegeta",
                "gohan", "piccolo", "frieza", "broly", "beerus", "jiren", "goku vs", "vegeta vs", "gohan vs",
                "goku transformation", "vegeta transformation", "dragon ball fight", "dragon ball funny",
                "dragon ball best moments", "dragon ball sad"]
FEED_QUERIES = ["dragon ball #shorts", "dbz #shorts", "dragon ball super #shorts", "dragon ball daima #shorts",
                "dragon ball edit", "dragon ball fight scene", "dragon ball moments"]
# (no per-character feed queries: searching "goku #shorts" would make Goku look viral because we asked for him)
FORMS = ["ultra instinct", "ultra ego", "super saiyan god", "super saiyan blue", "super saiyan 4", "super saiyan 3",
         "super saiyan 2", "super saiyan", "beast", "golden frieza", "black frieza", "orange piccolo", "true form",
         "kamehameha", "spirit bomb", "final flash", "galick gun", "special beam cannon", "destructo disc",
         "fusion", "transformation", "transform", "sacrifice", "death", "funny", "sigma", "sad", "training",
         "tournament of power", "cell games", "namek", "power level", "daima", "super hero"]
FORM_ALIAS = {"transform": "transformation", "変身": "transformation", "身勝手": "ultra instinct",
              "かめはめ波": "kamehameha", "元気玉": "spirit bomb", "超サイヤ人": "super saiyan", "超ヒーロー": "super hero",
              "ダイマ": "daima"}
FEED_DAYS = 365          # older uploads say little about what is wanted now


def _text(t):
    t = t.replace("🆚", " vs ").replace("ＶＳ", " vs ").replace("VS.", " vs ").replace(" x ", " vs ")
    for jp, en in JP_NAMES.items():
        t = t.replace(jp, f" {en} ")
    return t


def topics(text):
    """Topics in a title or phrase. A match-up needs 'vs' or exactly two names."""
    t = _text(text)
    names = names_in(t, ignore_case=True)
    if {"Goku Black"} & names:
        names.discard("Goku")
    low = t.lower()
    out = {f"n:{n}" for n in names}
    for f in FORMS:
        if re.search(rf"(?<![a-z0-9]){re.escape(f)}(?![a-z0-9])", low):   # not \b: JP text touches "daima"
            out.add(f"f:{FORM_ALIAS.get(f, f)}")
    for jp, f in FORM_ALIAS.items():
        if jp in text and not jp.isascii():
            out.add(f"f:{f}")
    # pairs only inside one part: "Frieza vs Vegito | Vegeta vs Jiren" is two match-ups, not six
    for part in re.split(r"[|｜/／,、]", t):
        named = sorted(names_in(part, ignore_case=True) - ({"Goku"} if "Goku Black" in names else set()))
        if len(named) >= 2 and (" vs" in part.lower() or len(named) == 2):
            for i, a in enumerate(named):
                for b in named[i + 1:]:
                    out.add(f"vs:{a}|{b}")
    return out


def suggestions(q):
    url = ("https://suggestqueries.google.com/complete/search?client=firefox&ds=yt&hl=en&gl=US&q="
           + urllib.parse.quote(q))
    for attempt in range(3):
        try:
            raw = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=20).read()
            return json.loads(raw.decode("utf-8", "replace"))[1]
        except (OSError, ValueError, IndexError) as e:
            print(f"  suggestions for '{q}' failed ({e}); retrying", flush=True)
            time.sleep(5 * (attempt + 1))
    return []


def search_listing(q, n=50):
    r = subprocess.run([sys.executable, "-m", "yt_dlp", "--flat-playlist", "-J", f"ytsearch{n}:{q}"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    if r.returncode or not r.stdout.strip():
        print(f"  listing for '{q}' failed: {r.stderr.strip()[-160:]}", flush=True)
        return []
    return json.loads(r.stdout).get("entries") or []


def build():
    search, feed, phrases = {}, {}, {}
    for seed in SEARCH_SEEDS:
        sugg = suggestions(seed)
        for rank, phrase in enumerate(sugg):
            tps = topics(phrase)
            if not tps:
                continue                       # "vegetable soup" etc.
            w = (10 - min(rank, 9)) / 10
            for tp in tps:
                search[tp] = search.get(tp, 0) + w
                phrases.setdefault(tp, [])
                if phrase not in phrases[tp]:
                    phrases[tp].append(phrase)
    now, seen = time.time(), set()
    examples = {}
    for q in FEED_QUERIES:
        for e in search_listing(q):
            if e.get("id") in seen:
                continue
            seen.add(e.get("id"))
            views, ts = e.get("view_count") or 0, e.get("timestamp") or e.get("release_timestamp")
            age = (now - ts) / 86400 if ts else FEED_DAYS
            if age > FEED_DAYS or not views:
                continue
            short = (e.get("duration") or 999) <= 180 or "/shorts/" in (e.get("url") or "")
            w = math.log10(1 + views / max(age, 1)) * (1.5 if short else 1.0)
            for tp in topics(e.get("title") or ""):
                feed[tp] = feed.get(tp, 0) + w
                if w > examples.get(tp, (0, ""))[0]:
                    examples[tp] = (w, f"{views:,} views in {age:.0f} d: {(e.get('title') or '')[:70]}")
    if not search and not feed:
        raise SystemExit(2)                    # nothing read: offline or blocked - no research, no cutting
    sm, fm = max(search.values(), default=1), max(feed.values(), default=1)
    out = {}
    for tp in set(search) | set(feed):
        s, f = search.get(tp, 0) / sm, feed.get(tp, 0) / fm
        out[tp] = {"score": round(s + f, 3), "search": round(s, 3), "feed": round(f, 3),
                   "phrases": phrases.get(tp, [])[:6], "example": examples.get(tp, (0, ""))[1]}
    return {"made": int(now), "videos_read": len(seen), "topics": dict(sorted(out.items(), key=lambda kv: -kv[1]["score"]))}


def score_title(title, demand, top_n=40):
    """How much people want a clip with this title. Match-ups count double: they are what people type and watch.
    Only topics in the current top_n count - a clip is 'wanted' only if it hits something near the top."""
    ranked = list(demand["topics"])[:top_n]
    hits = [tp for tp in topics(title) if tp in ranked]
    score = sum(demand["topics"][tp]["score"] * (2 if tp.startswith("vs:") else 1) for tp in hits)
    clip_names = {tp[2:] for tp in topics(title) if tp.startswith("n:")}
    searched = []                              # phrases people type that fit THIS clip (no names it lacks)
    for tp in sorted(hits, key=lambda t: -demand["topics"][t]["score"]):
        for ph in demand["topics"][tp]["phrases"]:
            if names_in(_text(ph), ignore_case=True) <= clip_names and ph not in searched:
                searched.append(ph)
    return round(score, 3), sorted(hits, key=lambda t: -demand["topics"][t]["score"]), searched[:5]


def main():
    out = Path(sys.argv[1])
    d = build()
    out.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"demand map: {len(d['topics'])} topics from {d['videos_read']} recent videos + search suggestions",
          flush=True)
    if "--show" in sys.argv:
        for tp, v in list(d["topics"].items())[:30]:
            print(f"  {v['score']:5.2f} (search {v['search']:.2f}, feed {v['feed']:.2f})  {tp:28s} "
                  f"{', '.join(v['phrases'][:2])}", flush=True)


if __name__ == "__main__":
    main()
