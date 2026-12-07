"""Builds kaggle/engine_test2.ipynb: round 2 of engine tests on Kaggle's free T4 x2 – every free option that could
make the reels better. Each test records time, peak GPU memory and pass/fail in results2.json and keeps its output
(images, clips, audio) so the results can be judged by eye.

  T1  Qwen2.5-VL-7B (4-bit) shot planner on GPU 1
  T2  stills: cinema-studio at resolution 1 and 1.5, z-image (Z-Image Turbo) – same prompt
  T3  effects (Wan 2.1 I2V 14B + camera-effect LoRAs: crash-zoom-in), fast preset
  T4  LTX-2.5 image-to-video with sound (Freefield `video`), 9:16, 4 s  (full video-ltx25 pack)
  T5  smooth (FILM frame interpolation x2) on a camera-moves clip
  T6  Real-ESRGAN general-x4v3 upscale on GPU 1 (spandrel), clip -> 1080x1920
  T7  sfx (Stable Audio 3) and music (MiniMax Music 3 instrumental)
"""
import json
from pathlib import Path

cells = []
def md(s): cells.append({"cell_type": "markdown", "metadata": {}, "source": s})
def code(s): cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": s})

md("# Free Reel Maker – engine test, round 2\nWrites `/kaggle/working/results2/results2.json` and every output. Needs GPU T4 x2, Internet, Kaggle Secret `HF_TOKEN` "
   "(licences accepted: FLUX 3 Klein, LTX-2.5).")

code(r'''
import os, sys, json, time, shutil, subprocess, threading, re, urllib.request
from pathlib import Path
OUT = Path('/kaggle/working/results2'); OUT.mkdir(parents=True, exist_ok=True)
R = {'started': time.strftime('%Y-%m-%d %H:%M:%S'), 'tests': {}}
def save(): (OUT/'results2.json').write_text(json.dumps(R, indent=2))
def sh(cmd, check=True, cwd=None, env=None, timeout=None):
    print('$', cmd[:300], flush=True)
    p = subprocess.run(cmd, shell=True, cwd=cwd, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    print(p.stdout[-4000:], flush=True)
    if check and p.returncode: raise RuntimeError(f'failed ({p.returncode}): {cmd[:200]}')
    return p
class GpuPeak:
    def __init__(self): self.peak = {}; self._stop = False
    def _run(self):
        while not self._stop:
            try:
                o = subprocess.run('nvidia-smi --query-gpu=index,memory.used --format=csv,noheader,nounits', shell=True, text=True, capture_output=True).stdout
                for line in o.strip().splitlines():
                    i, m = [x.strip() for x in line.split(',')]; self.peak[i] = max(self.peak.get(i, 0), int(m))
            except Exception: pass
            time.sleep(1)
    def __enter__(self): self.t = threading.Thread(target=self._run, daemon=True); self.t.start(); return self
    def __exit__(self, *a): self._stop = True; self.t.join(timeout=3)
def test(name):
    """Decorator-ish runner: records time, peak GPU and errors, never stops the notebook."""
    def wrap(fn):
        t0 = time.time()
        with GpuPeak() as g:
            try: res = fn() or {}; res.setdefault('ok', True)
            except Exception as e: res = {'ok': False, 'error': repr(e)[:1500]}
        res['seconds'] = round(time.time() - t0); res['peak_gpu_mib'] = g.peak
        R['tests'][name] = res; save(); print(name, json.dumps(res, indent=1)[:1500], flush=True)
        return res
    return wrap
try:
    from kaggle_secrets import UserSecretsClient
    os.environ['HF_TOKEN'] = UserSecretsClient().get_secret('HF_TOKEN')
except Exception as e: print('HF_TOKEN missing', e)
WORK = Path('/tmp/ff'); WORK.mkdir(parents=True, exist_ok=True)
FF, COMFY = WORK/'freefield', WORK/'comfy'
''')

