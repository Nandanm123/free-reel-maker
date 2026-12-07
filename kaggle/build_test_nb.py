"""Builds kaggle/engine_test.ipynb: the step-2 test of the Free Reel Maker build plan.

Measures, on Kaggle's free GPU: disk/RAM/GPU, then
  A) Freefield cinema-studio (one 9:16 still)
  B) Freefield camera-moves (one 3 s clip from that still)
  C) Wan 2.1 T2V 1.3B via diffusers (one short 480p clip)
Each test records wall time, peak GPU memory (nvidia-smi polling) and pass/fail into results.json.
"""
import json
from pathlib import Path

cells = []
def md(s): cells.append({"cell_type": "markdown", "metadata": {}, "source": s})
def code(s): cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": s})

md("# Free Reel Maker – engine test\nStep 2 of the build plan. Writes `/kaggle/working/results/results.json` plus the image and clips.\n"
   "Needs: GPU T4 x2, Internet on, Kaggle Secret `HF_TOKEN` (Hugging Face read token, FLUX 3 Klein licence accepted).")

code(r'''
import os, sys, json, time, shutil, subprocess, threading, re, urllib.request
from pathlib import Path
OUT = Path('/kaggle/working/results'); OUT.mkdir(parents=True, exist_ok=True)
R = {'started': time.strftime('%Y-%m-%d %H:%M:%S'), 'tests': {}}
def save():
    (OUT/'results.json').write_text(json.dumps(R, indent=2))
def sh(cmd, check=True, cwd=None, env=None):
    print('$', cmd, flush=True)
    p = subprocess.run(cmd, shell=True, cwd=cwd, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    print(p.stdout[-6000:], flush=True)
    if check and p.returncode: raise RuntimeError(f'failed ({p.returncode}): {cmd}')
    return p
class GpuPeak:
    """Polls nvidia-smi once a second; .peak = max MiB used per GPU."""
    def __init__(self): self.peak = {}; self._stop = False
    def _run(self):
        while not self._stop:
            try:
                o = subprocess.run('nvidia-smi --query-gpu=index,memory.used --format=csv,noheader,nounits',
                                   shell=True, text=True, capture_output=True).stdout
                for line in o.strip().splitlines():
                    i, m = [x.strip() for x in line.split(',')]
                    self.peak[i] = max(self.peak.get(i, 0), int(m))
            except Exception: pass
            time.sleep(1)
    def __enter__(self): self.t = threading.Thread(target=self._run, daemon=True); self.t.start(); return self
    def __exit__(self, *a): self._stop = True; self.t.join(timeout=3)
def disks():
    d = {}
    for p in ['/', '/tmp', '/kaggle/working', '/kaggle/tmp', '/kaggle/temp']:
        if os.path.exists(p):
            u = shutil.disk_usage(p); d[p] = {'free_gb': round(u.free/1e9, 1), 'total_gb': round(u.total/1e9, 1)}
    return d
''')

md("## 0. Environment")
code(r'''
sh('nvidia-smi', check=False)
sh('df -h', check=False)
sh('free -g', check=False)
import torch
R['env'] = {
  'gpus': [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())],
  'compute_capability': [list(torch.cuda.get_device_capability(i)) for i in range(torch.cuda.device_count())],
  'torch': torch.__version__, 'torch_cuda': torch.version.cuda, 'python': sys.version.split()[0],
  'driver': subprocess.run('nvidia-smi --query-gpu=driver_version --format=csv,noheader', shell=True, text=True, capture_output=True).stdout.strip(),
  'ram_gb': round(os.sysconf('SC_PAGE_SIZE')*os.sysconf('SC_PHYS_PAGES')/1e9, 1),
  'cpus': os.cpu_count(), 'disks': disks(),
}
print(json.dumps(R['env'], indent=2)); save()
# Work dir on the disk with the most free space (models are big and are not kept).
cands = [p for p in ['/kaggle/tmp', '/kaggle/temp', '/tmp', '/root'] if os.path.exists(p)]
WORK = Path(max(cands, key=lambda p: shutil.disk_usage(p).free)) / 'ff'
WORK.mkdir(parents=True, exist_ok=True); R['env']['work_dir'] = str(WORK); save(); print('WORK =', WORK)
''')

md("## 1. Hugging Face token from Kaggle Secrets")
code(r'''
try:
    from kaggle_secrets import UserSecretsClient
    os.environ['HF_TOKEN'] = UserSecretsClient().get_secret('HF_TOKEN')
    R['env']['hf_token'] = 'found'
except Exception as e:
    R['env']['hf_token'] = f'missing: {type(e).__name__}'
print('HF token:', R['env']['hf_token']); save()
''')

