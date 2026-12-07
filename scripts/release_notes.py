#!/usr/bin/env python3
import json, sys
job = json.load(open(sys.argv[1]))
try: rep = json.load(open(sys.argv[2]))
except Exception: rep = {}
print(f"**{job['theme']}** · {job.get('title','')}  \nDate: {job['date']}\n")
print("Scenes:\n" + "\n".join(f"{i+1}. {s}" for i, s in enumerate(job["scenes"])))
if rep:
    print(f"\nEngine: {rep.get('engine','')} · GPU time: {rep.get('total_seconds','?')} s · length: {rep.get('reel_seconds','?')} s")
print("\nMade with Freefield (MIT) and open-weight models; see LICENSES/. AI-generated: turn on the AI label when posting.")
