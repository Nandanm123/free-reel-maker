// Renders an animated astro reel from reel.html with headless Chrome (puppeteer-core, Apache-2.0) and ffmpeg.
//
//   node render.mjs <reel dir> <out.mp4> [--audio file] [--total 60] [--workers 3]
//   node render.mjs <reel dir> --stills 0.5,3,8 [--safe]       (check frames as PNG next to the reel)
//
// The reel dir holds reel.json (scenes and words, approved script) and timing.json (word times of the voice).
// Output for Instagram: 1080x1920, 30 fps constant, H.264 High, yuv420p, BT.709 tagged, CRF 16 capped at 20 Mb/s,
// closed 2 s GOP, AAC 48 kHz stereo 128 kb/s, moov first (Meta's Reels spec: H.264, 23-60 fps, <= 25 Mb/s VBR).
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { spawn, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import puppeteer from 'puppeteer-core';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const opt = (k, d) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : d; };
const reelDir = path.resolve(args[0]);
const outPath = args[1] && !args[1].startsWith('--') ? path.resolve(args[1]) : null;
const FPS = 30, TOTAL = parseFloat(opt('--total', '60')), WORKERS = parseInt(opt('--workers', '3'));
const CHROME = process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';

const reel = JSON.parse(fs.readFileSync(path.join(reelDir, 'reel.json'), 'utf8'));
const timing = JSON.parse(fs.readFileSync(path.join(reelDir, 'timing.json'), 'utf8'));
const data = {
  timing, scenes: reel.scenes, total: TOTAL, safe: args.includes('--safe'), palette: opt('--palette', reel.palette || 'indigo'), lang: reel.lang || 'kn',
  follow: { handle: reel.follow?.handle || '@nandan_verse_555', text: reel.follow?.text || 'ಇನ್ನಷ್ಟು ತಿಳಿಯಲು ಫಾಲೋ ಮಾಡಿ',
            button: reel.follow?.button || 'Follow', at: reel.follow?.at ?? timing.sentences.at(-1).start + 1.2 },
};

async function openPage(browser) {
  const page = await browser.newPage();
  await page.setViewport({ width: 1080, height: 1920, deviceScaleFactor: 1 });
  page.on('console', m => { if (m.type() === 'error') console.error('page:', m.text()); });
  page.on('pageerror', e => console.error('page error:', e.message));
  await page.goto('file://' + path.join(HERE, 'reel.html'));
  const info = await page.evaluate(d => window.setup(d), data);
  return { page, info };
}
async function frame(page, t) {
  const b64 = await page.evaluate(t => { window.renderAt(t); return document.getElementById('c').toDataURL('image/png').slice(22); }, t);
  return Buffer.from(b64, 'base64');
}

const browser = await puppeteer.launch({ executablePath: CHROME, headless: true,
  args: ['--force-color-profile=srgb', '--disable-lcd-text', '--font-render-hinting=none', '--allow-file-access-from-files'] });
