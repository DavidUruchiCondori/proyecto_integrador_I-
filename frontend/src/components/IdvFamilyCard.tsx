import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { api } from "../api";
import { ErrorNote, StatusBadge, fmtDate } from "./ui";
import {
  captureJpeg, faceDistance, loadModels, signalLabel, startCamera, stopCamera,
  watchBlink, watchFace, watchTurn, type Watcher,
} from "../idvLiveness";
import type { IdvStatusOut } from "../types";

const MAX_IMAGE_MB = 10;

const STATUS_TEXT: Record<string, { title: string; text: string; box: string }> = {
  pending: {
    title: "Confirma tu identidad",
    text: "Sube el anverso y el reverso de tu cédula de identidad y una selfie con prueba de vida. El equipo de supervisión revisará todo y te avisará el resultado.",
    box: "border-brand-600/20 bg-brand-50 text-brand-700",
  },
  in_review: {
    title: "Tu verificación de identidad está en revisión",
    text: "Recibimos tus capturas. No hace falta que hagas nada más: te avisaremos el resultado.",
    box: "border-amber-200 bg-amber-50 text-warn",
  },
  approved: {
    title: "Tu identidad está verificada",
    text: "Este paso ya está completo. La verificación y su fecha quedan registradas.",
    box: "border-green-200 bg-green-50 text-ok",
  },
  rejected: {
    title: "No se pudo verificar tu identidad",
    text: "Puedes volver a intentarlo ahora mismo: revisa que las fotos del documento se lean bien y repite la prueba de vida.",
    box: "border-red-200 bg-red-50 text-bad",
  },
};

const CHALLENGE_TEXT: Record<string, { order: string; text: string }> = {
  rostro: { order: "1 de 3", text: "Mira a la cámara y mantén tu rostro bien visible." },
  parpadeo: { order: "2 de 3", text: "Parpadea de forma natural." },
  giro: { order: "3 de 3", text: "Gira levemente la cabeza hacia un lado y vuelve al centro." },
  captura: { order: "Listo", text: "Acciones completadas. Tómate la selfie cuando quieras." },
};

type Step = "intro" | "documento" | "vida" | "confirmar";
type Challenge = "rostro" | "parpadeo" | "giro" | "captura";

