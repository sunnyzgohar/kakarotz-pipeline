"""Step 3 - script: a few words of the owner's voice over the moment - a short hook, 1-3 word reactions, a question.

Owner's direction (2026-12-07, after deleting a Short whose commentary did not match the picture): no commentary on
every scene, just a few words or reactions. So:
  HOOK      3-6 words, a take that stays true whatever part of the clip is shown - never a claimed action, because
            the cut ~24 s are often NOT the event in the upload title (tested 2026-12-07 on "Beerus Hits Bulma")
  REACTIONS 1-3 words on each action peak, pure exclamation - no names, no description, so they cannot be wrong
  QUESTION  one either/or question for the comments
Guards (the old LLM fact-check pass was removed: it ADDED a wrong character, Belmod, to a Beerus/Bulma clip):
  - names check, in code: any Dragon Ball name in the hook, question, title or label must be in the upload title or
    the arc's cast list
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

# Every Dragon Ball name the writer might drop. A name in the script must be one the title or the arc allows.
# Case-sensitive on purpose ("Pan", "Cell" as names); "Hit" is left out - too common as a plain word.
DB_NAMES = ["Goku", "Vegeta", "Gohan", "Goten", "Trunks", "Piccolo", "Krillin", "Bulma", "Chi-Chi", "Videl", "Pan",
            "Bra", "Yamcha", "Tien", "Chiaotzu", "Master Roshi", "Roshi", "Android 17", "Android 18", "Android 16",
            "Frieza", "Cooler", "Cell", "Cell Max", "Buu", "Majin Buu", "Kid Buu", "Babidi", "Dabura", "Raditz",
            "Nappa", "Bardock", "Broly", "Paragus", "Cheelai", "Beerus", "Whis", "Champa", "Vados", "Zeno", "Jiren",
            "Toppo", "Belmod", "Dyspo", "Kefla", "Caulifla", "Kale", "Cabba", "Zamasu", "Goku Black", "Hearts",
            "Moro", "Granolah", "Gas", "Gamma", "Gamma 1", "Gamma 2", "Magenta", "Hedo", "Gogeta", "Vegito",
            "Gotenks", "Shenron", "King Kai", "Supreme Kai", "Mr. Satan", "Hercule", "Uub", "Omega Shenron",
            "Baby", "Janemba", "Hirudegarn", "Glorio", "Gomah", "Masked Majin", "Yamcha", "Launch", "Oolong"]
JP_NAMES = {"悟空": "Goku", "ベジータ": "Vegeta", "悟飯": "Gohan", "ピッコロ": "Piccolo", "ビルス": "Beerus",
            "ウイス": "Whis", "ブルマ": "Bulma", "フリーザ": "Frieza", "ブロリー": "Broly", "ジレン": "Jiren",
            "トランクス": "Trunks", "悟天": "Goten", "クリリン": "Krillin", "セル": "Cell", "ブウ": "Buu",
            "ザマス": "Zamasu", "ゴクウブラック": "Goku Black", "パン": "Pan", "ゴマー": "Gomah"}


def arc_for(title):
    t = title.lower()
    for name, keys, cast in ARCS:
        if any(k in t for k in keys):
            return name, cast
    return None, {}


def names_in(text):
    """Dragon Ball names in a piece of text (longest first, so 'Goku Black' is not also counted as 'Goku')."""
    found, rest = set(), text
    for n in sorted(DB_NAMES, key=len, reverse=True):
        if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", rest):
            found.add(n)
            rest = re.sub(rf"(?<![\w-]){re.escape(n)}(?![\w-])", " ", rest)
    return found


def allowed_names(title):
    _, cast = arc_for(title)
    ok = names_in(title) | {en for jp, en in JP_NAMES.items() if jp in title}
    for n in cast:
        ok |= {p.strip() for p in n.split("/")}
    ok |= {n.split()[0] for n in ok if " " in n and n.split()[1].isdigit()}   # "Gamma 1" also allows "Gamma"
    return ok


def frame_times(length, peaks, n=6):
    """Where to look: just after the hook starts, every action peak, the closing seconds; filled evenly to n."""
    times = sorted({round(t, 2) for t in [min(1.0, length / 4), *[p for p in peaks if 0 < p < length],
                                          max(length - 1.5, 0.1)]})
    for _ in range(n):                           # bounded: a very short clip cannot loop forever
        if len(times) >= n or len(times) < 2:
            break
        a, b = max(zip(times, times[1:]), key=lambda ab: ab[1] - ab[0])   # split the widest gap
        times = sorted(set(times) | {round((a + b) / 2, 2)})
    return times[:n]


def frame_sheet(times):
    """Frames grabbed from the moment itself (not the 3 the PC cut), tiled 3 x 2 into one image for the vision model."""
    tiles = []
    for i, t in enumerate(times):
        out = WORK / f"look_{i}.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(WORK / "moment.mp4"),
                        "-frames:v", "1", "-vf", "scale=480:270:force_original_aspect_ratio=decrease,"
                        "pad=480:270:(ow-iw)/2:(oh-ih)/2", str(out)], check=True)
        tiles.append(Image.open(out).convert("RGB"))
        out.unlink()
    cols = 3
    sheet = Image.new("RGB", (480 * cols, 270 * ((len(tiles) + cols - 1) // cols)))
    for i, t in enumerate(tiles):
        sheet.paste(t, (480 * (i % cols), 270 * (i // cols)))
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def vision(model, url, text, max_tokens=400):
    r = call("/chat/completions", {"model": model, "temperature": 0.0, "max_tokens": max_tokens,
                                   "messages": [{"role": "user", "content": [{"type": "text", "text": text},
                                                                             {"type": "image_url",
                                                                              "image_url": {"url": url}}]}]})
    return re.sub(r"<think>.*?</think>", "", r["choices"][0]["message"]["content"], flags=re.S).strip()


def describe(model, url, title, n):
    arc, cast = arc_for(title)
    msg = (f"These are {n} frames in time order (left to right, top row first) from one official Dragon Ball clip "
           f"titled: {title!r}. In 2-3 plain sentences, say what happens. Name a character only if they match the "
           "cast below; otherwise describe them. Ignore on-screen text or logos. Smoke or dust is NOT an energy "
           "blast; coloured clothing is NOT an aura. Only call something a beam if you see a bright projectile.")
    if arc:
        msg += (f"\nThis clip is from the {arc} arc. Characters in it look like this:\n"
                + "\n".join(f"- {n}: {d}" for n, d in cast.items()))
    text = vision(model, url, msg)
    return f"(Arc: {arc}) {text}" if arc else text


PROMPT = """You write the few spoken words for a YouTube Short on KAKAROTZ, a Dragon Ball fan channel. The SCENE is
the star: about {length:.0f} seconds of the official clip plays with its own sound, and the owner's voice only cuts in
for a handful of words, like a fan reacting next to you. Never narrate or describe what is on screen.

