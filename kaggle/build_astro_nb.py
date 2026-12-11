"""Builds kaggle/astro_reel.ipynb: one Kannada astrology reel -> /kaggle/working/reel.mp4 (1080x1920).

A separate path from the AI reels (kaggle/build_reel_nb.py is not touched). The voice is not made here: it is made on
Nandan's Mac in his cloned voice and reaches Kaggle in a PRIVATE Kaggle dataset, attached to the kernel by
scripts/make_kernel.py (dataset_sources). The dataset holds reel.json (scenes), timing.json (when each word is said)
and voice.m4a. Nothing of it is in this public repository.

Steps: inputs and Kannada font check -> Freefield backend -> pictures (z-image, Z-Image Turbo, Apache-2.0) ->
background sound (sfx, Stable Audio 3; our own code-made sound if it fails) -> astro/render_reel.py (drawn graphics,
Kannada captions, voice on top) -> report.json with the GPU time of every step.
"""
import json
from pathlib import Path

cells = []
def md(s): cells.append({"cell_type": "markdown", "metadata": {}, "source": s})
def code(s): cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": s})

md("# Free Reel Maker – Kannada astrology reel\nOne queue item and its private dataset in, `/kaggle/working/reel.mp4` out. "
   "Needs GPU, Internet on, and the reel's private dataset attached (scripts/make_kernel.py does this).")

code(r'''
JOB = {}  # filled in by scripts/make_kernel.py
if not JOB:  # manual run from the Kaggle editor: attach the reel's dataset first
    JOB = {"id": "manual", "kind": "astro-kn", "engine_ref": "kannada-astrology-reels"}
SETTINGS = {
    "picture_width": 768, "picture_height": 1280, "picture_steps": 8,   # z-image sizes known to run on a Kaggle T4
    "sound": True,               # Stable Audio 3 background; our own code-made sound if it fails or is off
    "repo": "Nandanm123/free-reel-maker",
}
''')

code(r'''
import os, sys, json, time, shutil, subprocess, re, urllib.request, glob
from pathlib import Path
T0 = time.time()
OUT = Path('/kaggle/working'); ART = Path('/tmp/astro-parts'); ART.mkdir(parents=True, exist_ok=True)
LOG = open(OUT / 'run.log', 'a')
REPORT = {'job': JOB, 'settings': SETTINGS, 'steps': {}}
def log(*a):
    s = ' '.join(str(x) for x in a); print(s, flush=True); LOG.write(s + '\n'); LOG.flush()
def progress(pct, step, msg):
    print('REEL_PROGRESS ' + json.dumps({'pct': int(pct), 'step': step, 'msg': msg}), flush=True)
def save_report():
    REPORT['total_seconds'] = round(time.time() - T0); (OUT / 'report.json').write_text(json.dumps(REPORT, indent=2, ensure_ascii=False))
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
    log('HF_TOKEN not available (not needed: z-image and sfx are not gated):', type(e).__name__)
''')

