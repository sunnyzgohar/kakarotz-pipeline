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

from coldopen import cold_open_start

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


WHOOSH_GAP = 4.0


def sfx_events(video, rot, length, starts, lines):
    """(time in the Short, effect, volume): a whoosh on shot changes - at most one every WHOOSH_GAP s (a trailer can
    cut 2x a second: a whoosh on each would be constant noise), never on top of a voice reaction - and a soft
    impact under each reaction's big hit."""
    err = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(video), "-an", "-vf",
                          "scale=320:-2,select='gt(scene,0.32)',showinfo", "-f", "null", "-"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    cuts = sorted(((float(t) - rot) % length) for t in re.findall(r"pts_time:([\d.]+)", err))
    busy = [(st - 0.2, st + ln["dur"] + 0.1) for ln, st in zip(lines, starts)]
    events, last = [], -9.0
    for i, c in enumerate(cuts):
        if c < 0.5 or c > length - 0.4 or c - last < WHOOSH_GAP or any(a <= c <= b for a, b in busy):
            continue
        events.append((c - 0.12, ("whoosh-short", "whoosh-soft", "whoosh-medium-1s")[i % 3], 0.35))
        last = c
    for ln, st in zip(lines, starts):           # the reaction is spoken just before the hit (peak - 0.25 s)
        events.append((st + 0.2, ("impact-soft-2", "impact-soft-3")[len(events) % 2], 0.55))
    return events


