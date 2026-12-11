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
reel = "out/reel.mp4"
if job.get("kind") == "astro-kn" and os.path.exists(reel) and os.path.getsize(reel) > 0:
    # Kannada astrology reel: sent only here (it is not put on GitHub), attached when it fits in an email
    try: rep = json.load(open("out/report.json"))
    except Exception: rep = {}
    size = os.path.getsize(reel) / 1e6; attach = size <= 24
    msg["Subject"] = f"Kannada reel ready to check: {title} (post on {job.get('post_on', '?')})"
    body = (f"The Kannada astrology reel for {job.get('post_on', '?')} is ready for your check.\n\n"
            f"Title: {title}\nLength: {rep.get('reel_seconds', '?')} s\n"
            f"Background sound: {rep.get('sound', {}).get('source', '?')}\n"
            f"Kaggle GPU time used: {round(rep.get('total_seconds', 0) / 60)} min\n\n"
            + ("The reel is attached.\n" if attach else
               f"The reel ({size:.0f} MB) is too big for an email: download reel.mp4 from the Output tab of your private "
               f"Kaggle notebook {os.environ.get('KAGGLE_KERNEL', '')}.\n")
            + "\nPlease check: every word of the voice, the captions, the pictures. If it is right, post it yourself on "
              "Instagram. If not, tell Claude what to change.\n")
    msg.set_content(body)
    if attach:
        msg.add_attachment(open(reel, "rb").read(), maintype="video", subtype="mp4", filename=f"{job['id']}.mp4")
elif page:
    msg["Subject"] = f"Reel ready for {job['date']}: {job['theme']} · {title}"
    body = (f"Today's reel is ready for your approval.\n\nTheme: {job['theme']}\nTitle: {title}\n\n"
            f"Download (MP4, 9:16): {file}\nRelease page: {page}\n\nScenes:\n" +
            "\n".join(f"  {i+1}. {s}" for i, s in enumerate(job["scenes"])) +
            "\n\nIf you approve: download, add captions/voice if wanted, turn on Instagram's AI label, post.\n")
else:
    msg["Subject"] = f"Reel FAILED for {job['date']}: {job['theme']} · {title}"
    body = f"The reel for {job['date']} could not be made.\n\nRun log: {run}\n"
if not msg.get_content_type().startswith("multipart"):
    msg.set_content(body)
with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context()) as s:
    s.login(user, pw)
    s.send_message(msg)
print("sent to", to)
