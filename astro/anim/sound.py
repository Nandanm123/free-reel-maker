"""Sound for an animated reel: the same voice, drone and accent sounds as render_reel.py, made to a chosen length.

    python sound.py <reel dir> <out.wav> --total 61 [--follow 56.4]

The scene start times match reel.html (each scene starts 0.22 s before its first line). A soft bell is added when
the follow card comes in. Mix: voice on top, drone about 16 dB under it and pushed down while he speaks, the
accents a little above the drone; the whole at -14 LUFS, peaks under -1.5 dBTP.
"""
import json, os, subprocess, sys, tempfile
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from render_reel import make_bed, make_accents, _bell, _add  # noqa: E402

job, out = sys.argv[1], sys.argv[2]; args = sys.argv[3:]
opt = lambda k, d: type(d)(args[args.index(k) + 1]) if k in args else d
reel = json.load(open(os.path.join(job, "reel.json"))); timing = json.load(open(os.path.join(job, "timing.json")))
total = opt("--total", 61.0)
first = lambda line: next(s["start"] for s in timing["sentences"] if s["line"] == line)
starts = [0.0] + [max(0.0, first(sc["lines"][0]) - 0.22) for sc in reel["scenes"][1:]]
times = list(zip(starts, starts[1:] + [total]))
follow = opt("--follow", timing["sentences"][-1]["start"] + 1.2)

tmp = tempfile.mkdtemp(); sr = 48000
bed = os.path.join(tmp, "bed.wav"); make_bed(bed, total)
acc = os.path.join(tmp, "accents.wav"); make_accents(acc, total, reel, times)
import wave
with wave.open(acc) as w: x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float64) / 32767
_add(x, _bell(130.81 * 3, sr, 4.0), follow + 0.05, sr, 0.22)   # the follow card
with wave.open(acc, "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())

fc = (f"[0:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=0:{total},asetpts=PTS-STARTPTS,asplit=3[v][k1][k2];"
      f"[1:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{total},asetpts=PTS-STARTPTS,loudnorm=I=-32:TP=-9,"
      f"afade=t=in:d=0.3,afade=t=out:st={total - 1.2:.2f}:d=1.2[bg];"
      f"[2:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{total},asetpts=PTS-STARTPTS,volume=0.5[fx];"
      f"[bg][k1]sidechaincompress=threshold=0.03:ratio=3:attack=20:release=400[duck];"
      f"[fx][k2]sidechaincompress=threshold=0.05:ratio=2:attack=10:release=300[fxd];"
      f"[v][duck][fxd]amix=inputs=3:normalize=0:duration=first,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]")
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", os.path.join(job, "voice.m4a"), "-i", bed, "-i", acc,
                "-filter_complex", fc, "-map", "[a]", "-c:a", "pcm_s16le", "-t", f"{total:.3f}", out], check=True)
print("sound:", out, total, "s; follow bell at", round(follow, 2), "s")
