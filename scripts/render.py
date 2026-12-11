"""Step 5 - render the vertical Short, layout A (owner's choice 2026-12-05): the moment is the star.

  +------------------+
  |   BIG LABEL      |  2-4 words, whole Short
  | +--------------+ |
  | | official clip| |  whole 16:9 frame, 1080 wide, sharp (only ever scaled down), plays almost all the time
  | +--------------+ |
  |  captions        |  only while the owner speaks
  |    KAKAROTZ      |
  +==================+  progress bar
Owner's format (2026-12-12): no narration, no spoken question. The hook is on-screen TEXT for the first seconds; the
owner's voice only makes 2-3 reactions (sounds, at most 2 words) just before the big hits. Scene sound ("original" clips) plays at full level and dips
under each voice line; promo clips ("ours") get a quiet CC0 music bed instead - never a song's own audio.
Loudness -14 LUFS (measured, then corrected).
"""
import json
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
ASSETS = ROOT / "assets"
FONT = str(ASSETS / "fonts" / "Anton-Regular.ttf")
W, H = 1080, 1920
CLIP_Y = 620                                     # top of the clip
BG = (12, 12, 18)
MOOD_RGB = {"calm": (60, 140, 255), "excited": (255, 196, 0), "curious": (0, 210, 190), "intense": (255, 70, 30),
            "sad": (120, 130, 170), "suspense": (150, 60, 220)}
CAPS = WORK / "caps"


