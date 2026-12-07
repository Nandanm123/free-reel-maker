"""Builds kaggle/reel_maker.ipynb: one queued prompt -> one finished 9:16 reel at /kaggle/working/reel.mp4.

Steps: Freefield backend -> keyframes (cinema-studio) -> motion (camera-moves, with an ffmpeg
Ken Burns move as the fallback per shot) -> sound (sfx, optional) -> ffmpeg assembly with
crossfades and animated title text. Writes report.json and run.log next to the reel.
scripts/make_kernel.py replaces the JOB line with the day's queue item.
"""
import json
from pathlib import Path

cells = []
def md(s): cells.append({"cell_type": "markdown", "metadata": {}, "source": s})
def code(s): cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": s})

md("# Free Reel Maker – engine\nOne queue item in, `/kaggle/working/reel.mp4` (1080×1920) out. Needs GPU T4 ×2, Internet on, Kaggle Secret `HF_TOKEN`.")

code(r'''
JOB = {}  # filled in by scripts/make_kernel.py
if not JOB:  # manual run from the Kaggle editor
    JOB = {"id": "manual", "date": "", "theme": "AI", "title": "AI agents are here",
           "scenes": ["A glowing humanoid AI assistant organising holographic tasks above a desk in a dark studio"]}
SETTINGS = {
    "animator": "camera-moves",   # camera-moves | kenburns
    "clip_frames": 49,            # 49 = ~3 s at 16 fps (camera-moves options: 49, 81)
    "max_motion_seconds": 1500,   # if one camera-moves clip takes longer than this, later shots use kenburns
    "sound": True,                # Stable Audio 3 (sfx app); the reel is silent if it fails
    "total_budget_seconds": 4 * 3600,
}
''')

code(r'''
import os, sys, json, time, shutil, subprocess, re, urllib.request, random
from pathlib import Path
T0 = time.time()
OUT = Path('/kaggle/working'); ART = OUT / 'parts'; ART.mkdir(parents=True, exist_ok=True)
LOG = open(OUT / 'run.log', 'a')
REPORT = {'job': JOB, 'settings': SETTINGS, 'steps': {}, 'shots': []}
def log(*a):
    s = ' '.join(str(x) for x in a); print(s, flush=True); LOG.write(s + '\n'); LOG.flush()
def progress(pct, step, msg):
    """Read by the GitHub workflow from the live Kaggle log and shown on the web page."""
    print('REEL_PROGRESS ' + json.dumps({'pct': int(pct), 'step': step, 'msg': msg}), flush=True)
def save_report():
    REPORT['total_seconds'] = round(time.time() - T0); (OUT / 'report.json').write_text(json.dumps(REPORT, indent=2))
def sh(cmd, check=True, cwd=None, timeout=None):
    log('$', cmd)
    p = subprocess.run(cmd, shell=True, cwd=cwd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    log(p.stdout[-3000:])
    if check and p.returncode: raise RuntimeError(f'failed ({p.returncode}): {cmd}')
    return p
WORK = Path('/tmp/ff'); WORK.mkdir(parents=True, exist_ok=True)
FF, COMFY = WORK / 'freefield', WORK / 'comfy'
try:
    from kaggle_secrets import UserSecretsClient
    os.environ['HF_TOKEN'] = UserSecretsClient().get_secret('HF_TOKEN')
except Exception as e:
    log('HF_TOKEN not available:', type(e).__name__)
''')

