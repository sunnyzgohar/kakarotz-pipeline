"""Step 3 - script: write a 30-45 s commentary Short about the moment that was cut, one mood per line.

1. A vision model looks at 3 frames of the anchor moment (tiled into one image) and says what is on screen, so the
   script talks about the real picture instead of guessing from the upload's title.
2. A text model writes the Short as JSON: hook line over the anchor, commentary lines, a closing question that
   invites comments. Every line carries one of the owner's recorded moods (the voice step picks the matching clip).

Groq free API. Models are discovered from /v1/models at run time (they get retired without notice).
Writes work/script.json.
"""
import base64
import io
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image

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


def call(path, body=None, tries=4):
    """Groq call with retries: 429 = rate limit (wait), 400 json_validate_failed = model broke JSON mode (retry)."""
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
            time.sleep(20 if e.code == 429 else 3)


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


def describe(model, title):
    arc, cast = arc_for(title)
    tiles = [Image.open(f).convert("RGB").resize((480, 270)) for f in sorted((WORK / "frames").glob("*.jpg"))]
    sheet = Image.new("RGB", (480 * len(tiles), 270))
    for i, t in enumerate(tiles):
        sheet.paste(t, (480 * i, 0))
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=85)
    url = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    msg = (f"These are 3 frames, left to right, from a few seconds of an official Dragon Ball clip titled: {title!r}. "
           "Say in 2-3 plain sentences what happens: which characters (only if you are confident), what form or "
           "transformation, what action. Ignore any on-screen text or logos. If unsure who someone is, describe them.\n"
           "Name a form ONLY from what you literally see, using this guide (hair colour decides it):\n"
           "- blue hair, blue aura = Super Saiyan Blue\n- golden spiky hair = Super Saiyan (1, 2 or 3; long hair to the "
           "waist = Super Saiyan 3)\n- red hair, slimmer build = Super Saiyan God\n- SILVER/white hair with silver eyes "
           "= Ultra Instinct (Mastered)\n- BLACK hair with silver eyes and a silver-blue aura = Ultra Instinct Sign\n"
           "- black hair, no aura = base form\nNever call blue hair Ultra Instinct. If the hair colour is unclear, "
           "do not name a form.\n"
           "Describe only what you clearly see. Smoke or dust is NOT an energy blast; coloured clothing is NOT "
           "an aura. Only call something a beam or blast if you see a bright, glowing projectile.")
    if arc:
        msg += (f"\nThis clip is from the {arc} arc. Characters in it look like this:\n"
                + "\n".join(f"- {n}: {d}" for n, d in cast.items())
                + "\nName a character only if they match one of these descriptions.")
    r = call("/chat/completions", {"model": model, "temperature": 0.0, "max_tokens": 400,
                                   "messages": [{"role": "user", "content": [{"type": "text", "text": msg},
                                                                              {"type": "image_url", "image_url": {"url": url}}]}]})
    text = re.sub(r"<think>.*?</think>", "", r["choices"][0]["message"]["content"], flags=re.S).strip()
    return f"(Arc: {arc}) {text}" if arc else text


