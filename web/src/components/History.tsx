import { useMemo, useState } from "react";
import type { Job } from "../types";
import { elapsed, KIND_LABEL, money, STATUS_LABEL, timeAgo } from "./ui";

type Filter = "all" | "video" | "image" | "final" | "active";

const FILTERS: { key: Filter; label: string }[] = [
  { key: "all", label: "الكل" },
  { key: "active", label: "شغال" },
  { key: "video", label: "فيديو" },
  { key: "image", label: "صور" },
  { key: "final", label: "نهائي" },
];

export default function History({ jobs, onOpen, onNew }: { jobs: Job[]; onOpen: (j: Job) => void; onNew: () => void }) {
  const [filter, setFilter] = useState<Filter>("all");
  const shown = useMemo(
    () =>
      jobs.filter((j) => {
        if (filter === "video") return j.kind === "t2v" || j.kind === "i2v";
        if (filter === "image") return j.kind === "t2i" || j.kind === "edit";
        if (filter === "final") return j.quality === "final";
        if (filter === "active") return j.status === "queued" || j.status === "running";
        return true;
      }),
    [jobs, filter],
  );

  return (
    <div>
      <div className="history-head">
        <h2>شغلي</h2>
        <div className="chips">
          {FILTERS.map((f) => (
            <button key={f.key} className={f.key === filter ? "chip on" : "chip"} onClick={() => setFilter(f.key)}>
              {f.label}
            </button>
          ))}
        </div>
      </div>

      {jobs.length === 0 && (
        <div className="empty">
          <div className="logo big">RUSH</div>
          <h3>لسه مفيش حاجة هنا</h3>
          <ol>
            <li>اختار نوع الشغل والستايل</li>
            <li>ارفع صورة أو اكتب الوصف واعمل مسودة 480p رخيصة</li>
            <li>لو عجبتك اضغط "اعتماد" تطلع النسخة النهائية بنفس الشكل</li>
          </ol>
          <button className="primary" onClick={onNew}>
            ابدأ أول مسودة
          </button>
        </div>
      )}

      <div className="cards">
        {shown.map((j) => {
          const t = elapsed(j);
          return (
            <button key={j.id} className={`card ${j.status}`} onClick={() => onOpen(j)}>
              <div className="thumb" style={{ aspectRatio: `${j.width} / ${j.height}` }}>
                {j.thumb_url ? (
                  <img src={j.thumb_url} alt="" loading="lazy" />
                ) : j.status === "failed" ? (
                  <span className="fail-icon">!</span>
                ) : (
                  <div className="spinner" />
                )}
                <span className={`badge q ${j.quality}`}>{j.quality === "final" ? "نهائي" : "مسودة"}</span>
                {(j.kind === "t2v" || j.kind === "i2v") && <span className="badge kind">▶</span>}
              </div>
              <div className="meta">
                <span className={`status ${j.status}`}>
                  {STATUS_LABEL[j.status]}
                  {j.status === "running" && t ? ` · ${t}` : ""}
                </span>
                <span className="muted">{money(j.cost_usd ?? j.est_cost_usd)}</span>
              </div>
              <p className="prompt" dir="auto">
                {j.prompt}
              </p>
              <div className="meta small muted">
                <span>{KIND_LABEL[j.kind]}</span>
                <span>{timeAgo(j.created_at)}</span>
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}
