#!/usr/bin/env python3
"""Neon Lab Threads auto-poster (GitHub Actions).

Every run:
  - finds today's (Hong Kong time) post in schedule.json whose time has passed
    and that is not yet in posted.json, publishes it via the Threads API,
    adds the first comment (with poll if any), and records it in posted.json.
  - `--day N` posts that day right now (manual run), even if its time is "manual".
  - `--check` only verifies the token and prints the account + token expiry.

Env: THREADS_TOKEN (long-lived user token), MEDIA_BASE_URL (public base URL of media/).
Any failure exits non-zero, so GitHub emails the repo owner.
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://graph.threads.com/v1.0"
HKT = dt.timezone(dt.timedelta(hours=8))
HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN = os.environ.get("THREADS_TOKEN", "")
MEDIA_BASE = os.environ.get("MEDIA_BASE_URL", "").rstrip("/")


def call(method, path, **params):
    params["access_token"] = TOKEN
    data = urllib.parse.urlencode(params).encode()
    url = f"{API}/{path}"
    if method == "GET":
        req = urllib.request.Request(f"{url}?{data.decode()}")
    else:
        req = urllib.request.Request(url, data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"API error {e.code} on {method} {path}: {e.read().decode(errors='replace')}")


def wait_ready(container_id, label):
    for _ in range(40):  # up to ~10 min (videos take longer)
        st = call("GET", container_id, fields="status,error_message")
        if st.get("status") == "FINISHED":
            return
        if st.get("status") in ("ERROR", "EXPIRED"):
            raise SystemExit(f"{label} container failed: {st}")
        time.sleep(15)
    raise SystemExit(f"{label} container not ready in time: {st}")


def media_item(uid, name, carousel):
    url = f"{MEDIA_BASE}/{urllib.parse.quote(name)}"
    kind = "VIDEO" if name.lower().endswith((".mp4", ".mov")) else "IMAGE"
    params = {"media_type": kind, ("video_url" if kind == "VIDEO" else "image_url"): url}
    if carousel:
        params["is_carousel_item"] = "true"
    cid = call("POST", f"{uid}/threads", **params)["id"]
    wait_ready(cid, name)
    return cid


def publish(uid, creation_id):
    return call("POST", f"{uid}/threads_publish", creation_id=creation_id)["id"]


def post_entry(uid, p):
    media = p.get("media", [])
    base = {"text": p["text"]}
    if p.get("topic"):
        base["topic_tag"] = p["topic"]
    if len(media) > 1:
        children = [media_item(uid, m, True) for m in media]
        cid = call("POST", f"{uid}/threads", media_type="CAROUSEL", children=",".join(children), **base)["id"]
    elif len(media) == 1:
        name = media[0]
        kind = "VIDEO" if name.lower().endswith((".mp4", ".mov")) else "IMAGE"
        url = f"{MEDIA_BASE}/{urllib.parse.quote(name)}"
        cid = call("POST", f"{uid}/threads", media_type=kind,
                   **{("video_url" if kind == "VIDEO" else "image_url"): url}, **base)["id"]
    else:
        cid = call("POST", f"{uid}/threads", media_type="TEXT", **base)["id"]
    wait_ready(cid, "post")
    post_id = publish(uid, cid)
    print(f"Posted day {p['day']}: {post_id}")

    reply_id = None
    if p.get("first_comment"):
        rp = {"media_type": "TEXT", "text": p["first_comment"], "reply_to_id": post_id}
        if p.get("first_comment_poll"):
            opts = p["first_comment_poll"]
            rp["poll_attachment"] = json.dumps({f"option_{k}": v for k, v in zip("abcd", opts)}, ensure_ascii=False)
        time.sleep(10)
        rcid = call("POST", f"{uid}/threads", **rp)["id"]
        wait_ready(rcid, "reply")
        reply_id = publish(uid, rcid)
        print(f"  first comment: {reply_id}")
    link = call("GET", post_id, fields="permalink").get("permalink")
    print(f"  link: {link}")
    return {"post_id": post_id, "reply_id": reply_id, "permalink": link,
            "posted_at": dt.datetime.now(HKT).isoformat(timespec="minutes")}


def pick_variant(entries, quiz_live):
    want = "A" if quiz_live else "B"
    for e in entries:
        if e.get("variant", want) == want:
            return e
    return entries[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", type=int)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if not TOKEN:
        raise SystemExit("THREADS_TOKEN secret is missing")

    me = call("GET", "me", fields="id,username")
    uid = me["id"]
    print(f"Account: @{me['username']} ({uid})")
    if a.check:
        return

    sched = json.load(open(os.path.join(HERE, "schedule.json"), encoding="utf-8"))
    posted_path = os.path.join(HERE, "posted.json")
    posted = json.load(open(posted_path)) if os.path.exists(posted_path) else {}

    now = dt.datetime.now(HKT)
    if a.day:
        cands = [p for p in sched["posts"] if p["day"] == a.day]
    else:
        today = now.date().isoformat()
        cands = [p for p in sched["posts"] if p["date"] == today and p["time"] != "manual"
                 and now.strftime("%H:%M") >= p["time"]]
    if not cands:
        print(f"Nothing due at {now:%Y-%m-%d %H:%M} HKT.")
        return
    p = pick_variant(cands, sched.get("quiz_live", False))
    key = str(p["day"])
    if key in posted and not a.day:
        print(f"Day {key} already posted: {posted[key].get('permalink')}")
        return
    if key in posted and a.day:
        raise SystemExit(f"Day {key} already posted ({posted[key].get('permalink')}); refusing to post twice.")
    if not MEDIA_BASE and p.get("media"):
        raise SystemExit("MEDIA_BASE_URL is missing")

    posted[key] = post_entry(uid, p)
    with open(posted_path, "w") as f:
        json.dump(posted, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