PROMPT = """You write YouTube Shorts for KAKAROTZ, a Dragon Ball fan channel. The SCENE is the star: the viewer
watches about {length:.0f} seconds of the official clip, and the owner's voice only cuts in briefly, like a fan
reacting next to you. Short, punchy, human. Never narrate what the viewer can already see.

SOURCE TITLE: {title}
WHAT IS ON SCREEN: {seen}

Write exactly {n_lines} spoken lines:
1. HOOK (over the first seconds): 5 to 10 words. A bold take a fan wants to argue with, or a stake they can't
   ignore. Examples of the energy: "Pan is way stronger than she looks." / "Jiren didn't even flinch, and that's
   terrifying." Never start with "In this video", "Did you know", "I wonder", "Have you ever".
{middle}{last}. QUESTION (at the end): 8 to 14 words, ONE specific either/or question to answer in the comments.

Rules:
- FACTS: only what every long-time fan knows is canon (characters, arc, famous forms and events). NEVER invent
  technique names, numbers, episode facts or "hidden details". When unsure, give an opinion instead.
- The form or character named in WHAT IS ON SCREEN is authoritative.
- Talk about the scene only; never mention music, songs, trailers, subtitles or the upload.
- It must sound like a real fan reacting LIVE, not someone reading: fragments, exclamations, "oh", "no way",
  "come on", "look at that". Use ! where you'd raise your voice.
- SOUND TAGS make it human. Put at most ONE per line, at the very start, only where it fits:
  [surprise-oh] [surprise-wa] [surprise-ah] (shock or awe), [laughter] (cocky or funny moment), [sigh] (sad or
  weary), [question-en] (only on the final question). REACTIONS should usually start with a surprise tag.
- Spoken English with contractions. No hashtags, emojis or stage directions (tags above are the only exception).
- Each line gets ONE mood: {moods}. HOOK: intense, suspense, excited or curious. REACTIONS: excited or intense
  (sad only if the scene is a loss). QUESTION: curious.
- Also write: a title under 60 characters naming the moment or a "vs" (no lies), and 2-4 words of big text that
  sits above the clip for the whole Short (a punchy label, not a sentence).

Reply with JSON only:
{{"title": "...", "screen_text": "...", "lines": [{{"mood": "...", "text": "..."}}]}}"""


CHECK = """You are a Dragon Ball fact-checker. Below is a Short script as JSON, and what is really on screen:
{seen}

Rewrite a line ONLY if it makes a concrete claim that is wrong or doubtful: an invented technique, gesture, number or
episode fact, a "hidden detail", a wrong arc, a character or form that is not the one on screen. Opinions,
feelings and hype are NOT claims - leave those lines exactly as they are. Most lines should stay unchanged.
A rewritten line keeps its mood, length and punchy spoken style; do not turn it into "I feel..." or "I wonder...".
Line 0 is the HOOK: if you must change it, keep it a bold, arguable take - never make it vaguer or softer.
Keep sound tags like [surprise-oh] or [laughter] exactly where they are.
Also remove any mention of music, songs, openings or trailers.

Reply with the full corrected script as JSON only, same shape, plus "changed": [indices of rewritten lines].
SCRIPT:
{script}"""


def plain(text):
    """Typography an English voice model reads cleanly."""
    for a, b in (("‑", "-"), ("‐", "-"), ("—", ", "), ("–", ", "), ("’", "'"),
                 ("‘", "'"), ("“", '"'), ("”", '"'), ("…", "...")):
        text = text.replace(a, b)
    return re.sub(r"\s+", " ", text).strip()


TAG = re.compile(r"\[[a-z]+(?:-[a-z]+)?\]\s*")
ALLOWED_TAGS = {"[laughter]", "[sigh]", "[question-en]", "[surprise-ah]", "[surprise-oh]", "[surprise-wa]"}


def shape(lines):
    """Make delivery follow the scene, whatever the model returned: reactions are excited/intense and open with a
    surprise sound, the question is curious; unknown tags are dropped and at most one tag leads each line."""
    last = len(lines) - 1
    for i, ln in enumerate(lines):
        text = plain(ln["text"])
        tags = [t.strip() for t in TAG.findall(text) if t.strip() in ALLOWED_TAGS]
        body = TAG.sub("", text).strip()
        mood = ln.get("mood", "calm")
        if 0 < i < last:                         # reaction on an action peak
            if mood not in ("excited", "intense", "sad"):
                mood = "excited"
            if not tags:
                tags = ["[surprise-oh]"] if mood != "sad" else ["[sigh]"]
            if not body.endswith(("!", "?", ".")):
                body += "!"
        elif i == last:
            mood = "curious"
            tags = [t for t in tags if t == "[question-en]"]
        elif mood in ("calm", "sad"):
            mood = "intense"
        ln["mood"] = mood
        ln["text"] = (tags[0] + " " + body) if tags else body
        ln["caption"] = body                     # what is shown on screen: no tags