md("## 2. Freefield backend (tools/local_backend.py setup) and Node 22")
code(r'''
t0 = time.time()
FF = WORK / 'freefield'; COMFY = WORK / 'comfy'
if not FF.exists(): sh(f'git clone --depth 1 https://github.com/neuregex/freefield.git {FF}')
R['env']['freefield_commit'] = sh(f'git -C {FF} rev-parse HEAD').stdout.strip()
# Node >= 22.6 (package.json engines). Official tarball from nodejs.org, latest v22.
idx = json.load(urllib.request.urlopen('https://nodejs.org/dist/index.json'))
v22 = next(r['version'] for r in idx if r['version'].startswith('v22.'))
NODE = WORK / f'node-{v22}-linux-x64'
if not NODE.exists():
    sh(f'curl -fsSL https://nodejs.org/dist/{v22}/node-{v22}-linux-x64.tar.xz | tar -xJ -C {WORK}')
os.environ['PATH'] = f'{NODE}/bin:' + os.environ['PATH']
sh('node --version && npm --version')
sh('npm ci --no-audit --no-fund', cwd=FF)
sh(f'{sys.executable} tools/local_backend.py setup {COMFY}', cwd=FF)
sh(f'{sys.executable} tools/setup_token.py --env-only', cwd=FF)
env_txt = (FF/'.env').read_text()
env_txt = re.sub(r'^COMFY_BASE_URL=.*$', 'COMFY_BASE_URL=http://127.0.0.1:8000', env_txt, flags=re.M)
(FF/'.env').write_text(env_txt)
R['tests']['setup'] = {'ok': True, 'seconds': round(time.time()-t0)}; save()
''')

code(r'''
SERVE = None
def start_serve(extra=''):
    global SERVE
    log = open(OUT/'serve.log', 'a')
    SERVE = subprocess.Popen(f'{sys.executable} tools/local_backend.py serve {COMFY} {extra}', shell=True, cwd=FF,
                             stdout=log, stderr=subprocess.STDOUT, env={**os.environ, 'CUDA_VISIBLE_DEVICES': '0'})
    for _ in range(600):
        try:
            urllib.request.urlopen('http://127.0.0.1:8188/system_stats', timeout=2); break
        except Exception: time.sleep(2)
    time.sleep(10)  # proxy + gateway after ComfyUI
    print('serve running:', SERVE.poll() is None)
def stop_serve():
    global SERVE
    if SERVE and SERVE.poll() is None:
        SERVE.terminate()
        try: SERVE.wait(60)
        except Exception: SERVE.kill()
    SERVE = None; time.sleep(5)
def run_app(name, args, timeout=3*3600):
    t0 = time.time()
    with GpuPeak() as g:
        p = subprocess.run(f'npm run app -- {name} {args} --out {OUT}', shell=True, cwd=FF, text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    print(p.stdout[-4000:])
    return {'ok': p.returncode == 0, 'seconds': round(time.time()-t0), 'peak_gpu_mib': g.peak,
            'log_tail': p.stdout[-1500:], 'saved': re.findall(r'saved (\S+)', p.stdout)}
''')

md("## 3. Test A – cinema-studio (FLUX 3 Klein int8), 9:16")
code(r'''
try:
    t0 = time.time()
    sh(f'{sys.executable} tools/local_backend.py download {COMFY} image-flux3', cwd=FF)
    dl = round(time.time()-t0)
    start_serve()
    res = run_app('cinema-studio', '--set "prompt=A glowing neural network brain floating above a futuristic city at dawn" --set aspect=9:16 --set resolution=1')
    res['download_seconds'] = dl
except Exception as e:
    res = {'ok': False, 'error': repr(e)[:1500]}
R['tests']['cinema_studio'] = res; R['env']['disks_after_A'] = disks(); save(); print(json.dumps(res, indent=2))
''')

md("## 4. Test B – camera-moves (Wan 2.2 Fun Camera 14B fp8, RAM offload on 16 GB)\n"
   "The lite (w4a8) copy needs compute capability 8+, so the T4 uses the full fp8 files. FLUX files are removed first to make disk room.")
code(r'''
try:
    stop_serve()
    shutil.rmtree(COMFY/'models'/'diffusion_models', ignore_errors=True)
    shutil.rmtree(COMFY/'models'/'text_encoders', ignore_errors=True)
    img = next((s for s in R['tests'].get('cinema_studio', {}).get('saved', []) if s.lower().endswith(('.png', '.jpg', '.webp'))), None)
    if not img:  # fall back to any test image so B still measures something
        img = str(OUT/'fallback.png'); urllib.request.urlretrieve('https://raw.githubusercontent.com/comfyanonymous/ComfyUI/master/input/example.png', img)
    t0 = time.time()
    sh(f'{sys.executable} tools/local_backend.py download {COMFY} video-wan-camera', cwd=FF)
    dl = round(time.time()-t0)
    start_serve()
    res = run_app('camera-moves', f'--file "image={img}" --set "prompt=slow cinematic push in, light flickers across the city" '
                  f'--set "camera=Zoom In" --set width=480 --set height=832 --set frames=49 --preset fast')
    res['download_seconds'] = dl
except Exception as e:
    res = {'ok': False, 'error': repr(e)[:1500]}
R['tests']['camera_moves'] = res; R['env']['disks_after_B'] = disks(); save(); print(json.dumps(res, indent=2))
stop_serve()
shutil.rmtree(COMFY/'models'/'diffusion_models', ignore_errors=True)
''')

