#!/usr/bin/env python3
"""Neon Lab Threads auto-poster (GitHub Actions).

Every run:
  - finds today's (Hong Kong time) post in schedule.json whose time has passed
    and that is not yet in posted.json, publishes it via the Threads API,
    adds the first comment (with poll if any), and records it in posted.json.
  - `--id D01` posts that id right now (manual run), even if its time is "manual".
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
    # Threads sometimes answers publish with a 500 "unknown error"; retry the same
    # container (a container can only be published once, so this can't double-post).
    for attempt in range(4):
        try:
            return call("POST", f"{uid}/threads_publish", creation_id=creation_id)["id"]
        except SystemExit as e:
            if "API error 5" not in str(e) or attempt == 3:
                raise
            print(f"  publish got a server error, retrying in {30 * (attempt + 1)}s: {e}")
            time.sleep(30 * (attempt + 1))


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
        if p.get("poll"):
            base["poll_attachment"] = json.dumps({f"option_{k}": v for k, v in zip("abcd", p["poll"])}, ensure_ascii=False)
        cid = call("POST", f"{uid}/threads", media_type="TEXT", **base)["id"]
    wait_ready(cid, "post")
    post_id = publish(uid, cid)
    print(f"Posted {p['id']} ({p.get('type')}): {post_id}")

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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", help="post this id now, e.g. D01 or X03")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--list", action="store_true", help="print the account's recent posts")
    a = ap.parse_args()
    if not TOKEN:
        raise SystemExit("THREADS_TOKEN secret is missing")

    me = call("GET", "me", fields="id,username")
    uid = me["id"]
    print(f"Account: @{me['username']} ({uid})")
    if a.check:
        return
    if a.list:
        res = call("GET", f"{uid}/threads", fields="id,timestamp,permalink,text", limit=30)
        for t in res.get("data", []):
            print(t.get("timestamp"), t.get("permalink"), (t.get("text") or "").replace("\n", " ")[:50])
        return

    sched = json.load(open(os.path.join(HERE, "schedule.json"), encoding="utf-8"))
    posted_path = os.path.join(HERE, "posted.json")
    posted = json.load(open(posted_path)) if os.path.exists(posted_path) else {}
    want = "A" if sched.get("quiz_live") else "B"
    posts = [p for p in sched["posts"] if p.get("variant", want) == want]

    now = dt.datetime.now(HKT)
    if a.id:
        due = [p for p in sched["posts"] if p["id"] == a.id.upper()]
        if not due:
            raise SystemExit(f"No post with id {a.id}")
        if due[0]["id"] in posted:
            raise SystemExit(f"{a.id} already posted ({posted[due[0]['id']].get('permalink')}); refusing to post twice.")
    else:
        # GitHub cron can run hours late (even past midnight), so a post stays due
        # for 12h after its time instead of only on its own date.
        sched_at = lambda p: dt.datetime.fromisoformat(f"{p['date']}T{p['time']}").replace(tzinfo=HKT)
        due = [p for p in posts if p["time"] != "manual" and p["id"] not in posted
               and dt.timedelta(0) <= now - sched_at(p) <= dt.timedelta(hours=12)]
        # extra (X..) posts are skipped if GitHub runs more than 3h late, so they never pile onto the evening post
        late = lambda p: (now - sched_at(p)) > dt.timedelta(hours=3)
        for p in [p for p in due if p["id"].startswith("X") and late(p)]:
            print(f"Skipping {p['id']}: more than 3h late")
        due = [p for p in due if not (p["id"].startswith("X") and late(p))]
    if not due:
        print(f"Nothing due at {now:%Y-%m-%d %H:%M} HKT.")
        return

    errors = []
    for p in sorted(due, key=lambda p: (p["date"], p["time"])):
        if p.get("media") and not MEDIA_BASE:
            raise SystemExit("MEDIA_BASE_URL is missing")
        try:
            posted[p["id"]] = post_entry(uid, p) | {"type": p.get("type"), "date": p["date"]}
        except SystemExit as e:
            errors.append(f"{p['id']}: {e}")
        with open(posted_path, "w") as f:
            json.dump(posted, f, ensure_ascii=False, indent=2)
    if errors:
        raise SystemExit("Failed: " + " | ".join(errors))


if __name__ == "__main__":
    main()
