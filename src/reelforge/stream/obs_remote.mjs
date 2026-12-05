#!/usr/bin/env node
// obs_remote.mjs — empire live-ops steering wheel for OBS (obs-websocket v5, no deps).
// Usage:
//   node obs_remote.mjs status            version + current scene
//   node obs_remote.mjs scene "BRB"       switch program scene
//   node obs_remote.mjs replay            save replay-buffer (must be enabled in OBS)
//   node obs_remote.mjs marker "near miss"  append a wall-clock clip marker
//   node obs_remote.mjs watch             log live events (scene changes etc.)
// Env: OBS_WS_URL (default ws://127.0.0.1:4455), OBS_WS_PASSWORD (if auth enabled).
// Exit codes: 3 OBS_UNREACHABLE · 4 NODE_NO_WEBSOCKET (need Node >= 22) · 5 command failed.

import { appendFileSync, mkdirSync } from "node:fs";
import { createHash } from "node:crypto";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const WS_URL = process.env.OBS_WS_URL || "ws://127.0.0.1:4455";
const PASSWORD = process.env.OBS_WS_PASSWORD || "";
const MARKERS = resolve(dirname(fileURLToPath(import.meta.url)), "../../data/stream/markers.jsonl");

if (typeof WebSocket === "undefined") {
  console.error("NODE_NO_WEBSOCKET: global WebSocket missing — use Node >= 22");
  process.exit(4);
}

const sha256hex = (s) => createHash("sha256").update(s, "utf8").digest("hex");
const b64 = (s) => Buffer.from(s, "utf8").toString("base64");

function connect() {
  return new Promise((resolveWs, rejectWs) => {
    const ws = new WebSocket(WS_URL);
    const timer = setTimeout(() => { try { ws.close(); } catch {} rejectWs(new Error("timeout")); }, 4000);
    ws.onopen = () => { clearTimeout(timer); resolveWs(ws); };
    ws.onerror = () => { clearTimeout(timer); rejectWs(new Error("connection failed")); };
  });
}

function identify(ws, hello) {
  const msg = { op: 1, rpcVersion: 1 };
  const auth = hello?.authentication;
  if (auth?.challenge && auth?.salt) {
    // obs-websocket v5: base64(sha256(base64(sha256(password+salt)) + challenge))
    const secret = b64(sha256hex(PASSWORD + auth.salt));
    msg.authentication = b64(sha256hex(secret + auth.challenge));
  }
  if (process.argv[2] === "watch") msg.eventSubscriptions = 31; // All
  ws.send(JSON.stringify(msg));
}

let reqSeq = 0;
const pending = new Map();

function rpc(ws, requestType, requestData = {}) {
  return new Promise((res, rej) => {
    const requestId = `rf${++reqSeq}`;
    pending.set(requestId, { res, rej });
    ws.send(JSON.stringify({ op: 6, requestType, requestId, requestData }));
    setTimeout(() => { if (pending.has(requestId)) { pending.delete(requestId); rej(new Error(`${requestType} timeout`)); } }, 6000);
  });
}

async function main() {
  const [, , cmd, ...rest] = process.argv;
  if (!cmd) {
    console.error("usage: obs_remote.mjs status|scene <name>|replay|marker \"<note>\"|watch");
    process.exit(2);
  }
  if (cmd === "marker") {
    mkdirSync(dirname(MARKERS), { recursive: true });
    appendFileSync(MARKERS, JSON.stringify({
      wall_ts: new Date().toISOString(), offset_s: null,
      note: (rest[0] || "marked from OBS"), source: "obs",
    }) + "\n");
    console.log("MARKED (wall-clock — mapped to VOD offset after the stream)");
    return;
  }

  let ws;
  try {
    ws = await connect();
  } catch {
    console.error(`OBS_UNREACHABLE: ${WS_URL} (start OBS, enable Tools→WebSocket Server Settings)`);
    process.exit(3);
  }
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.op === 0) identify(ws, m.d);
    else if (m.op === 2) onIdentified(cmd, rest, ws).catch(fail);
    else if (m.op === 5) console.log(`EVENT ${m.d?.eventType} ${m.d?.eventData?.sceneName || ""}`.trim());
    else if (m.op === 7) {
      const p = pending.get(m.d?.requestId);
      if (p) {
        pending.delete(m.d?.requestId);
        m.d?.requestStatus?.ok ? p.res(m.d.responseData) : p.rej(new Error(m.d?.requestStatus?.comment || "rpc failed"));
      }
    }
  };

  const hang = (t) => new Promise((r) => setTimeout(r, t));
  await hang(8_6400_000); // keep socket alive for watch; commands exit themselves
}

async function onIdentified(cmd, rest, ws) {
  switch (cmd) {
    case "status": {
      const v = await rpc(ws, "GetVersion");
      const s = await rpc(ws, "GetSceneList");
      console.log(`OBS ${v.obsVersion} · scene: ${s.currentProgramSceneName} · scenes: ${s.scenes.map((x) => x.sceneName).join(", ")}`);
      process.exit(0);
    }
    case "scene":
      await rpc(ws, "SetCurrentProgramScene", { sceneName: rest[0] });
      console.log(`SCENE → ${rest[0]}`);
      process.exit(0);
    case "replay":
      await rpc(ws, "SaveReplayBuffer");
      console.log("REPLAY SAVED");
      process.exit(0);
    case "watch":
      console.log("WATCHING (ctrl-c to stop)…");
      return; // stay alive
    default:
      console.error(`unknown command: ${cmd}`);
      process.exit(2);
  }
}

function fail(e) {
  console.error(`OBS_COMMAND_FAILED: ${e.message}`);
  process.exit(5);
}

main().catch((e) => { console.error(`FATAL: ${e.message}`); process.exit(5); });
