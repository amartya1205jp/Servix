// End-to-end UI tests: drives the locally installed Google Chrome through the DevTools protocol
// (Node's built-in WebSocket; no extra dependencies). Real clicks and keyboard.
//
// Usage: node scripts/ui_smoke.mjs [baseUrl=http://localhost:4173] [--label=name]
//   * Deterministic suite: run it against the test stack (scripts/ui_test_stack.py), where the AI
//     provider is scripted and mock-tools starts fresh each run. `make test-ui` does both.
//   * Live integration: run it against the Docker stack (real Gemini/Groq); `make test-ui-live`.
// On any failure it writes the assertion, browser console, failed requests and a screenshot to
// reports/local/ui-runs/<timestamp>/ (gitignored) and exits non-zero. Nothing is skipped.
import { spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const BASE = process.argv.slice(2).find((a) => !a.startsWith("--")) || "http://localhost:4173";
const LABEL = (process.argv.find((a) => a.startsWith("--label=")) || "--label=run").slice(8);
const RUN_DIR = join("reports", "local", "ui-runs", `${new Date().toISOString().replace(/[:.]/g, "-")}-${LABEL}`);
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const PORT = 9333;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const chrome = spawn(CHROME, ["--headless=new", `--remote-debugging-port=${PORT}`, "--window-size=1440,900",
  `--user-data-dir=${mkdtempSync(join(tmpdir(), "servix-ui-"))}`, "--no-first-run", "about:blank"], { stdio: "ignore" });

let ws, id = 0;
const pending = new Map();
async function connect() {
  for (let i = 0; i < 50; i++) {
    try {
      const t = await (await fetch(`http://127.0.0.1:${PORT}/json/new?about:blank`, { method: "PUT" })).json();
      ws = new WebSocket(t.webSocketDebuggerUrl);
      await new Promise((ok, bad) => { ws.onopen = ok; ws.onerror = bad; });
      ws.onmessage = (m) => {
        const d = JSON.parse(m.data);
        if (d.id && pending.has(d.id)) { pending.get(d.id)(d); pending.delete(d.id); return; }
        onEvent(d);
      };
      return;
    } catch { await sleep(200); }
  }
  throw new Error("Chrome did not start");
}
const send = (method, params = {}) => new Promise((ok) => { const i = ++id; pending.set(i, ok); ws.send(JSON.stringify({ id: i, method, params })); });
async function js(expr) {
  const r = await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true });
  if (r.result?.exceptionDetails) throw new Error(r.result.exceptionDetails.exception?.description || "eval error");
  return r.result?.result?.value;
}
async function waitFor(expr, ms = 15000, label = expr) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) { if (await js(`!!(${expr})`)) return; await sleep(150); }
  throw new Error(`timeout waiting for: ${label}`);
}
async function go(path) { await send("Page.navigate", { url: BASE + path }); await sleep(300); }
// A page is settled when it has rendered and no loading placeholder is left (no fixed sleeps).
const SETTLED = `document.readyState === "complete" && !!document.querySelector("h1, h2") &&
  !document.querySelector('[data-testid="cockpit-loader"], [data-testid="pane-loading"]') &&
  !/Loading|Opening your inbox|Connecting|Reading the conversation/.test(document.body.innerText)`;
async function settle(label = "page settled") { await waitFor(SETTLED, 15000, label); await sleep(150); }
async function open(path) { await go(path); await settle(`${path} settled`); }
async function key(k) { await js(`window.dispatchEvent(new KeyboardEvent("keydown", {key: ${JSON.stringify(k)}, bubbles: true}))`); await sleep(250); }
const clickText = (sel, text) => js(`(() => { const el = [...document.querySelectorAll(${JSON.stringify(sel)})].find(e => e.textContent.includes(${JSON.stringify(text)})); if (!el) return false; el.click(); return true; })()`);
const text = () => js("document.body.textContent");
const setValue = (sel, value) => js(`(() => { const el = document.querySelector(${JSON.stringify(sel)}); const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value").set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event("input", {bubbles: true})); return true; })()`);