md("## 5. Test C – Wan 2.1 T2V 1.3B (diffusers, Apache-2.0), 480p\n"
   "Model card example uses bf16; the T4 has no native bf16, so the transformer runs fp16 here, VAE fp32 as on the card.")
code(r'''
WAN_SCRIPT = r"""
import torch, time, json, sys
from diffusers import AutoencoderKLWan, WanPipeline
from diffusers.utils import export_to_video
mid = 'Wan-AI/Wan2.1-T2V-1.3B-Diffusers'
vae = AutoencoderKLWan.from_pretrained(mid, subfolder='vae', torch_dtype=torch.float32)
pipe = WanPipeline.from_pretrained(mid, vae=vae, torch_dtype=torch.float16)
pipe.enable_model_cpu_offload()
t0 = time.time()
frames = pipe(prompt='A golden chariot on a misty battlefield at sunrise, cinematic, slow camera push',
              negative_prompt='blurry, low quality, distorted, text, watermark',
              height=832, width=480, num_frames=49, guidance_scale=5.0, num_inference_steps=int(sys.argv[2])).frames[0]
export_to_video(frames, sys.argv[1], fps=16)
print(json.dumps({'gen_seconds': round(time.time()-t0), 'torch_peak_mib': round(torch.cuda.max_memory_allocated()/2**20)}))
"""
(WORK/'wan_test.py').write_text(WAN_SCRIPT)
try:
    sh('pip install -q -U "diffusers>=0.33" transformers accelerate ftfy imageio imageio-ffmpeg', check=False)
    t0 = time.time()
    with GpuPeak() as g:
        p = subprocess.run(f'{sys.executable} {WORK}/wan_test.py {OUT}/wan21_test.mp4 30', shell=True, text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env={**os.environ, 'CUDA_VISIBLE_DEVICES': '1'})
    print(p.stdout[-4000:])
    m = re.findall(r'\{"gen_seconds".*\}', p.stdout)
    res = {'ok': p.returncode == 0 and (OUT/'wan21_test.mp4').exists(), 'seconds': round(time.time()-t0),
           'peak_gpu_mib': g.peak, **(json.loads(m[-1]) if m else {}), 'log_tail': p.stdout[-1500:]}
except Exception as e:
    res = {'ok': False, 'error': repr(e)[:1500]}
R['tests']['wan21_1_3b'] = res; save(); print(json.dumps(res, indent=2))
''')

md("## 6. Test D – LTX-2.5 22B distilled text-to-video with sound (Freefield `video-t2v`), 9:16\n"
   "Only the six files video-t2v uses are fetched (not the 66 GB pack). Largest phase 21.5 GB, so on 16 GB it runs with RAM offload.")
code(r'''
def download_app(app_id):
    """Fetch only the model files one app needs, into the same places local_backend.py download puts them."""
    from huggingface_hub import hf_hub_download
    app = json.load(open(FF/'apps'/app_id/'app.json'))
    pack = json.load(open(FF/'packs'/f"{app['pack']}.json"))
    want = {m['file'] for m in app['models'] if not m.get('optional')}
    for m in pack['models']:
        if m['file'] not in want: continue
        dest = COMFY/'models'/m['dir']/m['name']
        if dest.exists(): continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        p = hf_hub_download(repo_id=m['repo'], filename=m['file'], local_dir=WORK/'incoming', token=os.environ.get('HF_TOKEN') or False)
        shutil.move(p, dest); print('  ↓', m['name'], m['gb'], 'GB', flush=True)
    shutil.rmtree(WORK/'incoming', ignore_errors=True)
try:
    stop_serve()
    for d in ['diffusion_models', 'text_encoders', 'loras', 'checkpoints']:
        shutil.rmtree(COMFY/'models'/d, ignore_errors=True)
    t0 = time.time(); download_app('video-t2v'); dl = round(time.time()-t0)
    start_serve()
    res = run_app('video-t2v', '--set "prompt=Golden light sweeps across an ancient battlefield at dawn, a chariot rolls forward, dust in the air, low drums" '
                  '--set "aspect=9:16 (Portrait Widescreen)" --set duration=4 --set enhance=false')
    res['download_seconds'] = dl
except Exception as e:
    res = {'ok': False, 'error': repr(e)[:1500]}
R['tests']['ltx25_t2v'] = res; R['env']['disks_after_D'] = disks(); save(); print(json.dumps(res, indent=2))
stop_serve()
''')

md("## 7. Summary")
code(r'''
R['finished'] = time.strftime('%Y-%m-%d %H:%M:%S'); save()
for k, v in R['tests'].items():
    print(f"{k:15s} ok={v.get('ok')}  time={v.get('seconds')}s  download={v.get('download_seconds')}s  peak={v.get('peak_gpu_mib')}  {v.get('error','')[:200]}")
sh(f'ls -la {OUT}', check=False)
''')

nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
      "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}
Path(__file__).with_name("engine_test.ipynb").write_text(json.dumps(nb, indent=1))
print("wrote engine_test.ipynb", len(cells), "cells")
