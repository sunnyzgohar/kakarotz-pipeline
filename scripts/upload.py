"""Step 6 - upload the Short to the KAKAROTZ channel as PRIVATE. The owner watches it in YouTube Studio and
publishes it by hand; nothing goes public automatically.

Login: env YOUTUBE_TOKEN_JSON (an authorized-user token for the Kakarotz channel, made once on the owner's PC with
the 'Grandma Pipeline' Google app). The upload refuses to run if the token belongs to any other channel.

Description carries: the source credit (official upload + link), an honest note that the voice is an AI clone of
the owner's own voice (and YouTube's synthetic-media flag is set), and the credit line the voice model's licence
requires ("Built with Higgs Materials ...").
"""
import datetime
import json
import os
import random
import re
from pathlib import Path

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
HIGGS = ("Built with Higgs Materials licensed from Boson AI USA, Inc., Copyright Boson AI USA, Inc., All Rights "
         "Reserved and Meta Llama 3 licensed under the Meta Llama 3 Community License, Copyright Meta Platforms, "
         "Inc., All Rights Reserved.")


def tags_for(src):
    """What people actually type (demand.py's searched phrases for this clip) first, then the channel basics.
    YouTube caps all tags together at 500 characters."""
    names = [t[2:] for t in src.get("demand_topics", []) if t.startswith("n:")]
    tags, total = [], 0
    for t in dict.fromkeys([*src.get("searched", []), *names, "Dragon Ball", "Dragon Ball Super", "anime",
                            "shorts", "Kakarotz"]):
        if total + len(t) + 3 > 480:
            break
        tags.append(t)
        total += len(t) + 3
    return tags


def publish_time(slot, delay_hours, jitter_min=35):
    """2 Shorts a day (owner's choice): each scheduled run aims at its own daily slot (e.g. "14:00" UTC), shifted by
    up to +-35 min so posting times vary naturally. If the run started late (GitHub delays scheduled runs), publish
    1 h-1 h 20 min after upload instead - never in the past. Manual runs: delay_hours after upload."""
    now = datetime.datetime.now(datetime.timezone.utc)
    if slot:
        h, m = (int(x) for x in slot.split(":"))
        target = now.replace(hour=h, minute=m, second=0, microsecond=0) + datetime.timedelta(
            minutes=random.randint(-jitter_min, jitter_min))
        if target < now + datetime.timedelta(hours=1):
            target = now + datetime.timedelta(minutes=60 + random.randint(0, 20))
    else:
        target = now + datetime.timedelta(hours=delay_hours)
    return target.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def main():
    raw = os.environ.get("YOUTUBE_TOKEN_JSON", "").strip()
    if not raw:
        raise SystemExit("YOUTUBE_TOKEN_JSON is not set")
    info = json.loads(raw)
    creds = Credentials.from_authorized_user_info(info, info.get("scopes"))
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    me = yt.channels().list(part="snippet", mine=True).execute()["items"][0]
    if "kakarotz" not in me["snippet"]["title"].lower():
        raise SystemExit(f"refusing: this login belongs to '{me['snippet']['title']}', not Kakarotz")

    script = json.loads((WORK / "script.json").read_text(encoding="utf-8"))
    src = json.loads((WORK / "source.json").read_text(encoding="utf-8"))
    title = re.sub(r"\s+", " ", script["title"]).strip()[:90] + " #shorts"
    hook = re.sub(r"\[[a-z-]+\]\s*", "", script["lines"][0]["text"])
    question = re.sub(r"\[[a-z-]+\]\s*", "", script["lines"][-1]["text"])
    desc = "\n".join([
        hook,
        "",
        question + " Tell me in the comments!",
        "",
        f"Official clip: {src['title']} - {src['channel']}",
        src["url"],
        "Commentary by Kakarotz. The narration is an AI clone of my own voice.",
        "",
        " ".join(dict.fromkeys(["#DragonBall"] + [f"#{t[2:].replace(' ', '').replace('-', '').replace('.', '')}"
                                                   for t in src.get("demand_topics", []) if t.startswith("n:")][:3]
                               + ["#anime", "#shorts"])),
        "",
        "Voice: " + HIGGS,
    ])
    status = {"privacyStatus": "private", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}
    # Owner's choice (2026-12-05): publish automatically - but only after the quality gate passed, and with a delay
    # (YouTube's own scheduler flips private -> public at publishAt) so a glance at Studio can still stop it.
    check_path = WORK / "check.json"
    check = json.loads(check_path.read_text(encoding="utf-8")) if check_path.exists() else {"ok": False,
                                                                                            "problems": ["not checked"]}
    auto = os.environ.get("AUTO_PUBLISH", "") == "1"
    publish_at = None
    if auto and check["ok"]:
        publish_at = publish_time(os.environ.get("PUBLISH_SLOT_UTC", ""),
                                  float(os.environ.get("PUBLISH_DELAY_HOURS", "2")))
        status["publishAt"] = publish_at
    body = {
        "snippet": {"title": title, "description": desc, "categoryId": "1", "defaultLanguage": "en",
                    "defaultAudioLanguage": "en",
                    "tags": tags_for(src)},
        "status": status,
    }
    media = MediaFileUpload(str(WORK / "short.mp4"), mimetype="video/mp4", resumable=True, chunksize=8 * 1024 * 1024)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    vid = resp["id"]
    (WORK / "uploaded.json").write_text(json.dumps({"video_id": vid, "title": title}), encoding="utf-8")
    if publish_at:
        print(f"uploaded to Kakarotz: {title} -> https://youtu.be/{vid} - goes PUBLIC by itself at {publish_at} UTC",
              flush=True)
    elif auto:
        print(f"uploaded PRIVATE and HELD (quality check: {'; '.join(check['problems'])}) -> https://youtu.be/{vid}",
              flush=True)
    else:
        print(f"uploaded PRIVATE to Kakarotz: {title} -> https://youtu.be/{vid} (publish it in YouTube Studio)",
              flush=True)


if __name__ == "__main__":
    main()
