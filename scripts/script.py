"""Step 3 - script: on-screen hook text, 2-3 voice reactions on the big hits, a comment line for the description.

Owner's direction (2026-12-07 and 2026-12-12, after deleting Shorts where the voice felt "funny and irrelevant"):
no narration and no spoken question - just expression sounds. So:
  HOOK TEXT  3-6 words ON SCREEN only (never spoken), a take that stays true whatever part of the clip is shown -
             never a claimed action, because the cut ~24 s are often NOT the event in the upload title
  REACTIONS  2-3 spoken, just before the big hits: mostly sounds (Ohh!, Whoa!, Wow!), some 1-2 word gut reactions
             (No way!, Brutal!) - no names, no description, never repeated
  COMMENT    one opinion/memory line for the DESCRIPTION - never "who wins": fans already watched these fights
Guards (the old LLM fact-check pass was removed: it ADDED a wrong character, Belmod, to a Beerus/Bulma clip):
  - names check, in code: any Dragon Ball name in the hook, comment, title or label must be in the upload title or
    the arc's cast list; a "who wins" comment is rejected
  - picture check: a vision model sees 6 frames taken from the moment itself and flags any claim they contradict
A script that still fails after 3 attempts is written with "problems", and check.py holds the Short private.

Groq free API. Models are discovered from /v1/models at run time (they get retired without notice).
Writes work/script.json.
"""
import base64
import io
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw

from coldopen import cold_open_start, played_order
from names import JP_NAMES, names_in

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
API = "https://api.groq.com/openai/v1"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"  # default UA gets 403
MOODS = ["calm", "excited", "curious", "intense", "sad", "suspense"]
VISION_PREFERENCE = ["qwen/qwen3.8-27b", "llama-4", "vision", "vl"]
TEXT_PREFERENCE = ["openai/gpt-oss-120b", "llama-3.3-70b", "openai/gpt-oss-20b"]


def key():
    k = os.environ.get("GROQ_API_KEY", "").strip()
    if not k:
        raise SystemExit("GROQ_API_KEY is not set")
    return k