def text_png(text, size, fill, stroke, name, accent=None, max_w=960):
    font = ImageFont.truetype(FONT, size)
    rows, row = [], ""
    for w in text.split():
        test = (row + " " + w).strip()
        if font.getlength(test) > max_w and row:
            rows.append(row)
            row = w
        else:
            row = test
    rows.append(row)
    lh = int(size * 1.12)
    img = Image.new("RGBA", (W, lh * len(rows) + 50), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, r in enumerate(rows):
        d.text(((W - font.getlength(r)) / 2, 10 + i * lh), r, font=font, fill=fill, stroke_width=stroke,
               stroke_fill=(0, 0, 0))
    if accent:
        bw = min(300, int(font.getlength(rows[-1])))
        d.rectangle([(W - bw) / 2, img.height - 22, (W + bw) / 2, img.height - 12], fill=accent)
    img = img.crop((0, img.getbbox()[1], W, img.getbbox()[3]))
    p = CAPS / f"{name}.png"
    img.save(p)
    return p, img.height


def chunks(text, max_words=4, max_chars=22):
    out, cur = [], []
    for w in text.split():
        if cur and (len(cur) >= max_words or len(" ".join(cur + [w])) > max_chars):
            out.append(" ".join(cur))
            cur = []
        cur.append(w)
    if cur:
        out.append(" ".join(cur))
    return out


def schedule(lines, planned):
    """Start time of each reaction: the time script.py planned (just before a big hit), never overlapping."""
    times, t_free = [], 0.0
    for ln, want in zip(lines, planned):
        t = max(want, t_free + 0.3)
        times.append(round(t, 2))
        t_free = t + ln["dur"]
    return times, t_free


def main():
    CAPS.mkdir(parents=True, exist_ok=True)
    for f in CAPS.glob("*.png"):
        f.unlink()
    src = json.loads((WORK / "source.json").read_text(encoding="utf-8"))
    script = json.loads((WORK / "script.json").read_text(encoding="utf-8"))
    lines = json.loads((WORK / "voice.json").read_text(encoding="utf-8"))["lines"]
    length = float(src["moment_len"])
    starts, voice_end = schedule(lines, [ln["at"] for ln in script["lines"]])
    total = round(max(length, voice_end + 0.5), 2)
    hold = max(0.0, total - length)              # freeze the last frame if a reaction runs past the clip
    clip_h = int(round(1080 * 9 / 16))           # moment.mp4 is 1080 wide; letterbox slot is 16:9

    # static layout layer: background, big label above the clip, channel tag
    base = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(base)
    accent = MOOD_RGB[lines[0]["mood"]]
    d.rectangle([0, CLIP_Y - 8, W, CLIP_Y - 2], fill=accent)
    d.rectangle([0, CLIP_Y + clip_h + 2, W, CLIP_Y + clip_h + 8], fill=accent)
    lab, lab_h = text_png(script["screen_text"].upper(), 132, (255, 225, 40), 10, "label", max_w=980)
    lab_img = Image.open(lab)
    base.paste(lab_img, (0, max(140, (CLIP_Y - lab_h) // 2 + 20)), lab_img)
    tag, _ = text_png("KAKAROTZ", 44, (200, 200, 210), 3, "tag")
    tag_img = Image.open(tag)
    base.paste(tag_img, (0, H - 150), tag_img)
    base.save(WORK / "base.png")

    inputs = ["-loop", "1", "-t", f"{total:.2f}", "-i", str(WORK / "base.png"), "-i", str(WORK / "moment.mp4")]
    fc = ["[0:v]fps=30,format=yuv420p,setsar=1[bg]",
          f"[1:v]tpad=stop_mode=clone:stop_duration={hold + 0.2:.2f},trim=0:{total:.2f},setpts=PTS-STARTPTS,"
          f"scale=1080:{clip_h}:force_original_aspect_ratio=decrease,pad=1080:{clip_h}:(ow-iw)/2:(oh-ih)/2:black,"
          "fps=30,format=yuv420p,setsar=1[clip]",
          f"[bg][clip]overlay=0:{CLIP_Y}[v0]"]
    last, n = "v0", 2
    cap_top = CLIP_Y + clip_h + 70
    k = 0
    # the hook is TEXT only (owner, 2026-12-12): shown under the clip from the start until just before the first
    # reaction (at most 3 s), in chunks big enough to read
    hook_end = min(3.2, (starts[0] - 0.15) if starts else 3.2)
    if script.get("hook_text") and hook_end > 0.8:
        p, _ = text_png(script["hook_text"].upper(), 92, (255, 255, 255), 8, "hook", accent=accent, max_w=980)
        inputs += ["-i", str(p)]
        fc.append(f"[{last}][{n}:v]overlay=0:{cap_top}:enable='between(t,0.2,{hook_end:.3f})'[o{n}]")
        last, n = f"o{n}", n + 1
    for ln, st in zip(lines, starts):
        parts = chunks(re.sub(r"\[[a-z-]+\]\s*", "", ln["text"]))   # sound tags are spoken, never shown
        weights = [len(c) + 2 for c in parts]
        t = st
        for c in parts:
            dur = ln["dur"] * (len(c) + 2) / sum(weights)
            p, _ = text_png(c.upper(), 104, (255, 255, 255), 9, f"c{k:03d}", accent=MOOD_RGB[ln["mood"]])
            inputs += ["-i", str(p)]
            fc.append(f"[{last}][{n}:v]overlay=0:{cap_top}:enable='between(t,{t:.3f},{t + dur:.3f})'[o{n}]")
            last, n, t, k = f"o{n}", n + 1, t + dur, k + 1
    r, g, b = accent
    fc.append(f"color=c=0x{r:02x}{g:02x}{b:02x}:s={W}x14:r=30:d={total:.2f}[bar]")
    fc.append(f"[{last}][bar]overlay=x='-w+w*t/{total:.2f}':y=H-14:shortest=1[vout]")

    # ---- audio
    voice_in = []
    for ln, st in zip(lines, starts):
        inputs += ["-i", str(WORK / ln["file"])]
        ms = int(st * 1000)
        fc.append(f"[{n}:a]aresample=48000,adelay={ms}|{ms},apad[vo{n}]")
        voice_in.append(f"[vo{n}]")
        n += 1
    if src.get("audio") == "original":
        # scene sound at full level, dipping to 30% under each voice line (plus a little margin either side)
        dips = ",".join(f"volume=0.3:enable='between(t,{st - 0.15:.2f},{st + ln['dur'] + 0.2:.2f})'"
                        for ln, st in zip(lines, starts))
        fc.append(f"[1:a]aresample=48000,apad,atrim=0:{total:.2f},{dips}[bed]")
    else:
        inputs += ["-stream_loop", "-1", "-i", str(ASSETS / "music" / "music-tension-22s.mp3")]
        fc.append(f"[{n}:a]aresample=48000,volume=0.16,atrim=0:{total:.2f},"
                  f"afade=t=out:st={total - 1.5:.2f}:d=1.5[bed]")
        n += 1
    fc.append(f"[bed]{''.join(voice_in)}amix=inputs={len(voice_in) + 1}:duration=first:normalize=0,"
              f"atrim=0:{total:.2f}[amix]")
    fc.append("[amix]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]")
    (WORK / "filter.txt").write_text(";\n".join(fc), encoding="utf-8")
    out = WORK / "short.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", *inputs, "-/filter_complex", str(WORK / "filter.txt"),
                    "-map", "[vout]", "-map", "[aout]", "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "medium",
                    "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                    str(out)], check=True)

    # loudness: one-pass loudnorm lands ~2 LU low on short, punchy mixes; measure and correct the gain once
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(out), "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    if m and abs(float(m[-1]) + 14) > 0.7:
        gain = -14 - float(m[-1])
        fixed = WORK / "short_fixed.mp4"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(out), "-c:v", "copy", "-af",
                        f"volume={gain:.2f}dB,alimiter=limit=0.85", "-c:a", "aac", "-b:a", "192k",
                        "-movflags", "+faststart", str(fixed)], check=True)
        fixed.replace(out)
        print(f"loudness {float(m[-1]):.1f} -> corrected by {gain:+.1f} dB", flush=True)
    print(f"wrote work/short.mp4 ({total:.1f}s: clip {length:.1f}s + hold {hold:.1f}s, voice at {starts})", flush=True)


if __name__ == "__main__":
    main()
