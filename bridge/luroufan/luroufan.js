// Zero-dependency browser SDK for luroufan-tts v4 (Taiwan Mandarin + English bilingual, 100% client-side WebAssembly).
// Usage:
//   import { speak, synthesize, preload, stop } from "https://luroufan-tts.jakevin.uk/luroufan.js";
//   await speak("今天下午兩點有 AI meeting，記得開 Wi-Fi 測試 live demo！");
//   await speak("Good morning!", { voice: "luroufan_boy" });
import { rest, rested, wav } from "./reading.js";

const DEFAULT_BASE = new URL("./", import.meta.url).href;
const CACHE_NAME = "luroufan-tts";

// Probe for WebAssembly relaxed SIMD support.
const RELAXED_SIMD = WebAssembly.validate(new Uint8Array([
  0, 97, 115, 109, 1, 0, 0, 0, 1, 5, 1, 96, 0, 1, 123, 3, 2, 1, 0, 10, 15, 1, 13, 0,
  65, 1, 253, 15, 65, 2, 253, 15, 253, 128, 2, 11,
]));

const engines = new Map(); // baseUrl -> Promise<engine>
let audioContext = null;
let activeSources = [];
let activeRun = 0;

function normalizeBase(baseUrl) {
  const raw = baseUrl ?? DEFAULT_BASE;
  return raw.endsWith("/") ? raw : `${raw}/`;
}

const openCache = async () => globalThis.caches?.open(CACHE_NAME).catch(() => null);

async function fetchBytes(url, received) {
  const cache = await openCache();
  let response = await cache?.match(url);
  if (!response) {
    response = await fetch(url);
    if (!response.ok) throw new Error(`${url}: HTTP ${response.status}`);
    cache?.put(url, response.clone()).catch(() => {});
  }
  if (!response.body?.getReader) {
    const buf = new Uint8Array(await response.arrayBuffer());
    received?.(buf.length);
    return buf;
  }
  const chunks = [];
  let length = 0;
  for (const reader = response.body.getReader(); ;) {
    const { done, value } = await reader.read();
    if (done) break;
    chunks.push(value);
    received?.((length += value.length));
  }
  const bytes = new Uint8Array(length);
  let at = 0;
  for (const chunk of chunks) {
    bytes.set(chunk, at);
    at += chunk.length;
  }
  return bytes;
}

async function pruneOldCache(base, keepUrls) {
  const cache = await openCache();
  if (!cache) return;
  const keep = new Set(keepUrls);
  for (const request of await cache.keys()) {
    if (request.url.startsWith(base) && !keep.has(request.url)) {
      await cache.delete(request);
    }
  }
}

function addTrunk(engine, bytes) {
  const at = engine.mod.reserve(bytes.length);
  new Uint8Array(engine.mod.wasm_memory().buffer, at, bytes.length).set(bytes);
  return engine.core.load_voice();
}

function addFilm(engine, bytes) {
  const idx = engine.core.load_film(bytes);
  engine.core.speak_with_film(["<bos>", "a", "<eos>"], new Uint8Array([0, 1, 0]), engine.trunkPlace, idx, 1, 0, 0).free();
  return idx;
}

function addVoice(engine, bytes) {
  const place = addTrunk(engine, bytes);
  engine.core.speak(["<bos>", "a", "<eos>"], new Uint8Array([0, 1, 0]), place, 0, 1, 0, 0).free();
  return place;
}