def call(path, body=None, tries=6):
    """Groq call with retries: 429 = rate limit (wait as long as Groq says), 400 json_validate_failed = model broke
    JSON mode (retry). The viewer check makes ~3 image calls; the free tier allows ~7000 input tokens a minute."""
    for attempt in range(tries):
        req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body else None,
                                     headers={"Authorization": "Bearer " + key(), "Content-Type": "application/json",
                                              "User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            print(f"  groq HTTP {e.code} (try {attempt + 1}/{tries}): {detail}", flush=True)
            if e.code not in (400, 429, 500, 502, 503) or attempt == tries - 1:
                raise
            wait = re.search(r"try again in ([\d.]+)s", detail)
            time.sleep((float(wait.group(1)) + 3 if wait else 30) if e.code == 429 else 3)


def pick(models, prefs):
    for p in prefs:
        for m in models:
            if p in m:
                return m
    raise SystemExit(f"none of {prefs} is served; models now: {models}")


# Arc sheet: the upload title (EN or JP) tells us the arc; the arc gives the vision model a cast to choose from,
# with how each one LOOKS. Free models cannot reliably name Dragon Ball characters cold, but can match a description.
ARCS = [
    ("Tournament of Power (Dragon Ball Super)",
     ["限界突破", "survivor", "tournament of power", "力の大会", "universe survival", "宇宙サバイバル", "jiren", "ジレン"],
     {"Goku": "spiky hair, orange-and-blue gi", "Vegeta": "sharp widow's peak hair, blue bodysuit, white gloves",
      "Jiren": "grey skin, large glossy black eyes, bald, red-and-black Pride Trooper suit",
      "Frieza": "white and purple alien with a tail (Golden Frieza: shiny gold body)",
      "Android 17": "black hair, orange scarf, ranger outfit", "Hit": "purple skin, long dark coat, hat",
      "Kefla": "fused Saiyan woman, green-gold spiky hair", "Toppo": "large round body, Pride Trooper suit"}),
    ("Super Hero (movie)", ["super hero", "スーパーヒーロー", "gamma", "piccolo vs pan"],
     {"Piccolo": "green skin, antennae, white cape (Orange Piccolo: huge, orange skin)",
      "Gohan": "glasses or spiky hair (Gohan Beast: tall silver-white hair, red eyes)",
      "Gamma 1 / Gamma 2": "androids in suits with red or blue capes", "Pan": "little girl, red bandana",
      "Cell Max": "giant red monster"}),
    ("Broly (movie)", ["broly", "ブロリー"],
     {"Broly": "huge muscular Saiyan, scar, green-gold hair when Legendary", "Goku": "spiky hair, orange gi",
      "Vegeta": "widow's peak hair, blue suit", "Gogeta": "fused Saiyan in a blue-and-white fusion vest",
      "Frieza": "white and purple alien with a tail"}),
    ("Beerus / Battle of Gods", ["beerus", "ビルス", "battle of gods", "神と神", "super saiyan god"],
     {"Beerus": "purple cat-like god, Egyptian-style clothes", "Whis": "tall, light-blue skin, white hair, staff",
      "Goku": "spiky hair, orange gi (Super Saiyan God: red hair, slimmer)", "Bulma": "woman with blue or teal hair"}),
    ("Goku Black / Future Trunks", ["zamasu", "ザマス", "goku black", "ゴクウブラック", "future trunks", "未来トランクス"],
     {"Goku Black": "Goku's face in a dark gi (Rose: pink hair)", "Zamasu": "green skin, white mohawk, earrings",
      "Future Trunks": "lavender hair, sword, jacket"}),
    ("Dragon Ball DAIMA", ["daima", "ダイマ"],
     {"Goku": "shrunk to a small child, spiky hair, orange gi", "Vegeta": "small child, widow's peak",
      "Supreme Kai": "small, lilac skin, white mohawk"}),
]

def arc_for(title):
    t = title.lower()
    for name, keys, cast in ARCS:
        if any(k in t for k in keys):
            return name, cast
    return None, {}


# Official series/arc names, read from the upload title (EN or JP). Most specific first.
SERIES = [("Dragon Ball DAIMA", ["daima", "ダイマ"]),
          ("Dragon Ball Super: Super Hero", ["super hero", "スーパーヒーロー"]),
          ("Dragon Ball Super: Broly", ["super: broly", "super broly", "超 ブロリー", "超　ブロリー", "超ブロリー"]),
          ("Dragon Ball Super: Beerus", ["super: beerus", "超 ビルス", "超　ビルス", "超ビルス"]),
          ("Dragon Ball Super", ["dragon ball super", "ドラゴンボール超"]),
          ("Dragon Ball GT", ["dragon ball gt", "ドラゴンボールgt"]),
          ("Dragon Ball Z", ["dragon ball z", "ドラゴンボールz"]),
          ("Dragon Ball", ["dragon ball", "ドラゴンボール"])]


def series_of(title):
    t = title.lower()
    return next((name for name, keys in SERIES if any(k in t for k in keys)), "")


def candidate_names(title):
    """Who MIGHT be in the clip: names in the upload title plus the arc's cast. Only candidates - a name may be used
    only after the viewer check confirms it on screen (2026-12-12: a Daima teaser got "Supreme Kai" from the cast
    list although he never appears)."""
    _, cast = arc_for(title)
    ok = names_in(title) | {en for jp, en in JP_NAMES.items() if jp in title}
    for n in cast:
        ok |= {p.strip() for p in n.split("/")}
    return ok


def with_base_names(names):
    return set(names) | {n.split()[0] for n in names if " " in n and n.split()[1].isdigit()}   # "Gamma 1" -> "Gamma"


def frame_sheet(times, cols=4, tw=416, th=234):   # even sizes: an odd tile height breaks ffmpeg's pad on some clips
    """Frames grabbed from the moment itself, in the order given (the viewer's order), numbered 1..n in the corner
    and tiled into one image for the vision model."""
    tiles = []
    for i, t in enumerate(times):
        out = WORK / f"look_{i}.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(WORK / "moment.mp4"),
                        "-frames:v", "1", "-vf", f"scale={tw}:{th}:force_original_aspect_ratio=decrease,"
                        f"pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2", str(out)], check=True)
        tile = Image.open(out).convert("RGB")
        out.unlink()
        d = ImageDraw.Draw(tile)
        d.rectangle([0, 0, 34, 26], fill=(0, 0, 0))
        d.text((6, 5), str(i + 1), fill=(255, 255, 0))
        tiles.append(tile)
    sheet = Image.new("RGB", (tw * cols, th * ((len(tiles) + cols - 1) // cols)))
    for i, t in enumerate(tiles):
        sheet.paste(t, (tw * (i % cols), th * (i // cols)))
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def vision(model, url, text, max_tokens=400):
    r = call("/chat/completions", {"model": model, "temperature": 0.0, "max_tokens": max_tokens,
                                   "messages": [{"role": "user", "content": [{"type": "text", "text": text},
                                                                             {"type": "image_url",
                                                                              "image_url": {"url": url}}]}]})
    return re.sub(r"<think>.*?</think>", "", r["choices"][0]["message"]["content"], flags=re.S).strip()


VIEWER = """You are a viewer watching a YouTube Short. These {n} numbered frames are what you see, IN ORDER (frame 1
first). Frames 1-3 play under the opening text. The footage is from an official Dragon Ball upload titled {title!r}
- but the upload title is NOT proof of who is on screen: judge only by what the frames show.

Possible characters and how they look (from the story arc - many of them will NOT be in these frames):
{cast}

Reply JSON only:
{{"seen": "2-3 plain sentences: what a viewer actually sees happen, frame by frame where it matters",
  "opening": "one sentence: what is on screen in frames 1-3",
  "characters": [{{"name": "<one of the names above>", "frames": [<frame numbers>]}}],
  "not_scene_frames": [<frame numbers that are mostly text, credits, logos, title cards, or a blank/white/black screen>],
  "worth_watching": <1-10: would a Dragon Ball fan scrolling Shorts stop and enjoy this as a scene? 1 = credits/logos/
                     slideshow of stills, 10 = gripping action or emotion>,
  "why": "one short reason for that score"}}
List a character ONLY if they are clearly visible and clearly match the description in at least one frame. A small
figure, a silhouette, someone you are not sure about, or a name that is only in the title: leave them out. Ignore
on-screen text and logos. Smoke or dust is not an energy blast; coloured clothing is not an aura."""


def view_like_a_viewer(model, url, title, candidates, n):
    """What a viewer sees, and which candidate characters are CONFIRMED on screen (only these may be named)."""
    _, cast = arc_for(title)
    lines = [f"- {c}: {cast.get(c) or next((d for k, d in cast.items() if c in k.split(' / ')), 'as in the anime')}"
             for c in sorted(candidates)]
    reply = vision(model, url, VIEWER.format(n=n, title=title, cast="\n".join(lines) or "- (none known)"), 700)
    v = json.loads(re.search(r"\{.*\}", reply, re.S).group(0))
    claimed = {c.get("name", ""): c.get("frames") for c in v.get("characters", [])
               if isinstance(c, dict) and c.get("frames") and c.get("name") in candidates}
    confirmed = verify_names(model, url, {c: d for c, d in (ln[2:].split(": ", 1) for ln in lines)}, claimed)
    quality = {"not_scene_frames": [f for f in v.get("not_scene_frames", []) if isinstance(f, int)],
               "worth_watching": v.get("worth_watching"), "why": v.get("why", "")}
    return v.get("seen", ""), v.get("opening", ""), confirmed, quality


SKIP_EXIT = 3        # short.yml: drop this moment (skipped/), take the next most-wanted one in the same run


def not_worth_it(q, n):
    """Owner, 2026-12-12: a moment that is mostly credits, title cards, logos or blank screens is skipped, not made.
    Also a weak opening: frames 1-3 are what decides whether people scroll on."""
    bad = set(q["not_scene_frames"])
    score = q["worth_watching"] if isinstance(q["worth_watching"], (int, float)) else 5
    if len(bad) >= n // 3:
        return f"{len(bad)} of {n} frames are text/credits/logos/blank ({q['why']})"
    if bad >= {1, 2} or {1, 2, 3} & bad == {1, 2, 3}:
        return f"the opening frames are not a scene ({q['why']})"
    if score <= 4:
        return f"worth-watching score {score}/10 ({q['why']})"
    return ""


VERIFY = """Look closely at the numbered frames. For each check below, look ONLY at the frames given, describe in a few
plain words the person actually there, then say whether that person matches the description. If no such person is
there, or you are not sure, match is false.
{checks}
Reply JSON only: {{"checks": [{{"name": "...", "frame": <n>, "person_there": "...", "match": true|false}}]}}"""


def verify_names(model, url, looks, claimed):
    """Second, independent look at each claimed character (2026-12-12: the first pass 'confirmed' Bulma in a clip
    whose own description never mentioned her). Only names that pass both looks may be used."""
    if not claimed:
        return set()
    checks = "\n".join(f"- {c}: frames {fr} - is there {looks.get(c, 'this character')}?" for c, fr in claimed.items())
    reply = vision(model, url, VERIFY.format(checks=checks), 600)
    v = json.loads(re.search(r"\{.*\}", reply, re.S).group(0))
    ok = {c.get("name") for c in v.get("checks", []) if isinstance(c, dict) and c.get("match") is True}
    for c in v.get("checks", []):
        if isinstance(c, dict):
            print(f"  verify {c.get('name')}: frame {c.get('frame')} shows {c.get('person_there')!r} -> "
                  f"{'yes' if c.get('match') is True else 'NO'}", flush=True)
    return {c for c in claimed if c in ok}


PROMPT = """You write the text for a YouTube Short on KAKAROTZ, a Dragon Ball fan channel. The SCENE is the star:
about {length:.0f} seconds of the official clip plays with its own sound. The owner's voice makes ONLY {n_react} tiny
gut reactions on the big hits, like a fan gasping next to you - no narration, no sentences, no questions spoken.
These are famous moments fans have already watched, so never ask who wins or who would win.

OFFICIAL UPLOAD TITLE (which story - but the seconds shown are only PART of that clip, so people and events in the
title may NOT be on screen): {title}
WHAT A VIEWER SEES, in watch order (the Short opens on its biggest hit): {seen}
NAMES CONFIRMED ON SCREEN - the only Dragon Ball names you may use anywhere: {names}
If no names are confirmed, name NOBODY: write about what is seen ("this power", "this clash", "the new look").

IMPORTANT: never claim a specific action happens in these seconds ("Beerus slaps Bulma", "Goku blasts him", "she
transforms"). The viewer sees the clip; a claimed action that is not on screen looks fake. Never write "X vs Y",
"showdown" or "clash" unless WHAT A VIEWER SEES says those two fight each other - two characters in separate shots
are not a match-up.

Write:
- "hook_text": ON-SCREEN text for the first seconds (never spoken), 3 to 6 words, a bold take that stays true whatever
  part of the clip is shown - a character's nature, the stakes or the mood. Examples: "You do NOT make Beerus angry"
  / "A god's temper is no joke" / "Pan is tougher than she looks". Only listed names. It shows over the OPENING
  frames (see "Under the opening text" above), so it must fit what is on screen there.
- "reactions": exactly {n_react} spoken reactions, one per big hit, in order. Each is a sound with at most 2 words:
  mostly pure sounds ("Ohh!", "Whoa!", "Wow!", "Ha!") and now and then a 1-2 word gut reaction ("No way!",
  "Brutal!", "Oh come on!"). No names, no description. ONE sound tag at the very start: [surprise-oh]
  [surprise-wa] [surprise-ah] (shock or awe), [laughter] (cocky or funny), [sigh] (sad). Mood: excited or intense
  (sad only for a loss). Vary them - never the same reaction twice.
- "comment": one line for the video DESCRIPTION inviting comments: an opinion or a memory, 6 to 14 words, only listed
  names. Good: "Was this the hardest-hitting moment of the whole arc?" / "Where were you when you first saw this?" /
  "Is this Beerus at his scariest?" NEVER who wins, who would win or who is stronger, and never an "X or Y" choice
  between characters.
- "title": a YouTube title under 60 characters with listed names and a take or the story, but no claimed action
  (good: "Beerus Is Not Someone You Anger" / "Piccolo vs Pan: Training Day"; bad: "Beerus Slaps Bulma").
- "screen_text": 2-4 words of big text that sits above the clip the whole time (a punchy label, no claimed action).

Rules:
- Never invent technique names, numbers, forms, episode facts or "hidden details".
- Never mention music, songs, trailers, subtitles or the upload. No hashtags or emojis.
- WHAT PEOPLE SEARCH FOR about this clip right now: {searched}. If one fits, build the title around its words (a
  match-up like "Goku vs Beerus", a form, a name) so the Short shows up for that search - but still no claimed action
  and only listed names.

Reply with JSON only:
{{"title": "...", "screen_text": "...", "hook_text": "...", "comment": "...",
  "reactions": [{{"mood": "...", "text": "..."}}]}}"""

PICTURE = """You are a viewer. These {n} numbered frames are the YouTube Short in the order you watch it; frames 1-3
are on screen while the OPENING TEXT shows. Check the text below the way a viewer would:
- a CHARACTER named anywhere must be clearly visible in the frames (the opening text: in frames 1-3). Not clearly
  visible, or you are unsure = WRONG.
- an ACTION, glow, beam, power-up, form or event it states must be visible. Not visible or unsure = WRONG.
- "X vs Y", "showdown", "clash", "rivalry" or any fight BETWEEN two characters claims they face or fight EACH OTHER
  in these frames. Both merely appearing in separate shots is not enough = WRONG.
- the OPENING TEXT must fit what frames 1-3 show.
- pure hype, mood words and opinions that claim nothing checkable are fine.
Reply JSON only: {{"ok": true|false, "wrong": ["<piece>: <why>", ...]}}

TITLE: {title}
LABEL: {screen_text}
OPENING TEXT: {hook}"""

REACTION_FALLBACK = {"excited": ["[surprise-wa] Whoa!", "[surprise-oh] Ohh!", "[surprise-ah] Wow!", "[surprise-oh] No way!"],
                     "intense": ["[surprise-oh] Ohh!", "[surprise-wa] Brutal!", "[surprise-ah] Ouch!", "[surprise-wa] Whoa!"],
                     "sad": ["[sigh] Oh no...", "[sigh] Ohh..."]}
WHO_WINS = re.compile(r"\b(who|which)\b.{0,30}\b(wins?|won|winning|would win|stronger|strongest|beats?|survive)\b",
                      re.I)


def react_times(length, peaks, n):
    """When each reaction is spoken: just before each big hit; fill evenly if the cut found fewer hits than n."""
    at = sorted(p - 0.25 for p in peaks if 1.0 < p < length - 1.0)[:n]
    while len(at) < n:                           # widest gap gets the next one
        pts = [0.8, *at, length - 1.2]
        gaps = [(pts[i + 1] - pts[i], i) for i in range(len(pts) - 1)]
        g, i = max(gaps)
        at = sorted(at + [round(pts[i] + g / 2, 2)])
    return [round(t, 2) for t in at]


def plain(text):
    """Typography an English voice model reads cleanly."""
    for a, b in (("‑", "-"), ("‐", "-"), ("—", ", "), ("–", ", "), ("’", "'"),
                 ("‘", "'"), ("“", '"'), ("”", '"'), ("…", "...")):
        text = text.replace(a, b)
    return re.sub(r"\s+", " ", text).strip()


TAG = re.compile(r"\[[a-z]+(?:-[a-z]+)?\]\s*")
ALLOWED_TAGS = {"[laughter]", "[sigh]", "[question-en]", "[surprise-ah]", "[surprise-oh]", "[surprise-wa]"}


def words(text):
    return len(TAG.sub("", text).split())


def shape(lines):
    """Owner's format (2026-12-12): every spoken line is a reaction - a sound with at most 2 words, nameless,
    excited/intense/sad, one known sound tag at the start, never the same twice. Anything else is swapped for a
    safe sound from the fallback pool."""
    used = set()
    for i, ln in enumerate(lines):
        text = plain(ln.get("text", ""))
        tags = [t.strip() for t in TAG.findall(text) if t.strip() in ALLOWED_TAGS and t.strip() != "[question-en]"]
        body = TAG.sub("", text).strip()
        mood = ln.get("mood", "excited")
        if mood not in ("excited", "intense", "sad"):
            mood = "excited"
        if not body or len(body.split()) > 2 or names_in(body) or "?" in body or body.lower() in used:
            pool = [fb for fb in REACTION_FALLBACK[mood] if TAG.sub("", fb).strip().lower() not in used]
            fb = (pool or REACTION_FALLBACK[mood])[i % len(pool or REACTION_FALLBACK[mood])]
            tags, body = [TAG.findall(fb)[0].strip()], TAG.sub("", fb).strip()
        if not tags:
            tags = ["[surprise-oh]"] if mood != "sad" else ["[sigh]"]
        if not body.endswith(("!", ".")):
            body += "!"
        used.add(body.lower())
        ln["mood"], ln["text"], ln["caption"] = mood, tags[0] + " " + body, body   # caption: no tags


def problems_with(s, allowed, n_react):
    """Everything that would make this script wrong on screen or in the description. Empty list = usable."""
    out = []
    if len(s["lines"]) != n_react:
        out.append(f"{len(s['lines'])} reactions instead of {n_react}")
    if not 2 <= len(s["hook_text"].split()) <= 7:
        out.append(f"hook text is {len(s['hook_text'].split())} words")
    if not 4 <= len(s["comment"].split()) <= 18:
        out.append(f"comment line is {len(s['comment'].split())} words")
    if WHO_WINS.search(s["comment"]) or WHO_WINS.search(s["hook_text"]):
        out.append("asks who wins - fans already watched this fight")
    if re.search(r"\bor\b", s["comment"], re.I) and len(names_in(s["comment"])) >= 2:
        out.append("comment is an 'X or Y' pick between characters - ask an opinion or memory instead")
    for label, text in [("title", s["title"]), ("label", s["screen_text"]), ("hook", s["hook_text"]),
                        ("comment", s["comment"])]:
        # also read it in Title Case: a label is often ALL CAPS ("BELMOD ATTACKS"), which a case-sensitive match misses
        bad = names_in(text.title() if text.isupper() else text) - allowed
        if bad:
            out.append(f"{label} names {', '.join(sorted(bad))}, who is not in this clip")
    return out


def main():
    src = json.loads((WORK / "source.json").read_text(encoding="utf-8"))
    length, peaks = float(src.get("moment_len", 20)), src.get("peaks", [])
    models = [m["id"] for m in call("/models")["data"]]
    vmodel, tmodel = pick(models, VISION_PREFERENCE), pick(models, TEXT_PREFERENCE)
    # VIEWER CHECK (owner, 2026-12-12): look at the Short the way a viewer will - cold open first, frames in played
    # order - and allow only names that are confirmed on screen
    # cold open + loop only for one continuous fight scene: on a trailer montage the wrap looks random (owner)
    rot = cold_open_start(WORK / "moment.mp4", peaks, length) if src.get("kind") == "scene" else 0.0
    order = played_order(length, rot)
    times = [m for _, m in order]
    url = frame_sheet(times)
    candidates = candidate_names(src["title"])
    seen, opening, confirmed, quality = view_like_a_viewer(vmodel, url, src["title"], candidates, len(times))
    print(f"worth watching: {quality['worth_watching']}/10 - {quality['why']}; "
          f"not-a-scene frames: {quality['not_scene_frames'] or 'none'}", flush=True)
    reason = not_worth_it(quality, len(times))
    if reason:
        (WORK / "skip.json").write_text(json.dumps({"reason": reason, "seen": seen}, ensure_ascii=False, indent=1),
                                        encoding="utf-8")
        print(f"SKIP this moment: {reason}", flush=True)
        raise SystemExit(SKIP_EXIT)
    allowed = with_base_names(confirmed)
    seen = f"{seen} Under the opening text: {opening}"
    print(f"viewer frames (short s -> moment s): {order}\n[{vmodel}] viewer sees: {seen}\n"
          f"candidates: {sorted(candidates) or 'none'} -> confirmed on screen: {sorted(confirmed) or 'NOBODY'}",
          flush=True)
    n_react = 3 if len(peaks) >= 3 else 2        # owner: 2-3 reactions, on the big hits only
    at = react_times(length, peaks, n_react)
    s, problems = None, ["no script written"]
    for attempt in range(3):
        r = call("/chat/completions", {"model": tmodel, "temperature": 0.8, "max_tokens": 1200,
                                       "response_format": {"type": "json_object"},
                                       "messages": [{"role": "user", "content": PROMPT.format(
                                           title=src["title"], seen=seen, names=", ".join(sorted(allowed)) or
                                           "(none - name nobody)", moods=", ".join(MOODS), length=length,
                                           n_react=n_react,
                                           searched="; ".join(src.get("searched", [])) or "(no data - skip)")}]})
        try:
            cand = json.loads(r["choices"][0]["message"]["content"])
            cand["lines"] = [{"mood": str(ln.get("mood", "excited")).lower(), "text": str(ln.get("text", ""))}
                             for ln in cand.pop("reactions", []) if isinstance(ln, dict)][:n_react]
            while len(cand["lines"]) < n_react:  # too few: the pool fills in (shape swaps the empty text)
                cand["lines"].append({"mood": "excited", "text": ""})
            shape(cand["lines"])
            for ln, t in zip(cand["lines"], at):
                ln["at"] = t                     # render speaks each reaction here
            for k in ("title", "screen_text", "hook_text", "comment"):
                cand[k] = plain(TAG.sub("", str(cand.get(k, ""))))
            problems = problems_with(cand, allowed, n_react)
            if not problems:
                verdict = vision(vmodel, url, PICTURE.format(n=len(times), title=cand["title"],
                                                             screen_text=cand["screen_text"],
                                                             hook=cand["hook_text"]), 800)
                v = json.loads(re.search(r"\{.*\}", verdict, re.S).group(0))
                if not v.get("ok", False):
                    problems = ["picture check: " + "; ".join(v.get("wrong", ["frames contradict the text"]))]
            s = cand
        except (ValueError, KeyError, AttributeError, json.JSONDecodeError) as e:
            problems = [f"unusable reply ({e})"]
        if not problems:
            break
        print(f"attempt {attempt + 1} rejected: {'; '.join(problems)}", flush=True)
    if s is None:
        raise SystemExit("no usable script after 3 attempts")
    s["problems"], s["seen"], s["allowed_names"], s["frame_times"] = problems, seen, sorted(allowed), times
    s["cold_open"] = rot                         # render.py uses the same start the viewer check looked at
    # owner, 2026-12-12: the title also carries the official series name (always true, and what people search for)
    # - added AFTER the names/picture checks, because it names the source, not who is on screen
    series = series_of(src["title"])
    if series and series.lower() not in s["title"].lower():
        s["title"] = f"{s['title']} | {series}"
    s["words"] = sum(words(ln["text"]) for ln in s["lines"])
    (WORK / "script.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"TITLE: {s['title']}\nLABEL: {s['screen_text']}\nHOOK TEXT (on screen): {s['hook_text']}\n"
          f"DESCRIPTION LINE: {s['comment']}", flush=True)
    for ln in s["lines"]:
        print(f"  voice at {ln['at']:5.1f}s [{ln['mood']:8s}] {ln['text']}", flush=True)
    print("script checks: PASS" if not problems else "script checks: FAILED - " + "; ".join(problems), flush=True)


if __name__ == "__main__":
    main()