md("## Backend")
code(r'''
FREEFIELD_SHA = 'b9540bc7e65c17efa1d3a0a68fc931fd544e5ccb'
if not FF.exists():
    sh(f'git init -q {FF} && git -C {FF} fetch -q --depth 1 https://github.com/neuregex/freefield.git {FREEFIELD_SHA} && git -C {FF} checkout -q FETCH_HEAD')
idx = json.load(urllib.request.urlopen('https://nodejs.org/dist/index.json'))
v22 = next(r['version'] for r in idx if r['version'].startswith('v22.'))
NODE = WORK / f'node-{v22}-linux-x64'
if not NODE.exists(): sh(f'curl -fsSL https://nodejs.org/dist/{v22}/node-{v22}-linux-x64.tar.xz | tar -xJ -C {WORK}')
os.environ['PATH'] = f'{NODE}/bin:' + os.environ['PATH']
sh('npm ci --no-audit --no-fund', cwd=FF)
sh(f'{sys.executable} tools/local_backend.py setup {COMFY}', cwd=FF)
sh(f'{sys.executable} tools/setup_token.py --env-only', cwd=FF)
(FF/'.env').write_text(re.sub(r'^COMFY_BASE_URL=.*$', 'COMFY_BASE_URL=http://127.0.0.1:8000', (FF/'.env').read_text(), flags=re.M))
SERVE = None
def start_serve():
    global SERVE
    SERVE = subprocess.Popen(f'{sys.executable} tools/local_backend.py serve {COMFY}', shell=True, cwd=FF, stdout=open(OUT/'serve.log', 'a'),
                             stderr=subprocess.STDOUT, env={**os.environ, 'CUDA_VISIBLE_DEVICES': '0'})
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
def app(name, args, sub, timeout=3*3600):
    t = time.time()
    p = subprocess.run(f'npm run app -- {name} {args} --out {OUT/sub}', shell=True, cwd=FF, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    print(p.stdout[-2000:], flush=True)
    if p.returncode: raise RuntimeError(p.stdout[-800:])
    return {'gen_seconds': round(time.time() - t), 'saved': re.findall(r'saved (\S+)', p.stdout)}
def dl(*packs):
    t = time.time(); sh(f'{sys.executable} tools/local_backend.py download {COMFY} {" ".join(packs)}', cwd=FF); return round(time.time() - t)
def q(s): return "'" + s.replace("'", "'\\''") + "'"
PROMPT = 'A glowing humanoid AI assistant sorting floating holographic tasks above a desk in a dark studio, neon cyan and violet light'
''')

md("## T1 – Qwen2.5-VL-7B shot planner (GPU 1)")
code("ANALYZE = " + repr((Path(__file__).with_name("analyze.py")).read_text()) + "\n" + r'''
(WORK/'analyze.py').write_text(ANALYZE)
@test('T1_planner_qwen25vl7b')
def _():
    sh('pip install -q -U bitsandbytes qwen-vl-utils', check=False)
    (OUT/'plan_in.json').write_text(json.dumps({'prompt': 'AI agents now do the busywork for small business owners', 'theme': 'AI', 'n': 4,
        'moves': ['Zoom In', 'Pan Left', 'Zoom Out', 'Pan Right'], 'frames': []}))
    p = sh(f'{sys.executable} {WORK}/analyze.py {OUT}/plan_in.json {OUT}/plan.json', check=False, timeout=1800, env={**os.environ, 'CUDA_VISIBLE_DEVICES': '1'})
    ok = 'PLAN_OK' in p.stdout
    plan = json.loads((OUT/'plan.json').read_text()) if ok else {}
    return {'ok': ok and bool(plan.get('shots')), 'plan': plan, 'log_tail': p.stdout[-800:]}
''')

md("## T2 – stills: cinema-studio (res 1, 1.5) vs z-image")
code(r'''
dl('image-flux3', 'image')
start_serve()
@test('T2a_cinema_studio_res1')
def _(): return app('cinema-studio', f'--set prompt={q(PROMPT)} --set aspect=9:16 --set resolution=1 --set seed=7', 'stills_c1')
@test('T2b_cinema_studio_res1_5')
def _(): return app('cinema-studio', f'--set prompt={q(PROMPT)} --set aspect=9:16 --set resolution=1.5 --set seed=7', 'stills_c15')
@test('T2c_z_image_turbo')
def _(): return app('z-image', f'--set prompt={q(PROMPT)} --set width=768 --set height=1280 --set steps=8 --set seed=7', 'stills_z')
stop_serve()
STILL = next(iter(R['tests'].get('T2a_cinema_studio_res1', {}).get('saved', [])), None)
''')

md("## T3 – effects: Wan 2.1 I2V 14B + crash-zoom-in LoRA (fast)")
code(r'''
@test('T3_effects_crash_zoom')
def _():
    d = dl('video-wan-effects'); start_serve()
    try: r = app('effects', f'--file "image={STILL}" --set effect=crash-zoom-in --set subject={q("a glowing AI assistant")} --set aspect=portrait --set frames=49 --preset fast', 'effects')
    finally: stop_serve()
    r['download_seconds'] = d; return r
''')

md("## T4 – LTX-2.5 image-to-video with sound (full pack)")
code(r'''
@test('T4_ltx25_i2v_audio')
def _():
    d = dl('video-ltx25'); start_serve()
    try: r = app('video', f'--file "image={STILL}" --set prompt={q("the AI assistant raises its hand and the holograms swirl around it, soft electronic hum")} '
                 f'--set "aspect=9:16 (Portrait Widescreen)" --set duration=4 --set enhance=false', 'ltx')
    finally: stop_serve()
    r['download_seconds'] = d; return r
''')

