#!/usr/bin/env python3
"""Queue helper for the Free Reel Maker (used by the GitHub Actions workflows).

    queue_tool.py add-from-issue <issue_body_file>   append the ```json days``` block, dated to the next free weekdays
    queue_tool.py pick [--id ID]                     print the job for today (IST) as JSON, or nothing if none is due
    queue_tool.py mark <id> <status> [reel_url]      set status (running|done|failed) and the reel link

Weekdays only (Mon–Fri); dates are Asia/Kolkata calendar days.
"""
import json, re, sys, datetime as dt
from pathlib import Path

QUEUE = Path(__file__).resolve().parent.parent / "queue" / "prompts.json"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
THEMES = {"ai": "AI", "astrology": "Astrology", "bhagavad gita": "Bhagavad Gita", "gita": "Bhagavad Gita"}


def load():
    return json.loads(QUEUE.read_text()) if QUEUE.exists() else {"version": 1, "items": []}


def save(q):
    QUEUE.parent.mkdir(parents=True, exist_ok=True)
    QUEUE.write_text(json.dumps(q, indent=2, ensure_ascii=False) + "\n")


def today():
    return dt.datetime.now(IST).date()


def next_weekday(d):
    d += dt.timedelta(days=1)
    while d.weekday() >= 5:
        d += dt.timedelta(days=1)
    return d


def add_from_issue(path):
    body = Path(path).read_text()
    m = re.search(r"```json\s*(\{.*?\})\s*```", body, re.S)
    if not m:
        sys.exit("no ```json``` block in the issue")
    data = json.loads(m.group(1))
    q = load()
    if "reel" in data:  # chat page: one reel now, optional reference video attached to the issue
        r = data["reel"]
        prompt = str(r.get("prompt", "")).strip()[:2000]
        if not prompt:
            sys.exit("empty prompt")
        vids = re.findall(r"https://github\.com/user-attachments/(?:assets|files)/[\w\-./]+", body)
        d = today()
        item = {"id": f"{d.isoformat()}-{len(q['items']) + 1}", "date": d.isoformat(), "run": "now",
                "theme": THEMES.get(str(r.get("theme", "")).strip().lower(), str(r.get("theme", "AI"))[:40]),
                "title": str(r.get("title", ""))[:120], "prompt": prompt,
                "scenes": [s.strip()[:600] for s in prompt.splitlines() if s.strip()][:5],
                "ref_video": vids[0] if vids else "", "use_ref_audio": bool(r.get("use_ref_audio")),
                "req": str(r.get("req", ""))[:40], "status": "queued",
                "added": dt.datetime.now(IST).isoformat(timespec="minutes")}
        q["items"].append(item)
        save(q)
        print(f"- {item['theme']} · {item['title'] or item['scenes'][0][:60]} · reference video: {'yes' if item['ref_video'] else 'no'}")
        Path("/tmp/now_id").write_text(item["id"])
        return
    days = data.get("days", [])
    pending = [i["date"] for i in q["items"] if i["status"] in ("queued", "running")]
    # first free date: tomorrow-or-later weekday, after every date already taken
    last = max([dt.date.fromisoformat(x) for x in pending] + [today()])
    added = []
    for d in days:
        scenes = [str(s).strip()[:600] for s in d.get("scenes", []) if str(s).strip()][:5]
        if not scenes:
            continue
        last = next_weekday(last)
        theme = THEMES.get(str(d.get("theme", "")).strip().lower(), str(d.get("theme", "AI"))[:40])
        item = {"id": f"{last.isoformat()}-{len(q['items']) + 1}", "date": last.isoformat(), "theme": theme,
                "title": str(d.get("title", ""))[:120], "scenes": scenes, "status": "queued",
                "added": dt.datetime.now(IST).isoformat(timespec="minutes")}
        q["items"].append(item)
        added.append(item)
    save(q)
    print("\n".join(f"- {i['date']} · {i['theme']} · {i['title'] or i['scenes'][0][:60]}" for i in added) or "nothing added")


def pick(item_id=None):
    q = load()
    if item_id:
        hit = [i for i in q["items"] if i["id"] == item_id]
    else:  # today's item, else the oldest overdue one
        due = [i for i in q["items"] if i["status"] == "queued" and i["date"] <= today().isoformat()]
        hit = sorted(due, key=lambda i: (i["date"] != today().isoformat(), i["date"]))
    if hit:
        print(json.dumps(hit[0], ensure_ascii=False))


def mark(item_id, status, url=""):
    q = load()
    for i in q["items"]:
        if i["id"] == item_id:
            i["status"] = status
            if url:
                i["reel_url"] = url
            i["updated"] = dt.datetime.now(IST).isoformat(timespec="minutes")
    save(q)


if __name__ == "__main__":
    cmd, *a = sys.argv[1:] or ["help"]
    if cmd == "add-from-issue":
        add_from_issue(a[0])
    elif cmd == "pick":
        pick(a[1] if a[:1] == ["--id"] and len(a) > 1 else None)
    elif cmd == "mark":
        mark(*a[:3])
    else:
        print(__doc__)
