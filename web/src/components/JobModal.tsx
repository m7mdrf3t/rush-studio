import { useEffect, useState } from "react";
import { api } from "../api";
import type { Catalog, Job } from "../types";
import type { Seed } from "./GenerateForm";
import { elapsed, KIND_LABEL, money, STATUS_LABEL } from "./ui";

interface Props {
  job: Job;
  catalog: Catalog;
  onClose: () => void;
  onCreated: (j: Job, note?: string) => void;
  onReuse: (s: Seed) => void;
  onError: (e: unknown) => void;
}

export default function JobModal({ job, catalog, onClose, onCreated, onReuse, onError }: Props) {
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const spec = catalog.models.find((m) => m.key === job.model);
  const isVideo = job.kind === "t2v" || job.kind === "i2v";
  const finalSize = spec?.final.sizes[job.aspect];
  const finalCost = spec ? (spec.final.est_gpu_minutes / Math.max(spec.draft.est_gpu_minutes, 0.01)) * job.est_cost_usd : null;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const act = async (fn: () => Promise<Job | void>, note?: string) => {
    setBusy(true);
    try {
      const r = await fn();
      if (r) onCreated(r, note);
    } catch (e) {
      onError(e);
    } finally {
      setBusy(false);
    }
  };

  const reuse = (asset: string | null, url: string | null, kind = job.kind) =>
    onReuse({
      kind,
      model: kind === job.kind ? job.model : catalog.models.find((m) => m.kinds.includes(kind))?.key ?? job.model,
      prompt: job.prompt,
      negative_prompt: job.negative_prompt,
      preset: job.preset,
      aspect: job.aspect,
      seconds: job.seconds,
      input_asset: asset,
      input_url: url,
    });

  const copyPrompt = async () => {
    await navigator.clipboard.writeText(job.prompt);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  };

  const t = elapsed(job);

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal job" onClick={(e) => e.stopPropagation()}>
        <button className="close" onClick={onClose} aria-label="إغلاق">
          ×
        </button>
        <div className="viewer">
          {job.status === "succeeded" && job.output_url ? (
            isVideo ? (
              <video src={job.output_url} controls autoPlay loop playsInline />
            ) : (
              <img src={job.output_url} alt="" />
            )
          ) : job.status === "failed" ? (
            <div className="waiting">
              <span className="fail-icon">!</span>
              <p>الشغلانة دي فشلت</p>
              <p className="error" dir="ltr">
                {job.error}
              </p>
            </div>
          ) : (
            <div className="waiting">
              <div className="spinner" />
              <p>{job.status === "queued" ? "مستني الجهاز. أول شغلانة بعد ما يكون مطفي بتاخد 6 لـ 10 دقايق" : `بيترندر دلوقتي${t ? ` · ${t}` : ""}`}</p>
            </div>
          )}
        </div>
        <div className="details">
          <div className="tags">
            <span className={`status ${job.status}`}>{STATUS_LABEL[job.status]}</span>
            <span className={`badge q inline ${job.quality}`}>{job.quality === "final" ? "نهائي" : "مسودة"}</span>
            <span className="muted">{KIND_LABEL[job.kind]}</span>
          </div>

          <div className="actions">
            {job.status === "succeeded" && job.quality === "draft" && (
              <button
                className="primary big"
                disabled={busy}
                onClick={() => act(() => api.final(job.id), "اتبعت للنسخة النهائية بنفس الـ seed")}
              >
                عجبني، اعمل النهائي {finalSize ? `${finalSize[0]}×${finalSize[1]}` : ""}
                {finalCost != null && <small> · حوالي {money(finalCost)}</small>}
              </button>
            )}
            {job.status === "succeeded" && job.output_url && (
              <a className="button" href={job.output_url} download target="_blank" rel="noreferrer">
                ⬇ تحميل
              </a>
            )}
            {job.status === "succeeded" && !isVideo && (
              <button
                disabled={busy}
                onClick={() =>
                  act(async () => {
                    const r = await api.useAsInput(job.id);
                    reuse(r.asset, r.url, "i2v");
                  })
                }
              >
                ▶ حرّك الصورة دي
              </button>
            )}
            {(job.status === "succeeded" || job.status === "failed") && (
              <>
                <button disabled={busy} onClick={() => act(() => api.retry(job.id, true), "اتبعت نسخة تانية")}>
                  ↻ نسخة تانية
                </button>
                <button disabled={busy} onClick={() => reuse(job.input_asset, job.input_url)}>
                  ✎ عدّل الوصف
                </button>
              </>
            )}
            {job.status === "queued" && (
              <button disabled={busy} onClick={() => act(() => api.cancel(job.id))}>
                إلغاء
              </button>
            )}
          </div>

          <div className="prompt-box">
            <div className="row-between">
              <b>الوصف</b>
              <button className="link" onClick={copyPrompt}>
                {copied ? "اتنسخ" : "نسخ"}
              </button>
            </div>
            <p dir="auto">{job.prompt}</p>
          </div>

          <dl>
            <dt>التكلفة</dt>
            <dd>
              {job.cost_usd != null ? money(job.cost_usd) : `حوالي ${money(job.est_cost_usd)}`}
              {job.gpu_seconds ? ` · ${Math.round(job.gpu_seconds)} ث GPU` : ""}
            </dd>
            <dt>المقاس</dt>
            <dd dir="ltr">
              {job.width}×{job.height}
              {isVideo ? ` · ${(job.frames / job.fps).toFixed(1)}s @ ${job.fps}fps` : ""}
            </dd>
            <dt>الموديل</dt>
            <dd>{spec?.label ?? job.model}</dd>
            <dt>Seed</dt>
            <dd dir="ltr">{job.seed}</dd>
            {job.loras.length > 0 && (
              <>
                <dt>LoRA</dt>
                <dd dir="ltr">{job.loras.map((l) => `${l.name} ${l.scale}`).join(", ")}</dd>
              </>
            )}
          </dl>
        </div>
      </div>
    </div>
  );
}
