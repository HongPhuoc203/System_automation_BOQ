// Run against a Chrome DevTools session and the isolated frontend.
import assert from "node:assert/strict";
import { setTimeout as sleep } from "node:timers/promises";

const devtools = process.env.E2E_DEVTOOLS || "http://127.0.0.1:19223";
const frontend = process.env.E2E_FRONTEND || "http://localhost:13000";
const projects = (process.env.E2E_PROJECTS || "UI-AUDIT-BG-1217,UI-AUDIT-BN-1217,UI-AUDIT-VIN-1217").split(",");
const page = (await (await fetch(`${devtools}/json/list`)).json()).find((entry) => entry.type === "page");
const socket = new WebSocket(page.webSocketDebuggerUrl);
await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject; });
let id = 0;
const requests = new Map();
const getters = [];
const duplicateKeys = [];
socket.onmessage = ({ data }) => {
  const { id, result, error, method, params } = JSON.parse(data);
  if (requests.has(id)) {
    const { resolve, reject } = requests.get(id);
    requests.delete(id);
    if (error) reject(error);
    else resolve(result);
  }
  if (method === "Network.requestWillBeSent" && params.request.method === "GET") {
    const path = new URL(params.request.url).pathname;
    if (/\/(sheets|cad-schedules|cad-block-rules)$/.test(path)) getters.push(path);
  }
  if (method === "Runtime.consoleAPICalled" && params.args.some((arg) => /same key/i.test(arg.value || ""))) {
    duplicateKeys.push(`${params.args[1]?.value} ${params.args[2]?.value?.split("\n").find((line) => line.includes("webpack-internal")) ?? ""}`);
  }
};

function call(method, params) {
  return new Promise((resolve, reject) => {
    requests.set(++id, { resolve, reject });
    socket.send(JSON.stringify({ id, method, params }));
  });
}

async function evaluate(expression) {
  const result = await call("Runtime.evaluate", { expression, returnByValue: true });
  if (result.exceptionDetails) throw Error(result.exceptionDetails.text);
  return result.result.value;
}

async function waitFor(expression) {
  for (let attempt = 0; attempt < 100; attempt++) {
    if (await evaluate(expression)) return;
    await sleep(200);
  }
  throw Error(`Timed out waiting for ${expression}`);
}

const buttons = "[...document.querySelectorAll('button')]";
const findButton = (text) => `${buttons}.find(e => e.getClientRects().length && e.textContent.includes(${JSON.stringify(text)}))`;
const projectSelect = "[...document.querySelectorAll('select')].find(e=>e.closest('label')?.textContent.startsWith('Dự án đang mở'))";
const stepButton = (text) => `[...document.querySelectorAll('nav[aria-label] button')].find(e=>e.textContent.includes(${JSON.stringify(text)}))`;
const sheets = "[...document.querySelectorAll('summary')].filter(e=>e.textContent.startsWith('Tờ bản vẽ'))";
const schedules = "[...document.querySelectorAll('summary')].filter(e=>e.textContent.startsWith('Bảng thống kê trong bản vẽ'))";
const samples = [];

async function measure(label, start) {
  await waitFor(`${sheets}.some(e=>/[0-9]/.test(e.textContent) && e.getClientRects().length)`);
  await sleep(700);
  const panels = await evaluate(`[${sheets}.length, ${schedules}.length]`);
  const calls = getters.slice(start);
  const counts = ["sheets", "cad-schedules", "cad-block-rules"].map((suffix) => calls.filter((path) => path.endsWith(`/${suffix}`)).length);
  samples.push({ label, panels, counts, calls });
}

try {
  await Promise.all([call("Network.enable"), call("Runtime.enable"), call("Page.enable")]);
  duplicateKeys.length = 0; // Runtime.enable can replay warnings from an earlier page load.
  await call("Page.navigate", { url: frontend });
  let previousProject;
  for (const project of projects) {
    const start = getters.length;
    if (previousProject) {
      await evaluate(`(()=>{const select=${projectSelect}; select.value=[...select.options].find(option=>option.textContent.includes(${JSON.stringify(project)})).value; select.dispatchEvent(new Event('change',{bubbles:true}))})()`);
    } else {
      await waitFor(`!!${findButton(project)}`);
      await evaluate(`${findButton(project)}.click()`);
    }
    await waitFor("!!document.querySelector('nav[aria-label]')");
    // These audited projects have CAD drawings and no work list.
    await measure(project, start);
    if (previousProject) assert.ok(samples.at(-1).calls.every((path) => !path.includes(previousProject)), "The previous project was fetched again");
    previousProject = await evaluate(`${projectSelect}.value`);
    const beforeStepSwitch = getters.length;
    await evaluate(`${stepButton("Thêm bản vẽ & List")}.click()`);
    await evaluate(`${stepButton("Báo giá & Xác nhận")}.click()`);
    await waitFor(`${stepButton("Báo giá & Xác nhận")}.getAttribute('aria-current') === 'step'`);
    await sleep(400);
    assert.equal(getters.length, beforeStepSwitch, "Step switch reloaded the CAD panels");
    const select = "[...document.querySelectorAll('select')].find(e=>e.closest('label')?.textContent.startsWith('Bản vẽ đang xem'))";
    if (await evaluate(`${select}?.options.length > 1`)) {
      const drawingStart = getters.length;
      const previous = await evaluate(`${select}.value`);
      await evaluate(`(()=>{const e=${select}; e.selectedIndex=1; e.dispatchEvent(new Event('change',{bubbles:true}))})()`);
      await measure(`${project} second drawing`, drawingStart);
      assert.ok(samples.at(-1).calls.every((path) => !path.includes(previous)), "The previous drawing was fetched again");
    }
  }
  await evaluate(`${findButton("Danh sách dự án")}.click()`);
  await waitFor(`${sheets}.length === 0 && ${schedules}.length === 0`);
  console.log(JSON.stringify({ samples, duplicateKeyWarnings: duplicateKeys.length, duplicateKeys: [...new Set(duplicateKeys)] }, null, 2));
  for (const result of samples) {
    assert.deepEqual(result.panels, [1, 1], result.label);
    assert.deepEqual(result.counts, [1, 1, 1], result.label);
  }
  assert.equal(duplicateKeys.length, 0);
} finally {
  socket.close();
}
