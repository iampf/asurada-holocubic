// luroufan-tts sidecar: persistent Node process running the official
// browser SDK (WASM) locally. Protocol: one JSON object per stdin line
// {"text": "..."} -> one JSON line on stdout {"wav_b64": "..."} or
// {"error": "..."}. Voice is fixed to luroufan_boy (Taiwan-accent,
// naturally deep male, F0 ~104 Hz).
//
// Assets (SDK js + WASM + GGUF models, ~9 MiB) live next to this file
// and are downloaded at image build time by fetch_assets.py with
// pinned sha256 checksums. Upstream: Jakevin/luroufan-tts, Apache-2.0
// (see LICENSE / NOTICE in this directory).
import { readFileSync } from "node:fs";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";

// Shim fetch for file:// so the browser SDK runs in Node. Returning
// body: null also sidesteps an SDK bug: fetchBytes only accumulates
// the byte length inside the optional onProgress callback, so with a
// streaming body and no callback it would build a zero-length buffer.
const realFetch = globalThis.fetch;
globalThis.fetch = async (url, opts) => {
  const u = String(url);
  if (u.startsWith("file://")) {
    const buf = readFileSync(fileURLToPath(u));
    return {
      ok: true,
      status: 200,
      body: null,
      arrayBuffer: async () =>
        buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength),
      json: async () => JSON.parse(buf.toString("utf8")),
      clone() { return this; },
    };
  }
  return realFetch(url, opts);
};

const baseUrl = new URL("./", import.meta.url).href;
const { preload, synthesize } = await import(new URL("./luroufan.js", import.meta.url).href);
await preload({ baseUrl });
process.stdout.write(JSON.stringify({ ready: true }) + "\n");

const rl = createInterface({ input: process.stdin });
for await (const line of rl) {
  if (!line.trim()) continue;
  try {
    const { text } = JSON.parse(line);
    const r = await synthesize(String(text ?? ""), {
      voice: "luroufan_boy",
      baseUrl,
    });
    const buf = Buffer.from(await r.wav.arrayBuffer());
    if (!buf.length) throw new Error("empty wav");
    process.stdout.write(
      JSON.stringify({ wav_b64: buf.toString("base64"),
                       sample_rate: r.sampleRate }) + "\n");
  } catch (err) {
    process.stdout.write(
      JSON.stringify({ error: String(err?.message ?? err) }) + "\n");
  }
}
