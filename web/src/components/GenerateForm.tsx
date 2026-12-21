import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import type { Aspect, Catalog, Job, JobCreate, Kind, LoraRef, Usage } from "../types";
import { money } from "./ui";

export interface Seed {
  kind: Kind;
  model: string;
  prompt: string;
  negative_prompt: string;
  preset: string;
  aspect: Aspect;
  seconds: number;
  input_asset: string | null;
  input_url: string | null;
}

const KINDS: { key: Kind; label: string; hint: string; icon: string }[] = [
  { key: "i2v", label: "حرّك صورة", hint: "صورة ← فيديو", icon: "▶" },
  { key: "t2v", label: "فيديو من وصف", hint: "كلام ← فيديو", icon: "✦" },
  { key: "t2i", label: "صورة", hint: "بوست أو أول فريم", icon: "◼" },
  { key: "edit", label: "عدّل صورة", hint: "غيّر خلفية، ضيف موبايل", icon: "✎" },
];

const ASPECTS: { key: Aspect; label: string }[] = [
  { key: "9:16", label: "ريلز 9:16" },
  { key: "1:1", label: "بوست 1:1" },
  { key: "16:9", label: "عرض 16:9" },
];

interface Props {
  catalog: Catalog;
  usage: Usage | null;
  onCreated: (job: Job) => void;
  onError: (e: unknown) => void;
  seed: Seed | null;
}

