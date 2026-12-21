// Fake API for the UI demo build (VITE_DEMO=1). Nothing here calls a model or a server.
import catalogJson from "./catalog.json";
import type { Catalog, Job, JobCreate, Usage } from "../types";

const catalog = catalogJson as unknown as Catalog;
const now = () => new Date().toISOString();
const ago = (min: number) => new Date(Date.now() - min * 60000).toISOString();
let counter = 0;

function make(partial: Partial<Job> & Pick<Job, "kind" | "model" | "prompt">): Job {
  counter += 1;
  const spec = catalog.models.find((m) => m.key === partial.model)!;
  const quality = partial.quality ?? "draft";
  const prof = quality === "final" ? spec.final : spec.draft;
  const aspect = partial.aspect ?? "9:16";
  const [w, h] = prof.sizes[aspect];
  const video = partial.kind === "t2v" || partial.kind === "i2v";
  return {
    id: `demo-${counter}`,
    negative_prompt: "",
    preset: "rush-luxury-follow",
    quality,
    aspect,
    seconds: 5,
    seed: 1402416875,
    input_asset: null,
    loras: [],
    post: { upscale: 1, interpolate_fps: null },
    status: "succeeded",
    created_at: now(),
    started_at: now(),
    finished_at: now(),
    final_prompt: partial.prompt,
    width: w,
    height: h,
    frames: video ? 81 : 0,
    fps: video ? prof.fps : 0,
    steps: prof.steps,
    est_gpu_minutes: prof.est_gpu_minutes,
    gpu_seconds: prof.est_gpu_minutes * 60,
    error: null,
    approved: false,
    parent_job: null,
    est_cost_usd: (prof.est_gpu_minutes / 60) * 0.75,
    cost_usd: (prof.est_gpu_minutes / 60) * 0.75,
    output_url: null,
    thumb_url: null,
    input_url: null,
    ...partial,
  };
}

const jobs: Job[] = [
  make({ kind: "i2v", model: "wan22-i2v-a14b", prompt: "A young investor walks through a marble hotel lobby holding a matcha latte, checking the RUSH app", status: "running", thumb_url: null, created_at: ago(1), started_at: ago(1), finished_at: null, cost_usd: null }),
  make({ kind: "i2v", model: "wan22-i2v-a14b", quality: "final", prompt: "Close up of a phone on a marble cafe table showing EGX candlestick charts, slow orbit camera", thumb_url: "./demo/phone.jpg", output_url: "./demo/phone.jpg", created_at: ago(35) }),
  make({ kind: "i2v", model: "wan22-i2v-a14b", prompt: "Close up of a phone on a marble cafe table showing EGX candlestick charts, slow orbit camera", thumb_url: "./demo/lobby.jpg", output_url: "./demo/lobby.mp4", created_at: ago(70) }),
  make({ kind: "t2i", model: "zimage-turbo", aspect: "1:1", preset: "rush-poster", prompt: "Bold poster for today's EGX market wrap, black background, neon yellow accents", thumb_url: "./demo/poster.jpg", output_url: "./demo/poster.jpg", created_at: ago(180) }),
  make({ kind: "t2i", model: "qwen-image-2512", aspect: "1:1", preset: "rush-poster", prompt: "Quiz card layout with three answer boxes, minimal, fintech style", thumb_url: "./demo/quiz.jpg", output_url: "./demo/quiz.jpg", created_at: ago(1500) }),
];

const usage: Usage = {
  today_est_gpu_minutes: 41,
  today_est_cost_usd: 0.51,
  gpu_hourly_usd: 0.75,
  cap: 240,
  queues: { "gpu-video": 1, "gpu-image": 0 },
  gpu: { mode: "spot", state: "running", capacity: 1 },
};

const wait = <T,>(v: T) => new Promise<T>((r) => setTimeout(() => r(structuredClone(v)), 150));

function finishLater(job: Job) {
  setTimeout(() => {
    job.status = "running";
    job.started_at = now();
  }, 2500);
  setTimeout(() => {
    job.status = "succeeded";
    job.finished_at = now();
    const video = job.kind === "t2v" || job.kind === "i2v";
    job.thumb_url = video ? "./demo/lobby.jpg" : "./demo/poster.jpg";
    job.output_url = video ? "./demo/lobby.mp4" : "./demo/poster.jpg";
    job.cost_usd = job.est_cost_usd;
  }, 9000);
}

export const demoApi = {
  catalog: () => wait(catalog),
  usage: () => wait(usage),
  jobs: () => wait(jobs),
  job: (id: string) => wait(jobs.find((j) => j.id === id)!),
  create: (body: JobCreate) => {
    const j = make({ ...body, seed: body.seed ?? 77, status: "queued", started_at: null, finished_at: null, created_at: now(), cost_usd: null });
    jobs.unshift(j);
    finishLater(j);
    return wait(j);
  },
  final: (id: string) => {
    const d = jobs.find((j) => j.id === id)!;
    const j = make({ ...d, quality: "final", parent_job: d.id, status: "queued", output_url: null, thumb_url: null, created_at: now(), cost_usd: null });
    jobs.unshift(j);
    finishLater(j);
    return wait(j);
  },
  retry: (id: string) => demoApi.final(id),
  cancel: (id: string) => {
    const j = jobs.find((x) => x.id === id)!;
    j.status = "cancelled";
    return wait(j);
  },
  useAsInput: (id: string) => wait({ asset: `a-${id}`, url: jobs.find((j) => j.id === id)!.output_url ?? "" }),
  upload: (_file: File) => wait({ asset: "a-demo", url: "./demo/lobby.jpg", width: 480, height: 832 }),
};
