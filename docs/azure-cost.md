# Azure plan and cost (prices checked Dec 2026, USD, Linux list price)

## GPU options

| Option | GPU | On-demand | Spot | Scale to zero | Use |
|---|---|---|---|---|---|
| **Container Apps serverless GPU (A100)** | A100 80GB, 24 vCPU, 220 GB RAM | Per-second billing; the public page shows no rate. Check the [pricing calculator](https://azure.microsoft.com/en-us/pricing/calculator/?service=container-apps) for your region | n/a | **Yes**, 0 replicas when the queue is empty | Generation (recommended) |
| Container Apps serverless GPU (T4) | T4 16GB | per second | n/a | Yes | Too small for the 14B video models |
| VM Standard_NC24ads_A100_v4 | 1x A100 80GB | **$3.67/hr** East US (~$4.8 in Sweden Central by the same regional ratio as the 4-GPU size) | **~$0.68/hr** East US | No (you stop it) | LoRA training |
| VM Standard_NC40ads_H100_v5 | 1x H100 NVL 94GB | $6.98/hr East US, $9.07 Sweden Central, $9.98 UAE North | ~$1.40/hr East US | No | Faster training / finals if A100 is short |

Region: serverless A100 is offered in Australia East, Brazil South, Canada Central, East US, Italy North, Sweden Central, West US and West US 3. **UAE North is not on the list**, so the template defaults to **Sweden Central**. Latency doesn't matter for render jobs.

Quota: pay-as-you-go and EA subscriptions have serverless A100 and T4 quota by default. Other subscription types (sponsorship, MSDN, free) may need a request for **"Managed Environment Consumption NCA100 GPUs"**. A spot training VM needs **Spot vCPU** quota (24 for NC24ads).

## Rough monthly cost for RUSH volume

Assumptions (estimates, not measurements, refine after the first week):
- 30 final videos (1 a day, 5 s, 720p) + 90 drafts (3 per final)
- 240 images (quiz and company posts, ~4 tries each)
- GPU rate ~$4.8/hr (A100-class in Sweden Central; replace with the calculator's serverless rate)

| Item | GPU time / size | ~USD / month |
|---|---|---|
| Video drafts (480p, 4-step) ~3 min each | 4.5 h | 22 |
| Video finals (720p, 40-step) ~30 min each | 15 h | 72 |
| Images ~0.5 min each | 2 h | 10 |
| Cold starts + 10 min warm cooldown, ~40 sessions | 10 h | 48 |
| Premium Files share 300 GiB (model weights) | | ~50-60 |
| Container Registry Standard | | ~20 |
| Storage (media), Log Analytics, API container | | ~10-15 |
| **Total** | | **~230-250** |

Per item at that rate: draft video ~$0.25, final video ~$2.4, image ~$0.04.

Ways to cut it:
- Finals with the 4-step LoRA at 720p (~6-8 min instead of ~30): saves ~$55/month, small quality drop. Try both on the same seed.
- `gpuCooldownSeconds=300` halves idle cost; next draft then waits for a cold start more often.
- Standard Files instead of Premium: ~$15 instead of ~$55, but model loading on cold start gets slower.
- Daily cap: `DAILY_GPU_MINUTES_CAP` (default 240 estimated minutes) blocks new jobs past the cap.

## LoRA training cost
- RUSH style LoRA (Wan 2.2 14B, ~2500 steps on 2 s clips): ~4-6 h on one A100 -> **~$3-5 on spot**, ~$15-25 on-demand.
- Character LoRA (Z-Image, 2000 steps on images): ~1 h -> under $1 on spot.
- Plus a 512 GB premium disk while the VM exists (~$2-3 a day). Delete the VM after training.

## Sources
- https://www.azurespeed.com/AzureVmPricing/Standard_NC40ads_H100_v5
- https://www.azurespeed.com/AzureVmPricing/Standard_NC96ads_A100_v4
- https://sepahsalar.org/research/azure-gpu-cpu-costs/ (11 Aug 2026; A100/H100 spot)
- https://www.thundercompute.com/blog/azure-gpu-instances (updated 11 Dec 2026)
- https://learn.microsoft.com/en-us/azure/container-apps/gpu-serverless-overview

## Spot mode (the deployed default since 21 Dec 2026)

`gpuMode=spot`: a VM scale set of spot `Standard_NC24ads_A100_v4` (1x A100 80GB) in **East US**, sitting at
0 machines. The API turns it on when a job is queued; it switches itself off after 10 minutes with no work.
Cold start (boot + image pull + model load) is roughly 6-10 minutes; after that, jobs run back to back.

Same usage as above (30 finals, 90 drafts, 240 images a month), all figures are estimates:

| Item | ~USD / month |
|---|---|
| GPU: ~21.5 h rendering + ~12 h boots and idle (40 sessions) at ~$0.75/h spot (A100 spot ~$0.68/h East US, Aug 2026, + disk and IP while on) | ~25 |
| Models share, Premium Files 200 GiB | ~35 |
| Container Registry Basic | ~5 |
| API on Container Apps (scales to zero), Blob/Queue/Table, logs | ~5 |
| **Total** | **~70** |

Spot can be evicted when Azure needs the capacity. The job returns to the queue and runs again when the
machine is back. Needs at least 24 "Total Regional Spot vCPUs" quota in the region.
