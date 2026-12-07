STYLE = {
    'AI': 'futuristic, sleek technology, neon cyan and violet light, high contrast',
    'Astrology': 'cosmic and mystical, deep indigo night sky, glowing golden constellations, nebula light',
    'Bhagavad Gita': 'ancient India, sacred and serene, warm golden sunrise light, painterly epic atmosphere',
}.get(JOB['theme'], 'cinematic, dramatic light')
MOVES = ['Zoom In', 'Pan Left', 'Zoom Out', 'Pan Right', 'Pan Up', 'Pan Down', 'Static']
t = time.time(); REF = {}
progress(10, 'plan', 'Studying your reference video' if JOB.get('ref_video') else 'Reading your prompt and planning shots')

def probe_dur(f):
    return float(sh(f'ffprobe -v error -show_entries format=duration -of csv=p=0 "{f}"').stdout.strip().splitlines()[-1])

if JOB.get('ref_video'):
    try:
        ref = ART / 'ref.mp4'
        req = urllib.request.Request(JOB['ref_video'], headers={'User-Agent': 'Mozilla/5.0'})
        ref.write_bytes(urllib.request.urlopen(req, timeout=120).read())
        dur = probe_dur(ref)
        out = sh(f'ffmpeg -hide_banner -i "{ref}" -filter:v "select=gt(scene\\,0.3),showinfo" -an -f null - 2>&1', check=False).stdout
        cuts = [float(x) for x in re.findall(r'pts_time:([0-9.]+)', out)]
        bounds = [0.0] + [c for c in cuts if 0.8 < c < dur - 0.8] + [dur]
        lens = [round(min(5.0, max(2.0, b - a)), 2) for a, b in zip(bounds, bounds[1:]) if b - a > 0.5][:5] or [3.2] * 4
        for i in range(6):
            sh(f'ffmpeg -y -loglevel error -ss {dur * (i + 0.5) / 6:.2f} -i "{ref}" -frames:v 1 -vf scale=448:-2 "{ART}/ref_f{i}.jpg"', check=False)
        REF = {'path': str(ref), 'seconds': round(dur, 1), 'cuts': cuts[:20], 'shot_seconds': lens,
               'frames': sorted(str(p) for p in ART.glob('ref_f*.jpg'))}
        if JOB.get('use_ref_audio'):
            if sh(f'ffmpeg -y -loglevel error -i "{ref}" -vn -c:a aac -b:a 192k "{ART}/ref_audio.m4a"', check=False).returncode == 0:
                REF['audio'] = str(ART / 'ref_audio.m4a')
        log('reference video:', {k: v for k, v in REF.items() if k != 'frames'})
    except Exception as e:
        log('reference video could not be used:', e); REF = {}

n_shots = len(REF.get('shot_seconds', [])) or (len(JOB['scenes']) if len(JOB['scenes']) > 1 else 4)
(WORK / 'analyze.py').write_text(ANALYZE)
(ART / 'analyze_in.json').write_text(json.dumps({'prompt': JOB.get('prompt') or '\n'.join(JOB['scenes']), 'theme': JOB['theme'],
                                                 'n': n_shots, 'moves': MOVES, 'frames': REF.get('frames', [])}))
PLAN = {}
try:
    sh('pip install -q -U bitsandbytes qwen-vl-utils', check=False)
    p = subprocess.run(f'{sys.executable} {WORK}/analyze.py {ART}/analyze_in.json {ART}/plan.json', shell=True, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=1800, env={**os.environ, 'CUDA_VISIBLE_DEVICES': '1'})
    log(p.stdout[-2500:])
    if 'PLAN_OK' in p.stdout:
        PLAN = json.loads((ART / 'plan.json').read_text())
except Exception as e:
    log('analysis failed, using the template shot list:', e)

shots = [x for x in PLAN.get('shots', []) if isinstance(x, dict) and str(x.get('prompt', '')).strip()][:5]
if shots:
    look = PLAN.get('style_notes') or STYLE
    SHOTS = [{'n': i + 1, 'prompt': f"{x['prompt'].strip()}. {look}"[:900],
              'move': x.get('move') if x.get('move') in MOVES else MOVES[i % 5]} for i, x in enumerate(shots)]
else:
    EXPAND = ['wide establishing shot of {p}', 'close-up detail of {p}', 'dramatic low-angle shot of {p}', 'cinematic hero shot of {p}, epic finale']
    scenes = JOB['scenes'][:5] if len(JOB['scenes']) > 1 else [EXPAND[i % 4].format(p=JOB['scenes'][0]) for i in range(n_shots)]
    SHOTS = [{'n': i + 1, 'prompt': f'{s}. {STYLE}', 'move': MOVES[i % 5]} for i, s in enumerate(scenes)]
lens = REF.get('shot_seconds') or []
for i, s in enumerate(SHOTS):
    s['seconds'] = lens[i] if i < len(lens) else 3.2
SOUND_FROM_PLAN = str(PLAN.get('sound', ''))[:200]
REPORT['analysis'] = {'used_llm': bool(shots), 'style_notes': PLAN.get('style_notes', ''),
                      'reference': {k: v for k, v in REF.items() if k != 'frames'}, 'seconds': round(time.time() - t)}
for s in SHOTS: log(s)
save_report()
progress(14, 'plan', f'Shot list ready: {len(SHOTS)} shots')
