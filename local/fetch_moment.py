"""Runs on the OWNER'S PC (not GitHub): pick the next official clip, cut its moment, queue it for the Short job.

Why here: YouTube refuses downloads from GitHub's data-centre machines as bot traffic, and getting around that is
not something this project does. From a home connection the download is ordinary use. Only the ~24 s cut moment
(a few MB) leaves the PC, into the PRIVATE repo sunnyzgohar/kakarotz-clips - never the public pipeline repo,
because it is the rights holders' footage.

Leaves NOTHING on the PC (owner's rule, 2026-12-05): the queue is cloned into a temporary folder, and both that and
the work folder (downloaded clip, cut moment, frames) are deleted at the end - also when something fails.

    python local/fetch_moment.py            # queue one moment
    python local/fetch_moment.py --count 3  # queue several (e.g. before a few days away)
    python local/fetch_moment.py --rank-queue  # score what is already queued against today's demand (no changes)
    python local/fetch_moment.py --recut-queue # re-cut queued moments with the current cutter (90 s, clean cuts)

Owner's standing rule (2026-12-10): research demand FIRST. Every batch starts with scripts/demand.py (what viewers
watch and search for now, saved as demand.json in the clips repo, refreshed when older than DEMAND_MAX_AGE_H), and
find.py only picks clips that match it. If the research cannot run, nothing is cut.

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
DEMAND_MAX_AGE_H = 20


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


def demand_map(clips):
    """Today's demand map (clips/demand.json); rebuilt when missing or stale. None = research failed."""
    path = clips / "demand.json"
    if path.exists():
        age_h = (time.time() - json.loads(path.read_text(encoding="utf-8")).get("made", 0)) / 3600
        if age_h < DEMAND_MAX_AGE_H:
            print(f"demand map is {age_h:.0f} h old - reusing it", flush=True)
            return path
    if subprocess.run([sys.executable, "-u", str(ROOT / "scripts" / "demand.py"), str(path)]).returncode:
        return None
    subprocess.run(["git", "add", "demand.json"], cwd=clips, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "Demand research: what viewers watch and search for now"], cwd=clips)
    return path


def rank_queue(clips, demand_path, save=False):
    sys.path.insert(0, str(ROOT / "scripts"))
    from demand import score_title
    from find import KIND_FACTOR, MIN_DEMAND
    demand = json.loads(demand_path.read_text(encoding="utf-8"))
    rows = []
    for item in sorted((clips / "queue").glob("*/source.json")):
        src = json.loads(item.read_text(encoding="utf-8"))
        score, hits, searched = score_title(src["title"], demand)
        if save:                                    # the GitHub job only takes moments with demand >= MIN_DEMAND
            src["demand"] = round(score * KIND_FACTOR.get(src.get("kind"), 0.6), 3)
            src["demand_topics"], src["searched"] = hits, searched
            item.write_text(json.dumps(src, ensure_ascii=False, indent=1), encoding="utf-8")
        rows.append((round(score * KIND_FACTOR.get(src.get("kind"), 0.6), 2), item.parent.name, src["title"], hits))
    rows.sort(key=lambda r: -r[0])
    for score, name, title, hits in rows:
        print(f"{'KEEP' if score >= MIN_DEMAND else 'LOW '} {score:5.2f}  {name}  {title[:60]}  <- "
              f"{', '.join(hits[:3]) or 'nothing people want now'}", flush=True)
    low = sum(1 for r in rows if r[0] < MIN_DEMAND)
    print(f"{len(rows)} queued: {len(rows) - low} match demand, {low} do not"
          + (" - scores saved; low ones stay queued but are never made" if save else " (nothing was changed)"), flush=True)
    if save:
        subprocess.run(["git", "add", "-A", "queue", "demand.json"], cwd=clips, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "Score the queue against today's demand"], cwd=clips)
        push(clips)


