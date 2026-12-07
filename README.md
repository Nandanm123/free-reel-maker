# Free Reel Maker

By **Kiran Kumar S** ([@kiran-kumars953](https://github.com/kiran-kumars953)) and **Nandan Mallikarjuna** ([@Nandanm123](https://github.com/Nandanm123)).

One reel a day, Monday to Friday, at ₹0: paste prompts on a web page, Kaggle's free GPU makes a 9:16 reel, and the
reel's download link arrives by email for you to approve and post on Instagram yourself.

Built on two MIT-licensed projects: [Freefield](https://github.com/neuregex/freefield) (open-weights ComfyUI apps) and
[Open Generative AI](https://github.com/Anil-matcha/Open-Generative-AI) (studio UI). See [`LICENSES/CREDITS.md`](LICENSES/CREDITS.md).

## How it fits together

| Piece | Where | File |
|---|---|---|
| Prompt queue page | GitHub Pages | `web/index.html` |
| Queue | this repo | `queue/prompts.json` |
| Queue intake (issue → queue) | GitHub Actions | `.github/workflows/queue-from-issue.yml` |
| Daily run: Kaggle push, wait, download, release, email | GitHub Actions, 03:30 IST Mon–Fri | `.github/workflows/daily-reel.yml` |
| Engine | Kaggle notebook, GPU T4 ×2 | `kaggle/reel_maker.ipynb` |
| Engine test (step 2 of the plan) | Kaggle notebook | `kaggle/engine_test.ipynb` |
| Upstream code | vendored at pinned commits | `freefield/`, `oga-ui/` (workflow `vendor-upstream.yml`) |

Model weights are never stored here; Kaggle downloads them each run.

## Secrets (Settings → Secrets and variables → Actions)

| Name | What |
|---|---|
| `KAGGLE_USERNAME` | Kaggle username |
| `KAGGLE_API_TOKEN` | Kaggle API token (Kaggle → Settings → API Tokens) |
| `GMAIL_USER` | Gmail address that sends the mail |
| `GMAIL_APP_PASSWORD` | Gmail app password (needs 2-Step Verification) |
| `MAIL_TO` | Where reels are sent |

Kaggle side: the engine notebook reads `HF_TOKEN` (Hugging Face read token) from Kaggle Secrets.

## Limits

Kaggle gives about 30 GPU hours a week and 12 h per session; clips are short and low-resolution next to paid
services; some model licences limit commercial use (see `LICENSES/CREDITS.md`). No public tunnels to the GPU.