def main():
    CAPS.mkdir(parents=True, exist_ok=True)
    for f in CAPS.glob("*.png"):
        f.unlink()
    src = json.loads((WORK / "source.json").read_text(encoding="utf-8"))
    script = json.loads((WORK / "script.json").read_text(encoding="utf-8"))
    lines = json.loads((WORK / "voice.json").read_text(encoding="utf-8"))["lines"]
    length = float(src["moment_len"])
    # COLD OPEN + SEAMLESS LOOP (owner, 2026-12-12): the Short starts just before the biggest hit, plays to the end
    # of the moment, cuts to its start (the build-up) and stops exactly where it began - so YouTube's replay runs
    # straight on with no visible seam. Reaction times rotate with the picture.
    rot = script.get("cold_open")              # script.py already chose it (its viewer check saw this order)
    if rot is None:
        rot = (cold_open_start(WORK / "moment.mp4", src.get("peaks", []), length)
               if src.get("kind") == "scene" else 0.0)  # cold open only for one continuous fight scene
    pairs = sorted(zip(lines, [(ln["at"] - rot) % length for ln in script["lines"]]), key=lambda p: p[1])
    lines = [p[0] for p in pairs]
    starts, voice_end = schedule(lines, [p[1] for p in pairs])
    if voice_end > length - 0.2:                 # a reaction must finish before the loop point: pull it earlier
        shift = voice_end - (length - 0.2)
        starts = [round(max(0.2, s - shift), 2) for s in starts]
    total = round(length, 2)
    clip_h = int(round(1080 * 9 / 16))           # moment.mp4 is 1080 wide; letterbox slot is 16:9

    # static layout layer: background, big label above the clip, channel tag
    base = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(base)
    accent = MOOD_RGB[lines[0]["mood"]]
    d.rectangle([0, CLIP_Y - 8, W, CLIP_Y - 2], fill=accent)
    d.rectangle([0, CLIP_Y + clip_h + 2, W, CLIP_Y + clip_h + 8], fill=accent)
    lab, lab_h = text_png(script["screen_text"].upper(), 132, (255, 225, 40), 10, "label", max_w=980)
    lab_y = max(140, (CLIP_Y - lab_h) // 2 + 20)     # label is overlaid later: the hook text takes its place first
    tag, _ = text_png("KAKAROTZ", 44, (200, 200, 210), 3, "tag")
    tag_img = Image.open(tag)
    base.paste(tag_img, (0, H - 150), tag_img)
    base.save(WORK / "base.png")

    inputs = ["-loop", "1", "-t", f"{total:.2f}", "-i", str(WORK / "base.png"), "-i", str(WORK / "moment.mp4")]
    fit = (f"scale=1080:{clip_h}:force_original_aspect_ratio=decrease,pad=1080:{clip_h}:(ow-iw)/2:(oh-ih)/2:black,"
           "fps=30,format=yuv420p,setsar=1")
    if rot > 0:                                  # [big hit .. end] then [start .. big hit]
        fc = ["[0:v]fps=30,format=yuv420p,setsar=1[bg]",
              f"[1:v]split[va][vb]",
              f"[va]trim=start={rot:.3f}:end={length:.3f},setpts=PTS-STARTPTS,{fit}[ca]",
              f"[vb]trim=start=0:end={rot:.3f},setpts=PTS-STARTPTS,{fit}[cb]",
              "[ca][cb]concat=n=2:v=1:a=0[clip]"]
    else:
        fc = ["[0:v]fps=30,format=yuv420p,setsar=1[bg]",
              f"[1:v]trim=0:{total:.2f},setpts=PTS-STARTPTS,{fit}[clip]"]
    fc.append(f"[bg][clip]overlay=0:{CLIP_Y}:shortest=1[v0]")
    last, n = "v0", 2
    cap_top = CLIP_Y + clip_h + 70
    k = 0
    # the hook is TEXT only (owner, 2026-12-12): big, in the label's place over the cold open (about 2.8 s), then
    # the label takes over for the rest of the Short
    hook_end = 2.8 if script.get("hook_text") else 0.0
    if hook_end:
        p, hook_h = text_png(script["hook_text"].upper(), 112, (255, 255, 255), 10, "hook", accent=accent,
                             max_w=1000)
        inputs += ["-i", str(p)]
        fc.append(f"[{last}][{n}:v]overlay=0:{max(110, (CLIP_Y - hook_h) // 2 + 20)}:"
                  f"enable='lt(t,{hook_end:.3f})'[o{n}]")
        last, n = f"o{n}", n + 1
    inputs += ["-i", str(lab)]
    fc.append(f"[{last}][{n}:v]overlay=0:{lab_y}:enable='gte(t,{hook_end:.3f})'[o{n}]")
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
        if rot > 0:                              # scene sound rotates with the picture, so the loop is seamless too
            fc.append("[1:a]aresample=48000,asplit[aa][ab]")
            fc.append(f"[aa]atrim=start={rot:.3f}:end={length:.3f},asetpts=PTS-STARTPTS[a1]")
            fc.append(f"[ab]atrim=start=0:end={rot:.3f},asetpts=PTS-STARTPTS[a2]")
            fc.append(f"[a1][a2]concat=n=2:v=0:a=1,apad,atrim=0:{total:.2f},{dips}[bed]")
        else:
            fc.append(f"[1:a]aresample=48000,apad,atrim=0:{total:.2f},{dips}[bed]")
    else:
        # Trailers/previews (owner, 2026-12-12): no music bed ("too loud") and never the trailer's own audio (its
        # score is a Content ID match) - instead quiet CC0 whooshes on the shot changes and a soft impact on each
        # big hit, so the edit still has sound.
        fc.append(f"anullsrc=r=48000:cl=mono,atrim=0:{total:.2f}[silence]")
        events = sfx_events(WORK / "moment.mp4", rot, length, starts, lines)
        sfx_in = []
        for t, name, vol in events:
            inputs += ["-i", str(ASSETS / "sfx" / f"{name}.wav")]
            ms = int(max(0.0, t) * 1000)
            fc.append(f"[{n}:a]aresample=48000,volume={vol},adelay={ms}|{ms},apad[sx{n}]")
            sfx_in.append(f"[sx{n}]")
            n += 1
        fc.append(f"[silence]{''.join(sfx_in)}amix=inputs={len(sfx_in) + 1}:duration=first:normalize=0[bed]")
        print(f"sound: {len(events)} CC0 effects (whooshes on shot changes, impacts on hits), no music", flush=True)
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
    print(f"wrote work/short.mp4 ({total:.1f}s, starts {rot:.1f}s into the moment, loops seamlessly; "
          f"voice at {starts})", flush=True)


if __name__ == "__main__":
    main()