export default function IdvFamilyCard() {
  const [status, setStatus] = useState<IdvStatusOut | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [step, setStep] = useState<Step>("intro");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  // Documento (anverso y reverso como archivos)
  const [anverso, setAnverso] = useState<File | null>(null);
  const [reverso, setReverso] = useState<File | null>(null);
  const anversoRef = useRef<HTMLInputElement>(null);
  const reversoRef = useRef<HTMLInputElement>(null);

  // Prueba de vida
  const videoRef = useRef<HTMLVideoElement>(null);
  const selfieInputRef = useRef<HTMLInputElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const [cam, setCam] = useState<"off" | "on" | "no">("off");
  const [challenge, setChallenge] = useState<Challenge>("rostro");
  const [attempt, setAttempt] = useState(0);
  const [signals, setSignals] = useState<Record<string, string>>({});
  const [selfie, setSelfie] = useState<File | null>(null);
  const [selfieUrl, setSelfieUrl] = useState<string | null>(null);

  useEffect(() => {
    api.idvStatus().then(setStatus).catch((e) =>
      setStatusError(e instanceof Error ? e.message : "No se pudo consultar el estado de tu identidad"));
  }, []);

  // La cámara se apaga al salir del paso de prueba de vida y al desmontar la tarjeta.
  useEffect(() => {
    if (step !== "vida" && streamRef.current) {
      stopCamera(streamRef.current);
      streamRef.current = null;
      setCam("off");
    }
  }, [step]);
  useEffect(() => () => stopCamera(streamRef.current), []);

  // Orquesta los desafíos de prueba de vida: rostro → parpadeo → giro → captura.
  useEffect(() => {
    if (cam !== "on" || challenge === "captura") return;
    const video = videoRef.current;
    if (!video) return;
    const watcher: Watcher =
      challenge === "rostro" ? watchFace(video) : challenge === "parpadeo" ? watchBlink(video) : watchTurn(video);
    let alive = true;
    watcher.done.then((ok) => {
      if (!alive) return;
      if (!ok) {
        setError("No se completó la acción dentro del tiempo. Pulsa «Reintentar».");
        return;
      }
      setError(null);
      const key = challenge === "rostro" ? "face" : challenge === "parpadeo" ? "blink" : "turn";
      setSignals((s) => ({ ...s, [key]: "true" }));
      setChallenge((c) => (c === "rostro" ? "parpadeo" : c === "parpadeo" ? "giro" : "captura"));
    });
    return () => { alive = false; watcher.cancel(); };
  }, [cam, challenge, attempt]);

  function validateImage(f: File): string | null {
    if (f.type !== "image/jpeg" && f.type !== "image/png") return "Las capturas deben ser imágenes JPG o PNG.";
    if (f.size > MAX_IMAGE_MB * 1024 * 1024)
      return `La imagen supera ${MAX_IMAGE_MB} MB. Reduce la calidad e inténtalo de nuevo.`;
    return null;
  }

  function pickImage(setter: (f: File) => void) {
    return (e: ChangeEvent<HTMLInputElement>) => {
      const f = e.target.files?.[0];
      e.target.value = "";
      if (!f) return;
      const problem = validateImage(f);
      if (problem) { setError(problem); return; }
      setError(null);
      setter(f);
    };
  }

  /** Selfie alternativa desde archivo (p. ej. sin cámara disponible). */
  function pickSelfieFile(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    const problem = validateImage(f);
    if (problem) { setError(problem); return; }
    setError(null);
    setSelfie(f);
    setSelfieUrl((prev) => { if (prev) URL.revokeObjectURL(prev); return URL.createObjectURL(f); });
    setSignals((s) => ({ ...s, fallback: "true" }));
    setChallenge("captura");
  }

  async function openCamera() {
    setBusy("camera");
    setError(null);
    try {
      await loadModels();
      const video = videoRef.current;
      if (!video) throw new Error("Vídeo no disponible");
      streamRef.current = await startCamera(video);
      setCam("on");
      setChallenge("rostro");
    } catch {
      setCam("no");
    } finally {
      setBusy(null);
    }
  }

  async function takeSelfie() {
    const video = videoRef.current;
    if (!video) return;
    setBusy("selfie");
    setError(null);
    try {
      const file = await captureJpeg(video);
      setSelfie(file);
      setSelfieUrl((prev) => { if (prev) URL.revokeObjectURL(prev); return URL.createObjectURL(file); });
      const next = { ...signals };
      if (anverso) {
        try {
          const d = await faceDistance(video, anverso);
          if (d !== null) next.descriptor_vs_documento = d.toFixed(2);
        } catch { /* sin comparación automática: decide la revisión humana */ }
      }
      setSignals(next);
      setChallenge("captura");
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se pudo capturar la selfie");
    } finally {
      setBusy(null);
    }
  }

  async function submit() {
    if (!anverso || !reverso || !selfie) return;
    setBusy("submit");
    setError(null);
    try {
      await api.idvStart(anverso, reverso, selfie, signals);
      setStatus(await api.idvStatus());
      setStep("intro");
      setAnverso(null);
      setReverso(null);
      setSelfie(null);
      setSelfieUrl((u) => { if (u) URL.revokeObjectURL(u); return null; });
      setSignals({});
      setChallenge("rostro");
      setAttempt(0);
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se pudo enviar la verificación");
      api.idvStatus().then(setStatus).catch(() => { /* el estado mostrado queda como estaba */ });
    } finally {
      setBusy(null);
    }
  }

  const st = STATUS_TEXT[status?.idv_status ?? "pending"] ?? STATUS_TEXT.pending;
  const canStart = status !== null && (status.idv_status === "pending" || status.idv_status === "rejected");

  return (
    <section className="card p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="font-semibold">Verificación de identidad</h3>
          <p className="mt-1 text-sm text-ink/60">
            Documento + prueba de vida. Lo revisa el equipo de supervisión; tus imágenes no se comparten con terceros.
          </p>
        </div>
        {status && <StatusBadge value={status.idv_status} />}
      </div>

      <div className={`mt-4 rounded-xl border p-4 ${st.box}`}>
        <p className="font-semibold">{st.title}</p>
        <p className="mt-1 text-sm">{st.text}</p>
        {status?.reason && <p className="mt-1 text-sm font-medium">Motivo: {status.reason}</p>}
        {status?.decided_at && (
          <p className="mt-1 text-xs opacity-80">Última actualización: {fmtDate(status.decided_at)}</p>
        )}
      </div>

      {statusError ? (
        <div className="mt-3"><ErrorNote message={statusError} /></div>
      ) : !status ? (
        <p className="mt-3 text-sm text-ink/60">Cargando estado…</p>
      ) : step === "intro" && canStart ? (
        <button
          className="btn-primary mt-4"
          onClick={() => { setStep("documento"); setError(null); }}
        >
          {status.idv_status === "rejected" ? "Intentar de nuevo" : "Iniciar verificación"}
        </button>
      ) : null}

      {step === "documento" && (
        <div className="mt-4 space-y-3">
          <p className="text-sm text-ink/70">
            Toma fotos nítidas de ambos lados de tu cédula (JPG o PNG, hasta {MAX_IMAGE_MB} MB cada una).
          </p>
          <div className="grid gap-3 md:grid-cols-2">
            <div className="rounded-xl border border-brand-100 p-3">
              <p className="text-sm font-medium">Anverso (frente)</p>
              <button type="button" className="btn-ghost mt-2" disabled={busy !== null}
                onClick={() => anversoRef.current?.click()}>
                {anverso ? "Reemplazar foto" : "Elegir o tomar foto"}
              </button>
              <p className="mt-1 truncate text-xs text-ink/60">
                {anverso ? `${anverso.name} · ${Math.round(anverso.size / 1024)} KB` : "Sin foto"}
              </p>
            </div>
            <div className="rounded-xl border border-brand-100 p-3">
              <p className="text-sm font-medium">Reverso (dorso)</p>
              <button type="button" className="btn-ghost mt-2" disabled={busy !== null}
                onClick={() => reversoRef.current?.click()}>
                {reverso ? "Reemplazar foto" : "Elegir o tomar foto"}
              </button>
              <p className="mt-1 truncate text-xs text-ink/60">
                {reverso ? `${reverso.name} · ${Math.round(reverso.size / 1024)} KB` : "Sin foto"}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <button className="btn-ghost" onClick={() => setStep("intro")}>Cancelar</button>
            <button
              className="btn-primary"
              disabled={!anverso || !reverso}
              onClick={() => { setStep("vida"); setError(null); }}
            >
              Continuar con la prueba de vida
            </button>
          </div>
        </div>
      )}

      {error && step !== "intro" && (
        <div className="mt-3"><ErrorNote message={error} /></div>
      )}

      {step === "vida" && (
        <div className="mt-4 space-y-3">
          {/* El vídeo permanece montado durante todo el paso (startCamera hace play() sobre este
              nodo); solo se hace visible con la cámara activa. */}
          <video
            ref={videoRef}
            playsInline
            muted
            className={`mx-auto aspect-[4/3] w-full max-w-sm rounded-xl border border-brand-100 bg-black object-cover ${
              cam === "on" ? "" : "opacity-0"
            }`}
          />
          <p className="text-sm font-medium">{CHALLENGE_TEXT[challenge].order}</p>
          <p className="text-sm text-ink/70">{CHALLENGE_TEXT[challenge].text}</p>

          {cam === "on" && challenge !== "captura" && (
            <ul className="flex flex-wrap gap-2 text-xs">
              {(["face", "blink", "turn"] as const).map((k) => (
                <li
                  key={k}
                  className={`rounded-full border px-2 py-0.5 ${
                    signals[k] === "true" ? "border-green-200 bg-green-50 text-ok" : "border-brand-100 text-ink/50"
                  }`}
                >
                  {signals[k] === "true" ? "✓" : "○"} {signalLabel(k)}
                </li>
              ))}
            </ul>
          )}

          {cam === "off" && (
            <div className="flex flex-wrap gap-2">
              <button className="btn-primary" disabled={busy !== null} onClick={openCamera}>
                {busy === "camera" ? "Activando cámara…" : "Activar cámara"}
              </button>
              <button type="button" className="btn-ghost" disabled={busy !== null}
                onClick={() => selfieInputRef.current?.click()}>
                Usar una selfie desde archivo
              </button>
            </div>
          )}

          {cam === "no" && (
            <div className="space-y-2">
              <p className="text-sm text-ink/70">
                No pudimos acceder a la cámara. Puedes continuar con una selfie desde archivo.
              </p>
              <div className="flex flex-wrap gap-2">
                <button type="button" className="btn-primary" disabled={busy !== null}
                  onClick={() => selfieInputRef.current?.click()}>
                  Elegir selfie desde archivo
                </button>
                <button className="btn-ghost" disabled={busy !== null} onClick={openCamera}>
                  Probar la cámara de nuevo
                </button>
              </div>
            </div>
          )}

          {challenge === "captura" && (
            <div className="space-y-3">
              {selfieUrl && (
                <img src={selfieUrl} alt="Selfie capturada"
                  className="h-24 w-24 rounded-xl border border-brand-100 object-cover" />
              )}
              <div className="flex flex-wrap gap-2">
                {cam === "on" && (
                  <button className="btn-ghost" disabled={busy !== null} onClick={takeSelfie}>
                    {busy === "selfie" ? "Capturando…" : selfie ? "Volver a capturar" : "Tomar selfie"}
                  </button>
                )}
                <button className="btn-primary" disabled={!selfie || busy !== null}
                  onClick={() => { setStep("confirmar"); setError(null); }}>
                  Continuar
                </button>
              </div>
            </div>
          )}

          {error && cam === "on" && (
            <button className="btn-ghost" onClick={() => { setAttempt((a) => a + 1); setError(null); }}>
              Reintentar
            </button>
          )}

          <button className="btn-ghost" onClick={() => setStep("documento")}>Volver</button>
        </div>
      )}

      {step === "confirmar" && (
        <div className="mt-4 space-y-3">
          <p className="text-sm text-ink/70">
            Revisa que todo se lea bien antes de enviar: el equipo de supervisión verá estas capturas y las señales de vida.
          </p>
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="rounded-xl border border-brand-100 p-3">
              <p className="text-xs font-medium text-ink/60">Anverso</p>
              <p className="mt-1 truncate text-sm">{anverso?.name ?? "Sin foto"}</p>
            </div>
            <div className="rounded-xl border border-brand-100 p-3">
              <p className="text-xs font-medium text-ink/60">Reverso</p>
              <p className="mt-1 truncate text-sm">{reverso?.name ?? "Sin foto"}</p>
            </div>
            <div className="rounded-xl border border-brand-100 p-3">
              <p className="text-xs font-medium text-ink/60">Selfie</p>
              {selfieUrl ? (
                <img src={selfieUrl} alt="Selfie a enviar"
                  className="mt-1 h-16 w-16 rounded-lg border border-brand-100 object-cover" />
              ) : (
                <p className="mt-1 text-sm">Sin foto</p>
              )}
            </div>
          </div>
          {Object.keys(signals).length > 0 && (
            <ul className="space-y-1 text-sm text-ink/70">
              {Object.entries(signals).map(([k, v]) => (
                <li key={k}>
                  {signalLabel(k)}: <span className="font-medium">{v === "true" ? "sí" : v}</span>
                </li>
              ))}
            </ul>
          )}
          <div className="flex flex-wrap gap-2">
            <button className="btn-ghost" onClick={() => setStep("vida")}>Volver</button>
            <button className="btn-primary" disabled={busy !== null} onClick={submit}>
              {busy === "submit" ? "Enviando…" : "Enviar verificación"}
            </button>
          </div>
        </div>
      )}

      {/* Entradas de archivo ocultas: las abren los botones mediante refs. */}
      <input ref={anversoRef} type="file" accept="image/jpeg,image/png" className="hidden"
        onChange={pickImage(setAnverso)} />
      <input ref={reversoRef} type="file" accept="image/jpeg,image/png" className="hidden"
        onChange={pickImage(setReverso)} />
      <input ref={selfieInputRef} type="file" accept="image/jpeg,image/png" className="hidden"
        onChange={pickSelfieFile} />
    </section>
  );
}