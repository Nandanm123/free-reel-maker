#!/usr/bin/env python3
"""Email the reel link (or the failure) via Gmail SMTP with an app password. Secrets come from the environment."""
import json, os, smtplib, sys, ssl
from email.message import EmailMessage

job = json.load(open(sys.argv[1]))
user, pw = os.environ.get("GMAIL_USER", ""), os.environ.get("GMAIL_APP_PASSWORD", "")
to = os.environ.get("MAIL_TO") or user
page, file, run = os.environ.get("REEL_PAGE", ""), os.environ.get("REEL_FILE", ""), os.environ.get("RUN_URL", "")
if not (user and pw):
    sys.exit("GMAIL_USER / GMAIL_APP_PASSWORD secrets are not set")
title = job.get("title") or job["scenes"][0][:60]
msg = EmailMessage()
msg["From"], msg["To"] = user, to
if page:
    msg["Subject"] = f"Reel ready for {job['date']}: {job['theme']} · {title}"
    body = (f"Today's reel is ready for your approval.\n\nTheme: {job['theme']}\nTitle: {title}\n\n"
            f"Download (MP4, 9:16): {file}\nRelease page: {page}\n\nScenes:\n" +
            "\n".join(f"  {i+1}. {s}" for i, s in enumerate(job["scenes"])) +
            "\n\nIf you approve: download, add captions/voice if wanted, turn on Instagram's AI label, post.\n")
else:
    msg["Subject"] = f"Reel FAILED for {job['date']}: {job['theme']} · {title}"
    body = f"The reel for {job['date']} could not be made.\n\nRun log: {run}\n"
msg.set_content(body)
with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context()) as s:
    s.login(user, pw)
    s.send_message(msg)
print("sent to", to)
