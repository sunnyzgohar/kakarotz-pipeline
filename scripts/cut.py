"""Step 2 - cut: download the picked official clip and cut its strongest continuous MOMENT (18-24 s).

Owner's direction (2026-12-05): the moment is the star, not the voice-over. So the Short is mostly real footage,
shown whole (letterboxed 16:9, never cropped to a tall slice, never stretched - downloaded at up to 1080p and only
scaled DOWN), with the owner's voice cutting in briefly at the peaks.

Sound: "original" (fight scenes) keeps the scene's own audio - hits, blasts, shouting. "ours" (trailers, previews,
openings) is downloaded picture-only, because those carry music, the strictest Content ID match.

Intensity = how much the picture changes frame to frame. Writes:
  work/moment.mp4   1080 px wide, original aspect, with scene audio when allowed
  work/frames/*.jpg 3 sharp frames across the moment, for the script writer
  source.json       + moment_start, moment_len, peaks (seconds into the moment, for the voice reactions)
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from net import network_error, online, wait_for_internet

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
EDGE_S = 2.5                 # skip studio logos / end cards
FPS = 10
MIN_LEN, MAX_LEN = 12.0, 24.0


def run(cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, encoding="utf-8", errors="replace")


def download(src):
    out, tag = WORK / "source.mp4", WORK / "source.id"
    if out.exists() and tag.exists() and tag.read_text().strip() == src["id"]:
        return out                               # same clip already here (re-runs while tuning)
    for f in WORK.glob("source.*"):
        if f.suffix not in (".json",):
            f.unlink()
    fmt = ("bv*[height<=1080]+ba/b[height<=1080]" if src["audio"] == "original"
           else "bv*[height<=1080][ext=mp4]/bv*[height<=1080]")
    # YouTube only serves the HD streams after a JavaScript challenge: yt-dlp solves it with Node (preinstalled on
    # GitHub runners) and its own solver script. Without them only ~360-720p is offered.
    # A stalled connection once hung a batch for good (0 bytes, no error): drop a silent socket after 30 s, retry a
    # few times, and give up on the clip after 10 min so the batch moves on instead of freezing overnight.
    cmd = [sys.executable, "-m", "yt_dlp", "--js-runtimes", "node", "--remote-components", "ejs:github",
           "--socket-timeout", "30", "--retries", "5", "--fragment-retries", "5",
           "-f", fmt, "--merge-output-format", "mp4", "--no-playlist", "-o", str(out), src["url"]]
    print("+", " ".join(cmd), flush=True)
    # The home connection drops for minutes at a time, and a failed clip is marked used for good. So a failure while
    # the PC is offline is NOT the clip's fault: wait for the internet to come back and try again. Only a failure
    # with the internet up (removed video, region block, broken stream) counts against the clip.
    for attempt in range(1, 5):
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=600)
            break
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
            err = (getattr(e, "stderr", "") or "").strip()[-300:]
            print(f"download attempt {attempt} failed: {err or type(e).__name__}", flush=True)
            if online() and not network_error(err):
                raise
            if attempt == 4 or not wait_for_internet():
                raise
    tag.write_text(src["id"])
    return out


def motion_curve(video):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(video), "-an", "-vf",
                        f"fps={FPS},scale=160:-2,tblend=all_mode=difference,signalstats,"
                        "metadata=print:key=lavfi.signalstats.YAVG", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    vals = [float(m) for m in re.findall(r"lavfi\.signalstats\.YAVG=([\d.]+)", r.stderr)]
    if not vals:
        raise SystemExit("could not measure motion: " + r.stderr[-300:])
    return vals


def smooth(v, k=FPS):
    out, acc = [], 0.0
    for i, x in enumerate(v):
        acc += x - (v[i - k] if i >= k else 0)
        out.append(acc / min(i + 1, k))
    return out


def main():
    src = json.loads((WORK / "source.json").read_text(encoding="utf-8"))
    video = download(src)
    curve = motion_curve(video)
    # channel end cards ("watch on CR / subscribe") are animated and would win on motion: drop them
    tail = {"Crunchyroll": 13.0}.get(src["channel"], 0.0)
    if tail and len(curve) / FPS > tail + 2 * MIN_LEN:
        curve = curve[: len(curve) - int(tail * FPS)]
    clip_len = len(curve) / FPS
    length = max(MIN_LEN, min(MAX_LEN, clip_len - 2 * EDGE_S))
    n = int(length * FPS)
    lo, hi = int(EDGE_S * FPS), max(int(EDGE_S * FPS) + 1, len(curve) - int(EDGE_S * FPS) - n)
    # strongest sustained stretch: total motion, damped by the share of still frames (talking heads, title cards)
    best, best_i = -1.0, lo
    for i in range(lo, hi):
        w = curve[i:i + n]
        score = sum(w) / n * (sum(1 for x in w if x > 3) / n)
        if score > best:
            best, best_i = score, i
    start = best_i / FPS
    # peaks for the voice reactions: biggest 1-s motion bursts, >=5 s apart, not in the first 4 s or last 5 s
    sm = smooth(curve[best_i:best_i + n])
    order = sorted(range(len(sm)), key=lambda i: -sm[i])
    peaks = []
    for i in order:
        t = i / FPS
        if 4.0 <= t <= length - 5.0 and all(abs(t - p) >= 5.0 for p in peaks):
            peaks.append(round(t, 2))
        if len(peaks) == 2:
            break
    peaks.sort()
    print(f"clip {clip_len:.0f}s ({src['kind']}, audio {src['audio']}): moment {length:.0f}s from {start:.1f}s, "
          f"score {best:.1f}, peaks {peaks}", flush=True)

    # whole frame, scaled DOWN to 1080 wide. Promo material (not scene clips) burns lyrics into the bottom band and
    # logos into the top corners, so for those trim a thin border; scene clips are shown untouched.
    vf = "scale=1080:-2:flags=lanczos" if src["kind"] == "scene" else \
        "crop=iw*0.90:ih*0.82:iw*0.05:ih*0.05,scale=1080:-2:flags=lanczos"
    cmd = ["ffmpeg", "-y", "-ss", f"{start:.2f}", "-t", f"{length:.2f}", "-i", str(video), "-vf",
           vf + ",fps=30,format=yuv420p,setsar=1", "-c:v", "libx264", "-preset", "medium", "-crf", "20"]
    cmd += (["-c:a", "aac", "-b:a", "192k", "-ar", "48000"] if src["audio"] == "original" else ["-an"])
    run(cmd + [str(WORK / "moment.mp4")])

    frames = WORK / "frames"
    shutil.rmtree(frames, ignore_errors=True)
    frames.mkdir()
    # 3 frames for the vision model: the opening (under the hook) and the action peaks (under the reactions), each
    # nudged to the sharpest instant within +-0.6 s so a fast scene is still readable
    wanted = [1.0] + peaks
    while len(wanted) < 3:
        wanted.append(length / 2 if len(wanted) == 1 else length * 0.8)
    for k, w in enumerate(sorted(wanted)[:3]):
        c = best_i + int(w * FPS)
        near = range(max(best_i, c - 6), min(best_i + n, c + 7))
        j = min(near, key=lambda i: curve[i]) if near else c
        t = j / FPS
        run(["ffmpeg", "-y", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1", "-vf", "scale=640:-2",
             str(frames / f"f{k}.jpg")])
    src.update(moment_start=start, moment_len=round(length, 2), peaks=peaks, motion_score=round(best, 2))
    (WORK / "source.json").write_text(json.dumps(src, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote work/moment.mp4 and 3 frames", flush=True)


if __name__ == "__main__":
    main()
