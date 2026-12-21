export type Kind = "t2v" | "i2v" | "t2i" | "edit";
export type Quality = "draft" | "final";
export type Aspect = "9:16" | "16:9" | "1:1";
export type Status = "queued" | "running" | "succeeded" | "failed" | "cancelled";

export interface QualityProfile {
  sizes: Record<Aspect, [number, number]>;
  steps: number;
  guidance: number;
  fps: number;
  max_seconds: number;
  est_gpu_minutes: number;
}

export interface ModelSpec {
  key: string;
  label: string;
  repo: string;
  kinds: Kind[];
  queue: string;
  licence: string;
  commercial_ok: string;
  draft: QualityProfile;
  final: QualityProfile;
  audio: boolean;
  experimental: boolean;
  notes: string;
}

export interface Preset {
  key: string;
  label: string;
  kinds: Kind[];
  prefix: string;
  suffix: string;
  negative: string;
  aspect: Aspect;
}

export interface LoraInfo {
  name: string;
  label?: string;
  base?: string;
  trigger?: string;
  default_scale?: number;
}

export interface Catalog {
  models: ModelSpec[];
  presets: Preset[];
  loras: LoraInfo[];
  daily_gpu_minutes_cap: number;
}

export interface LoraRef {
  name: string;
  scale: number;
}

export interface JobCreate {
  kind: Kind;
  model: string;
  prompt: string;
  negative_prompt: string;
  preset: string;
  quality: Quality;
  aspect: Aspect;
  seconds: number;
  seed: number | null;
  input_asset: string | null;
  loras: LoraRef[];
  post: { upscale: 1 | 2; interpolate_fps: 24 | 30 | 48 | 60 | null };
}

export interface Job extends JobCreate {
  id: string;
  status: Status;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  final_prompt: string;
  width: number;
  height: number;
  frames: number;
  fps: number;
  steps: number;
  est_gpu_minutes: number;
  gpu_seconds: number;
  error: string | null;
  approved: boolean;
  parent_job: string | null;
  est_cost_usd: number;
  cost_usd: number | null;
  output_url: string | null;
  thumb_url: string | null;
  input_url: string | null;
}

export interface GpuState {
  mode: string;
  state: "off" | "starting" | "running" | "auto" | "unknown";
  capacity?: number;
  retry_in?: number;
}

export interface Usage {
  today_est_gpu_minutes: number;
  today_est_cost_usd: number;
  gpu_hourly_usd: number;
  cap: number;
  queues: Record<string, number>;
  gpu: GpuState;
}