async function loadEngine(base, onProgress) {
  const filesUrl = new URL("files.json", base).href;
  const files = await (await fetch(filesUrl, { cache: "no-cache" })).json();
  const { glue, wasm } = files[RELAXED_SIMD ? "relaxed" : "simd"];
  const yomiUrl = new URL(files.yomi.name, base).href;
  const wasmUrl = new URL(wasm.name, base).href;
  const glueUrl = new URL(glue, base).href;
  const voice0Url = new URL(files.voices[0].file.name, base).href;

  if (files.trunk) {
    const trunkUrl = new URL(files.trunk.name, base).href;
    const wanted = [
      { url: wasmUrl, size: wasm.size },
      { url: yomiUrl, size: files.yomi.size },
      { url: trunkUrl, size: files.trunk.size },
      { url: voice0Url, size: files.voices[0].file.size },
    ];
    const total = wanted.reduce((sum, item) => sum + item.size, 0);
    const got = wanted.map(() => 0);
    const [code, yomiBytes, trunkBytes, film0Bytes] = await Promise.all(
      wanted.map((item, i) => fetchBytes(item.url, (length) => {
        got[i] = length;
        const loaded = got.reduce((a, b) => a + b, 0);
        onProgress?.({ loaded, total, progress: total ? Math.min(1, loaded / total) : 1 });
      }))
    );
    const mod = await import(glueUrl);
    await mod.default({ module_or_path: code });
    const core = new mod.LuroufanEngine();
    core.load_yomi(yomiBytes);
    const engine = {
      base,
      mod,
      core,
      files,
      trunkPlace: null,
      models: new Map(),
      films: new Map(),
      sampleRate: core.sample_rate(),
      hop: core.hop(),
      voices: files.voices.map((v) => v.voice),
    };
    engine.trunkPlace = addTrunk(engine, trunkBytes);
    engine.films.set(voice0Url, Promise.resolve(addFilm(engine, film0Bytes)));
    const allUrls = [wasmUrl, yomiUrl, trunkUrl, ...files.voices.map((v) => new URL(v.file.name, base).href)];
    pruneOldCache(base, allUrls).catch(() => {});
    return engine;
  }

  const wanted = [
    { url: wasmUrl, size: wasm.size },
    { url: yomiUrl, size: files.yomi.size },
    { url: voice0Url, size: files.voices[0].file.size },
  ];
  const total = wanted.reduce((sum, item) => sum + item.size, 0);
  const got = wanted.map(() => 0);
  const [code, yomiBytes, voiceBytes] = await Promise.all(
    wanted.map((item, i) => fetchBytes(item.url, (length) => {
      got[i] = length;
      const loaded = got.reduce((a, b) => a + b, 0);
      onProgress?.({ loaded, total, progress: total ? Math.min(1, loaded / total) : 1 });
    }))
  );
  const mod = await import(glueUrl);
  await mod.default({ module_or_path: code });
  const core = new mod.LuroufanEngine();
  core.load_yomi(yomiBytes);
  const engine = {
    base,
    mod,
    core,
    files,
    trunkPlace: null,
    models: new Map(),
    films: new Map(),
    sampleRate: core.sample_rate(),
    hop: core.hop(),
    voices: files.voices.map((v) => v.voice),
  };
  engine.models.set(voice0Url, Promise.resolve(addVoice(engine, voiceBytes)));
  const allUrls = [wasmUrl, yomiUrl, ...files.voices.map((v) => new URL(v.file.name, base).href)];
  pruneOldCache(base, allUrls).catch(() => {});
  return engine;
}

async function getEngine(baseUrl, onProgress) {
  const base = normalizeBase(baseUrl);
  if (!engines.has(base)) {
    const promise = loadEngine(base, onProgress).catch((error) => {
      engines.delete(base);
      throw error;
    });
    engines.set(base, promise);
  }
  return await engines.get(base);
}

function resolveVoiceEntry(engine, voice = 0) {
  if (typeof voice === "string") {
    const found = engine.files.voices.find((v) => v.voice === voice);
    if (found) return found;
  }
  return engine.files.voices[Number(voice) || 0] ?? engine.files.voices[0];
}

async function getVoiceHandle(engine, voice = 0) {
  const entry = resolveVoiceEntry(engine, voice);
  const url = new URL(entry.file.name, engine.base).href;
  if (entry.film) {
    if (!engine.films.has(url)) {
      const promise = fetchBytes(url)
        .then((bytes) => addFilm(engine, bytes))
        .catch((error) => {
          engine.films.delete(url);
          throw error;
        });
      engine.films.set(url, promise);
    }
    return { film: true, place: engine.trunkPlace, filmIndex: await engine.films.get(url), who: entry.who };
  }
  if (!engine.models.has(url)) {
    const promise = fetchBytes(url)
      .then((bytes) => addVoice(engine, bytes))
      .catch((error) => {
        engine.models.delete(url);
        throw error;
      });
    engine.models.set(url, promise);
  }
  return { film: false, place: await engine.models.get(url), filmIndex: null, who: entry.who };
}

function concatAudio(parts) {
  const total = parts.reduce((sum, part) => sum + part.length, 0);
  const out = new Float32Array(total);
  let at = 0;
  for (const part of parts) {
    out.set(part, at);
    at += part.length;
  }
  return out;
}

/**
 * Downloads and initializes the WebAssembly model (cached in Cache API after first visit).
 */
export async function preload({ baseUrl, onProgress } = {}) {
  const engine = await getEngine(baseUrl, onProgress);
  return { voices: [...engine.voices], sampleRate: engine.sampleRate, hop: engine.hop };
}

/**
 * Synthesizes Taiwan Mandarin / English / code-switched speech and returns PCM Float32Array + downloadable WAV Blob.
 */