md("## 1. The reel's private inputs, the renderer and the Kannada font\nChecked first, so a missing input fails in seconds, not after the GPU work.")
code(r'''
t = time.time(); progress(2, 'inputs', 'Reading the reel inputs')
found = sorted(glob.glob('/kaggle/input/**/reel.json', recursive=True))
if not found: raise RuntimeError('no reel.json under /kaggle/input: the private dataset is not attached')
SRC = Path(found[0]).parent; JOBDIR = Path('/tmp/astro-job'); (JOBDIR / 'pictures').mkdir(parents=True, exist_ok=True)
for f in ('reel.json', 'timing.json', 'voice.m4a'):
    if not (SRC / f).exists(): raise RuntimeError(f'{f} is missing from the dataset {SRC}')
    shutil.copy(SRC / f, JOBDIR / f)
REEL = json.loads((JOBDIR / 'reel.json').read_text()); TIMING = json.loads((JOBDIR / 'timing.json').read_text())
log('reel', REEL['id'], len(REEL['scenes']), 'scenes, voice', TIMING['seconds'], 's')
ENGINE = Path('/tmp/astro-engine'); (ENGINE / 'fonts').mkdir(parents=True, exist_ok=True)
raw = f"https://raw.githubusercontent.com/{SETTINGS['repo']}/{JOB.get('engine_ref') or 'main'}/astro"
for f in ('render_reel.py', 'draw_backgrounds.py', 'fonts/NotoSansKannada.ttf', 'fonts/NotoSans.ttf', 'fonts/OFL.txt'):
    urllib.request.urlretrieve(f'{raw}/{f}', ENGINE / f)
from PIL import features
if not features.check('raqm'):   # raqm joins Kannada letters; without it the captions would be broken
    sh('apt-get install -y -q libraqm0 libfribidi0 libharfbuzz0b', check=False)
    sh(f'{sys.executable} -m pip install -q --upgrade pillow', check=False)
ok = subprocess.run([sys.executable, '-c', 'from PIL import features; print(features.check("raqm"))'], capture_output=True, text=True).stdout.strip()
if ok != 'True': raise RuntimeError('Pillow cannot shape Kannada text here (no raqm)')
REPORT['steps']['inputs_seconds'] = round(time.time() - t); save_report()
''')

md("## 2. Freefield backend (same pinned commit as the AI reels)")
code(r'''
t = time.time(); progress(4, 'setup', 'Installing the engine')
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
                             stdout=open(ART/'serve.log', 'a'), stderr=subprocess.STDOUT, env={**os.environ, 'CUDA_VISIBLE_DEVICES': '0'})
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
def app(name, args, out, timeout=3600):
    t = time.time()
    p = subprocess.run(f'npm run app -- {name} {args} --out {out}', shell=True, cwd=FF, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    log(p.stdout[-1500:])
    saved = re.findall(r'saved (\S+)', p.stdout)
    return (saved if p.returncode == 0 else None), round(time.time() - t)
def q(s):  # shell-quote a --set value
    return "'" + s.replace("'", "'\\''") + "'"
def only_pack(name, src, keep):
    """A pack file with only the models one app needs (the audio pack also carries a 15 GB music model we do not use)."""
    p = json.loads((FF / 'packs' / f'{src}.json').read_text())
    p['models'] = [m for m in p['models'] if any(k in m['name'] for k in keep)]
    (FF / 'packs' / f'{name}.json').write_text(json.dumps(p)); return name
REPORT['steps']['setup_seconds'] = round(time.time() - t); save_report()
progress(10, 'setup', 'Engine installed on the GPU')
''')

md("## 3. Pictures – z-image (Z-Image Turbo), one per picture name in reel.json\n"
   "Anything that states a fact (the nine lights, the six lamps, the chart) is drawn by the renderer, not by this model.")
code(r'''
t = time.time(); REPORT['pictures'] = {}
progress(12, 'stills', 'Downloading the picture model')
sh(f'{sys.executable} tools/local_backend.py download {COMFY} image', cwd=FF)
start_serve()
from PIL import Image
for k, (name, prompt) in enumerate(REEL['pictures'].items()):
    progress(15 + 25 * k / len(REEL['pictures']), 'stills', f'Painting picture {k + 1} of {len(REEL["pictures"])}')
    got = None
    for seed in (11 + k, 101 + k):
        saved, secs = app('z-image', f'--set prompt={q(prompt)} --set width={SETTINGS["picture_width"]} --set height={SETTINGS["picture_height"]} '
                          f'--set steps={SETTINGS["picture_steps"]} --set seed={seed}', ART / f'pic-{name}')
        got = next((x for x in (saved or []) if x.lower().endswith(('.png', '.jpg', '.webp'))), None)
        if got: break
    REPORT['pictures'][name] = {'ok': bool(got), 'seed': seed, 'seconds': secs}
    if got:
        Image.open(got).convert('RGB').save(JOBDIR / 'pictures' / f'{name}.png')
        (OUT / 'pictures').mkdir(exist_ok=True); shutil.copy(JOBDIR / 'pictures' / f'{name}.png', OUT / 'pictures' / f'{name}.png')
    log('picture', name, got, secs, 's')
stop_serve()
shutil.rmtree(COMFY / 'models' / 'diffusion_models', ignore_errors=True)   # room on disk for the sound model
REPORT['steps']['pictures_seconds'] = round(time.time() - t); save_report()
''')