md("## 1. Freefield backend")
code(r'''
t = time.time()
FREEFIELD_SHA = 'b9540bc7e65c17efa1d3a0a68fc931fd544e5ccb'   # same commit as LICENSES/CREDITS.md
if not FF.exists():
    sh(f'git init -q {FF} && git -C {FF} fetch -q --depth 1 https://github.com/neuregex/freefield.git {FREEFIELD_SHA} && git -C {FF} checkout -q FETCH_HEAD')
idx = json.load(urllib.request.urlopen('https://nodejs.org/dist/index.json'))
v22 = next(r['version'] for r in idx if r['version'].startswith('v22.'))
NODE = WORK / f'node-{v22}-linux-x64'
if not NODE.exists():
    sh(f'curl -fsSL https://nodejs.org/dist/{v22}/node-{v22}-linux-x64.tar.xz | tar -xJ -C {WORK}')
os.environ['PATH'] = f'{NODE}/bin:' + os.environ['PATH']
sh('npm ci --no-audit --no-fund', cwd=FF)
sh(f'{sys.executable} tools/local_backend.py setup {COMFY}', cwd=FF)
sh(f'{sys.executable} tools/setup_token.py --env-only', cwd=FF)
env_txt = re.sub(r'^COMFY_BASE_URL=.*$', 'COMFY_BASE_URL=http://127.0.0.1:8000', (FF/'.env').read_text(), flags=re.M)
(FF/'.env').write_text(env_txt)
SERVE = None
def start_serve():
    global SERVE
    SERVE = subprocess.Popen(f'{sys.executable} tools/local_backend.py serve {COMFY}', shell=True, cwd=FF,
                             stdout=open(OUT/'serve.log', 'a'), stderr=subprocess.STDOUT, env={**os.environ, 'CUDA_VISIBLE_DEVICES': '0'})
    for _ in range(600):
        try: urllib.request.urlopen('http://127.0.0.1:8188/system_stats', timeout=2); break
        except Exception: time.sleep(2)
    time.sleep(10)
def stop_serve():
    global SERVE
    if SERVE and SERVE.poll() is None:
        SERVE.terminate()
        try: SERVE.wait(60)
        except Exception: SERVE.kill()
    SERVE = None; time.sleep(5)
def app(name, args, out, timeout=3*3600):
    t = time.time()
    p = subprocess.run(f'npm run app -- {name} {args} --out {out}', shell=True, cwd=FF, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    log(p.stdout[-1500:])
    saved = re.findall(r'saved (\S+)', p.stdout)
    return (saved if p.returncode == 0 else None), round(time.time() - t)
def q(s):  # shell-quote a --set value
    return "'" + s.replace("'", "'\\''") + "'"
REPORT['steps']['setup_seconds'] = round(time.time() - t); save_report()
progress(8, 'setup', 'Engine installed on the GPU')
''')

md("## 2. Understand the prompt (and the optional reference video)\n"
   "Qwen2.5-VL-7B-Instruct (Apache-2.0, 4-bit) on the second T4 reads the reference frames for style, camera and pacing "
   "and writes the shot list; ffmpeg scene detection gives the cut timing. Any failure falls back to the template shot list.")
code("ANALYZE = " + repr((Path(__file__).with_name("analyze.py")).read_text()) + "\n" + (Path(__file__).with_name("cell_understand.py")).read_text())

md("## 3. Keyframes – cinema-studio (FLUX 3 Klein), 9:16")
code(r'''
t = time.time()
progress(15, 'stills', 'Downloading the image model')
sh(f'{sys.executable} tools/local_backend.py download {COMFY} image-flux3', cwd=FF)
start_serve()
for s in SHOTS:
    progress(16 + 19 * (s['n'] - 1) / len(SHOTS), 'stills', f"Painting still {s['n']} of {len(SHOTS)}")
    saved, secs = app('cinema-studio', f'--set prompt={q(s["prompt"])} --set aspect=9:16 --set resolution=1', ART / f'key{s["n"]}')
    s['key'] = next((x for x in (saved or []) if x.lower().endswith(('.png', '.jpg', '.webp'))), None)
    s['key_seconds'] = secs; log('keyframe', s['n'], s['key'], secs, 's')
stop_serve()
if not any(s['key'] for s in SHOTS): raise RuntimeError('no keyframe was made')
SHOTS = [s for s in SHOTS if s['key']]
REPORT['steps']['keyframes_seconds'] = round(time.time() - t); REPORT['shots'] = SHOTS; save_report()
''')

