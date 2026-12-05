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
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
REPO = "https://github.com/sunnyzgohar/kakarotz-clips"


def sh(cmd, cwd=None):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=cwd)


def push(clips):
    """The GitHub job moves used moments out of the queue while a batch runs, so sync first; retry on a flaky line."""
    for attempt in range(5):
        pulled = subprocess.run(["git", "pull", "-q", "--rebase"], cwd=clips).returncode == 0
        if pulled and subprocess.run(["git", "push", "-q"], cwd=clips).returncode == 0:
            return
        print(f"push attempt {attempt + 1} failed, retrying in 30 s", flush=True)
        time.sleep(30)
    raise SystemExit("could not push the queue after 5 attempts")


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
    ap.add_argument("--top-up", type=int, default=0,
                    help="instead of --count: queue only as many as needed to have this many waiting")
    ap.add_argument("--unuse", nargs="*", default=[], help="video ids to take back out of used.json first")
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="kakarotz_queue_"))
    clips = tmp / "clips"
    try:
        sh(["git", "clone", "-q", "--depth", "1", REPO, str(clips)])
        sh(["git", "config", "user.name", "Sunny Gohar"], cwd=clips)
        sh(["git", "config", "user.email", "sunnyzgohar@users.noreply.github.com"], cwd=clips)
        used_path = clips / "used.json"
        waiting = len([d for d in (clips / "queue").glob("*") if d.is_dir()]) if (clips / "queue").exists() else 0
        count = max(0, a.top_up - waiting) if a.top_up else a.count
        print(f"{waiting} moment(s) waiting in the queue; queueing {count} more", flush=True)
        if count == 0:
            return
        made, failed = 0, 0
        if a.unuse and used_path.exists():           # give clips burned by a dropped connection another chance
            used = json.loads(used_path.read_text(encoding="utf-8"))
            used_path.write_text(json.dumps([u for u in used if u not in a.unuse], indent=1), encoding="utf-8")
            if subprocess.run(["git", "commit", "-q", "-am", f"Re-allow {', '.join(a.unuse)}"], cwd=clips).returncode == 0:
                print(f"re-allowed {a.unuse}", flush=True)
        for _ in range(count):
            # find.py: exit 1 = every official clip used (library done); exit 2 = PC offline (stop, try later)
            rc = subprocess.run([sys.executable, "-u", str(ROOT / "scripts" / "find.py"), str(used_path)]).returncode
            if rc == 2:
                print("the PC is offline and stayed offline - stopping; run again later", flush=True)
                break
            if rc:
                print("no unused official clip left - library complete", flush=True)
                break
            src = json.loads((WORK / "source.json").read_text(encoding="utf-8"))
            if subprocess.run([sys.executable, "-u", str(ROOT / "scripts" / "cut.py")]).returncode:
                # one bad clip (removed video, region block, broken stream) must not stop a long batch:
                # mark it used so it is never picked again, and move on
                failed += 1
                print(f"skipping {src['id']} ({src['title'][:50]}): download or cut failed", flush=True)
                used = json.loads(used_path.read_text(encoding="utf-8")) if used_path.exists() else []
                used_path.write_text(json.dumps(used + [src["id"]], indent=1), encoding="utf-8")
                wipe(WORK)
                continue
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
            made += 1
            print(f"queued {item.name}: {src['title']} ({made} so far)", flush=True)
            wipe(WORK)                           # this clip's download is no longer needed
            if made % 5 == 0:                    # save progress: a dropped line can't lose hours of work
                push(clips)
        if failed:
            sh(["git", "add", "used.json"], cwd=clips)
            subprocess.run(["git", "commit", "-q", "-m", f"Skip {failed} clips that failed to download"], cwd=clips)
        print(f"queued {made}, skipped {failed}", flush=True)
        push(clips)
        print("pushed to the private clips repo - the GitHub Short job will use the oldest queued moment", flush=True)
    finally:
        wipe(WORK)
        wipe(tmp)
        print("cleaned up: no clips left on this PC", flush=True)


if __name__ == "__main__":
    main()