OFFICIAL UPLOAD TITLE (tells you who and which story - but the seconds shown are only PART of that clip, so the
event in the title may not be on screen): {title}
ROUGH LOOK AT THE FRAMES (may be wrong about who is who - never trust it for names): {seen}
NAMES YOU MAY USE (no other Dragon Ball name at all): {names}

IMPORTANT: never claim a specific action happens in these seconds ("Beerus slaps Bulma", "Goku blasts him", "she
transforms"). The viewer sees the clip; a claimed action that is not on screen looks fake.

Write exactly {n_lines} spoken lines:
1. HOOK (first seconds): 3 to 6 words, a bold take that stays true whatever part of the clip is shown - about a
   character's nature, the stakes or the mood. Energy examples: "You do NOT make Beerus angry." / "A god's temper
   is no joke." / "Pan is way tougher than she looks." Only use names from the list.
{middle}{last}. QUESTION (last seconds): 6 to 12 words, ONE either/or question for the comments, only listed names.

Rules:
- Reactions are pure exclamations: no names, no description, nothing a viewer could check against the picture.
- Never invent technique names, numbers, forms, episode facts or "hidden details".
- Never mention music, songs, trailers, subtitles or the upload.
- SOUND TAGS make it human. At most ONE per line, at the very start: [surprise-oh] [surprise-wa] [surprise-ah]
  (shock or awe), [laughter] (cocky or funny), [sigh] (sad), [question-en] (only on the final question).
- Spoken English with contractions. No hashtags, emojis or stage directions.
- Each line gets ONE mood: {moods}. HOOK: intense, suspense, excited or curious. REACTIONS: excited or intense
  (sad only if it is a loss). QUESTION: curious.
- Also write: a YouTube title under 60 characters with listed names and a take or the story, but no claimed action
  (good: "Beerus Is Not Someone You Anger" / "Piccolo vs Pan: Training Day"; bad: "Beerus Slaps Bulma"), and 2-4
  words of big text that sits above the clip (a punchy label, not a sentence, no claimed action).

Reply with JSON only:
{{"title": "...", "screen_text": "...", "lines": [{{"mood": "...", "text": "..."}}]}}"""

PICTURE = """These {n} frames (time order, left to right, top row first) are the whole moment a YouTube Short shows.
Its text is below. Flag a piece ONLY if the frames clearly CONTRADICT it - e.g. it names someone who is plainly not
in any frame, or claims an action, glow, beam or form that is plainly absent. Hype, opinions and questions are fine.
If you cannot tell, it is fine. Reply JSON only: {{"ok": true|false, "wrong": ["<piece>: <why>", ...]}}

TITLE: {title}
LABEL: {screen_text}
HOOK: {hook}"""

REACTION_FALLBACK = {"excited": ["[surprise-wa] Whoa!", "[surprise-oh] No way!", "[surprise-ah] Oh!"],
                     "intense": ["[surprise-oh] Oh no!", "[surprise-wa] Brutal!", "[surprise-ah] Ouch!"],
                     "sad": ["[sigh] Oh no..."]}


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
    """Make delivery follow the scene, whatever the model returned: reactions are excited/intense, at most 3 words,
    nameless, and open with a surprise sound; the question is curious; unknown tags dropped, one tag per line."""
    last = len(lines) - 1
    for i, ln in enumerate(lines):
        text = plain(ln["text"])
        tags = [t.strip() for t in TAG.findall(text) if t.strip() in ALLOWED_TAGS]
        body = TAG.sub("", text).strip()
        mood = ln.get("mood", "calm")
        if 0 < i < last:                         # reaction on an action peak
            if mood not in ("excited", "intense", "sad"):
                mood = "excited"
            if len(body.split()) > 3 or names_in(body):
                pool = REACTION_FALLBACK[mood]   # too wordy or names someone: swap for a safe exclamation
                fb = pool[i % len(pool)]
                tags, body = [TAG.findall(fb)[0].strip()], TAG.sub("", fb).strip()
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


def problems_with(s, allowed, n_lines):
    """Everything that would make this script wrong on screen. Empty list = usable."""
    out = []
    lines = s["lines"]
    if len(lines) != n_lines:
        out.append(f"{len(lines)} lines instead of {n_lines}")
        return out
    if not 2 <= words(lines[0]["text"]) <= 8:
        out.append(f"hook is {words(lines[0]['text'])} words")
    if not 4 <= words(lines[-1]["text"]) <= 16:
        out.append(f"question is {words(lines[-1]['text'])} words")
    for label, text in [("title", s["title"]), ("label", s["screen_text"]), ("hook", lines[0]["text"]),
                        ("question", lines[-1]["text"])]:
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
    times = frame_times(length, peaks)
    url = frame_sheet(times)
    seen = describe(vmodel, url, src["title"], len(times))
    allowed = allowed_names(src["title"])
    print(f"frames at {times}\n[{vmodel}] sees: {seen}\nnames allowed: {sorted(allowed) or 'none'}", flush=True)
    middle = "".join(f"{i + 2}. REACTION on a peak of the action: 1 to 3 words, a gut exclamation "
                     "(e.g. \"No way!\", \"Oh, come on!\", \"Brutal!\").\n" for i in range(len(peaks)))
    n_lines = len(peaks) + 2
    s, problems = None, ["no script written"]
    for attempt in range(3):
        r = call("/chat/completions", {"model": tmodel, "temperature": 0.8, "max_tokens": 1200,
                                       "response_format": {"type": "json_object"},
                                       "messages": [{"role": "user", "content": PROMPT.format(
                                           title=src["title"], seen=seen, names=", ".join(sorted(allowed)) or
                                           "(none - name nobody)", moods=", ".join(MOODS), length=length,
                                           n_lines=n_lines, middle=middle, last=n_lines)}]})
        try:
            cand = json.loads(r["choices"][0]["message"]["content"])
            cand["lines"] = [ln for ln in cand["lines"] if ln.get("text", "").strip()]
            for ln in cand["lines"]:
                ln["mood"] = ln.get("mood", "calm").lower() if ln.get("mood", "").lower() in MOODS else "calm"
            cand["title"], cand["screen_text"] = plain(TAG.sub("", cand["title"])), plain(TAG.sub("", cand["screen_text"]))
            if len(cand["lines"]) == n_lines:
                shape(cand["lines"])
            problems = problems_with(cand, allowed, n_lines)
            if not problems:
                verdict = vision(vmodel, url, PICTURE.format(n=len(times), title=cand["title"],
                                                             screen_text=cand["screen_text"],
                                                             hook=TAG.sub("", cand["lines"][0]["text"])), 800)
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
    s["words"] = sum(words(ln["text"]) for ln in s["lines"])
    (WORK / "script.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"TITLE: {s['title']}\nSCREEN: {s['screen_text']}  ({s['words']} words)", flush=True)
    for ln in s["lines"]:
        print(f"  [{ln['mood']:8s}] {ln['text']}", flush=True)
    print("script checks: PASS" if not problems else "script checks: FAILED - " + "; ".join(problems), flush=True)


if __name__ == "__main__":
    main()