export async function synthesize(text, { speed = 1, pitch = 0, voice = 0, baseUrl, onProgress } = {}) {
  const clean = String(text ?? "").trim();
  const engine = await getEngine(baseUrl, onProgress);
  if (!clean) {
    const empty = new Float32Array(0);
    return { audio: empty, sampleRate: engine.sampleRate, duration: 0, wav: wav([], engine.sampleRate) };
  }
  const handle = await getVoiceHandle(engine, voice);
  const sentences = JSON.parse(engine.core.read(clean));
  const pitchRad = (Number(pitch) * Math.LN2) / 12;
  const spd = Number(speed);
  const parts = [];

  for (const [i, sentence] of sentences.entries()) {
    const effSpeed = Math.max(0.25, Math.min(4.0, spd * (sentence.default_speed ?? 1.0)));
    const speech = handle.film
      ? engine.core.speak_with_film(sentence.symbols, Uint8Array.from(sentence.tones), handle.place, handle.filmIndex, effSpeed, pitchRad, 0)
      : engine.core.speak(sentence.symbols, Uint8Array.from(sentence.tones), handle.place, handle.who, effSpeed, pitchRad, 0);
    const raw = speech.audio();
    speech.free();
    const gap = rest(clean, sentence, sentences[i + 1]) / effSpeed;
    parts.push(rested(raw, gap, engine.sampleRate, engine.hop));
  }

  const audio = concatAudio(parts);
  return {
    audio,
    sampleRate: engine.sampleRate,
    duration: audio.length / engine.sampleRate,
    wav: wav(parts, engine.sampleRate),
  };
}

/**
 * Stops any ongoing playback started by speak().
 */
export function stop() {
  activeRun++;
  for (const source of activeSources) {
    try { source.stop(); } catch { /* already stopped */ }
  }
  activeSources = [];
}

/**
 * Synthesizes and plays speech immediately via Web Audio API.
 * Call inside a user gesture (click/tap) so browser autoplay policies allow playback.
 */
export async function speak(text, { speed = 1, pitch = 0, voice = 0, baseUrl, onProgress } = {}) {
  const clean = String(text ?? "").trim();
  if (!clean) return { duration: 0, sampleRate: 24000, stopped: false };

  const AudioCtx = globalThis.AudioContext ?? globalThis.webkitAudioContext;
  if (!AudioCtx) throw new Error("Web Audio API is not available in this environment.");
  audioContext ??= new AudioCtx();
  const resumePromise = audioContext.state === "suspended" ? audioContext.resume() : Promise.resolve();

  stop();
  const runId = activeRun;
  const engine = await getEngine(baseUrl, onProgress);
  await resumePromise;
  if (runId !== activeRun) return { duration: 0, sampleRate: engine.sampleRate, stopped: true };

  const handle = await getVoiceHandle(engine, voice);
  if (runId !== activeRun) return { duration: 0, sampleRate: engine.sampleRate, stopped: true };

  const sentences = JSON.parse(engine.core.read(clean));
  const pitchRad = (Number(pitch) * Math.LN2) / 12;
  const spd = Number(speed);
  let nextStart = 0;
  let totalSamples = 0;

  for (const [i, sentence] of sentences.entries()) {
    if (runId !== activeRun) return { duration: totalSamples / engine.sampleRate, sampleRate: engine.sampleRate, stopped: true };
    const effSpeed = Math.max(0.25, Math.min(4.0, spd * (sentence.default_speed ?? 1.0)));
    const speech = handle.film
      ? engine.core.speak_with_film(sentence.symbols, Uint8Array.from(sentence.tones), handle.place, handle.filmIndex, effSpeed, pitchRad, 0)
      : engine.core.speak(sentence.symbols, Uint8Array.from(sentence.tones), handle.place, handle.who, effSpeed, pitchRad, 0);
    const raw = speech.audio();
    speech.free();
    const gap = rest(clean, sentence, sentences[i + 1]) / effSpeed;
    const audio = rested(raw, gap, engine.sampleRate, engine.hop);

    const buffer = audioContext.createBuffer(1, audio.length, engine.sampleRate);
    buffer.copyToChannel(audio, 0);
    const source = audioContext.createBufferSource();
    source.buffer = buffer;
    source.connect(audioContext.destination);
    const startAt = Math.max(audioContext.currentTime + 0.05, nextStart);
    nextStart = startAt + buffer.duration;
    totalSamples += audio.length;
    activeSources.push(source);
    source.onended = () => {
      activeSources = activeSources.filter((s) => s !== source);
    };
    source.start(startAt);

    if (i + 1 < sentences.length) {
      await new Promise((resolve) => setTimeout(resolve, 0));
    }
  }

  return { duration: totalSamples / engine.sampleRate, sampleRate: engine.sampleRate, stopped: false };
}

const LuroufanTTS = { preload, synthesize, speak, stop };
if (typeof globalThis !== "undefined") {
  globalThis.LuroufanTTS = LuroufanTTS;
}
export default LuroufanTTS;
