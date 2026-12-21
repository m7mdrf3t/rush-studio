import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, apiKey, DEMO } from "./api";
import type { Catalog, Job, Usage } from "./types";
import GenerateForm, { type Seed } from "./components/GenerateForm";
import History from "./components/History";
import JobModal from "./components/JobModal";
import { GpuPill, money } from "./components/ui";

type View = "create" | "library";

export default function App() {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [open, setOpen] = useState<Job | null>(null);
  const [needKey, setNeedKey] = useState(false);
  const [keyDraft, setKeyDraft] = useState(apiKey.get());
  const [toast, setToast] = useState<{ text: string; kind: "ok" | "err" } | null>(null);
  const [seed, setSeed] = useState<Seed | null>(null);
  const [view, setView] = useState<View>("create");
  const timer = useRef<number | null>(null);

  const say = useCallback((text: string, kind: "ok" | "err" = "ok") => {
    setToast({ text, kind });
    window.setTimeout(() => setToast((t) => (t?.text === text ? null : t)), 6000);
  }, []);

  const handle = useCallback(
    (e: unknown) => {
      if (e instanceof ApiError && e.status === 401) setNeedKey(true);
      else say(e instanceof Error ? e.message : String(e), "err");
    },
    [say],
  );

  const refresh = useCallback(async () => {
    try {
      const [j, u] = await Promise.all([api.jobs(), api.usage()]);
      setJobs(j);
      setUsage(u);
      setOpen((cur) => (cur ? j.find((x) => x.id === cur.id) ?? cur : cur));
    } catch (e) {
      handle(e);
    }
  }, [handle]);

  const load = useCallback(() => {
    api.catalog().then(setCatalog).catch(handle);
    refresh();
  }, [handle, refresh]);

  useEffect(() => {
    if (!needKey) load();
  }, [needKey, load]);

  const busy = jobs.some((j) => j.status === "queued" || j.status === "running");
  useEffect(() => {
    if (needKey) return;
    if (timer.current) window.clearInterval(timer.current);
    timer.current = window.setInterval(refresh, busy ? 5000 : 30000);
    return () => {
      if (timer.current) window.clearInterval(timer.current);
    };
  }, [busy, refresh, needKey]);

  const onCreated = (job: Job, note?: string) => {
    setJobs((prev) => [job, ...prev.filter((p) => p.id !== job.id)]);
    const cold = usage?.gpu.state === "off";
    say(note ?? (cold ? "اتبعت. الجهاز بيصحى، أول شغلانة بتاخد 6 لـ 10 دقايق" : "اتبعت للطابور"));
    setView("library");
    refresh();
  };

  const saveKey = () => {
    apiKey.set(keyDraft);
    setNeedKey(false);
  };

  return (
    <div className="app">
      {DEMO && (
        <div className="demo-banner" dir="ltr">
          Live demo with sample data. No AI calls are made.{" "}
          <a href="https://github.com/m7mdrf3t/rush-studio" target="_blank" rel="noreferrer">
            Deploy your own →
          </a>
        </div>
      )}
      <header className="top">
        <div className="brand">
          <span className="logo">RUSH</span>
          <span className="sub">Studio</span>
        </div>
        {usage && (
          <div className="top-stats">
            <GpuPill gpu={usage.gpu} />
            <div className="spend" title="تقدير تكلفة الـ GPU النهارده">
              <b>{money(usage.today_est_cost_usd)}</b>
              <span className="muted"> النهارده</span>
              <div className="bar">
                <div style={{ width: `${Math.min(100, (usage.today_est_gpu_minutes / usage.cap) * 100)}%` }} />
              </div>
            </div>
          </div>
        )}
        <button className="icon-btn" onClick={() => setNeedKey(true)} aria-label="مفتاح الدخول" title="مفتاح الدخول">
          ⚿
        </button>
      </header>

      <main className={`layout view-${view}`}>
        <section className="panel create">
          {catalog ? (
            <GenerateForm catalog={catalog} usage={usage} onCreated={onCreated} onError={handle} seed={seed} />
          ) : (
            <div className="skeleton">
              <div />
              <div />
              <div />
            </div>
          )}
        </section>
        <section className="panel library">
          <History jobs={jobs} onOpen={setOpen} onNew={() => setView("create")} />
        </section>
      </main>

      <nav className="bottom-nav">
        <button className={view === "create" ? "on" : ""} onClick={() => setView("create")}>
          <span>＋</span>اعمل
        </button>
        <button className={view === "library" ? "on" : ""} onClick={() => setView("library")}>
          <span>▦</span>شغلي
          {busy && <i className="dot" />}
        </button>
      </nav>

      {toast && (
        <div className={`toast ${toast.kind}`} onClick={() => setToast(null)}>
          {toast.text}
        </div>
      )}

      {open && catalog && (
        <JobModal
          job={open}
          catalog={catalog}
          onClose={() => setOpen(null)}
          onCreated={(j, note) => {
            onCreated(j, note);
            setOpen(j);
          }}
          onReuse={(s) => {
            setSeed({ ...s });
            setOpen(null);
            setView("create");
          }}
          onError={handle}
        />
      )}

      {needKey && (
        <div className="modal-backdrop">
          <div className="modal small">
            <div className="logo big">RUSH</div>
            <h3>أهلًا في RUSH Studio</h3>
            <p className="muted">اكتب مفتاح الدخول اللي اتعمل وقت النشر. بيتحفظ على الجهاز ده بس.</p>
            <input
              type="password"
              value={keyDraft}
              onChange={(e) => setKeyDraft(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && keyDraft && saveKey()}
              dir="ltr"
              placeholder="STUDIO_API_KEY"
              autoFocus
            />
            <button className="primary big" disabled={!keyDraft} onClick={saveKey}>
              دخول
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