md("## 4. Motion – camera-moves (Wan 2.2 Fun Camera), Ken Burns fallback")
code(r'''
def kenburns(img, out, move, seconds=3.2, fps=30):
    """ffmpeg zoompan on the still, 1080x1920. Used when camera-moves is off, fails or is too slow."""
    n = int(seconds * fps)
    z = {'Zoom In': "z='min(zoom+0.0015,1.25)'", 'Zoom Out': "z='if(eq(on,0),1.25,max(zoom-0.0015,1.0))'"}.get(move, "z='1.15'")
    x = {'Pan Left': f"x='(iw-iw/zoom)*(1-on/{n})'", 'Pan Right': f"x='(iw-iw/zoom)*on/{n}'"}.get(move, "x='iw/2-(iw/zoom/2)'")
    y = {'Pan Up': f"y='(ih-ih/zoom)*(1-on/{n})'"}.get(move, "y='ih/2-(ih/zoom/2)'")
    sh(f'ffmpeg -y -loglevel error -i "{img}" -vf "scale=2160:3840,zoompan={z}:{x}:{y}:d={n}:s=1080x1920:fps={fps},format=yuv420p" '
       f'-frames:v {n} -c:v libx264 -preset veryfast -crf 18 "{out}"')
    return str(out)

t = time.time()
use_camera = SETTINGS['animator'] == 'camera-moves'
if use_camera:
    try:
        sh(f'{sys.executable} tools/local_backend.py download {COMFY} video-wan-camera', cwd=FF)
        start_serve()
    except Exception as e:
        log('camera-moves unavailable, using kenburns:', e); use_camera = False
progress(36, 'motion', 'Loading the motion model')
for s in SHOTS:
    progress(37 + 43 * (s['n'] - 1) / len(SHOTS), 'motion', f"Animating shot {s['n']} of {len(SHOTS)}")
    clip = None
    if use_camera and time.time() - T0 < SETTINGS['total_budget_seconds']:
        saved, secs = app('camera-moves', f'--file "image={s["key"]}" --set prompt={q(s["prompt"])} --set "camera={s["move"]}" '
                          f'--set width=480 --set height=832 --set frames={81 if s["seconds"] >= 4 else 49} --preset fast', ART / f'clip{s["n"]}')
        clip = next((x for x in (saved or []) if x.lower().endswith(('.mp4', '.webm', '.mov', '.gif'))), None)
        s['motion'], s['motion_seconds'] = ('camera-moves', secs) if clip else ('camera-moves failed', secs)
        if not clip or secs > SETTINGS['max_motion_seconds']:
            log('switching later shots to kenburns'); use_camera = False
    if not clip:
        clip = kenburns(s['key'], ART / f'kb{s["n"]}.mp4', s['move'], seconds=s['seconds'] + 0.4); s['motion'] = s.get('motion', '') + ' kenburns'
    s['clip'] = clip; log('clip', s['n'], s['motion'], clip)
stop_serve()
REPORT['steps']['motion_seconds'] = round(time.time() - t); REPORT['shots'] = SHOTS; save_report()
''')

md("## 5. Sound – sfx (Stable Audio 3), optional")
code(r'''
t = time.time(); AUDIO = None
progress(82, 'sound', 'Making the sound')
SOUND = {'AI': 'cinematic electronic ambience, deep synth pulse, soft digital whooshes',
         'Astrology': 'ethereal cosmic ambience, shimmering bells, slow deep drone',
         'Bhagavad Gita': 'calm Indian temple ambience, tanpura drone, soft bells, gentle wind'}.get(JOB['theme'], 'cinematic ambience')
if REF.get('audio'):
    AUDIO = REF['audio']; REPORT['steps']['sound'] = {'ok': True, 'source': 'reference video'}
elif SETTINGS['sound']:
    SOUND = SOUND_FROM_PLAN or SOUND
    try:
        sh(f'{sys.executable} tools/local_backend.py download {COMFY} audio', cwd=FF)
        start_serve()
        seconds = max(8, min(30, int(sum(x['seconds'] for x in SHOTS)) + 2))
        saved, secs = app('sfx', f'--set description={q(SOUND)} --set category=SFX --set seconds={seconds} --set reprompt=false', ART / 'sfx')
        AUDIO = next((x for x in (saved or []) if x.lower().endswith(('.wav', '.flac', '.mp3', '.ogg', '.m4a'))), None)
        REPORT['steps']['sound'] = {'ok': bool(AUDIO), 'seconds': secs}
    except Exception as e:
        REPORT['steps']['sound'] = {'ok': False, 'error': repr(e)[:500]}
    stop_serve()
REPORT['steps']['sound_seconds'] = round(time.time() - t); save_report()
''')