def main():
    src = json.loads((WORK / "source.json").read_text(encoding="utf-8"))
    models = [m["id"] for m in call("/models")["data"]]
    vmodel, tmodel = pick(models, VISION_PREFERENCE), pick(models, TEXT_PREFERENCE)
    seen = describe(vmodel, src["title"])
    print(f"[{vmodel}] sees: {seen}", flush=True)
    # one quick reaction per motion peak found by the cut step (0-2), each 3-8 words
    n_peaks = len(src.get("peaks", []))
    middle = "".join(f"{i + 2}. REACTION at a peak of the action: 3 to 8 words, a gut reaction, not a description "
                     "(e.g. \"Oh, she's not playing around.\").\n" for i in range(n_peaks))
    n_lines = n_peaks + 2
    for attempt in range(3):
        r = call("/chat/completions", {"model": tmodel, "temperature": 0.8, "max_tokens": 2000,
                                       "response_format": {"type": "json_object"},
                                       "messages": [{"role": "user", "content": PROMPT.format(
                                           title=src["title"], seen=seen, moods=", ".join(MOODS),
                                           length=src.get("moment_len", 20), n_lines=n_lines, middle=middle,
                                           last=n_lines)}]})
        try:
            s = json.loads(r["choices"][0]["message"]["content"])
            lines = [ln for ln in s["lines"] if ln.get("text", "").strip()]
            for ln in lines:
                ln["mood"] = ln.get("mood", "calm").lower() if ln.get("mood", "").lower() in MOODS else "calm"
            words = sum(len(ln["text"].split()) for ln in lines)
            if not (15 <= words <= 50) or len(lines) != n_lines:
                raise ValueError(f"{words} words in {len(lines)} lines")
            s["lines"], s["words"], s["seen"] = lines, words, seen
            break
        except (ValueError, KeyError, json.JSONDecodeError) as e:
            print(f"attempt {attempt + 1} rejected: {e}", flush=True)
    else:
        raise SystemExit("no usable script after 3 attempts")
    # second pass: a fact-check that turns any doubtful claim into opinion (fans fact-check everything)
    draft = {k: s[k] for k in ("title", "screen_text", "lines")}
    r = call("/chat/completions", {"model": tmodel, "temperature": 0.1, "max_tokens": 2000,
                                   "response_format": {"type": "json_object"},
                                   "messages": [{"role": "user", "content": CHECK.format(
                                       script=json.dumps(draft, ensure_ascii=False), seen=seen)}]})
    try:
        fixed = json.loads(r["choices"][0]["message"]["content"])
        if len(fixed.get("lines", [])) == n_lines:
            for ln in fixed["lines"]:
                ln["mood"] = ln.get("mood", "calm").lower() if ln.get("mood", "").lower() in MOODS else "calm"
            s["changed_by_factcheck"] = fixed.get("changed", [])
            s["draft_lines"], s["lines"] = s["lines"], fixed["lines"]
            s["title"] = fixed.get("title", s["title"])
    except (KeyError, json.JSONDecodeError) as e:
        print(f"fact-check pass unusable ({e}); keeping the draft", flush=True)
    shape(s["lines"])
    s["title"], s["screen_text"] = plain(TAG.sub("", s["title"])), plain(TAG.sub("", s["screen_text"]))
    s["words"] = sum(len(ln["text"].split()) for ln in s["lines"])
    print(f"fact-check rewrote lines: {s.get('changed_by_factcheck', [])}", flush=True)
    (WORK / "script.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"TITLE: {s['title']}\nSCREEN: {s['screen_text']}  ({s['words']} words)", flush=True)
    for ln in s["lines"]:
        print(f"  [{ln['mood']:8s}] {ln['text']}", flush=True)


if __name__ == "__main__":
    main()
