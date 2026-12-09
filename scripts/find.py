"""Step 1 - find: list OFFICIAL Dragon Ball uploads and pick today's source clip.

Rule (agreed with the channel owner): footage comes only from the rights holders' own channels below, never from
other fans' uploads - a fan creator can file a manual takedown, which is a channel strike, not just a claim.

Pick (owner's standing rule 2026-12-10: research demand first, never make what people don't watch): with a demand map
from demand.py, every clip is scored by what viewers watch and search for NOW; clips that match nothing in demand are
never picked, even if that ends the batch. Without a map (old behaviour): most-viewed official clip not used before.
Writes work/source.json (with "demand", "demand_topics" and "searched" - phrases people type that fit the clip). State of used clips lives in state/used.json (committed by the workflow).
"""
import json
import subprocess
import sys
from pathlib import Path

from net import network_error, online, wait_for_internet
from demand import score_title

ROOT = Path(__file__).resolve().parent.parent
OFFICIAL = {
    "Toei Animation (JP)": "UCLhgIX2L5ZCaWdlaxR_oTAg",
    "Toei Animation": "UCQYYekTKCb1y12sas08T6gQ",
    "Crunchyroll": "UC6pGDc4bFGD1_36IKv3FnYg",
}
QUERIES = ["dragon ball", "ドラゴンボール"]
KEYWORDS = ("dragon ball", "ドラゴンボール", "goku", "悟空", "vegeta", "daima", "broly", "beerus", "frieza")
MIN_S, MAX_S = 30, 600          # long enough to hold a moment, short enough to download fast

# What kind of upload it is decides the sound (owner's decision 2026-12-05: real scene sound for fight scenes,
# NEVER a song's audio - music is the strictest Content ID match and can block a Short in whole countries).
SONG = ("opening", "ending", "主題歌", "オープニング", "エンディング", " op ", " ed ", "theme", "song", " mv",
        "music video", "jaka jaan", "歌：", "歌:", "(歌", "（歌")
TRAILER = ("trailer", "teaser", "pv", "予告", "トレーラー", "ティザー", "特報", "cm", "promo", "announcement")
SCENE = ("clip", " vs ", " vs.", "fight", "fights", "transform", "battle", "hits", "kamehameha", "本編", "名場面",
         "バトル", "対決", "変身")
KIND_RANK = {"scene": 0, "trailer": 1, "song": 2}        # fight scenes first: the moment IS the content
KIND_FACTOR = {"scene": 1.0, "trailer": 0.6, "song": 0.3}  # with a demand map: real scenes beat promo footage
MIN_DEMAND = 0.15        # below this a clip matches nothing people really want right now - not cut


def kind_of(title):
    t = f" {title.lower()} "
    if any(k in t for k in SONG):
        return "song"
    if any(k in t for k in TRAILER):             # before SCENE: an episode preview titled "...battle!" has music
        return "trailer"
    if any(k in t for k in SCENE):
        return "scene"
    return "trailer"                             # unknown promo material: treat as music-bearing, use our own sound


def list_channel(cid, query):
    url = f"https://www.youtube.com/channel/{cid}/search?query={query}"
    # A listing that fails because the PC is offline would leave a partial catalogue, and the pick would come from
    # whatever few clips were listed - so when offline, wait for the internet and list again.
    for attempt in range(1, 4):
        r = subprocess.run([sys.executable, "-m", "yt_dlp", "--flat-playlist", "-J", "--playlist-end", "200", url],
                           capture_output=True, text=True, encoding="utf-8")
        if r.returncode == 0 and r.stdout.strip():
            return json.loads(r.stdout).get("entries") or []
        print(f"  could not list {cid} / {query}: {r.stderr.strip()[-160:]}", flush=True)
        if attempt == 3 or (online() and not network_error(r.stderr)) or not wait_for_internet():
            break
    if not online():
        raise SystemExit(2)                      # offline: stop rather than pick from a partial catalogue
    return []


def main():
    # the list of already-used clips lives with the queue (private clips repo) when the PC fetcher passes it in
    used_path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "state" / "used.json"
    used = set(json.loads(used_path.read_text(encoding="utf-8"))) if used_path.exists() else set()
    demand = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")) if len(sys.argv) > 2 else None
    found = {}
    for name, cid in OFFICIAL.items():
        for q in QUERIES:
            for e in list_channel(cid, q):
                title = (e.get("title") or "")
                dur = e.get("duration") or 0
                if not any(k in title.lower() for k in KEYWORDS) or not (MIN_S <= dur <= MAX_S):
                    continue
                if "#shorts" in title.lower() or "/shorts/" in (e.get("url") or ""):
                    continue                     # already-vertical Shorts would be a thin strip in layout A
                kind = kind_of(title)
                found[e["id"]] = {"id": e["id"], "title": title, "duration": dur, "views": e.get("view_count") or 0,
                                  "channel": name, "kind": kind,
                                  "audio": "original" if kind == "scene" else "ours",
                                  "url": f"https://www.youtube.com/watch?v={e['id']}"}
    fresh = [v for k, v in found.items() if k not in used]
    kinds = {k: sum(1 for v in found.values() if v["kind"] == k) for k in KIND_RANK}
    print(f"official Dragon Ball clips: {len(found)} {kinds}, not used yet: {len(fresh)}", flush=True)
    if demand:
        for v in fresh:
            score, hits, searched = score_title(v["title"], demand)
            v["demand"], v["demand_topics"], v["searched"] = round(score * KIND_FACTOR[v["kind"]], 3), hits, searched
        wanted = sorted((v for v in fresh if v["demand"] >= MIN_DEMAND), key=lambda v: (-v["demand"], -v["views"]))
        print(f"wanted by viewers right now: {len(wanted)} of {len(fresh)}", flush=True)
        for v in wanted[:10]:
            print(f"  {v['demand']:5.2f} [{v['kind']:7s}] {v['views']:>11,}  {v['title'][:50]}  <- "
                  f"{', '.join(v['demand_topics'][:3])}", flush=True)
        fresh = wanted
    else:
        fresh.sort(key=lambda v: (KIND_RANK[v["kind"]], -v["views"]))
        for v in fresh[:10]:
            print(f"  [{v['kind']:7s}] {v['views']:>11,}  {v['duration']:>4}s  {v['channel']:20s} {v['title'][:55]}",
                  flush=True)
    if not fresh:
        raise SystemExit("no unused official clip left that viewers want right now - stop; research again later"
                         if demand else "no unused official clip left - widen QUERIES or allow re-use of the best clips")
    pick = fresh[0]
    (ROOT / "work").mkdir(exist_ok=True)
    (ROOT / "work" / "source.json").write_text(json.dumps(pick, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"PICK: {pick['title']} ({pick['url']})", flush=True)


if __name__ == "__main__":
    main()
