// Run with the isolated frontend and a Chrome DevTools session on a test-only profile.
import assert from "node:assert/strict";
import { setTimeout as sleep } from "node:timers/promises";

const project = process.env.E2E_PROJECT || "E2E-BN-NUOC";
const devtools = process.env.E2E_DEVTOOLS || "http://127.0.0.1:19222";
const frontend = process.env.E2E_FRONTEND || "http://localhost:13000";
const [page] = (await (await fetch(devtools + "/json/list")).json()).filter((item) => item.type === "page");
const socket = new WebSocket(page.webSocketDebuggerUrl);
await new Promise((resolve, reject) => {
  socket.onopen = resolve;
  socket.onerror = reject;
});
let nextId = 0;
const requests = new Map();
socket.onmessage = ({ data }) => {
  const response = JSON.parse(data);
  const request = requests.get(response.id);
  if (!request) return;
  requests.delete(response.id);
  if (response.error) request.reject(response.error);
  else request.resolve(response.result);
};

function call(method, params) {
  return new Promise((resolve, reject) => {
    const id = ++nextId;
    requests.set(id, { resolve, reject });
    socket.send(JSON.stringify({ id, method, params }));
  });
}

async function evaluate(expression) {
  const result = await call("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
  if (result.exceptionDetails) throw Error(result.exceptionDetails.exception?.description || expression);
  return result.result.value;
}

async function waitFor(expression) {
  for (let attempt = 0; attempt < 150; attempt++) {
    const value = await evaluate(expression);
    if (value) return value;
    await sleep(200);
  }
  throw Error("Timed out waiting for " + expression);
}

function click(text, selector = "button") {
  return evaluate("(()=>{const button = [...document.querySelectorAll(" + JSON.stringify(selector) +
    ")].find(e=>e.getClientRects().length && e.textContent.includes(" + JSON.stringify(text) +
    ")); button?.click(); return Boolean(button)})()");
}

function holdCadSaves() {
  const originalFetch = window.fetch.bind(window);
  const test = window.phase4c = { exports: 0, held: false, release: null, recount: false, releaseRule: null };
  window.fetch = async (input, init) => {
    const url = input.toString();
    if (url.includes("/export?")) {
      test.exports++;
      return new Response("test", { status: 200 });
    }
    if (url.endsWith("/sheets") && init?.method === "PATCH") {
      test.held = true;
      await new Promise((resolve) => { test.release = resolve; });
      test.recount = true;
      const result = await (await originalFetch(url.replace(/\/sheets$/, "/status"))).json();
      return Response.json({ ...result, status: "PENDING", parse_summary: { sheet_recount_pending: true } });
    }
    if (url.endsWith("/cad-block-rules") && init?.method === "PUT") {
      await new Promise((resolve) => { test.releaseRule = resolve; });
      return Response.json(JSON.parse(init.body));
    }
    if (test.recount && url.endsWith("/status")) {
      const result = await (await originalFetch(input, init)).json();
      return Response.json({ ...result, status: "PARSING", parse_summary: { sheet_recount_pending: true } });
    }
    return originalFetch(input, init);
  };
}

try {
  await call("Page.navigate", { url: frontend });
  await waitFor("[...document.querySelectorAll('button')].some(e=>e.textContent.includes(" + JSON.stringify(project) + "))");
  assert.equal(await click(project), true);
  await waitFor("!!document.querySelector('nav[aria-label]')");
  await sleep(700);
  await click("Thêm bản vẽ & List", "nav button");
  await waitFor("[...document.querySelectorAll('summary')].some(e=>e.getClientRects().length && e.textContent.includes('Tờ bản vẽ ('))");
  await click("Tờ bản vẽ", "summary");
  await waitFor("[...document.querySelectorAll('button')].some(e=>e.getClientRects().length && e.textContent==='Tính lại' && !e.disabled)");
  await evaluate("(" + holdCadSaves.toString() + ")()");
  assert.equal(await evaluate("(()=>{const button=[...document.querySelectorAll('button')].find(e=>e.getClientRects().length && e.textContent==='Tính lại' && !e.disabled);button?.click();return !!button})()"), true);
  await waitFor("window.phase4c.held");
  const exportButton = "[...document.querySelectorAll('button')].find(e=>e.getClientRects().length && e.textContent.includes('Xuất Báo giá Tư nhân'))";
  const disabledWhileSaving = await evaluate(exportButton + "?.disabled");
  await click("Xuất Báo giá Tư nhân");
  const requestsDuringSave = await evaluate("window.phase4c.exports");
  console.log({ disabledWhileSaving, requestsDuringSave });
  assert.equal(requestsDuringSave, 0, "An export request escaped while the sheet save was unresolved");
  assert.equal(disabledWhileSaving, true);
  await evaluate("window.phase4c.release()");
  await sleep(600);
  assert.equal(await evaluate(exportButton + "?.disabled"), true, "Export should stay disabled during the recount");
  await evaluate("window.phase4c.recount = false");
  await waitFor("(" + exportButton + ")?.disabled === false");
  await click("Xuất Báo giá Tư nhân");
  assert.equal(await waitFor("window.phase4c.exports"), 1, "Export should resume after recount");
  console.log("PASS: browser export waits for the sheet save and recount.");

  await click("Quy tắc block", "summary");
  await evaluate("(()=>{const field=[...document.querySelectorAll('input[aria-label=\"Tên block\"]')].find(e=>e.getClientRects().length);Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(field,'E2E-RACE');field.dispatchEvent(new Event('input',{bubbles:true}));})()");
  await click("Lưu quy tắc");
  await waitFor("Boolean(window.phase4c.releaseRule)");
  const disabledWhileSavingRule = await evaluate(exportButton + "?.disabled");
  await click("Xuất Báo giá Tư nhân");
  assert.equal(await evaluate("window.phase4c.exports"), 1, "A rule save must also block export");
  assert.equal(disabledWhileSavingRule, true);
  await evaluate("window.phase4c.releaseRule()");
  await waitFor("(" + exportButton + ")?.disabled === false");
  console.log("PASS: browser export waits for the block rule save.");
} finally {
  socket.close();
}
