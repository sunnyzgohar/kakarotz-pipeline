"""Runs on the OWNER'S PC (not GitHub): pick the next official clip, cut its moment, queue it for the Short job.

Why here: YouTube refuses downloads from GitHub's data-centre machines as bot traffic, and getting around that is
not something this project does. From a home connection the download is ordinary use. Only the ~24 s cut moment
(a few MB) leaves the PC, into the PRIVATE repo sunnyzgohar/kakarotz-clips - never the public pipeline repo,
because it is the rights holders' footage.

    python local/fetch_moment.py            # queue one moment
    python local/fetch_moment.py --count 3  # queue several (e.g. before a few days away)

Needs: python, yt-dlp, ffmpeg and node on PATH, and the clips repo cloned at D:/kakarotz_clips.
"""
import argparse
import datetime
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLIPS = Path("D:/kakarotz_clips")
WORK = ROOT / "work"


def sh(cmd, cwd=None):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=cwd)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=1)
    a = ap.parse_args()
    if not (CLIPS / ".git").exists():
        raise SystemExit(f"clone the clips repo first: git clone https://github.com/sunnyzgohar/kakarotz-clips {CLIPS}")
    sh(["git", "pull", "-q", "--rebase"], cwd=CLIPS)
    used_path = CLIPS / "used.json"
    if not used_path.exists():
        used_path.write_text("[]", encoding="utf-8")
    for _ in range(a.count):
        sh([sys.executable, "-u", str(ROOT / "scripts" / "find.py"), str(used_path)])
        sh([sys.executable, "-u", str(ROOT / "scripts" / "cut.py")])
        src = json.loads((WORK / "source.json").read_text(encoding="utf-8"))
        item = CLIPS / "queue" / f"{datetime.datetime.now():%Y%m%d_%H%M%S}_{src['id']}"
        (item / "frames").mkdir(parents=True)
        shutil.copy2(WORK / "moment.mp4", item / "moment.mp4")
        shutil.copy2(WORK / "source.json", item / "source.json")
        for f in (WORK / "frames").glob("*.jpg"):
            shutil.copy2(f, item / "frames" / f.name)
        used = json.loads(used_path.read_text(encoding="utf-8"))
        used.append(src["id"])
        used_path.write_text(json.dumps(used, indent=1), encoding="utf-8")
        sh(["git", "add", "-A", "queue", "used.json"], cwd=CLIPS)
        sh(["git", "commit", "-q", "-m", f"Queue moment: {src['title'][:60]}"], cwd=CLIPS)
        print(f"queued {item.name}: {src['title']}", flush=True)
    sh(["git", "push", "-q"], cwd=CLIPS)
    print("pushed to the private clips repo - the GitHub Short job will use the oldest queued moment", flush=True)


if __name__ == "__main__":
    main()