md("## 4. Background sound – sfx (Stable Audio 3), kept quiet under the voice\nIf it fails, the renderer makes our own drone and bells by code.")
code(r'''
t = time.time(); REPORT['sound'] = {'source': 'code-made drone and bells'}
total = TIMING['seconds'] + REEL.get('tail', 1.4) + 1
if SETTINGS['sound'] and REEL.get('sound'):
    progress(45, 'sound', 'Making the background sound')
    try:
        pack = only_pack('astro-sfx', 'audio', ('stable_audio_3', 't5gemma', 'qwen3.5_2b'))
        sh(f'{sys.executable} tools/local_backend.py download {COMFY} {pack}', cwd=FF)
        start_serve()
        saved, secs = app('sfx', f'--set description={q(REEL["sound"])} --set category=SFX --set seconds={int(total) + 1} '
                          f'--set reprompt=false --set seed=7', ART / 'sfx')
        snd = next((x for x in (saved or []) if x.lower().endswith(('.wav', '.flac', '.mp3', '.ogg', '.m4a'))), None)
        if snd:
            sh(f'ffmpeg -y -loglevel error -i "{snd}" -ac 1 -ar 48000 "{JOBDIR}/sound.wav"')
            REPORT['sound'] = {'source': 'Stable Audio 3 (sfx app)', 'seconds': secs, 'prompt': REEL['sound']}
        else:
            REPORT['sound']['note'] = 'sfx made nothing'
    except Exception as e:
        REPORT['sound']['note'] = repr(e)[:400]
    stop_serve()
REPORT['steps']['sound_seconds'] = round(time.time() - t); save_report()
''')

md("## 5. Render – drawn graphics, Kannada captions, voice on top (CPU)")
code(r'''
t = time.time(); progress(70, 'edit', 'Drawing the reel: graphics, captions, voice')
import multiprocessing
sh(f'{sys.executable} {ENGINE}/render_reel.py {JOBDIR} {OUT}/reel.mp4 --workers {max(1, multiprocessing.cpu_count())}')
for s in ('1.0', '4.5', '20.0'):   # a few frames to check the Kannada letters by eye
    sh(f'{sys.executable} {ENGINE}/render_reel.py {JOBDIR} {OUT}/check --stills {s}', check=False)
probe = json.loads(subprocess.run(f'ffprobe -v error -show_entries stream=codec_type,width,height,duration -of json "{OUT}/reel.mp4"', shell=True, capture_output=True, text=True).stdout)
REPORT['probe'] = probe; REPORT['reel_seconds'] = round(float(next(s['duration'] for s in probe['streams'] if s['codec_type'] == 'video')), 1)
REPORT['engine'] = 'astro: z-image pictures + drawn graphics + Kannada captions + ' + REPORT['sound']['source']
REPORT['steps']['render_seconds'] = round(time.time() - t); save_report()
log('reel ready:', OUT / 'reel.mp4', REPORT['reel_seconds'], 's; GPU session so far', REPORT['total_seconds'], 's')
progress(97, 'edit', 'Reel finished')
''')

md("## 6. Clean up (the voice and the scenes stay only in the private dataset)")
code(r'''
shutil.rmtree(JOBDIR, ignore_errors=True); shutil.rmtree(ART, ignore_errors=True)
save_report()
for f in sorted(OUT.rglob('*')): print(f.relative_to(OUT), f.stat().st_size if f.is_file() else '')
''')

nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
      "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}
Path(__file__).with_name("astro_reel.ipynb").write_text(json.dumps(nb, indent=1))
print("wrote astro_reel.ipynb", len(cells), "cells")