// Diagnostics: the browser console and network problems, kept per check.
let consoleLog = [], netLog = [];
const requests = new Map();
function onEvent(d) {
  const p = d.params || {};
  if (d.method === "Runtime.consoleAPICalled") consoleLog.push(`${p.type}: ${(p.args || []).map((a) => a.value ?? a.description ?? "").join(" ")}`.slice(0, 400));
  if (d.method === "Runtime.exceptionThrown") consoleLog.push(`exception: ${p.exceptionDetails?.exception?.description || p.exceptionDetails?.text}`.slice(0, 600));
  if (d.method === "Log.entryAdded") consoleLog.push(`${p.entry.level}: ${p.entry.text} ${p.entry.url || ""}`.slice(0, 400));
  if (d.method === "Network.requestWillBeSent") requests.set(p.requestId, `${p.request.method} ${p.request.url.replace(BASE, "")}`);
  if (d.method === "Network.responseReceived" && p.response.status >= 400) netLog.push(`${p.response.status} ${requests.get(p.requestId) || p.response.url}`);
  if (d.method === "Network.loadingFailed" && !p.canceled) netLog.push(`FAILED ${requests.get(p.requestId) || p.requestId}: ${p.errorText}`);
  // Request interception for the loading and error-state checks: hold requests (to observe a genuinely
  // slow load) or fail them (to observe the error states). Only active inside those checks.
  if (d.method === "Fetch.requestPaused") {
    if (intercept === "fail") send("Fetch.failRequest", { requestId: p.requestId, errorReason: "ConnectionRefused" });
    else held.push(p.requestId);
  }
}
let intercept = null, held = [];
async function holdRequests(urlPattern) { intercept = "hold"; held = []; await send("Fetch.enable", { patterns: [{ urlPattern }] }); }
async function failRequests(urlPattern) { intercept = "fail"; await send("Fetch.enable", { patterns: [{ urlPattern }] }); }
async function releaseRequests() { const ids = held; held = []; for (const requestId of ids) await send("Fetch.continueRequest", { requestId }); }
async function stopIntercepting() { await releaseRequests(); await send("Fetch.disable"); intercept = null; }
const LOADER = `document.querySelector('[data-testid="cockpit-loader"]')`;
// Reads supplied samples through the real backend (same call the "Read with Servix" button makes), pacing for the
// public preview's 8-a-minute limit when it applies (live stack). Fails loudly if a sample cannot be read.
async function readSamples(ids) {
  for (const sid of ids) {
    for (let attempt = 0; ; attempt++) {
      const r = await js(`fetch("/api/samples/${sid}", {method: "POST", headers: {"X-Servix-Workspace": localStorage.getItem("servix.workspace.v1")}})
        .then(async (x) => ({status: x.status, body: await x.json()}))`);
      if (r.status === 200 && r.body.record) break;
      if (attempt >= 8) throw new Error(`could not read ${sid}: ${r.status} ${JSON.stringify(r.body).slice(0, 200)}`);
      await sleep(r.status === 202 || r.status === 429 ? 9000 : 2000);
    }
  }
}
const nextStepOf = (scope, tid) => js(`document.querySelector('${scope} [data-thread="${tid}"] [data-testid="next-step"]')?.textContent || ""`);
const CONFIRMED = "No reply needed. The dealership already confirmed this time in the conversation.";
const UNCONFIRMED = "Let the customer know their appointment is booked.";
const WAITING = "Waiting for the customer to choose. Follow up if there is no reply.";
const loaderMessage = () => js(`${LOADER}?.querySelector("p")?.textContent || ""`);

const results = [];
async function check(name, fn) {
  consoleLog = []; netLog = [];
  const t0 = Date.now();
  try { await fn(); results.push(["PASS", name]); }
  catch (e) {
    results.push(["FAIL", `${name}: ${e.message}`]);
    mkdirSync(RUN_DIR, { recursive: true });
    const slug = name.replace(/[^a-z0-9]+/gi, "-").slice(0, 60);
    let url = "", body = "";
    try { url = await js("location.href"); body = (await js("document.body.innerText")).slice(0, 4000); } catch {}
    try { const shot = await send("Page.captureScreenshot", { format: "png" }); writeFileSync(join(RUN_DIR, `${slug}.png`), Buffer.from(shot.result.data, "base64")); } catch {}
    writeFileSync(join(RUN_DIR, `${slug}.json`), JSON.stringify({ check: name, assertion: e.message, url, elapsed_ms: Date.now() - t0,
      console: consoleLog, network: netLog, visible_text: body }, null, 2));
    console.log(`FAIL details: ${join(RUN_DIR, slug)}.{json,png}`);
  }
}
const assert = (c, m) => { if (!c) throw new Error(m); };
const EM = "—";

