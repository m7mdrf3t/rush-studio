# Open models for RUSH Studio (checked 20-21 Dec 2026)

Sources were read on the dates shown; re-check a model card before using a model commercially.

## Video

| Model | Size | Licence (commercial) | GPU need | Output | Audio | Role in the studio |
|---|---|---|---|---|---|---|
| **Wan 2.2 I2V / T2V A14B** (Alibaba, Jul 2025) | 27B MoE, 14B active | Apache 2.0 (yes) | 80 GB card for the reference script; fits one A100 80GB with CPU offload | 480p / 720p, 16 fps, ~5 s | No | Main quality model. Drafts at 480p with the 4-step lightx2v distill LoRAs (Apache 2.0), finals at 720p / 40 steps |
| **Wan 2.2 TI2V-5B** | 5B | Apache 2.0 (yes) | 24 GB (8 GB with offload) | 1280x704, 24 fps | No | Fast and cheap, good for b-roll and tests |
| **LTX-2.5** (Lightricks, Aug 2026) | 22B | LTX-2.x Community Licence: free under $10M yearly revenue, paid above | 32 GB+ | Up to 1080p native, 4K with upscaler, up to 50 fps | **Yes, synced** | Only strong open model with sound. Marked experimental: its Diffusers support needs diffusers from GitHub main |
| Wan-Animate-2 (Aug 2026) | - | Apache 2.0 | - | - | - | Not wired in yet: animates a character image from a driving video. Good phase-2 add for "character does this exact move" |
| HunyuanVideo 1.5 (Tencent) | 8.3B | Custom; not valid in EU/UK/South Korea | 14 GB+ | 720p, 1080p with SR | No | Left out: the GPUs run in Sweden (EU) |
| MiniMax H3 | 33B | Custom; excludes US/EU/UK/South Korea | - | 768p, 4-15 s | Yes | Left out for the same reason |
| Kandinsky 6.0 Pro / Lite | 29B / 3B | MIT | 96 GB / ~12 GB | - | Yes | Watch list |
| MAGI-2-preview | 114B MoE | Apache 2.0 | 8x Hopper | 1080p, 10 s | Yes | Too big for a scale-to-zero setup |

**Not open:** Wan 2.5, 2.6, 2.7 and 3.0 have no public weights (checked 27 Oct 2026); they're hosted APIs only. Wan 2.2 is the newest downloadable Wan.

## Images

| Model | Size | Licence | GPU | Notes |
|---|---|---|---|---|
| **Z-Image Turbo** (Nov 2025) | 6B | Apache 2.0 | 16 GB | 8 steps, very fast. Default for posters and first frames. Easy to LoRA-train |
| **Qwen-Image 2512** | ~20B | Apache 2.0 | ~48 GB bf16 | Strongest open model for text inside images (English/Chinese tested by its authors; **Arabic text rendering is unverified** - put Arabic headlines on in design, not in the prompt) |
| **Qwen-Image-Edit 2511** | ~20B | Apache 2.0 | ~48 GB | Edit by instruction: change background, outfit, add product |
| HiDream-O1-Image (May 2026) | 8B | MIT | ~10 GB FP8 | Good alternative with built-in editing |
| FLUX.2 [klein] 4B | 4B | Apache 2.0 | 12 GB | Fine. The 9B and [dev] weights are non-commercial |
| Qwen-Image 2.1 (Sep 2026) | - | Research only | - | Not usable commercially without a separate licence |

## Honest quality comparison with Higgsfield

Higgsfield (Dec 2026) serves hosted models such as Kling 4.0, Seedance 2.5, Veo 3.1 and Wan 3.0, with native audio and up to 30 s clips. None of those weights are public.

- **Where the open stack is behind:** motion realism in complex action, physics, hands, prompt following on long prompts, native clip length (5 s for Wan 2.2 vs 10-30 s hosted), and audio (only LTX-2.5 has it).
- **Where it can match or win:** brand consistency (LoRA on the RUSH look and recurring characters), image-to-video from a strong first frame, b-roll, product/phone shots, posters, unlimited drafts with no credits, privacy, and full control of seeds and settings.
- **Practical split:** run volume work (quiz/company posts, b-roll, character clips from a good first frame) on the studio; keep Higgsfield for the few hero shots a month that need the top hosted models.

## Sources
- https://vdf.ai/blog/best-local-video-generation-models/ (4 Nov 2026)
- https://www.turingpost.com/p/6-opensource-video-generation-models
- https://www.nemovideo.com/blog/ai-video-models/wan-3-0-open-source (27 Oct 2026)
- https://huggingface.co/Lightricks/LTX-2.5
- https://huggingface.co/lightx2v/Wan2.2-Distill-Loras
- https://thetoolshelf.com/posts/best-open-weight-image-models (2 Nov 2026)
- https://help.bfl.ai/articles/7108141705-can-i-run-or-fine-tune-flux-2-klein-locally
- https://higgsfield.ai/blog/best-ai-video-generators-2026 (2 Dec 2026)
