// Capture product screenshots (2x) from a running Servix app via the Chrome DevTools protocol.
// Creates its own workspace, reads supplied sample conversations through the REAL pipeline,
// then captures cockpit and landing views. Usage: node scripts/capture_screens.mjs <baseUrl> <outDir>
import { spawn } from "node:child_process";
import { mkdtempSync, mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const BASE = process.argv[2] || "http://localhost:4173";
const OUT = process.argv[3] || "reports/screens";
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const PORT = 9334;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
mkdirSync(OUT, { recursive: true });

const chrome = spawn(CHROME, ["--headless=new", `--remote-debugging-port=${PORT}`, "--hide-scrollbars",
  `--user-data-dir=${mkdtempSync(join(tmpdir(), "servix-cap-"))}`, "--no-first-run", "about:blank"], { stdio: "ignore" });
let ws, id = 0;
const pending = new Map();
for (let i = 0; i < 50 && !ws; i++) {
  try {
    const t = await (await fetch(`http://127.0.0.1:${PORT}/json/new?about:blank`, { method: "PUT" })).json();
    ws = new WebSocket(t.webSocketDebuggerUrl);
    await new Promise((ok, bad) => { ws.onopen = ok; ws.onerror = bad; });
  } catch { ws = undefined; await sleep(200); }
}
ws.onmessage = (m) => { const d = JSON.parse(m.data); if (d.id && pending.has(d.id)) { pending.get(d.id)(d); pending.delete(d.id); } };
const send = (method, params = {}) => new Promise((ok) => { const i = ++id; pending.set(i, ok); ws.send(JSON.stringify({ id: i, method, params })); });
const js = async (e) => (await send("Runtime.evaluate", { expression: e, awaitPromise: true, returnByValue: true })).result?.result?.value;
async function size(w, h) { await send("Emulation.setDeviceMetricsOverride", { width: w, height: h, deviceScaleFactor: 2, mobile: false }); }
async function go(p, wait = 1800) { await send("Page.navigate", { url: BASE + p }); await sleep(wait); }
async function shot(name) {
  const r = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: false });
  writeFileSync(join(OUT, `${name}.png`), Buffer.from(r.result.data, "base64"));
  console.log("captured", name);
}

await send("Page.enable"); await send("Runtime.enable");
await size(1440, 900);
await go("/app/inbox");
await js(`localStorage.setItem("servix.tour.v1","done"); localStorage.setItem("servix.inbox.details","open"); true`);

// Empty workspace first.
await go("/app/inbox"); await shot("c_empty_inbox");
// Tour step (spotlight on Browse conversations).
await js(`localStorage.removeItem("servix.tour.v1"); true`);
await go("/app/inbox", 1500);
await js(`[...document.querySelectorAll("button")].find(b => b.textContent.trim() === "Next")?.click(); true`); await sleep(500);
await shot("c_tour");
await js(`[...document.querySelectorAll("button")].find(b => b.textContent.includes("Skip tour"))?.click(); localStorage.setItem("servix.tour.v1","done"); true`);

// Read supplied samples through the real pipeline (paced for the 8/minute preview limit).
const ids = {};
for (const ex of ["D040", "D021", "D029", "D014", "D044", "D001", "D039", "D060", "D047", "D015", "D045", "D042", "D052", "D017"]) {
  for (let attempt = 0; attempt < 6; attempt++) {
    const r = await js(`fetch("/api/samples/${ex}", {method:"POST", headers:{"X-Servix-Workspace": localStorage.getItem("servix.workspace.v1")}})
      .then(async x => ({status: x.status, body: await x.json()}))`);
    if (r.status === 200 && r.body.record) {
      ids[ex] = r.body.conversation.thread_id;
      // Marketing screenshots should show an AI reading: if the provider failed and safe rules were used, read once more.
      let mode = r.body.record.trace.mode;
      for (let k = 0; k < 2 && mode !== "llm"; k++) {
        await sleep(8000);
        const again = await js(`fetch("/api/process", {method:"POST", headers:{"Content-Type":"application/json","X-Servix-Workspace": localStorage.getItem("servix.workspace.v1")}, body: JSON.stringify({thread_id: "${ex}"})})
          .then(async x => x.ok ? (await x.json()).trace.mode : "error")`);
        mode = again; console.log("re-read", ex, mode);
      }
      console.log("added", ex, mode); break;
    }
    console.log("retry", ex, r.status); await sleep(12000);
  }
}

// Sales follow-up statuses set by an "advisor" so the Sales page shows the pipeline (workspace-only state).
for (const [tid, status] of [["D015", "follow_up"], ["D045", "reviewed"]]) {
  await js(`fetch("/api/sales/${tid}", {method:"POST", headers:{"Content-Type":"application/json","X-Servix-Workspace": localStorage.getItem("servix.workspace.v1")}, body: JSON.stringify({status: "${status}"})}).then(x => x.status)`);
}
await go(`/app/inbox/${ids.D040}`, 2500); await shot("c_inbox");
await go(`/app/inbox/${ids.D001}`, 2500); await shot("c_confirmed");
await go(`/app/inbox/${ids.D044}?open=requested_slot,vehicle`, 2500); await shot("c_evidence");
await go(`/app/inbox/${ids.D021}`, 2500); await shot("c_urgent_ticket");
for (const [p, n] of [["/app/overview", "c_overview"], ["/app/appointments", "c_appointments"], ["/app/escalations", "c_urgent"],
  ["/app/sales", "c_sales"], ["/app/samples/D040", "c_samples"], ["/app/activity", "c_activity"]]) {
  await go(p, 2000); await shot(n);
}
for (const [p, n] of [["/", "l_hero"], ["/privacy", "p_privacy"], ["/help", "p_help"]]) { await go(p, 2000); await shot(n); }
await size(1440, 8200); await go("/", 2500);
await js(`document.querySelectorAll(".reveal,.reveal-shot").forEach(e => e.classList.add("is-visible")); true`); await sleep(1500);
await shot("l_full");
ws.close(); chrome.kill();