try {
  if (args.includes('--cover')) {   // cover.png for the profile grid
    const { page } = await openPage(browser);
    const b64 = await page.evaluate(l => { window.renderCover(l); return document.getElementById('c').toDataURL('image/png').slice(22); }, reel.cover_label || '');
    const f = path.join(reelDir, data.safe ? 'stills/cover-safe.png' : 'cover.png'); fs.mkdirSync(path.dirname(f), { recursive: true });
    fs.writeFileSync(f, Buffer.from(b64, 'base64')); console.log('wrote', f);
  } else if (args.includes('--audit')) {   // checks every frame: words in the safe box, no words on words, no empty or jumping frames
    const { page } = await openPage(browser), N = Math.round(TOTAL * FPS), issues = [], perFrame = [];
    const SAFE = { x0: 65, x1: 1015, y0: 269, y1: 1248 }, TOL = 4;
    for (let i = 0; i < N; i++) {
      const t = i / FPS, r = await page.evaluate(t => window.auditAt(t), t), bad = [];
      const vis = r.boxes.filter(b => b.a > 0.35);
      for (const b of vis) {
        if (b.x0 < SAFE.x0 - TOL || b.x1 > SAFE.x1 + TOL || b.y0 < SAFE.y0 - TOL || b.y1 > SAFE.y1 + TOL) bad.push(`outside safe box: ${b.w} [${b.x0},${b.y0},${b.x1},${b.y1}]`);
        if (b.x1 > 850 && b.y1 > 1152) bad.push(`under the right-side buttons: ${b.w}`);
      }
      const strong = r.boxes.filter(b => b.a > 0.6);
      for (let m = 0; m < strong.length; m++) for (let n = m + 1; n < strong.length; n++) {
        const A = strong[m], B = strong[n]; if (A.b === B.b) continue;
        const ix = Math.min(A.x1, B.x1) - Math.max(A.x0, B.x0), iy = Math.min(A.y1, B.y1) - Math.max(A.y0, B.y0);
        if (ix > 0 && iy > 0) { const ar = ix * iy, mn = Math.min((A.x1 - A.x0) * (A.y1 - A.y0), (B.x1 - B.x0) * (B.y1 - B.y0));
          if (ar > 0.12 * mn) bad.push(`words on words: ${A.w} / ${B.w}`); }
      }
      if (r.all[0] < 14) bad.push(`too dark (mean ${r.all[0]})`);
      if (r.bottom[1] < 5) bad.push(`flat bottom (sd ${r.bottom[1]})`);
      if (r.mid[1] < 6) bad.push(`flat middle (sd ${r.mid[1]})`);
      if (i > 0 && r.diff > 14) bad.push(`jump from the frame before (${r.diff})`);
      perFrame.push({ f: i, t: +t.toFixed(3), words: vis.length, all: r.all, top: r.top, mid: r.mid, bottom: r.bottom, diff: r.diff });
      if (bad.length) issues.push({ f: i, t: +t.toFixed(2), bad: [...new Set(bad)] });
      if ((i + 1) % 300 === 0) console.log(`checked ${i + 1}/${N}`);
    }
    const out = path.join(reelDir, 'work', 'frame-check.json'); fs.mkdirSync(path.dirname(out), { recursive: true });
    const maxDiff = perFrame.reduce((m, p) => p.diff > m.diff ? p : m, perFrame[1]);
    const summary = { frames: N, frames_with_issues: issues.length, biggest_change: { t: maxDiff.t, diff: maxDiff.diff },
      darkest: perFrame.reduce((m, p) => p.all[0] < m.all[0] ? p : m).all[0], frames_without_words: perFrame.filter(p => !p.words).length };
    fs.writeFileSync(out, JSON.stringify({ summary, issues, perFrame }, null, 1));
    console.log(JSON.stringify(summary)); const seen = {};
    for (const it of issues) for (const b of it.bad) { const k = b.replace(/\[.*\]|\(.*\)/g, '').trim(); (seen[k] ||= []).push(it.t); }
    for (const [k, ts] of Object.entries(seen)) console.log(`${ts.length} frames: ${k}  (at ${ts.slice(0, 6).join(', ')}${ts.length > 6 ? ' ...' : ''})`);
  } else if (opt('--stills')) {
    const { page, info } = await openPage(browser); console.log(JSON.stringify(info));
    const dir = path.join(reelDir, 'stills'); fs.mkdirSync(dir, { recursive: true });
    for (const s of opt('--stills').split(',')) {
      const t = parseFloat(s), f = path.join(dir, `t${t.toFixed(2)}${data.safe ? '-safe' : ''}${opt('--palette') ? '-' + opt('--palette') : ''}.png`);
      fs.writeFileSync(f, await frame(page, t)); console.log('wrote', f);
    }
  } else {
    const N = Math.round(TOTAL * FPS), tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'astro-anim-')), per = Math.ceil(N / WORKERS);
    const t0 = Date.now(); let done = 0;
    const jobs = [...Array(WORKERS).keys()].map(async w => {
      const a = w * per, z = Math.min(N, a + per); if (a >= z) return null;
      const { page } = await openPage(browser), seg = path.join(tmp, `seg${w}.mkv`);
      const ff = spawn('ffmpeg', ['-v', 'error', '-y', '-f', 'image2pipe', '-c:v', 'png', '-framerate', String(FPS), '-i', '-',
        '-c:v', 'libx264rgb', '-preset', 'ultrafast', '-qp', '0', seg], { stdio: ['pipe', 'inherit', 'inherit'] });
      for (let i = a; i < z; i++) {
        const buf = await frame(page, i / FPS);
        if (!ff.stdin.write(buf)) await new Promise(r => ff.stdin.once('drain', r));
        if (++done % 150 === 0) console.log(`frames ${done}/${N}  ${((Date.now() - t0) / 1000).toFixed(0)} s`);
      }
      ff.stdin.end(); await new Promise(r => ff.on('close', r)); await page.close(); return seg;
    });
    const segs = (await Promise.all(jobs)).filter(Boolean);
    console.log(`all ${N} frames in ${((Date.now() - t0) / 1000).toFixed(0)} s`);
    fs.writeFileSync(path.join(tmp, 'list.txt'), segs.map(s => `file '${s}'`).join('\n'));
    const audio = opt('--audio');
    const enc = ['-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', path.join(tmp, 'list.txt')];
    if (audio) enc.push('-i', audio);
    enc.push('-vf', 'scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv',
      '-c:v', 'libx264', '-profile:v', 'high', '-preset', 'slow', '-crf', opt('--crf', '16'), '-maxrate', '20M', '-bufsize', '40M',
      '-g', '60', '-keyint_min', '60', '-sc_threshold', '0', '-r', String(FPS), '-fps_mode', 'cfr',
      '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv');
    if (audio) enc.push('-map', '0:v', '-map', '1:a', '-c:a', 'aac', '-b:a', '128k', '-ar', '48000', '-ac', '2',
      '-af', `apad=whole_dur=${TOTAL},afade=t=out:st=${(TOTAL - 1.2).toFixed(2)}:d=1.2`);
    enc.push('-t', String(TOTAL), '-movflags', '+faststart', outPath);
    const r = spawnSync('ffmpeg', enc, { stdio: 'inherit' });
    if (r.status) throw new Error('final encode failed');
    fs.rmSync(tmp, { recursive: true, force: true });
    console.log('wrote', outPath);
  }
} finally { await browser.close(); }
