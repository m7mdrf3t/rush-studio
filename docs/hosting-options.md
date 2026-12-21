# Cheaper places to run RUSH Studio (prices read 20-21 Dec 2026)

Same usage as docs/azure-cost.md: 30 final videos (5 s, 720p), 90 drafts (480p), 240 images a month,
scale to zero. GPU-hour options assume ~27 GPU hours a month (21.5 h of rendering + ~6 h of cold starts);
that rendering time is an estimate, measure it in the first week.

| Option | How it bills | Price read | Est. / month | Code change |
|---|---|---|---|---|
| **fal.ai per output** (same open models, hosted) | per second of video / per image | Wan 2.2 A14B i2v with LoRAs $0.10/video-second; Wan 2.2 i2v $0.04/s at 480p, $0.08/s at 720p; Wan 2.2 turbo $0.05 (480p) / $0.10 (720p) per video; Z-Image Turbo $0.005/image; LTX-2.5 fast $0.09/s at 720p with audio | **~$25-40** (finals ~$15, drafts ~$5-18, images ~$1-5) + ~$5 for the API on Container Apps and Blob | Add a `fal` inference backend: worker runs on CPU and calls fal with SAS links for the input image and LoRA files. No GPU apps, no models share, no model-sync |
| **Modal** (serverless GPU, your own code) | per second, scale to zero; CPU and RAM billed on top | A100 80GB $0.000747/s (~$2.69/h); $30/month free credit; volumes 1 TiB free | **~$65-80** | Wrap the existing worker in a Modal function (`@app.function(gpu="A100-80GB")`), weights on a Modal Volume; API calls `.spawn()` instead of Azure Queue |
| **RunPod Serverless** (flex workers) | per second; cold start billed from worker start; idle timeout default 5 s | A100 80GB $2.99/h; 48GB cards $1.22-1.89/h; network volume $0.07/GB-month | **~$100-110** | Package the worker as a RunPod handler (`runpod.serverless.start`), weights on a network volume; API calls the endpoint's `/run` |
| Azure, trimmed (current code) | per second on serverless A100 | VM-equivalent $3.67/h East US; serverless rate not published | ~$150-170 with Standard Files, Basic ACR, 5 min cooldown | Parameters only |
| Azure, as designed | | | ~$230-250 | none |
| Vast.ai | per second, marketplace hosts | A100 80GB PCIe ~$0.84-0.87/h | lowest raw GPU price | Marketplace hosts vary in reliability and security; fine for training runs, weaker for a production service |
| Replicate (private deployment) | per second, **including idle and setup time** | A100 80GB $5.04/h | higher than all above | Not recommended for scale-to-zero |
| Lambda | on-demand instances only | - | - | No serverless; good only for training |

## Recommendation
Keep the RUSH Studio UI, API, history and Blob storage, and switch the GPU worker to **fal** for now:
same open models (Wan 2.2, Z-Image, LTX-2.5), LoRA support on the Wan 2.2 endpoint, about 85% cheaper
than the Azure GPU plan at RUSH volume, and nothing to keep warm. fal even beats self-hosting per job
(a 5 s 720p final is ~$0.50 on fal vs ~$1.35 of A100 time at our 30-minute estimate).

Trade-offs: prompts and images go to fal (a third party), you depend on which endpoints fal offers,
and custom pipeline changes are limited to their parameters. Move to Modal when you need full control
(custom pipelines, experimental models) or volume grows a lot.

## Sources
- https://fal.ai/pricing
- https://fal.ai/models/fal-ai/wan/v2.2-a14b/image-to-video/llms.txt
- https://fal.ai/models/fal-ai/wan/v2.2-a14b/image-to-video/lora/llms.txt
- https://fal.ai/models/fal-ai/wan/v2.2-a14b/image-to-video/turbo
- https://fal.ai/models/lightricks/ltx-2.5/image-to-video/fast
- https://modal.com/pricing
- https://www.runpod.io/pricing
- https://docs.runpod.io/serverless/pricing
- https://replicate.com/pricing
- https://computeprices.com/providers/vast/gpus/a100-pcie-80gb

## Versus subscriptions (read 20-21 Dec 2026)

| Option | Price | What RUSH volume gets | Notes |
|---|---|---|---|
| **Higgsfield Plus** | $59/month monthly, $30/month billed yearly; 1,200 credits | Kling 3.0 is ~8.75 credits per 5 s 720p clip with sound, so ~130 clips; Nano Banana, Seedream and Flux.2 Pro images unlimited for 365 days | Top hosted models; credits run out fast on Seedance 2.5 (~70 credits / 10 s) or Veo 3.1 (~80 credits / 8 s). Unlimited models only on higgsfield.ai, not through the API |
| Higgsfield Starter | $19/month, 270 credits | ~30 Kling 3.0 clips | Unlimited Seedream 5.0 Lite + Flux.2 Pro (1K) |
| Google AI Pro | ~$20/month, 1,000 Flow credits | Veo 3.1 Lite 720p is 10 credits per clip, so ~100 clips | Fast/Quality Veo costs more credits per clip (not listed on the help page) |
| OpenAI (ChatGPT plans / Sora 2) | Sora 2 API $0.10/s at 720p, Pro $0.30-0.70/s | 5 s 720p ~$0.50 on the API | Consumer limits not published; no brand LoRA |
| RUSH Studio on fal | ~$25-40/month | Open models, your own RUSH LoRAs, unlimited drafts by budget | Below the hosted models in motion realism |

Recommendation: Higgsfield Plus as the main tool (hero videos + unlimited images), RUSH Studio on fal
only later for brand-LoRA volume work. Skip the Azure GPU plan at this volume.

Sources: https://higgsfield.ai/pricing.md, https://higgsfield.ai/blog/best-ai-video-generators-2026,
https://support.google.com/flow/answer/16526234, https://www.datallmlab.com/blog/sora-2-cost.html
