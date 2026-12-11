"""Quality gate before a Short may go public by itself (the owner chose auto-publish; this is the safety net).

Writes work/check.json {"ok": bool, "problems": [...]}. upload.py publishes only when ok; otherwise the Short is
uploaded PRIVATE and held for the owner. A held Short is better than a broken one in public.
"""
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"


def probe(args):
    return subprocess.run(["ffmpeg", "-hide_banner", *args, "-f", "null", "-"], capture_output=True, text=True,
                          encoding="utf-8", errors="replace").stderr


def main():
    problems = []
    video = WORK / "short.mp4"
    script = json.loads((WORK / "script.json").read_text(encoding="utf-8"))
    if not video.exists():
        problems.append("no video rendered")
    else:
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                    str(video)], capture_output=True, text=True).stdout.strip() or 0)
        if not 15 <= dur <= 60:
            problems.append(f"length {dur:.1f}s is outside 15-60 s")
        m = re.findall(r"I:\s+(-?[\d.]+) LUFS", probe(["-i", str(video), "-af", "ebur128"]))
        if not m or not -17.5 <= float(m[-1]) <= -10.5:
            problems.append(f"loudness {m[-1] if m else '?'} LUFS is off target (-14)")
        # the clip area (y 620..1228) must have real, changing picture: not black, not one frozen frame
        err = probe(["-i", str(video), "-vf", "crop=1080:600:0:624,fps=2,signalstats,"
                     "metadata=print:key=lavfi.signalstats.YAVG", "-an"])
        luma = [float(x) for x in re.findall(r"YAVG=([\d.]+)", err)]
        if not luma or sum(luma) / len(luma) < 18:
            problems.append("the clip area is (nearly) black")
        elif max(luma) - min(luma) < 1.0:
            problems.append("the clip area looks frozen")
    lines = script.get("lines", [])
    if not 2 <= len(lines) <= 3:                 # owner's format: 2-3 reactions, nothing else spoken
        problems.append(f"{len(lines)} voice reactions (want 2-3)")
    if not script.get("hook_text") or not script.get("comment"):
        problems.append("hook text or description comment missing")
    if "problems" not in script:
        problems.append("the script checks (names, picture) did not run")
    problems += [f"script: {p}" for p in script.get("problems", [])]
    if any(re.search(r"\[[a-z-]+\]", ln.get("caption", "")) for ln in lines):
        problems.append("a sound tag leaked into the captions")
    ok = not problems
    (WORK / "check.json").write_text(json.dumps({"ok": ok, "problems": problems}, indent=1), encoding="utf-8")
    print("quality check: PASS - may auto-publish" if ok else "quality check: HOLD for the owner - " + "; ".join(problems),
          flush=True)


if __name__ == "__main__":
    main()
