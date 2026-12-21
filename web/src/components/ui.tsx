import type { GpuState, Job } from "../types";

export const money = (v: number | null | undefined) => {
  if (v == null) return "-";
  if (v < 0.01) return "أقل من سنت";
  return `$${v.toFixed(v < 1 ? 2 : 1)}`;
};

export const STATUS_LABEL: Record<Job["status"], string> = {
  queued: "في الطابور",
  running: "بيترندر",
  succeeded: "جاهز",
  failed: "فشل",
  cancelled: "اتلغى",
};

export const KIND_LABEL: Record<Job["kind"], string> = {
  i2v: "فيديو من صورة",
  t2v: "فيديو من نص",
  t2i: "صورة",
  edit: "تعديل صورة",
};

const GPU_LABEL: Record<GpuState["state"], string> = {
  off: "الجهاز مطفي",
  starting: "الجهاز بيصحى",
  running: "الجهاز شغال",
  auto: "GPU تلقائي",
  unknown: "حالة الجهاز مش معروفة",
};

export function GpuPill({ gpu }: { gpu: GpuState }) {
  return (
    <span className={`pill gpu-${gpu.state}`} title={gpu.mode === "spot" ? "A100 spot: بيطفي لوحده بعد 10 دقايق من غير شغل" : ""}>
      <i />
      {GPU_LABEL[gpu.state] ?? gpu.state}
    </span>
  );
}

export function timeAgo(iso: string): string {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "دلوقتي";
  if (s < 3600) return `من ${Math.round(s / 60)} دقيقة`;
  if (s < 86400) return `من ${Math.round(s / 3600)} ساعة`;
  return new Date(iso).toLocaleDateString("ar-EG", { day: "numeric", month: "short" });
}

export function elapsed(job: Job): string | null {
  if (!job.started_at) return null;
  const end = job.finished_at ? new Date(job.finished_at).getTime() : Date.now();
  const s = Math.max(0, Math.round((end - new Date(job.started_at).getTime()) / 1000));
  return s < 60 ? `${s} ث` : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")} د`;
}
