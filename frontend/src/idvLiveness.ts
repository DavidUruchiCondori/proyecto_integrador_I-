/**
 * Prueba de vida en el navegador con face-api (modelos locales en /public/models):
 * detección de rostro (SSD MobileNet), puntos faciales (68) para el parpadeo y el
 * giro, y descriptores de rostro para comparar la selfie con la foto del documento.
 * Todo corre en el dispositivo: los fotogramas jamás se envían a ningún servidor;
 * al final solo viajan las capturas elegidas y las señales declaradas (p. ej. blink=true).
 */
import * as faceapi from "@vladmandic/face-api";

let modelsPromise: Promise<void> | null = null;

/** Carga una sola vez los modelos locales (detección, landmarks 68 y reconocimiento). */
export function loadModels(): Promise<void> {
  modelsPromise ??= (async () => {
    // El backend de tfjs se inicializa por sí solo al cargar los pesos; no hace falta tf.ready().
    await Promise.all([
      faceapi.nets.ssdMobilenetv1.loadFromUri("/models"),
      faceapi.nets.faceLandmark68Net.loadFromUri("/models"),
      faceapi.nets.faceRecognitionNet.loadFromUri("/models"),
    ]);
  })();
  return modelsPromise;
}

export async function startCamera(video: HTMLVideoElement): Promise<MediaStream> {
  const stream = await navigator.mediaDevices.getUserMedia({
    video: { facingMode: "user", width: { ideal: 640 }, height: { ideal: 480 } },
    audio: false,
  });
  video.srcObject = stream;
  await video.play();
  return stream;
}

export function stopCamera(stream: MediaStream | null): void {
  stream?.getTracks().forEach((t) => t.stop());
}

/** Fotograma actual del vídeo como JPEG listo para enviar al backend. */
export async function captureJpeg(video: HTMLVideoElement): Promise<File> {
  if (!video.videoWidth) throw new Error("La cámara aún no está lista; espera un instante e inténtalo de nuevo");
  const canvas = document.createElement("canvas");
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  canvas.getContext("2d")?.drawImage(video, 0, 0, canvas.width, canvas.height);
  const blob = await new Promise<Blob | null>((res) => canvas.toBlob(res, "image/jpeg", 0.9));
  if (!blob) throw new Error("No se pudo capturar la imagen");
  return new File([blob], "selfie.jpg", { type: "image/jpeg" });
}

/** Etiquetas legibles de las señales de prueba de vida (el supervisor las ve tal cual). */
export const SIGNAL_LABELS: Record<string, string> = {
  face: "Rostro presente",
  blink: "Parpadeo detectado",
  turn: "Giro de cabeza",
  descriptor_vs_documento: "Distancia facial respecto al documento",
  fallback: "Selfie cargada desde archivo (sin cámara)",
};

export const signalLabel = (k: string) => SIGNAL_LABELS[k] ?? k;

// --- Detección y umbrales ---------------------------------------------------

const EAR_CLOSED = 0.19; // ojo cerrado (relación de aspecto por debajo de este valor)
const EAR_OPEN = 0.23; // ojo vuelto a abrir
const TURN_RATIO = 0.09; // desplazamiento de la nariz respecto a la línea de los ojos

const dist = (a: faceapi.Point, b: faceapi.Point) => Math.hypot(a.x - b.x, a.y - b.y);

/** Relación de aspecto del ojo con los índices estándar de los 68 puntos. */
function eyeAspect(p: faceapi.Point[]): number {
  const d = (i: number, j: number) => dist(p[i], p[j]);
  return (d(1, 5) + d(2, 4)) / (2 * d(0, 3));
}

async function detectFace(input: HTMLVideoElement | HTMLImageElement) {
  const res = await faceapi
    .detectSingleFace(input, new faceapi.SsdMobilenetv1Options({ minConfidence: 0.5 }))
    .withFaceLandmarks();
  return res ?? undefined;
}

export interface Watcher {
  /** true si la acción se completó; false si se canceló o venció el plazo. */
  done: Promise<boolean>;
  cancel(): void;
}

/** Patrón común: sondeo cada 120 ms con plazo; finish() resuelve una sola vez y limpia los temporizadores. */
function watch(timeoutMs: number, check: (finish: (ok: boolean) => void) => Promise<void>): Watcher {
  let timer = 0;
  let deadline = 0;
  let settled = false;
  let resolveDone!: (ok: boolean) => void;
  const done = new Promise<boolean>((r) => { resolveDone = r; });
  const finish = (ok: boolean) => {
    if (settled) return;
    settled = true;
    window.clearInterval(timer);
    window.clearTimeout(deadline);
    resolveDone(ok);
  };
  timer = window.setInterval(() => void check(finish).catch(() => { /* fotograma perdido: se reintenta */ }), 120);
  deadline = window.setTimeout(() => finish(false), timeoutMs);
  return { done, cancel: () => finish(false) };
}

/** Espera a que haya un rostro en cámara (paso 1) o vence el plazo. */
export function watchFace(video: HTMLVideoElement, timeoutMs = 30_000): Watcher {
  return watch(timeoutMs, async (finish) => {
    if (await detectFace(video)) finish(true);
  });
}

/** Espera un parpadeo completo (cerrar y volver a abrir el ojo) o vence el plazo. */
export function watchBlink(video: HTMLVideoElement, timeoutMs = 25_000): Watcher {
  let closed = false;
  return watch(timeoutMs, async (finish) => {
    const face = await detectFace(video);
    if (!face) return;
    const p = face.landmarks.positions;
    const ear = (eyeAspect(p.slice(36, 42)) + eyeAspect(p.slice(42, 48))) / 2;
    if (!closed && ear < EAR_CLOSED) closed = true;
    else if (closed && ear >= EAR_OPEN) finish(true);
  });
}

/** Espera un giro de cabeza: el punto de la nariz se aparta de la línea de los ojos. */
export function watchTurn(video: HTMLVideoElement, timeoutMs = 25_000): Watcher {
  let base: number | null = null;
  return watch(timeoutMs, async (finish) => {
    const face = await detectFace(video);
    if (!face) return;
    const p = face.landmarks.positions;
    const eyeMid = { x: (p[36].x + p[45].x) / 2, y: (p[36].y + p[45].y) / 2 };
    const eyeW = Math.hypot(p[45].x - p[36].x, p[45].y - p[36].y) || 1;
    const ratio = (p[30].x - eyeMid.x) / eyeW; // ~0 mirando al frente
    if (base === null) base = ratio;
    if (Math.abs(ratio - base) > TURN_RATIO) finish(true);
  });
}

/** Distancia euclídea entre el rostro de la cámara y el de una foto (menor = más parecido); null si no hay rostro. */
export async function faceDistance(video: HTMLVideoElement, photo: File): Promise<number | null> {
  const img = await loadImage(photo);
  const [a, b] = await Promise.all([detectDescriptor(video), detectDescriptor(img)]);
  if (!a || !b) return null;
  return faceapi.euclideanDistance(a, b);
}

async function detectDescriptor(input: HTMLVideoElement | HTMLImageElement): Promise<Float32Array | undefined> {
  const res = await faceapi
    .detectSingleFace(input, new faceapi.SsdMobilenetv1Options({ minConfidence: 0.5 }))
    .withFaceLandmarks()
    .withFaceDescriptor();
  return res?.descriptor ?? undefined;
}

function loadImage(file: File): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => { URL.revokeObjectURL(url); resolve(img); };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error("No se pudo leer la imagen")); };
    img.src = url;
  });
}