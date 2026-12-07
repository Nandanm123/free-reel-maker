#!/usr/bin/env python3
"""Live progress for the web page, kept on the `status` branch as one file, live.json (main stays clean).

    progress.py <item_id> <state> [kaggle_log_file]

state: queued | running | done | failed | a raw `kaggle kernels status` line (mapped to queued/running).
The engine notebook prints lines `REEL_PROGRESS {"pct": .., "step": .., "msg": ..}`; the newest one in the log wins.
Each call writes a fresh one-commit `status` branch and force-pushes it, so the branch never grows.
"""
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def git(*a, check=True, cwd=None):
    return subprocess.run(["git", *a], cwd=cwd, text=True, capture_output=True, check=check).stdout


def main():
    item_id, state = sys.argv[1], sys.argv[2]
    log = Path(sys.argv[3]).read_text(errors="ignore") if len(sys.argv) > 3 and Path(sys.argv[3]).exists() else ""
    s = state.upper()
    if "QUEUED" in s or s == "QUEUED":
        state = "queued"
    elif "RUNNING" in s:
        state = "running"
    elif "COMPLETE" in s:
        state = "running"  # finished on Kaggle; the workflow still downloads and publishes, then marks done
    elif "ERROR" in s or "CANCEL" in s:
        state = "failed"
    elif state.lower() in ("done", "failed", "queued", "running"):
        state = state.lower()
    else:
        state = "running"

    git("fetch", "-q", "origin", "status", check=False)
    try:
        live = json.loads(git("show", "origin/status:live.json"))
    except Exception:
        live = {}

    cur = live.get(item_id, {})
    # only a running notebook's log is current; a queued version's log is the previous run's
    found = re.findall(r"REEL_PROGRESS (\{.*?\})", log.replace('\\"', '"')) if state == "running" else []
    if found:
        try:
            cur.update(json.loads(found[-1]))
        except ValueError:
            pass
    cur["state"] = state
    if state == "running" and not found and (not cur.get("msg") or cur["msg"].startswith("Waiting")):
        cur.update(pct=4, step="setup", msg="Kaggle GPU started, installing the engine")
    if state == "queued":
        cur.update(pct=2, step="queued", msg="Waiting for a free Kaggle GPU")
    if state == "done":
        cur.update(pct=100, msg="Reel ready")
    if state == "failed":
        if not cur.get("msg", "").startswith("Stopped"):
            cur["msg"] = "Stopped: " + cur.get("msg", "")
    cur["updated"] = dt.datetime.now(IST).isoformat(timespec="seconds")
    cur.setdefault("started", cur["updated"])
    live[item_id] = cur
    live = dict(sorted(live.items(), key=lambda kv: kv[1].get("updated", ""))[-20:])  # keep the latest 20

    # one-file, one-commit branch built with plumbing (no checkout needed)
    data = json.dumps(live, indent=1) + "\n"
    blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], input=data, text=True, capture_output=True, check=True).stdout.strip()
    tree = subprocess.run(["git", "mktree"], input=f"100644 blob {blob}\tlive.json\n", text=True, capture_output=True, check=True).stdout.strip()
    commit = git("-c", "user.name=reel-bot", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                 "commit-tree", tree, "-m", f"status {item_id}: {state} {cur.get('pct', '')}%").strip()
    git("push", "-q", "-f", "origin", f"{commit}:refs/heads/status")
    print(item_id, json.dumps(cur))


if __name__ == "__main__":
    main()