md("## 6. Assemble – 1080×1920, 30 fps, crossfades, animated title")
code(r'''
t = time.time()
progress(90, 'edit', 'Editing the reel: cuts, title, music')
FONT = sh('fc-match -f "%{file}" "DejaVu Sans:bold"', check=False).stdout.strip() or '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
norm = []
for s in SHOTS:  # every clip to the same size, rate and length
    o = ART / f'n{s["n"]}.mp4'
    sh(f'ffmpeg -y -loglevel error -i "{s["clip"]}" -t {s["seconds"] + 0.4:.2f} -vf "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,format=yuv420p" '
       f'-an -c:v libx264 -preset veryfast -crf 18 "{o}"')
    d = float(sh(f'ffprobe -v error -show_entries format=duration -of csv=p=0 "{o}"').stdout.strip().splitlines()[-1])
    norm.append((o, d))
XF = 0.4
inputs = ' '.join(f'-i "{o}"' for o, _ in norm)
chain, last, offset = [], '0:v', 0.0
for i in range(1, len(norm)):
    offset += norm[i - 1][1] - XF
    chain.append(f'[{last}][{i}:v]xfade=transition=fade:duration={XF}:offset={offset:.2f}[x{i}]'); last = f'x{i}'
total = sum(d for _, d in norm) - XF * (len(norm) - 1)
import textwrap
title = (JOB.get('title') or '').strip()[:80]
if title:   # textfile= avoids escaping; wrapped so it fits 1080 px
    (ART / 'title.txt').write_text(textwrap.fill(title, 18))
tag = JOB['theme'].upper().replace(':', '\\:')
draw = (f"drawtext=fontfile='{FONT}':text='{tag}':fontsize=44:fontcolor=white@0.85:x=(w-tw)/2:y=150:"
        f"alpha='if(lt(t,0.3),t/0.3,1)'")
if title:
    draw += (f",drawtext=fontfile='{FONT}':textfile='{ART}/title.txt':fontsize=70:line_spacing=14:fontcolor=white:borderw=4:bordercolor=black@0.6:"
             f"x=(w-tw)/2:y='h*0.64+30*max(0,1-t/0.6)':alpha='if(lt(t,0.6),t/0.6,if(lt(t,3.2),1,max(0,1-(t-3.2)/0.5)))'")
vf = (';'.join(chain) + f';[{last}]{draw}[v]') if chain else f'[0:v]{draw}[v]'
audio_in = f'-i "{AUDIO}"' if AUDIO else ''
amap = f'-map {len(norm)}:a -af "afade=t=in:d=0.5,afade=t=out:st={max(0,total-1):.2f}:d=1" -c:a aac -b:a 192k -shortest' if AUDIO else ''
sh(f'ffmpeg -y -loglevel error {inputs} {audio_in} -filter_complex "{vf}" -map "[v]" {amap} '
   f'-t {total:.2f} -c:v libx264 -preset veryfast -crf 20 -pix_fmt yuv420p -movflags +faststart "{OUT}/reel.mp4"')
probe = json.loads(sh(f'ffprobe -v error -show_entries stream=codec_type,width,height,duration -of json "{OUT}/reel.mp4"').stdout)
REPORT['reel_seconds'] = round(total, 1); REPORT['probe'] = probe
REPORT['engine'] = 'Freefield cinema-studio + ' + ', '.join(sorted({s['motion'].strip() for s in SHOTS})) + (' + sfx' if AUDIO else '')
REPORT['steps']['assemble_seconds'] = round(time.time() - t); save_report()
log('reel ready:', OUT / 'reel.mp4', round(total, 1), 's')
progress(97, 'edit', 'Reel finished, publishing')
''')

md("## 7. Clean the output folder (only reel.mp4, report.json, run.log are downloaded)")
code(r'''
shutil.rmtree(ART, ignore_errors=True)
for f in OUT.iterdir(): print(f.name, f.stat().st_size if f.is_file() else '')
''')

nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
      "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}
Path(__file__).with_name("reel_maker.ipynb").write_text(json.dumps(nb, indent=1))
print("wrote reel_maker.ipynb", len(cells), "cells")
