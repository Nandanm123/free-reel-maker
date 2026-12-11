#!/usr/bin/env python3
"""Build the folder that `kaggle kernels push` uploads: the engine notebook with today's job written into it,
plus kernel-metadata.json (fields as in the Kaggle CLI's kernels_metadata.md). No secrets go in here:
the notebook reads HF_TOKEN from Kaggle Secrets.

    make_kernel.py job.json build/kernel <owner>/<slug>

Kannada astrology items ("kind": "astro-kn") use kaggle/astro_reel.ipynb instead, with the reel's private Kaggle
dataset ("voice_dataset": owner/slug) attached, and the commit to take astro/ from (ENGINE_REF, else the branch).
Every other item is built exactly as before.
"""
import json, os, sys
from pathlib import Path

job_file, out_dir, kernel_id = sys.argv[1:4]
root = Path(__file__).resolve().parent.parent
job = json.loads(Path(job_file).read_text())
astro = job.get("kind") == "astro-kn"
if astro:
    if not job.get("voice_dataset"):
        sys.exit("astro item without voice_dataset")
    job["engine_ref"] = os.environ.get("ENGINE_REF") or job.get("engine_ref") or "main"
nb = json.loads((root / "kaggle" / ("astro_reel.ipynb" if astro else "reel_maker.ipynb")).read_text())
marker = "JOB = {}  # filled in by scripts/make_kernel.py"
for c in nb["cells"]:
    src = "".join(c["source"]) if isinstance(c["source"], list) else c["source"]
    if marker in src:
        # repr, not json.dumps: JSON false/true/null are not valid Python
        c["source"] = src.replace(marker, "JOB = " + repr(job))
        break
else:
    sys.exit("marker not found in the notebook")
out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
(out / "reel_maker.ipynb").write_text(json.dumps(nb, ensure_ascii=False))
slug = kernel_id.split("/")[1]
(out / "kernel-metadata.json").write_text(json.dumps({
    "id": kernel_id, "title": slug, "code_file": "reel_maker.ipynb", "language": "python",
    "kernel_type": "notebook", "is_private": True, "enable_gpu": True, "enable_tpu": False,
    "enable_internet": True, "dataset_sources": [job["voice_dataset"]] if astro else [], "competition_sources": [], "kernel_sources": [], "model_sources": [],
}, indent=1))
print("kernel folder ready:", out, kernel_id)
