"""Runs on the OWNER'S PC (not GitHub): pick the next official clip, cut its moment, queue it for the Short job.

Why here: YouTube refuses downloads from GitHub's data-centre machines as bot traffic, and getting around that is
not something this project does. From a home connection the download is ordinary use. Only the ~24 s cut moment
(a few MB) leaves the PC, into the PRIVATE repo sunnyzgohar/kakarotz-clips - never the public pipeline repo,
because it is the rights holders' footage.

Leaves NOTHING on the PC (owner's rule, 2026-12-05): the queue is cloned into a temporary folder, and both that and
the work folder (downloaded clip, cut moment, frames) are deleted at the end - also when something fails.

    python local/fetch_moment.py            # queue one moment
    python local/fetch_moment.py --count 3  # queue several (e.g. before a few days away)

Needs: python, yt-dlp, ffmpeg and node on PATH.
"""
import argparse
import datetime
import json
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
REPO = "https://github.com/sunnyzgohar/kakarotz-clips"


def sh(cmd, cwd=None):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=cwd)


def wipe(path):
    """Delete a folder tree, including git's read-only object files on Windows."""
    def unlock(func, p, _exc):
        Path(p).chmod(stat.S_IWRITE)
        func(p)
    if Path(path).exists():
        shutil.rmtree(path, onexc=unlock) if sys.version_info >= (3, 12) else shutil.rmtree(path, onerror=unlock)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=1)
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="kakarotz_queue_"))
    clips = tmp / "clips"
    try:
        sh(["git", "clone", "-q", "--depth", "1", REPO, str(clips)])
        sh(["git", "config", "user.name", "Sunny Gohar"], cwd=clips)
        sh(["git", "config", "user.email", "sunnyzgohar@users.noreply.github.com"], cwd=clips)
        used_path = clips / "used.json"
        for _ in range(a.count):
            sh([sys.executable, "-u", str(ROOT / "scripts" / "find.py"), str(used_path)])
            sh([sys.executable, "-u", str(ROOT / "scripts" / "cut.py")])
            src = json.loads((WORK / "source.json").read_text(encoding="utf-8"))
            item = clips / "queue" / f"{datetime.datetime.now():%Y%m%d_%H%M%S}_{src['id']}"
            (item / "frames").mkdir(parents=True)
            shutil.copy2(WORK / "moment.mp4", item / "moment.mp4")
            shutil.copy2(WORK / "source.json", item / "source.json")
            for f in (WORK / "frames").glob("*.jpg"):
                shutil.copy2(f, item / "frames" / f.name)
            used = json.loads(used_path.read_text(encoding="utf-8")) if used_path.exists() else []
            used.append(src["id"])
            used_path.write_text(json.dumps(used, indent=1), encoding="utf-8")
            sh(["git", "add", "-A", "queue", "used.json"], cwd=clips)
            sh(["git", "commit", "-q", "-m", f"Queue moment: {src['title'][:60]}"], cwd=clips)
            print(f"queued {item.name}: {src['title']}", flush=True)
            wipe(WORK)                           # this clip's download is no longer needed
        sh(["git", "push", "-q"], cwd=clips)
        print("pushed to the private clips repo - the GitHub Short job will use the oldest queued moment", flush=True)
    finally:
        wipe(WORK)
        wipe(tmp)
        print("cleaned up: no clips left on this PC", flush=True)


if __name__ == "__main__":
    main()