export default function GenerateForm({ catalog, usage, onCreated, onError, seed }: Props) {
  const [kind, setKind] = useState<Kind>("i2v");
  const models = useMemo(() => catalog.models.filter((m) => m.kinds.includes(kind)), [catalog, kind]);
  const presets = useMemo(() => catalog.presets.filter((p) => p.kinds.includes(kind)), [catalog, kind]);
  const [model, setModel] = useState(models[0]?.key ?? "");
  const [preset, setPreset] = useState("none");
  const [prompt, setPrompt] = useState("");
  const [negative, setNegative] = useState("");
  const [aspect, setAspect] = useState<Aspect>("9:16");
  const [seconds, setSeconds] = useState(5);
  const [seedValue, setSeedValue] = useState<string>("");
  const [asset, setAsset] = useState<{ id: string; url: string } | null>(null);
  const [loras, setLoras] = useState<LoraRef[]>([]);
  const [upscale, setUpscale] = useState<1 | 2>(1);
  const [interp, setInterp] = useState<"" | "30" | "48" | "60">("");
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(false);

  useEffect(() => {
    if (!models.find((m) => m.key === model)) setModel(models[0]?.key ?? "");
    if (!presets.find((p) => p.key === preset)) setPreset(presets.find((p) => p.key !== "none")?.key ?? "none");
  }, [models, presets, model, preset]);

  useEffect(() => {
    if (!seed) return;
    setKind(seed.kind);
    setModel(seed.model);
    setPrompt(seed.prompt);
    setNegative(seed.negative_prompt);
    setPreset(seed.preset);
    setAspect(seed.aspect);
    setSeconds(seed.seconds);
    setAsset(seed.input_asset && seed.input_url ? { id: seed.input_asset, url: seed.input_url } : null);
  }, [seed]);

  const spec = catalog.models.find((m) => m.key === model);
  const isVideo = kind === "t2v" || kind === "i2v";
  const needsImage = kind === "i2v" || kind === "edit";
  const usableLoras = catalog.loras.filter((l) => !l.base || l.base === model);
  const hourly = usage?.gpu_hourly_usd ?? 0.75;
  const draftMinutes = (spec?.draft.est_gpu_minutes ?? 0) * (isVideo ? Math.max(0.4, seconds / (spec?.draft.max_seconds ?? 5)) : 1);
  const finalMinutes = (spec?.final.est_gpu_minutes ?? 0) * (isVideo ? Math.max(0.4, seconds / (spec?.final.max_seconds ?? 5)) : 1);
  const presetObj = presets.find((p) => p.key === preset);

  const upload = async (file: File | undefined) => {
    if (!file) return;
    setUploading(true);
    try {
      const r = await api.upload(file);
      setAsset({ id: r.asset, url: r.url });
    } catch (e) {
      onError(e);
    } finally {
      setUploading(false);
    }
  };

  const toggleLora = (name: string, on: boolean, scale = 0.8) =>
    setLoras((prev) => (on ? [...prev.filter((l) => l.name !== name), { name, scale }] : prev.filter((l) => l.name !== name)));

  const submit = async () => {
    if (!spec) return;
    const body: JobCreate = {
      kind,
      model,
      prompt,
      negative_prompt: negative,
      preset,
      quality: "draft",
      aspect,
      seconds,
      seed: seedValue.trim() ? Number(seedValue) : null,
      input_asset: needsImage ? asset?.id ?? null : null,
      loras,
      post: { upscale, interpolate_fps: isVideo && interp ? (Number(interp) as 30 | 48 | 60) : null },
    };
    setBusy(true);
    try {
      onCreated(await api.create(body));
    } catch (e) {
      onError(e);
    } finally {
      setBusy(false);
    }
  };

  const missing = !spec ? "اختار موديل" : needsImage && !asset ? "ارفع صورة الأول" : prompt.trim().length < 3 ? "اكتب وصف للقطة" : null;

  return (
    <div className="form">
      <h2 className="step-title">
        <span className="num">1</span>عايز تعمل إيه؟
      </h2>
      <div className="kinds">
        {KINDS.map((k) => (
          <button key={k.key} className={k.key === kind ? "kind on" : "kind"} onClick={() => setKind(k.key)}>
            <span className="kicon">{k.icon}</span>
            <b>{k.label}</b>
            <small>{k.hint}</small>
          </button>
        ))}
      </div>

      <h2 className="step-title">
        <span className="num">2</span>الستايل
      </h2>
      <div className="chips wrap">
        {presets.map((p) => (
          <button key={p.key} className={p.key === preset ? "chip on" : "chip"} onClick={() => setPreset(p.key)}>
            {p.label.replace("RUSH: ", "")}
          </button>
        ))}
      </div>
      {presetObj && presetObj.key !== "none" && (
        <p className="hint" dir="ltr">
          + {presetObj.suffix.slice(0, 110)}…
        </p>
      )}

      <h2 className="step-title">
        <span className="num">3</span>
        {needsImage ? "الصورة والوصف" : "الوصف"}
      </h2>
      {needsImage && (
        <label className={`drop ${asset ? "has" : ""}`}>
          {asset ? (
            <img src={asset.url} alt="" />
          ) : (
            <span>
              <b>{uploading ? "بيرفع…" : "اضغط واختار صورة"}</b>
              <small className="muted">{kind === "i2v" ? "دي هتبقى أول فريم في الفيديو" : "الصورة اللي هتتعدل"}</small>
            </span>
          )}
          <input type="file" accept="image/*" onChange={(e) => upload(e.target.files?.[0])} />
          {asset && <span className="replace">تغيير</span>}
        </label>
      )}
      <textarea
        rows={4}
        dir="auto"
        value={prompt}
        onChange={(e) => setPrompt(e.target.value)}
        placeholder={
          kind === "edit"
            ? "Replace the background with a marble hotel lobby, keep the phone and the hand…"
            : "A young investor walks through a marble lobby holding a matcha latte, checking the RUSH app…"
        }
      />
      <p className="hint">الإنجليزي بيدي نتيجة أدق. الكتابة العربي جوه الصورة بتطلع ضعيفة، حطها في الديزاين بعدين.</p>

      <div className="row-2">
        <div>
          <label>المقاس</label>
          <div className="chips">
            {ASPECTS.map((a) => (
              <button key={a.key} className={a.key === aspect ? "chip on" : "chip"} onClick={() => setAspect(a.key)}>
                {a.label}
              </button>
            ))}
          </div>
        </div>
        {isVideo && (
          <div>
            <label>المدة: {seconds} ثواني</label>
            <input type="range" min={2} max={spec?.final.max_seconds ?? 5} step={1} value={seconds} onChange={(e) => setSeconds(Number(e.target.value))} />
          </div>
        )}
      </div>

      {usableLoras.length > 0 && (
        <>
          <label>ستايلات وشخصيات RUSH المدربة</label>
          <div className="loras">
            {usableLoras.map((l) => {
              const on = loras.find((x) => x.name === l.name);
              return (
                <div key={l.name} className={on ? "lora on" : "lora"}>
                  <label className="check">
                    <input type="checkbox" checked={!!on} onChange={(e) => toggleLora(l.name, e.target.checked, l.default_scale ?? 0.8)} />
                    {l.label ?? l.name}
                    {l.trigger && <code dir="ltr">{l.trigger}</code>}
                  </label>
                  {on && (
                    <input type="range" min={0.2} max={1.5} step={0.05} value={on.scale} onChange={(e) => toggleLora(l.name, true, Number(e.target.value))} />
                  )}
                </div>
              );
            })}
          </div>
        </>
      )}

      <details className="advanced">
        <summary>إعدادات متقدمة</summary>
        <label>الموديل</label>
        <select value={model} onChange={(e) => setModel(e.target.value)}>
          {models.map((m) => (
            <option key={m.key} value={m.key}>
              {m.label}
              {m.experimental ? " (تجريبي)" : ""}
            </option>
          ))}
        </select>
        {spec && (
          <p className="hint" dir="ltr">
            {spec.repo} · {spec.licence}
          </p>
        )}
        <label>حاجات مش عايزها تظهر</label>
        <textarea rows={2} dir="auto" value={negative} onChange={(e) => setNegative(e.target.value)} />
        <div className="row-2">
          <div>
            <label>Seed</label>
            <input dir="ltr" inputMode="numeric" placeholder="عشوائي" value={seedValue} onChange={(e) => setSeedValue(e.target.value.replace(/\D/g, ""))} />
          </div>
          <div>
            <label>تكبير</label>
            <select value={upscale} onChange={(e) => setUpscale(Number(e.target.value) as 1 | 2)}>
              <option value={1}>بدون</option>
              <option value={2}>2x</option>
            </select>
          </div>
        </div>
        {isVideo && (
          <>
            <label>نعومة الحركة</label>
            <select value={interp} onChange={(e) => setInterp(e.target.value as typeof interp)}>
              <option value="">زي ما هي</option>
              <option value="30">30 fps</option>
              <option value="48">48 fps</option>
              <option value="60">60 fps</option>
            </select>
          </>
        )}
      </details>

      <div className="submit-bar">
        <button className="primary big" disabled={!!missing || busy} onClick={submit}>
          {busy ? "بيتبعت…" : missing ?? "اعمل مسودة 480p"}
        </button>
        {spec && (
          <p className="hint center">
            المسودة حوالي {money((draftMinutes / 60) * hourly)} · النسخة النهائية حوالي {money((finalMinutes / 60) * hourly)}
            {isVideo ? " · بنفس الـ seed بعد ما توافق" : ""}
          </p>
        )}
      </div>
    </div>
  );
}