md("## T5 – camera-moves clip, then FILM smoothing x2")
code(r'''
@test('T5a_camera_moves_fast')
def _():
    d = dl('video-wan-camera'); start_serve()
    try: r = app('camera-moves', f'--file "image={STILL}" --set prompt={q(PROMPT)} --set "camera=Zoom In" --set width=480 --set height=832 --set frames=49 --preset fast', 'cam')
    finally: stop_serve()
    r['download_seconds'] = d; return r
CLIP = next((x for x in R['tests'].get('T5a_camera_moves_fast', {}).get('saved', []) if x.endswith('.mp4')), None)
@test('T5b_smooth_film_x2')
def _():
    d = dl('upscale'); start_serve()
    try: r = app('smooth', f'--file "clip={CLIP}" --set factor=2', 'smooth')
    finally: stop_serve()
    r['download_seconds'] = d; return r
''')

md("## T6 – Real-ESRGAN general-x4v3 upscale on GPU 1 (spandrel, BSD-3 weights)")
code(r'''
UPSCALE = r"""
import sys, torch, numpy as np, subprocess, json, time
from spandrel import ModelLoader
src, dst, w = sys.argv[1], sys.argv[2], sys.argv[3]
m = ModelLoader().load_from_file(w).model.half().cuda().eval()
probe = json.loads(subprocess.run(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=width,height,r_frame_rate','-of','json',src],capture_output=True,text=True).stdout)['streams'][0]
W, H = probe['width'], probe['height']; fps = probe['r_frame_rate']
dec = subprocess.Popen(['ffmpeg','-v','error','-i',src,'-f','rawvideo','-pix_fmt','rgb24','-'], stdout=subprocess.PIPE)
enc = subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{W*4}x{H*4}','-r',fps,'-i','-',
                        '-vf','scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920','-c:v','libx264','-crf','16','-pix_fmt','yuv420p',dst], stdin=subprocess.PIPE)
n = 0; t = time.time()
with torch.inference_mode():
    while True:
        buf = dec.stdout.read(W*H*3)
        if len(buf) < W*H*3: break
        x = torch.from_numpy(np.frombuffer(buf, np.uint8).reshape(H, W, 3).copy()).cuda().permute(2,0,1)[None].half()/255
        y = (m(x).clamp(0,1)*255).round().byte()[0].permute(1,2,0).cpu().numpy()
        enc.stdin.write(y.tobytes()); n += 1
enc.stdin.close(); enc.wait()
print(json.dumps({'frames': n, 'seconds': round(time.time()-t, 1), 'in': f'{W}x{H}'}))
"""
@test('T6_realesrgan_x4v3_upscale')
def _():
    sh('pip install -q spandrel', check=False)
    w = WORK/'realesr-general-x4v3.pth'
    if not w.exists(): urllib.request.urlretrieve('https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesr-general-x4v3.pth', w)
    (WORK/'up.py').write_text(UPSCALE)
    p = sh(f'{sys.executable} {WORK}/up.py "{CLIP}" {OUT}/upscaled_1080x1920.mp4 {w}', env={**os.environ, 'CUDA_VISIBLE_DEVICES': '1'}, timeout=3600)
    return {'ok': (OUT/'upscaled_1080x1920.mp4').exists(), 'stats': p.stdout.strip().splitlines()[-1]}
''')

md("## T7 – sound: sfx (Stable Audio 3) and music (MiniMax Music 3, instrumental)")
code(r'''
@test('T7a_sfx')
def _():
    d = dl('audio'); start_serve()
    try: r = app('sfx', f'--set description={q("cinematic electronic ambience, deep synth pulse, soft digital whooshes")} --set category=SFX --set seconds=15 --set reprompt=false', 'sfx')
    finally: stop_serve()
    r['download_seconds'] = d; return r
@test('T7b_music')
def _():
    start_serve()
    try: return app('music', f'--set style={q("cinematic electronic, uplifting synth arpeggios, 100 bpm, instrumental")} --set seconds=20', 'music')
    finally: stop_serve()
''')

md("## Summary")
code(r'''
R['finished'] = time.strftime('%Y-%m-%d %H:%M:%S'); save()
for k, v in R['tests'].items():
    print(f"{k:28s} ok={v.get('ok')}  total={v.get('seconds')}s  gen={v.get('gen_seconds')}s  dl={v.get('download_seconds')}s  peak={v.get('peak_gpu_mib')}  {str(v.get('error',''))[:160]}")
sh(f'find {OUT} -type f -size +1k | head -50', check=False)
''')

nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
      "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}
Path(__file__).with_name("engine_test2.ipynb").write_text(json.dumps(nb, indent=1))
print("wrote engine_test2.ipynb", len(cells), "cells")
