import type { Catalog, Job, JobCreate, Usage } from "./types";
import { demoApi } from "./demo/demoApi";

export const DEMO = import.meta.env.VITE_DEMO === "1";

const KEY_STORAGE = "rush-studio-key";

export const apiKey = {
  get: () => localStorage.getItem(KEY_STORAGE) ?? "",
  set: (v: string) => localStorage.setItem(KEY_STORAGE, v.trim()),
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const key = apiKey.get();
  if (key) headers.set("X-API-Key", key);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const res = await fetch(path, { ...init, headers });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const body = await res.json();
      msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, msg);
  }
  return res.json() as Promise<T>;
}

const realApi = {
  catalog: () => call<Catalog>("/api/catalog"),
  usage: () => call<Usage>("/api/usage"),
  jobs: (limit = 60) => call<Job[]>(`/api/jobs?limit=${limit}`),
  job: (id: string) => call<Job>(`/api/jobs/${id}`),
  create: (body: JobCreate) => call<Job>("/api/jobs", { method: "POST", body: JSON.stringify(body) }),
  final: (id: string) => call<Job>(`/api/jobs/${id}/final`, { method: "POST" }),
  retry: (id: string, newSeed: boolean) => call<Job>(`/api/jobs/${id}/retry?new_seed=${newSeed}`, { method: "POST" }),
  cancel: (id: string) => call<Job>(`/api/jobs/${id}/cancel`, { method: "POST" }),
  useAsInput: (id: string) => call<{ asset: string; url: string }>(`/api/jobs/${id}/use-as-input`, { method: "POST" }),
  upload: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return call<{ asset: string; url: string; width: number; height: number }>("/api/uploads", {
      method: "POST",
      body: fd,
    });
  },
};

export const api: typeof realApi = DEMO ? (demoApi as unknown as typeof realApi) : realApi;
