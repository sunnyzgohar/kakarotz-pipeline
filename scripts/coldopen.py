"""Where a Short starts (owner, 2026-12-12): just before the BIGGEST hit, then it wraps round so the replay is seamless.

Shared by script.py (so the viewer check looks at the Short in the order a viewer sees it) and render.py.
"""
import re
import subprocess


def cold_open_start(video, peaks, length, lead=0.6):
    """Seconds into the moment where the Short starts. cut.py keeps its two peaks in time order, so measure which
    one has more motion (mean frame difference over 1 s) in the moment itself. 0 = no rotation."""
    peaks = [p for p in peaks if lead + 0.5 < p < length - 2.0]
    if not peaks:
        return 0.0
    def probe(vf):
        err = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(video), "-an", "-vf",
                              f"fps=10,scale=160:-2,format=gray,{vf}signalstats,"
                              "metadata=print:key=lavfi.signalstats.YAVG", "-f", "null", "-"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
        return [float(x) for x in re.findall(r"YAVG=([\d.]+)", err)]
    motion, luma = probe("tblend=all_mode=difference,"), probe("")

    def strength(p):
        """Mean motion over 1 s, counting only frames with real picture: a flash to white or black (a scene
        transition, a credit card on white) is huge 'motion' but nothing to open on (2026-12-12: a Short opened
        on the Akira Toriyama credit card)."""
        idx = range(max(0, int((p - 0.5) * 10)), min(len(motion), int((p + 0.5) * 10)))
        good = [motion[i] for i in idx if i < len(luma) and 30 <= luma[i] <= 215]
        return sum(good) / len(idx) if idx and len(good) >= len(idx) * 0.7 else 0.0
    big = max(peaks, key=strength)
    print(f"cold open: biggest hit at {big:.1f}s (motion {', '.join(f'{p:.1f}s={strength(p):.1f}' for p in peaks)})",
          flush=True)
    if strength(big) == 0.0:                     # every peak is a flash/blank: no cold open, play from the start
        print("cold open: no peak shows real picture - playing from the start", flush=True)
        return 0.0
    return round(big - lead, 2)


def played_order(length, rot, n=12, hook_s=2.8):
    """(seconds into the Short, seconds into the moment) for n frames a viewer sees: 3 under the opening text, the
    rest spread over the remainder."""
    short_t = [0.3, 1.4, 2.5] + [hook_s + (length - hook_s - 0.4) * i / (n - 4) for i in range(n - 3)]
    return [(round(t, 2), round((rot + t) % length, 2)) for t in short_t[:n]]