try {
  await connect();
  await send("Page.enable"); await send("Runtime.enable"); await send("Log.enable"); await send("Network.enable");

  await check("landing: serif headline, dev-set label, footer links, no em dash", async () => {
    await go("/"); await waitFor(`document.querySelector("h1")`);
    const t = await text();
    assert(t.includes("Every conversation deserves a resolution."), "headline");
    assert(t.includes("Measured on 60 labelled development conversations"), "dev label");
    assert(await js(`getComputedStyle(document.querySelector("h1")).fontFamily.includes("Instrument Serif")`), "serif font");
    for (const href of ["/about", "/privacy", "/terms", "/cookies", "/help", "/support"]) assert(await js(`!!document.querySelector('footer a[href="${href}"]')`), `footer ${href}`);
    assert(!t.includes(EM), "em dash on landing");
  });

  await check("motion: below-fold sections reveal on scroll; reduced motion shows them at once", async () => {
    await go("/"); await sleep(400);
    const hidden = await js(`[...document.querySelectorAll(".reveal")].filter(e => e.getBoundingClientRect().top > innerHeight * 1.5).some(e => getComputedStyle(e).opacity === "0")`);
    assert(hidden, "no hidden below-fold reveal (motion inactive?)");
    await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
    await go("/"); await sleep(500);
    const allShown = await js(`[...document.querySelectorAll(".reveal,.reveal-shot")].every(e => getComputedStyle(e).opacity === "1" && getComputedStyle(e).transform === "none")`);
    const anim = await js(`[...document.querySelectorAll(".drift,.glow")].every(e => getComputedStyle(e).animationName === "none")`);
    await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "no-preference" }] });
    assert(allShown && anim, `reduced motion not respected (reveal ${allShown}, anim ${anim})`);
  });

  await check("information pages render; legal pages are marked as drafts; no em dash", async () => {
    for (const [p, must] of [["/about", "product preview"], ["/privacy", "Groq"], ["/terms", "No warranty"], ["/cookies", "do not set cookies"],
      ["/help", "What do the statuses mean?"], ["/support", "no live support desk"]]) {
      await go(p); await waitFor(`document.querySelector("h1")`);
      const t = await text();
      assert(t.includes(must), `${p} missing "${must}"`);
      if (["/privacy", "/terms", "/cookies"].includes(p)) assert(t.includes("Product-preview draft"), `${p} draft notice`);
      assert(!t.includes(EM), `em dash on ${p}`);
      assert(!/@[a-z0-9-]+\.(com|in|io)/i.test(t), `${p} shows an email address`);
    }
  });

  await check("first visit: tour starts, can be skipped, and stays skipped after reload", async () => {
    await go("/app"); await waitFor(`document.body.textContent.includes("Step 1 of")`, 8000, "tour start");
    await clickText("button", "Next"); await waitFor(`document.body.textContent.includes("Step 2 of")`, 3000);
    await clickText("button", "Skip tour"); await sleep(300);
    assert(!(await text()).includes("Step 2 of"), "tour still visible");
    await go("/app/inbox"); await sleep(1500);
    assert(!(await text()).includes("Step 1 of"), "tour came back after skipping");
  });

  await check("empty workspace: no demo records, welcome message, one action: browse supplied conversations", async () => {
    await go("/app/inbox"); await waitFor(`document.body.textContent.includes("Your inbox is ready.")`, 8000);
    const t = await text();
    assert(t.includes("Browse supplied conversations"), "browse action");
    for (const gone of ["Add a conversation", "Import a conversation", "Connect a channel"]) assert(!t.includes(gone), `still offers "${gone}"`);
    const n = await js(`fetch("/api/threads",{headers:{"X-Servix-Workspace":localStorage.getItem("servix.workspace.v1")}}).then(r=>r.json()).then(j=>j.count)`);
    assert(n === 0, `workspace not empty (${n})`);
  });

  await check("no sign-in anywhere: cockpit opens directly, no password fields or sign-in links", async () => {
    for (const p of ["/", "/app/inbox", "/app/samples"]) {
      await open(p);
      assert(!(await js(`!!document.querySelector('input[type="password"]')`)), `password field on ${p}`);
      assert(!/\b(sign in|log in|sign up|create account)\b/i.test(await js(`[...document.querySelectorAll("a,button")].map(e=>e.textContent).join(" | ")`)), `sign-in control on ${p}`);
    }
  });

  await check("tour can be replayed from Help and closed with Escape", async () => {
    await open("/app/inbox");
    await clickText("aside button", "Help"); await sleep(200);
    await clickText("button", "Take the tour again");
    await waitFor(`document.body.textContent.includes("Step 1 of")`, 3000);
    await clickText("button", "Next"); await waitFor(`document.body.textContent.includes("Start with a conversation")`, 3000, "browse step");
    await key("Escape"); await sleep(300);
    assert(!(await text()).includes("Step 2 of"), "Escape did not close the tour");
  });

  await check("browse: all 100 supplied conversations, labelled as assignment samples, masked", async () => {
    await key("b"); await waitFor(`location.pathname.startsWith("/app/samples") && document.body.textContent.includes("of 100 conversations")`, 8000, "sample list");
    const t = await text();
    assert(t.includes("100 of 100 conversations"), "count");
    assert(/Trackaroo assignment starter kit/.test(t) && t.includes("not live customer traffic"), "sample notice");
    assert(!/\+91\d{10}|\b[6-9]\d{9}\b/.test(t), "raw phone in sample list");
    for (const leak of ["forbidden_actions", "acceptable_abstain", "expected"]) assert(!t.includes(leak), `ground truth term "${leak}"`);
    await clickText("button", "Voice notes"); await sleep(200);
    const voice = await js(`document.querySelectorAll("[data-sample]").length`);
    assert(voice > 0 && voice < 100, `voice filter (${voice})`);
    await clickText("button", "All"); await setValue('input[aria-label="Search sample conversations"]', "D021"); await sleep(200);
    assert((await js(`document.querySelectorAll("[data-sample]").length`)) === 1, "search by id");
    await js(`document.querySelector('[data-sample="D021"]').click()`);
    await waitFor(`document.body.textContent.includes("Sample D021") && document.body.textContent.includes("Customer")`, 5000, "preview with messages");
  });

  await check("reading a selected sample runs the real backend and shows ticket, evidence, next step and metrics", async () => {
    await clickText("button", "Read with Servix");
    await waitFor(`location.pathname === "/app/inbox/D021"`, 90000, "navigate to ticket");
    // The brief comes with the list refresh; the conversation header loads separately. Wait for both.
    await waitFor(`document.body.textContent.includes("Next step") && document.body.textContent.includes("Assignment sample conversation")`, 15000, "brief and conversation header");
    await settle("ticket view settled");
    const t = await text();
    assert(t.includes("Sample D021") && t.includes("not live customer traffic"), "sample labels");
    assert(await js(`!!document.querySelector('[data-testid="run-stats"]')`) && /Read in \d+\.\d s/.test(t), "processing metrics");
    assert(/dealership tool call/.test(t), "tool call count");
    assert(t.includes("Why Servix says this"), "evidence");
    await waitFor(`document.body.textContent.includes("Urgent")`, 10000, "urgent status");
  });

  await check("evidence: clicking a quote highlights it in the conversation", async () => {
    await waitFor(`document.querySelector('aside[aria-label="Details and evidence"]')`, 5000, "details panel");
    await js(`[...document.querySelectorAll('aside[aria-label="Details and evidence"] button')].find(b => b.textContent.trim().startsWith("“"))?.click()`);
    await waitFor(`document.querySelector("mark.evidence")`, 5000, "highlight");
  });

  await check("details: urgency and mood are separate badges, never run together", async () => {
    const r = await js(`(() => { const u = document.querySelector('[data-fact="Urgency"] [data-testid="urgency-badge"]');
      const m = document.querySelector('[data-fact="Mood"] [data-testid="mood-badge"]');
      return { u: u?.textContent, m: m?.textContent, rows: !!u && !!m && u.closest("[data-fact]") !== m.closest("[data-fact]"),
        merged: document.querySelector('[data-fact="Urgency"] dd')?.textContent.trim() !== u?.textContent || document.querySelector('[data-fact="Mood"] dd')?.textContent.trim() !== m?.textContent }; })()`);
    assert(r.u === "High" && r.m === "Angry", `badges: urgency=${r.u} mood=${r.m}`);
    assert(r.rows, "urgency and mood are not in separate rows");
    assert(!r.merged, "urgency and mood still run together as text");
  });

  await check("ticket in schema format is available under technical details", async () => {
    const ok = await js(`(() => { const d = [...document.querySelectorAll("details")].find(x => x.textContent.includes("Ticket as returned")); if (!d) return false;
      d.closest("details").open = true; d.open = true; const j = JSON.parse(d.querySelector("pre").textContent); return j.thread_id === "D021" && "booking" in j && "usage" in j; })()`);
    assert(ok, "ticket JSON");
  });

  await check("mark for service manager: honest wording, persists, and Return to queue undoes it", async () => {
    await clickText("button", "Mark for service manager");
    await waitFor(`document.body.textContent.includes("Marked for manager")`, 8000, "marked status");
    let t = await text();
    assert(t.includes("Tell your service manager about this. Servix doesn't contact anyone."), "next step after marking");
    assert(t.includes("Marked in this workspace only. Nobody was notified. This mark is kept until the Servix server restarts."), "notice");
    await key("4"); await waitFor(`document.body.textContent.includes("Marked for manager ·")`, 5000, "Urgent page shows the mark");
    await key("1"); await waitFor(`document.body.textContent.includes("Return to queue")`, 5000);
    await clickText("button", "Return to queue");
    await waitFor(`!document.body.textContent.includes("Marked for manager") && document.body.textContent.includes("Mark for service manager")`, 8000, "undo");
  });

  await check("details panel toggles with D and remembers the choice", async () => {
    await key("d"); await sleep(200);
    assert(!(await js(`!!document.querySelector('aside[aria-label="Details and evidence"]')`)), "panel still open");
    assert((await js(`localStorage.getItem("servix.inbox.details")`)) === "closed", "not persisted");
    await key("d");
  });

  await check("sample list marks the read conversation and opens it from there", async () => {
    await go("/app/samples/D021"); await waitFor(`document.body.textContent.includes("Open in inbox")`, 8000);
    assert(await js(`!!document.querySelector('[data-sample="D021"] [aria-label="Read, in your inbox"]')`), "read marker");
  });

  await check("no channel connectors and no customer portal", async () => {
    await open("/app/inbox");
    assert(!(await js(`!!document.querySelector('a[href="/app/channels"]')`)), "Channels link still in sidebar");
    for (const p of ["/app/channels", "/app/new"]) { await go(p); await waitFor(`location.pathname.startsWith("/app/inbox")`, 4000, `${p} redirect`); }
    for (const p of ["/portal", "/customer", "/login", "/signup"]) { await go(p); await waitFor(`location.pathname === "/"`, 4000, `${p} redirect`); }
    for (const p of ["/", "/app/inbox", "/app/settings", "/help"]) {
      await open(p);
      const t = await text();
      assert(!/\bConnected\b/.test(t) && !t.includes("WhatsApp Business"), `connector claim on ${p}`);
    }
  });

  await check("keyboard: B opens the sample browser; number keys switch sections", async () => {
    await open("/app/inbox");
    await key("b"); await waitFor(`location.pathname.startsWith("/app/samples")`, 3000);
    await key("4"); await waitFor(`location.pathname === "/app/escalations"`, 3000);
    await key("6"); await waitFor(`location.pathname === "/app/activity"`, 3000);
    await key("1"); await waitFor(`location.pathname.startsWith("/app/inbox")`, 3000);
  });

  await check("remove a conversation from the workspace", async () => {
    await waitFor(`document.querySelector('button[title="Remove from workspace"]')`, 5000);
    await js(`window.confirm = () => true`);
    await js(`document.querySelector('button[title="Remove from workspace"]').click()`);
    await waitFor(`document.body.textContent.includes("Your inbox is ready.")`, 8000, "back to empty");
  });

  await check("loader: going from the landing page to the cockpit shows the branded loader while the workspace loads", async () => {
    await open("/");
    await holdRequests("*/api/threads*");
    await clickText("a", "Open the cockpit");
    await waitFor(LOADER, 8000, "loader appears");
    await sleep(700);  // past the short grace period, so the skeleton and illustration are showing
    assert(await js(`getComputedStyle(${LOADER}.firstElementChild.nextElementSibling).opacity === "1"`), "loader content not visible");
    assert(await js(`${LOADER}.querySelectorAll(".skel").length > 20 && !!${LOADER}.querySelector("aside") && !!${LOADER}.querySelector("svg")`), "skeleton/illustration missing");
    assert((await loaderMessage()).length > 10, "no loading message");
    assert(!/\d+\s?%/.test(await js(`${LOADER}.innerText`)), "percentage counter shown");
    await stopIntercepting();
    await waitFor(`!${LOADER} && document.body.textContent.includes("Your inbox is ready.")`, 10000, "loader gives way to the inbox");
  });

  await check("loader: opening /app directly shows it, and the illustration changes between entries", async () => {
    const seen = [];
    for (let i = 0; i < 2; i++) {
      await holdRequests("*/api/threads*");
      await go("/app/inbox");
      await waitFor(LOADER, 8000, "loader on direct open");
      seen.push(await loaderMessage());
      assert(await js(`getComputedStyle(document.documentElement).backgroundColor !== "rgb(255, 255, 255)"`), "white flash behind the loader");
      await stopIntercepting();
      await waitFor(`!${LOADER} && document.body.textContent.includes("Your inbox is ready.")`, 10000, "inbox after direct open");
    }
    assert(seen[0] !== seen[1], `same illustration on consecutive entries (${seen.join(" / ")})`);
  });

  await check("loader: never shown when switching screens, filters or conversations", async () => {
    await open("/app/inbox");
    await js(`window.__loaderSeen = false; new MutationObserver(() => { if (${LOADER}) window.__loaderSeen = true; }).observe(document.body, { childList: true, subtree: true }); true`);
    for (const k of ["2", "3", "4", "5", "6", "7", "b", "1"]) { await key(k); await sleep(250); }
    await key("b"); await waitFor(`document.querySelectorAll("[data-sample]").length > 0`, 8000, "sample list");
    await clickText("button", "SMS"); await sleep(200);
    await js(`document.querySelectorAll("[data-sample]")[1]?.click(); true`); await sleep(300);
    await key("1"); await sleep(300);
    assert(!(await js("window.__loaderSeen")), "full-page loader appeared during in-app navigation");
  });

  await check("errors: a failed workspace request shows a clear message and a working Try again", async () => {
    await failRequests("*/api/threads*");
    await go("/app/inbox");
    await waitFor(`document.querySelector('[data-testid="workspace-error"]')`, 10000, "workspace error state");
    const t = await text();
    assert(t.includes("Can't load your workspace") && t.includes("Try again") && !(await js(`!!${LOADER}`)), "error state incomplete or loader still showing");
    await stopIntercepting();
    await clickText("button", "Try again");
    await waitFor(`document.body.textContent.includes("Your inbox is ready.")`, 10000, "recovers after Try again");
  });

  await check("errors: a failed cockpit download offers Reload instead of an endless loader", async () => {
    await send("Network.setCacheDisabled", { cacheDisabled: true });
    await failRequests("*/assets/Layout-*");
    await go("/app/inbox");
    await waitFor(`document.body.textContent.includes("Servix didn't finish loading")`, 10000, "download error state");
    assert(await js(`[...document.querySelectorAll("button")].some(b => b.textContent.includes("Reload"))`), "no Reload action");
    await stopIntercepting();
    await send("Network.setCacheDisabled", { cacheDisabled: false });
  });

  await check("reduced motion: the loader is static and appears without animation", async () => {
    await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
    await holdRequests("*/api/threads*");
    await go("/app/inbox");
    await waitFor(LOADER, 8000, "loader with reduced motion");
    const still = await js(`[...${LOADER}.querySelectorAll(".skel, .motif *")].every(e => getComputedStyle(e).animationName === "none")
      && getComputedStyle(${LOADER}).animationName === "none"`);
    await stopIntercepting();
    await send("Emulation.setEmulatedMedia", { features: [] });
    assert(still, "loader still animates with reduced motion");
    await waitFor(`!${LOADER}`, 10000, "loader gone");
  });

  await check("browse: a page-shaped skeleton while the samples load (no lone loading sentence), then the list", async () => {
    await holdRequests("*/api/samples");
    try {
      await go("/app/samples");
      await waitFor(`document.querySelector('[data-testid="pane-loading"]')`, 10000, "samples skeleton");
      await sleep(800);
      const shape = await js(`(() => { const p = document.querySelector('[data-testid="pane-loading"]');
        return { skel: p.querySelectorAll(".skel").length, opacity: getComputedStyle(p).opacity, shell: !!document.querySelector("header h1") }; })()`);
      assert(shape.skel > 20 && shape.opacity === "1" && shape.shell, `skeleton ${JSON.stringify(shape)}`);
      assert(!(await js(`[...document.querySelectorAll("main *")].some(e => e.children.length === 0 && /Loading the sample conversations/.test(e.textContent) && e.offsetParent !== null && !e.classList.contains("sr-only"))`)), "a visible loading sentence");
    } finally { await stopIntercepting(); }
    await waitFor(`!document.querySelector('[data-testid="pane-loading"]') && document.body.textContent.includes("of 100 conversations")`, 10000, "list after skeleton");
  });

  await check("browse: returning to the page is instant (cached list, no skeleton)", async () => {
    await key("1"); await sleep(300);
    await js(`window.__paneSeen = false; new MutationObserver(() => { if (document.querySelector('[data-testid="pane-loading"]')) window.__paneSeen = true; }).observe(document.body, { childList: true, subtree: true }); true`);
    await key("b");
    await waitFor(`document.body.textContent.includes("of 100 conversations")`, 5000, "samples again");
    assert(!(await js("window.__paneSeen")), "skeleton shown although the list was already loaded");
  });

  await check("browse: a failed samples request shows a retry, never a stuck skeleton", async () => {
    await failRequests("*/api/samples");
    try {
      await go("/app/samples");
      await waitFor(`document.querySelector('[data-testid="samples-error"]')`, 10000, "samples error state");
      assert(!(await js(`!!document.querySelector('[data-testid="pane-loading"]')`)), "skeleton still showing with the error");
    } finally { await stopIntercepting(); }
    await clickText("button", "Try again");
    await waitFor(`document.body.textContent.includes("of 100 conversations")`, 10000, "recovers after Try again");
  });

  await check("loader: once visible it stays briefly instead of flashing", async () => {
    await holdRequests("*/api/threads*");
    let still;
    try {
      await go("/app/inbox");
      await waitFor(LOADER, 8000, "loader");
      await sleep(320);
      await releaseRequests();
      await sleep(150);
      still = await js(`!!${LOADER}`);
    } finally { await stopIntercepting(); }
    assert(still, "loader vanished immediately after a short load (flash)");
    await waitFor(`!${LOADER}`, 5000, "loader goes away after its minimum time");
  });

  await check("header: no decorative status pill on any cockpit page", async () => {
    for (const p of ["/app/inbox", "/app/samples", "/app/overview", "/app/sales", "/app/settings"]) {
      await open(p);
      const t = await js(`document.querySelector("header")?.innerText || ""`);
      assert(!/Servix is ready|Basic mode|Connecting/.test(t), `${p} header: ${t.slice(0, 120)}`);
    }
  });

  await check("appointments: confirmed, not confirmed and waiting states, consistent on Inbox, Overview and Appointments", async () => {
    await open("/app/inbox");
    await readSamples(["D001", "D052", "D017", "D002", "D018"]);
    await open("/app/inbox/D001");
    await waitFor(`document.body.textContent.includes(${JSON.stringify(CONFIRMED)})`, 10000, "D001 confirmed advice");
    assert(await js(`document.querySelector('[data-testid="advice-evidence"]')?.textContent.includes("Noted sir, Saturday 16th afternoon. See you at 2.")`), "dealer quote as evidence");
    await js(`document.querySelector('[data-testid="advice-evidence"]').click(); true`);
    await waitFor(`document.querySelector("mark.evidence")?.textContent.includes("Saturday 16th afternoon")`, 5000, "evidence highlights the dealer message");
    await open("/app/appointments");
    assert((await nextStepOf('[data-group="confirmed"]', "D001")) === CONFIRMED, "Appointments D001");
    assert((await nextStepOf('[data-group="tell-customer"]', "D052")) === UNCONFIRMED, "Appointments D052");
    for (const tid of ["D017", "D002", "D018"]) assert((await nextStepOf('[data-group="waiting"]', tid)) === WAITING, `Appointments ${tid}`);
    await open("/app/overview");
    const ov = await js(`[...document.querySelectorAll('[data-thread] [data-testid="next-step"]')].map(e => e.closest("[data-thread]").dataset.thread + "=" + e.textContent)`);
    for (const [tid, want] of [["D052", UNCONFIRMED], ["D017", WAITING]]) {
      const hit = ov.find((x) => x.startsWith(tid + "="));
      assert(!hit || hit === `${tid}=${want}`, `Overview ${tid}: ${hit}`);
    }
    assert(!ov.some((x) => x.includes("Confirm the appointment with the customer")), "old blanket wording still shown");
    await open("/app/inbox/D052");
    await waitFor(`document.body.textContent.includes(${JSON.stringify(UNCONFIRMED)})`, 8000, "D052 inbox advice");
  });

  await check("sales: four lead types become traceable opportunities; D058 is not a lead", async () => {
    await readSamples(["D047", "D015", "D045", "D042", "D058"]);
    await open("/app/sales");
    const want = { D047: ["New car", "wife ke liye ek chhoti automatic gaadi"], D015: ["Vehicle exchange", "purani gaadi ka kitna mil jata hai"],
      D045: ["Accessories", "Looking for a dashcam and proper seat covers"], D042: ["Extended warranty", "extended warranty for a 2021 Nexon"] };
    for (const [tid, [cat, quote]] of Object.entries(want)) {
      const card = `document.querySelector('[data-opportunity="${tid}"]')`;
      await waitFor(card, 5000, `${tid} opportunity`);
      assert(await js(`${card}.querySelector('[data-testid="sales-category"]').textContent.includes(${JSON.stringify(cat)})`), `${tid} category`);
      assert(await js(`${card}.querySelector('[data-testid="sales-quote"]').textContent.includes(${JSON.stringify(quote)})`), `${tid} quote`);
      assert(await js(`${card}.textContent.includes("Sample ${tid}") && ${card}.querySelector('[data-testid="sales-status"]').textContent === "New"`), `${tid} source/status`);
      assert(await js(`${card}.querySelector('[data-testid="sales-quote"]').getAttribute("href").startsWith("/app/inbox/${tid}")`), `${tid} opens its conversation`);
    }
    assert(!(await js(`!!document.querySelector('[data-opportunity="D058"]')`)), "D058 shown as a lead");
    assert((await js(`document.querySelector('[data-count="new"]').textContent`)) === "4", "New count");
    await open("/app/inbox/D058");
    await waitFor(`document.body.textContent.includes("Upset customer") || document.body.textContent.includes("Urgent")`, 8000, "D058 angry");
    assert(!(await js(`!!document.querySelector('main') && (document.querySelector('main').innerText.includes("Sales lead:") || [...document.querySelectorAll("main span")].some(e => e.textContent.trim() === "Sales lead"))`)), "D058 has a sales lead badge");
    await open("/app/inbox/D015");  // service side unchanged by the lead
    await waitFor(`document.body.textContent.includes("Sales lead: Exchange")`, 8000, "D015 lead card");
    assert((await text()).includes("Service appointment"), "D015 service request kept");
  });

  await check("masked phone numbers: even CSS dots, last four digits, accessible label (sales card and conversation)", async () => {
    const inspect = (sel) => js(`(() => { const all = [...document.querySelectorAll(${JSON.stringify(sel)})];
      if (!all.length) return null;
      return all.map((v) => { const dots = [...v.querySelectorAll(".mask-dots > span")]; const r = dots.map((d) => d.getBoundingClientRect());
        const gaps = r.slice(1).map((b, i) => +(b.left - r[i].right).toFixed(2));
        return { dots: dots.length, sizes: [...new Set(r.map((b) => b.width.toFixed(2) + "x" + b.height.toFixed(2)))], gaps: [...new Set(gaps)],
          glyphs: v.textContent.includes("•"), digits: (v.textContent.match(/\\d{4}$/) || [""])[0],
          label: v.parentElement.querySelector(".sr-only")?.textContent || "" }; }); })()`);
    await open("/app/sales");
    const sales = await inspect('[data-opportunity] [data-testid="masked-value"][data-kind="phone"]');
    await open("/app/inbox/D047");
    const timeline = await inspect('ol [data-testid="masked-value"][data-kind="phone"]');
    for (const [where, list] of [["sales card", sales], ["conversation header", timeline]]) {
      assert(list && list.length, `${where}: no masked value rendered`);
      for (const v of list) {
        assert(v.dots === 6 && v.sizes.length === 1 && v.gaps.length === 1, `${where}: uneven dots ${JSON.stringify(v)}`);
        assert(!v.glyphs && /^\d{4}$/.test(v.digits), `${where}: glyphs or digits wrong ${JSON.stringify(v)}`);
        assert(new RegExp("phone number ending in " + v.digits).test(v.label), `${where}: accessible label ${v.label}`);
      }
    }
    assert(!/\+91\d{10}|\b[6-9]\d{9}\b/.test(await text()), "a full phone number is visible");
  });

  await check("masked registrations: KA05 + two even CSS dots + 56, accessible label, no bullet glyphs (every location)", async () => {
    const inspect = (sel) => js(`(() => [...document.querySelectorAll(${JSON.stringify(sel)})].map((v) => {
      const box = v.querySelector(".mask-dots"), dots = [...box.children].map((d) => d.getBoundingClientRect()), cs = getComputedStyle(box);
      const fs = parseFloat(getComputedStyle(v).fontSize);
      return { text: v.textContent, dots: dots.length, sizes: [...new Set(dots.map((b) => (b.width / fs).toFixed(3) + "x" + (b.height / fs).toFixed(3)))],
        gaps: [...new Set(dots.slice(1).map((b, i) => ((b.left - dots[i].right) / fs).toFixed(3)))],
        margins: [(parseFloat(cs.marginLeft) / fs).toFixed(3), (parseFloat(cs.marginRight) / fs).toFixed(3)],
        label: v.parentElement.querySelector(".sr-only")?.textContent || "" }; }))()`);
    // Visible text nodes only: screen-reader labels and the plain-text summary preview (copied as is) are left out.
    const glyphs = () => js(`(() => { const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); const hits = [];
      while (w.nextNode()) { const n = w.currentNode; if (n.textContent.includes("•") && !n.parentElement.closest(".sr-only, pre")) hits.push(n.textContent.slice(0, 60)); }
      return hits; })()`);
    const sel = '[data-testid="masked-value"][data-kind="registration"]';
    const found = {};
    for (const [where, path, scope] of [["sales card", "/app/sales", "[data-opportunity]"], ["conversation facts", "/app/inbox/D017", '[data-fact="Vehicle"]'],
      ["message text", "/app/inbox/D017", "ol"], ["evidence panel", "/app/inbox/D017", 'aside[aria-label="Details and evidence"]'], ["settings example", "/app/settings", "main"]]) {
      await open(path);
      found[where] = await inspect(`${scope} ${sel}`);
      assert(found[where].length, `${where}: no masked registration rendered`);
      for (const v of found[where]) {
        const m = /^([A-Z0-9]{4})([A-Z0-9]{2})$/.exec(v.text);
        assert(m && v.dots === 2, `${where}: not 4 characters + 2 dots + 2 characters ${JSON.stringify(v)}`);
        const near = (x, want) => Math.abs(parseFloat(x) - want) < 0.006;
        assert(v.sizes.length === 1 && v.sizes[0].split("x").every((x) => near(x, 0.3)) && v.gaps.length === 1 && near(v.gaps[0], 0.14)
          && v.margins.every((x) => near(x, 0.14)), `${where}: dots or spacing ${JSON.stringify(v)}`);
        assert(v.label === `vehicle registration starting ${m[1]} and ending ${m[2]}, partly hidden`, `${where}: accessible label ${v.label}`);
      }
      const left = await glyphs();
      assert(!left.length, `${where}: bullet glyphs still visible ${JSON.stringify(left)}`);
    }
    // Same dot treatment as phone numbers (same em-based size and gap).
    await open("/app/sales");
    const phone = (await js(`(() => { const v = document.querySelector('[data-kind="phone"]'); const fs = parseFloat(getComputedStyle(v).fontSize);
      const d = [...v.querySelectorAll(".mask-dots > span")].map((b) => b.getBoundingClientRect()); return [d[0].width / fs, (d[1].left - d[0].right) / fs]; })()`));
    assert(Math.abs(phone[0] - 0.3) < 0.006 && Math.abs(phone[1] - 0.14) < 0.006, `phone dots differ: ${phone}`);
  });

  await check("sales: follow-up actions update status, counts and wording; summary copies exactly", async () => {
    await send("Browser.grantPermissions", { origin: new URL(BASE).origin, permissions: ["clipboardReadWrite", "clipboardSanitizedWrite"] });
    await send("Emulation.setFocusEmulationEnabled", { enabled: true });
    await open("/app/sales");
    const card = (tid) => `document.querySelector('[data-opportunity="${tid}"]')`;
    const press = (tid, label) => js(`[...${card(tid)}.querySelectorAll("button")].find(b => b.textContent.includes(${JSON.stringify(label)}))?.click() ?? false`);
    const status = (tid) => js(`${card(tid)}?.querySelector('[data-testid="sales-status"]').textContent`);
    await press("D047", "Mark as reviewed");
    await waitFor(`${card("D047")}?.querySelector('[data-testid="sales-status"]').textContent === "Reviewed"`, 8000, "reviewed");
    assert(await js(`!!document.querySelector('[data-sales-group="reviewed"] [data-opportunity="D047"]')`), "moved to Reviewed group, still visible");
    await press("D047", "Mark for sales follow-up");
    await waitFor(`${card("D047")}?.querySelector('[data-testid="sales-status"]').textContent === "Follow-up requested"`, 8000, "follow-up");
    assert(await js(`${card("D047")}.querySelector('[data-testid="sales-notice"]').textContent.includes("Follow-up requested in this Servix workspace. No external salesperson was notified.")`), "follow-up notice");
    await press("D015", "Qualified"); await waitFor(`${card("D015")}?.querySelector('[data-testid="sales-status"]').textContent === "Qualified"`, 8000, "qualified");
    assert(await js(`${card("D015")}.querySelector('[data-testid="sales-notice"]').textContent.includes("not a sale")`), "qualified is not a sale");
    await press("D045", "Not qualified"); await waitFor(`${card("D045")}?.querySelector('[data-testid="sales-status"]').textContent === "Not qualified"`, 8000, "not qualified");
    const counts = await js(`Object.fromEntries([...document.querySelectorAll("[data-count]")].map(e => [e.dataset.count, e.textContent]))`);
    assert(JSON.stringify(counts) === JSON.stringify({ new: "1", reviewed: "0", follow_up: "1", qualified: "1", not_qualified: "1" }), `counts ${JSON.stringify(counts)}`);
    await open("/app/sales");  // statuses live on the server for this workspace
    assert((await status("D047")) === "Follow-up requested" && (await status("D045")) === "Not qualified", "statuses persist across navigation");
    // Copy summary: what lands on the clipboard is exactly the previewed summary, with the required parts.
    const summary = await js(`${card("D042")}.querySelector('[data-testid="sales-summary"]').textContent`);
    for (const part of ["Sales follow-up: Extended warranty", "extended warranty for a 2021 Nexon", "Servix conversation D042", "Recommended follow-up:",
      "Current vehicle:", "Servix has not contacted anyone"]) assert(summary.includes(part), `summary missing "${part}"`);
    await press("D042", "Copy sales handover summary");
    await waitFor(`${card("D042")}.textContent.includes("Copied")`, 3000, "copied state");
    const clip = await js(`navigator.clipboard.readText()`);
    assert(clip === summary, "clipboard differs from the summary");
  });

  await check("honesty: no screen claims a manager, salesperson or customer was notified", async () => {
    const claim = /\b(has been|was|were|is being|will be) (notified|informed|assigned|contacted)\b/i;
    for (const p of ["/app/inbox/D021", "/app/escalations", "/app/sales", "/app/appointments", "/app/overview", "/app/settings", "/", "/help"]) {
      await open(p);
      const t = await js("document.body.innerText");
      for (const m of t.matchAll(new RegExp(claim, "gi"))) {
        const before = t.slice(Math.max(0, m.index - 40), m.index).toLowerCase();
        assert(/\b(nobody|no one|no external \w+|not|never)\b[^.]*$/.test(before), `${p}: "${t.slice(Math.max(0, m.index - 40), m.index + 30)}"`);
      }
      assert(!/is handling this|handed (it )?to the (service )?manager/i.test(t), `${p}: implies a manager took it`);
    }
  });

  await check("no raw phone numbers and no em dash anywhere in the cockpit", async () => {
    for (const p of ["/app/inbox", "/app/samples", "/app/overview", "/app/appointments", "/app/escalations", "/app/sales", "/app/activity", "/app/settings"]) {
      await open(p);
      const t = await text();
      assert(!/\+91\d{10}|\b[6-9]\d{9}\b/.test(t), `raw phone on ${p}`);
      // Interface copy only: customers' own words in the supplied threads (e.g. D071, D073) are data and stay verbatim.
      const ui = await js(`(() => { const c = document.body.cloneNode(true); c.querySelectorAll("[data-sample] p, p.whitespace-pre-wrap, aside button").forEach(e => e.remove()); return c.textContent; })()`);
      assert(!ui.includes(EM), `em dash in interface copy on ${p}`);
    }
  });
} finally {
  for (const [s, n] of results) console.log(`${s}  ${n}`);
  const fails = results.filter((r) => r[0] === "FAIL").length;
  console.log(`\n${results.length - fails}/${results.length} passed`);
  try { ws?.close(); } catch {}
  chrome.kill();
  process.exit(fails ? 1 : 0);
}
