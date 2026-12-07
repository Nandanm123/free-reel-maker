# Credits and licences

This repository combines two MIT-licensed projects. Their licence texts are kept unchanged in this folder.

| Folder | Project | Upstream | Commit vendored | Licence |
|---|---|---|---|---|
| `freefield/` | Freefield, by Sammir Femat (neuregex) | https://github.com/neuregex/freefield | b9540bc7e65c17efa1d3a0a68fc931fd544e5ccb | MIT, `Freefield-MIT.txt` |
| `oga-ui/` | Open Generative AI, by Anil Chandra Naidu Matcha and contributors | https://github.com/Anil-matcha/Open-Generative-AI | 47aa47e204e572408962325c1254bdb875b4122b | MIT, `Open-Generative-AI-MIT.txt` |

What was left out when vendoring (to stay under GitHub's size limits; nothing was modified):
- `freefield/web/` (the studio's web UI and its example media) and `freefield/docs/media/`.
- `oga-ui/docs/`, root `*.png` screenshots, and the three git submodules under `oga-ui/packages/`.

## Model weights

No model weights are stored in this repository. The Kaggle notebook downloads them each session, and each keeps its own
licence (listed per app in `freefield/apps/<app>/app.json`). The ones the reel engine uses:

- FLUX 3 Image Klein (int8): FLUX Kommunity licence (gated; accept it on Hugging Face). Check it before monetising.
- Wan 2.2 Fun Camera 14B, Wan 2.1 T2V 1.3B: Apache-2.0.
- Stable Audio 3 medium: Stable Audio Community licence. Check its commercial-use terms before monetising.