def recut_queue(clips, demand_path):
    """Owner, 2026-12-12: moments were capped at 24 s and could start/end on title cards. Re-cut every queued moment
    that wants it (demand >= MIN_DEMAND) and was cut by the old rules, with the new cutter (up to 90 s, clean shot
    changes, cards trimmed). Saves every 5; a failed download leaves the old moment as it was."""
    sys.path.insert(0, str(ROOT / "scripts"))
    from find import MIN_DEMAND
    todo = []
    for p in sorted((clips / "queue").glob("*/source.json")):
        s = json.loads(p.read_text(encoding="utf-8"))
        if s.get("cut_version", 1) < 2 and (s.get("demand") or 0) >= MIN_DEMAND:
            todo.append(p.parent)
    print(f"{len(todo)} queued moment(s) to re-cut with the new rules", flush=True)
    done = 0
    for item in todo:
        src = json.loads((item / "source.json").read_text(encoding="utf-8"))
        for k in ("moment_start", "moment_len", "peaks", "motion_score", "shots"):
            src.pop(k, None)
        wipe(WORK)
        WORK.mkdir(parents=True)
        (WORK / "source.json").write_text(json.dumps(src, ensure_ascii=False, indent=1), encoding="utf-8")
        if subprocess.run([sys.executable, "-u", str(ROOT / "scripts" / "cut.py")]).returncode:
            print(f"re-cut failed for {item.name} - keeping the old moment", flush=True)
            continue
        shutil.rmtree(item / "frames", ignore_errors=True)
        (item / "frames").mkdir()
        shutil.copy2(WORK / "moment.mp4", item / "moment.mp4")
        shutil.copy2(WORK / "source.json", item / "source.json")
        for f in (WORK / "frames").glob("*.jpg"):
            shutil.copy2(f, item / "frames" / f.name)
        sh(["git", "add", "-A", str(item.relative_to(clips))], cwd=clips)
        sh(["git", "commit", "-q", "-m", f"Re-cut {item.name}: up to 90 s, clean shot changes, cards trimmed"],
           cwd=clips)
        done += 1
        if done % 5 == 0:
            push(clips)
    push(clips)
    print(f"re-cut {done} of {len(todo)}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=1)
    ap.add_argument("--top-up", type=int, default=0,
                    help="instead of --count: queue only as many as needed to have this many waiting")
    ap.add_argument("--unuse", nargs="*", default=[], help="video ids to take back out of used.json first")
    ap.add_argument("--rank-queue", action="store_true", help="only score the queued moments against demand")
    ap.add_argument("--save", action="store_true", help="with --rank-queue: write the scores into the queue and push")
    ap.add_argument("--recut-queue", action="store_true", help="re-cut queued moments with the current cutter rules")
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="kakarotz_queue_"))
    clips = tmp / "clips"
    try:
        sh(["git", "clone", "-q", "--depth", "1", REPO, str(clips)])
        sh(["git", "config", "user.name", "Sunny Gohar"], cwd=clips)
        sh(["git", "config", "user.email", "sunnyzgohar@users.noreply.github.com"], cwd=clips)
        used_path = clips / "used.json"
        demand_path = demand_map(clips)
        if demand_path is None:
            print("demand research failed (offline?) - nothing is cut without it; run again later", flush=True)
            return
        if a.rank_queue:
            rank_queue(clips, demand_path, a.save)
            return
        if a.recut_queue:
            recut_queue(clips, demand_path)
            return
        waiting = len([d for d in (clips / "queue").glob("*") if d.is_dir()]) if (clips / "queue").exists() else 0
        count = max(0, a.top_up - waiting) if a.top_up else a.count
        print(f"{waiting} moment(s) waiting in the queue; queueing {count} more", flush=True)
        if count == 0:
            push(clips)                                 # still save today's demand map
            return
        made, failed = 0, 0
        if a.unuse and used_path.exists():           # give clips burned by a dropped connection another chance
            used = json.loads(used_path.read_text(encoding="utf-8"))
            used_path.write_text(json.dumps([u for u in used if u not in a.unuse], indent=1), encoding="utf-8")
            if subprocess.run(["git", "commit", "-q", "-am", f"Re-allow {', '.join(a.unuse)}"], cwd=clips).returncode == 0:
                print(f"re-allowed {a.unuse}", flush=True)
        for _ in range(count):
            # find.py: exit 1 = no unused clip that viewers want; exit 2 = PC offline (stop, try later)
            rc = subprocess.run([sys.executable, "-u", str(ROOT / "scripts" / "find.py"), str(used_path),
                                 str(demand_path)]).returncode
            if rc == 2:
                print("the PC is offline and stayed offline - stopping; run again later", flush=True)
                break
            if rc:
                print("no unused official clip left that viewers want right now - stopping", flush=True)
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
            sh(["git", "add", "-A", "queue", "used.json", "demand.json"], cwd=clips)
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
