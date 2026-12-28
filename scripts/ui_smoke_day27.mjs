// 阶段 27 工作台真实浏览器验收：Edge headless + Chrome DevTools Protocol。
// 启动真实模型/应用进程，用 DOM 操作登录、登记/激活/切换/回滚方案、起报并核对结果页与截图。
import { spawn } from 'node:child_process';
import net from 'node:net';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const WORK = path.join(ROOT, '_probe', 'day27_browser');
const EVIDENCE = path.join(ROOT, '_evidence', 'core-workflow-integration');
fs.mkdirSync(WORK, { recursive: true });
fs.mkdirSync(EVIDENCE, { recursive: true });
const PYTHON = process.env.QINGHE_TEST_PYTHON || 'python';
const EDGE = 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
const TOKEN = 'day27-browser-internal-token-not-for-production';
const BOOTSTRAP = 'Day27-browser-bootstrap-pass';
const sleep = ms => new Promise(r => setTimeout(r, ms));
const freePort = () => new Promise((resolve, reject) => {
  const s = net.createServer(); s.once('error', reject);
  s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => resolve(p)); });
});
const children = [];
let ws = null, browserChild = null;
const result = {
  date: '核心业务贯通阶段', kind: 'edge-headless-cdp-ui-e2e', started_at: new Date().toISOString(),
  checks: [], consoleErrors: [], runtimeExceptions: [], badResponses: [], failedRequests: [], dialogs: [], screenshots: [], pass: false,
};
const check = (name, condition, detail) => {
  const item = { name, ok: Boolean(condition), detail };
  result.checks.push(item);
  if (!condition) throw new Error('CHECK FAILED: ' + name + ' :: ' + JSON.stringify(detail));
  console.log('  ✓ ' + name + (detail === undefined ? '' : ' :: ' + String(typeof detail === 'string' ? detail : JSON.stringify(detail)).slice(0, 220)));
};

async function waitHttp(url, options = {}, timeout = 25000) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    try { const r = await fetch(url, options); if (r.ok) return r; } catch (_) {}
    await sleep(150);
  }
  throw new Error('HTTP not ready: ' + url);
}

function spawnService(name, command, args, env, logfile) {
  const fd = fs.openSync(logfile, 'w');
  const child = spawn(command, args, { cwd: ROOT, env, stdio: ['ignore', fd, fd], windowsHide: true });
  fs.closeSync(fd);
  children.push({ name, child, logfile });
  return child;
}

class Cdp {
  constructor(socket) {
    this.ws = socket; this.next = 1; this.pending = new Map(); this.listeners = new Map();
    socket.addEventListener('message', ev => {
      const msg = JSON.parse(typeof ev.data === 'string' ? ev.data : Buffer.from(ev.data).toString('utf8'));
      if (msg.id) {
        const p = this.pending.get(msg.id); if (!p) return;
        this.pending.delete(msg.id); clearTimeout(p.timer);
        if (msg.error) p.reject(new Error(msg.method + ' ' + JSON.stringify(msg.error))); else p.resolve(msg.result);
      } else if (msg.method) {
        const list = this.listeners.get(msg.method) || [];
        for (const fn of list) { try { const r = fn(msg.params || {}); if (r && r.catch) r.catch(() => {}); } catch (_) {} }
      }
    });
  }
  on(method, fn) { if (!this.listeners.has(method)) this.listeners.set(method, []); this.listeners.get(method).push(fn); }
  send(method, params = {}) {
    return new Promise((resolve, reject) => {
      const id = this.next++;
      const timer = setTimeout(() => { this.pending.delete(id); reject(new Error('CDP timeout: ' + method)); }, 30000);
      this.pending.set(id, { resolve, reject, timer });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
}

async function main() {
  fs.rmSync(path.join(WORK, 'edge-profile'), { recursive: true, force: true });
  const downloads = path.join(WORK, 'downloads'); fs.rmSync(downloads, { recursive: true, force: true }); fs.mkdirSync(downloads, { recursive: true });
  const appDb = path.join(WORK, 'app.sqlite3'), modelDb = path.join(WORK, 'model.sqlite3');
  for (const db of [appDb, modelDb]) for (const s of ['', '-wal', '-shm']) fs.rmSync(db + s, { force: true });
  const appPort = await freePort(), modelPort = await freePort(), cdpPort = await freePort();
  const appUrl = `http://127.0.0.1:${appPort}`, modelUrl = `http://127.0.0.1:${modelPort}`;
  result.appUrl = appUrl; result.modelUrl = modelUrl;
  const env = {
    ...process.env, PYTHONPATH: path.join(ROOT, 'src'), PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8',
    QINGHE_BIND_HOST: '127.0.0.1', QINGHE_INTERNAL_TOKEN: TOKEN, QINGHE_BOOTSTRAP_PASSWORD: BOOTSTRAP,
    QINGHE_APP_DB_PATH: appDb, QINGHE_MODEL_DB_PATH: modelDb, QINGHE_MODEL_URL: modelUrl,
    QINGHE_PASSWORD_ITERATIONS: '1000', QINGHE_LOG_LEVEL: 'warning', QINGHE_SESSION_TTL_MINUTES: '30',
    QINGHE_FORECAST_POLL_INTERVAL_SECONDS: '0.03', QINGHE_FORECAST_JOB_TIMEOUT_SECONDS: '20',
    QINGHE_FORECAST_IDLE_WAIT_SECONDS: '0.05', QINGHE_FORECAST_WORKER_ENABLED: 'true',
  };
  const py = [PYTHON, '-X', 'utf8', '-m', 'uvicorn'];
  spawnService('model', py[0], [...py.slice(1), 'qinghe.model_service:create_app', '--factory', '--port', String(modelPort), '--log-level', 'warning'], { ...env }, path.join(WORK, 'model.log'));
  spawnService('app', py[0], [...py.slice(1), 'qinghe.api:create_app', '--factory', '--port', String(appPort), '--log-level', 'warning'], { ...env }, path.join(WORK, 'app.log'));
  await waitHttp(modelUrl + '/health', { headers: { 'X-Internal-Token': TOKEN } });
  const health = await (await waitHttp(appUrl + '/health')).json();
  check('应用健康检查三项 ok', health.status === 'ok' && Object.values(health.checks).every(v => v.status === 'ok'), health.status);
  console.log('services ready ' + appUrl);

  const profile = path.join(WORK, 'edge-profile');
  const edgeFd = fs.openSync(path.join(WORK, 'edge.log'), 'w');
  browserChild = spawn(EDGE, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check', '--disable-extensions',
    '--disable-background-networking', '--disable-component-update', '--disable-sync', '--hide-crash-restore-bubble',
    '--remote-debugging-port=' + cdpPort, '--user-data-dir=' + profile, '--window-size=1440,1200', 'about:blank',
  ], { stdio: ['ignore', edgeFd, edgeFd], windowsHide: true });
  fs.closeSync(edgeFd);
  children.push({ name: 'edge', child: browserChild, logfile: path.join(WORK, 'edge.log') });
  let target = null;
  for (let i = 0; i < 150; i++) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${cdpPort}/json/list`)).json();
      target = list.find(t => t.type === 'page');
      if (target) break;
    } catch (_) {}
    await sleep(150);
  }
  if (!target) throw new Error('Edge DevTools endpoint not ready');
  ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { ws.addEventListener('open', resolve, { once: true }); ws.addEventListener('error', reject, { once: true }); });
  const cdp = new Cdp(ws);
  const dialogPrompts = [];
  cdp.on('Page.javascriptDialogOpening', p => {
    result.dialogs.push({ type: p.type, message: p.message });
    const promptText = dialogPrompts.shift() || undefined;
    cdp.send('Page.handleJavaScriptDialog', { accept: true, promptText }).catch(e => result.runtimeExceptions.push(String(e)));
  });
  cdp.on('Runtime.exceptionThrown', p => result.runtimeExceptions.push(p.exceptionDetails?.exception?.description || p.exceptionDetails?.text || 'unknown'));
  cdp.on('Log.entryAdded', p => { if (p.entry?.level === 'error') result.consoleErrors.push(p.entry.text); });
  cdp.on('Runtime.consoleAPICalled', p => { if (p.type === 'error') result.consoleErrors.push((p.args || []).map(a => a.value || a.description || '').join(' ')); });
  cdp.on('Network.responseReceived', p => { if (p.response.status >= 400) result.badResponses.push({ url: p.response.url, status: p.response.status, type: p.type }); });
  cdp.on('Network.loadingFailed', p => { if (!p.canceled) result.failedRequests.push({ errorText: p.errorText, type: p.type }); });
  await cdp.send('Page.enable'); await cdp.send('Runtime.enable'); await cdp.send('Log.enable'); await cdp.send('Network.enable');
  await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1100, deviceScaleFactor: 1, mobile: false });
  try { await cdp.send('Browser.setDownloadBehavior', { behavior: 'allow', downloadPath: downloads, eventsEnabled: true }); } catch (_) {}

  async function evaluate(expression) {
    const r = await cdp.send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true, userGesture: true });
    if (r.exceptionDetails) throw new Error('evaluate failed: ' + (r.exceptionDetails.exception?.description || r.exceptionDetails.text));
    return r.result?.value;
  }
  async function waitFor(label, expression, timeout = 20000, interval = 120) {
    const deadline = Date.now() + timeout; let lastError = null;
    while (Date.now() < deadline) {
      try { const v = await evaluate(expression); if (v) return v; } catch (e) { lastError = e; }
      await sleep(interval);
    }
    throw new Error(`timeout waiting for ${label}; expression=${expression}; lastError=${lastError}`);
  }
  const setValue = (selector, value) => evaluate(`(()=>{const e=document.querySelector(${JSON.stringify(selector)}); if(!e) throw new Error('missing ${selector}'); e.value=${JSON.stringify(value)}; e.dispatchEvent(new Event('input',{bubbles:true})); e.dispatchEvent(new Event('change',{bubbles:true})); return e.value;})()`);
  const textOf = selector => evaluate(`(()=>{const e=document.querySelector(${JSON.stringify(selector)}); return e?e.textContent:'';})()`);
  const clickText = (scope, includes) => evaluate(`(()=>{const b=[...document.querySelectorAll(${JSON.stringify(scope)} + ' button')].find(x=>x.textContent.includes(${JSON.stringify(includes)})); if(!b) throw new Error('button not found: '+'${includes}'); b.click(); return b.textContent;})()`);
  async function screenshot(name) {
    const r = await cdp.send('Page.captureScreenshot', { format: 'png', fromSurface: true });
    const p = path.join(EVIDENCE, name); fs.writeFileSync(p, Buffer.from(r.data, 'base64'));
    result.screenshots.push({ path: p, bytes: fs.statSync(p).size });
    console.log('  screenshot -> ' + p);
  }
  async function login(username, password) {
    await waitFor('login form', `document.readyState==='complete' && !!document.getElementById('login-form')`);
    await setValue('#username', username); await setValue('#password', password);
    await evaluate(`document.getElementById('login-button').click()`);
    await waitFor(`${username} logged in`, `document.getElementById('login-view').hidden && !document.getElementById('app-view').hidden && document.getElementById('role-label').textContent.includes(${JSON.stringify(username)})`);
    return textOf('#role-label');
  }
  async function rowButton(name, includes) {
    return evaluate(`(()=>{const row=[...document.querySelectorAll('#schemes-body tbody tr')].find(r=>r.cells[0].textContent.includes(${JSON.stringify(name)})); if(!row) throw new Error('row not found'); const b=[...row.querySelectorAll('button')].find(x=>x.textContent.includes(${JSON.stringify(includes)})); if(!b) throw new Error('row button not found'); b.click(); return true;})()`);
  }
  const rowState = name => evaluate(`(()=>{const row=[...document.querySelectorAll('#schemes-body tbody tr')].find(r=>r.cells[0].textContent.includes(${JSON.stringify(name)})); return row?[...row.cells].map(c=>c.innerText.trim()):null;})()`);

  await cdp.send('Page.navigate', { url: appUrl + '/ui/' });
  await waitFor('page loaded', `document.readyState==='complete' && !!document.getElementById('login-form')`);
  console.log('1) 管理员登录并进入默认预报工作台');
  const adminRole = await login('admin', BOOTSTRAP);
  check('管理员登录后默认进入预报工作台', await evaluate(`!document.getElementById('page-forecast').hidden && document.querySelector('.nav[data-page="forecast"]').classList.contains('active')`), adminRole);
  // 管理员身份下先显示角色提示并禁用起报；非预报员提示按设计优先于“暂无活动方案”引导。
  check('管理员无起报权限：按钮禁用并提示仅预报员可起报', await evaluate(`document.getElementById('start-button').disabled && document.getElementById('forecast-form-hint').textContent.includes('仅预报员可以发起起报') && document.getElementById('forecast-role-note').hidden===false`), await textOf('#forecast-form-hint'));
  check('初始预报记录为空态', await evaluate(`document.getElementById('forecasts-body').textContent.includes('暂无预报记录') && document.getElementById('forecast-total').textContent.includes('共 0 条记录')`), await textOf('#forecast-total'));

  console.log('2) 方案管理 D1：登记草稿 -> 激活 -> 登记第二方案 -> 切换 -> 回滚');
  await evaluate(`document.querySelector('.nav[data-page="schemes"]').click()`);
  await waitFor('schemes page', `!document.getElementById('page-schemes').hidden && !document.getElementById('scheme-admin').hidden && document.querySelectorAll('#sf-param option').length>0 && document.getElementById('schemes-body').textContent.includes('暂无方案')`);
  const paramOptions = await evaluate(`[...document.querySelectorAll('#sf-param option')].map(o=>o.textContent)`);
  check('管理员方案表单加载冻结参数集', paramOptions.some(t => t.includes('calib-2023A')), paramOptions);
  const calibIndex = await evaluate(`[...document.querySelectorAll('#sf-param option')].findIndex(o=>o.textContent.includes('calib-2023A'))`);
  await setValue('#sf-name', '青河一期率定方案'); await setValue('#sf-param', String(calibIndex));
  await evaluate(`document.getElementById('scheme-create').click()`);
  await waitFor('scheme A created draft', `document.getElementById('schemes-body').textContent.includes('青河一期率定方案') && document.getElementById('schemes-body').textContent.includes('draft')`);
  check('界面登记新方案为 draft/rev1 并提示审计', (await textOf('#flash')).includes('新方案已登记为 draft') && (await rowState('青河一期率定方案'))[4].includes('draft') && (await rowState('青河一期率定方案'))[5] === '1', await rowState('青河一期率定方案'));

  dialogPrompts.push('阶段27浏览器验收启用');
  await rowButton('青河一期率定方案', '激活');
  await waitFor('scheme A active', `(()=>{const r=[...document.querySelectorAll('#schemes-body tbody tr')].find(r=>r.cells[0].textContent.includes('青河一期率定方案')); return r && r.innerText.includes('active') && r.cells[5].innerText.trim()==='2';})()`);
  check('界面激活方案 A：active/rev2，提示带审计编号', (await textOf('#flash')).includes('方案已执行') && (await textOf('#flash')).includes('审计'), await textOf('#flash'));
  check('激活前弹出原因输入框', result.dialogs.some(d => d.type === 'prompt' && d.message.includes('激活')), result.dialogs.map(d => d.type));

  await setValue('#sf-name', '青河应急对比方案'); await setValue('#sf-param', String(calibIndex));
  await evaluate(`document.getElementById('scheme-create').click()`);
  await waitFor('scheme B created', `document.querySelectorAll('#schemes-body tbody tr').length===2 && document.getElementById('schemes-body').textContent.includes('青河应急对比方案')`);
  dialogPrompts.push('阶段27浏览器切换对比方案');
  await rowButton('青河应急对比方案', '激活');
  await waitFor('scheme B active A inactive', `(()=>{const rows=[...document.querySelectorAll('#schemes-body tbody tr')]; const a=rows.find(r=>r.cells[0].textContent.includes('青河一期率定方案')); const b=rows.find(r=>r.cells[0].textContent.includes('青河应急对比方案')); return a&&b&&a.innerText.includes('inactive')&&a.cells[5].innerText.trim()==='3'&&b.innerText.includes('active')&&b.cells[5].innerText.trim()==='2';})()`);
  check('界面切换 B 后仅 B active，A 被置换为 inactive/rev3', true, await rowState('青河一期率定方案'));
  dialogPrompts.push('阶段27浏览器回滚至稳定方案');
  await rowButton('青河一期率定方案', '回滚');
  await waitFor('scheme A rolled back active', `(()=>{const rows=[...document.querySelectorAll('#schemes-body tbody tr')]; const a=rows.find(r=>r.cells[0].textContent.includes('青河一期率定方案')); const b=rows.find(r=>r.cells[0].textContent.includes('青河应急对比方案')); return a&&b&&a.innerText.includes('active')&&a.cells[5].innerText.trim()==='4'&&b.innerText.includes('inactive')&&b.cells[5].innerText.trim()==='3';})()`);
  const aState = await rowState('青河一期率定方案'), bState = await rowState('青河应急对比方案');
  check('界面回滚后 A active/rev4、B inactive/rev3', aState[4].includes('active') && aState[5] === '4' && bState[5] === '3', { a: aState, b: bState });
  check('方案管理提示返回成功并含审计编号', (await textOf('#flash')).includes('回滚') && (await textOf('#flash')).includes('审计'), await textOf('#flash'));
  await evaluate(`window.scrollTo(0,0)`); await sleep(200);
  await screenshot('ui-schemes.png');
  result.schemeAdmin = { afterRollback: { a: aState, b: bState }, flash: await textOf('#flash'), promptCount: result.dialogs.length };

  console.log('3) 退出管理员，预报员登录');
  await evaluate(`document.getElementById('logout').click()`);
  await waitFor('login view after logout', `!document.getElementById('login-view').hidden && document.getElementById('app-view').hidden && sessionStorage.getItem('qh_token')===null`);
  await login('forecaster', BOOTSTRAP);
  await waitFor('forecaster forecast workbench ready', `!document.getElementById('page-forecast').hidden && !document.getElementById('start-button').disabled && document.getElementById('forecast-role-note').hidden && document.getElementById('f-scheme').value.length>0 && document.getElementById('forecast-total').textContent.includes('共 0 条记录')`);
  const fOptions = await evaluate(`[...document.querySelectorAll('#f-scheme option')].map(o=>({value:o.value,text:o.textContent}))`);
  const evOptions = await evaluate(`[...document.querySelectorAll('#f-event option')].map(o=>o.value)`);
  check('预报员看到 1 个活动方案且起报按钮可用', fOptions.length === 1 && fOptions[0].text.includes('青河一期率定方案') && fOptions[0].text.includes('rev 4'), fOptions);
  check('历史场次下拉来自 /events', evOptions.includes('event1'), evOptions);
  await setValue('#f-event', 'event1');
  check('预报员可填优先级', await evaluate(`!document.getElementById('f-priority').disabled && [...document.getElementById('f-priority').options].map(o=>o.value).includes('normal')`), await evaluate(`[...document.getElementById('f-priority').options].map(o=>o.value)`));

  console.log('4) 一键起报 -> 轮询到 succeeded -> 详情指标/过程线/快照');
  await evaluate(`document.getElementById('start-button').click()`);
  const flashSubmitted = await waitFor('submission accepted', `(()=>{const t=document.getElementById('flash').textContent; return t.includes('已受理起报')?t:'';})()`, 8000, 80);
  check('一键起报得到 202 受理反馈', flashSubmitted.includes('queued'), flashSubmitted);
  const successDetail = await waitFor('forecast succeeded and detail rendered', `(()=>{const b=document.getElementById('detail-body'); const t=document.getElementById('forecast-total').textContent; return !!b && b.textContent.includes('DC · 确定性系数') && b.textContent.includes('逐时段结果（40 个时段') && t.includes('成功 1');})()`, 25000, 150);
  const ui = await evaluate(`(()=>{
    const b=document.getElementById('detail-body');
    return {
      total:document.getElementById('forecast-total').textContent,
      refreshed:document.getElementById('forecast-refreshed').textContent,
      rows:document.querySelectorAll('#forecasts-body tbody tr').length,
      rowText:document.querySelector('#forecasts-body tbody tr').innerText,
      forecastId:document.querySelector('#forecasts-body tbody tr span.mono').title,
      detailTitle:document.getElementById('detail-title').textContent,
      metrics:[...b.querySelectorAll('.metric')].map(m=>m.innerText.replace(/\\n+/g,' | ')),
      svg:{viewBox:b.querySelector('svg').getAttribute('viewBox'), label:b.querySelector('svg').getAttribute('aria-label'), sims:[...b.querySelectorAll('svg path.fcsim')].map(p=>p.getAttribute('d').length), obs:[...b.querySelectorAll('svg path.fcobs')].map(p=>p.getAttribute('d').length), rainBars:b.querySelectorAll('svg rect.fcrain').length, axisCount:b.querySelectorAll('svg text.fcaxis').length},
      pointRows:b.querySelectorAll('table.dense tbody tr').length,
      firstPoint:[...b.querySelector('table.dense tbody tr').cells].map(c=>c.innerText),
      kv:[...b.querySelectorAll('dl.kv div')].map(d=>d.innerText.replace(/\\n+/g,' | ')),
      stateItems:b.querySelectorAll('dl.kv') .length,
      actions:[...document.getElementById('detail-actions').querySelectorAll('button')].map(x=>x.textContent)
    };})()`);
  result.uiDetail = ui;
  check('预报记录表显示 1 条 succeeded/draft，DC 列可读', ui.rows === 1 && ui.rowText.includes('succeeded') && ui.rowText.includes('draft') && ui.rowText.includes('0.9997'), ui.rowText.replace(/\u0000/g, ' '));
  check('详情指标卡 7 张，含 DC/RMSE/KGE/洪峰/峰现/径流深/耗时', ui.metrics.length === 7 && ui.metrics[0].includes('0.9997') && ui.metrics[1].includes('1.227') && ui.metrics[2].includes('0.9945') && ui.metrics[3].includes('-1.52%') && ui.metrics[4].includes('+0.0 h') && ui.metrics[5].includes('-0.54%'), ui.metrics);
  check('原生 SVG 过程线含模拟实线、实测虚线、雨量柱', ui.svg.sims.length === 1 && ui.svg.sims[0] > 100 && ui.svg.obs.length === 1 && ui.svg.obs[0] > 100 && ui.svg.rainBars > 0 && ui.svg.viewBox === '0 0 980 420', ui.svg);
  check('逐时段表 40 行，首行 period 0 与雨量/蒸发一致', ui.pointRows === 40 && ui.firstPoint[0].trim() === '0' && ui.firstPoint[2].trim() === '0.00' && ui.firstPoint[3].trim() === '0.80', ui.firstPoint);
  const kvJoined = ui.kv.join('\n');
  check('详情展示模型/参数集版本、YAML 与快照哈希、请求审计信息', kvJoined.includes('xaj / 1.0.0') && kvJoined.includes('calib-2023A / 1.0.0') && kvJoined.includes('参数 YAML SHA-256') && kvJoined.includes('输入快照 ID') && kvJoined.includes('snap_') && kvJoined.includes('快照载荷 SHA-256') && kvJoined.includes('请求 ID / 受理审计 ID') && kvJoined.includes('方案 / 修订') && kvJoined.includes('rev 4'), ui.kv);
  check('详情动作区有导出 CSV 与快照回放', ui.actions.includes('导出 CSV') && ui.actions.includes('快照回放'), ui.actions);

  await evaluate(`document.getElementById('detail-panel').scrollIntoView({block:'start'})`); await sleep(350);
  const scrolled = await evaluate(`(()=>{const r=document.getElementById('detail-panel').getBoundingClientRect(); const svg=document.querySelector('#detail-body svg').getBoundingClientRect(); return {panelTop:Math.round(r.top),svgTop:Math.round(svg.top),svgBottom:Math.round(svg.bottom),viewport:window.innerHeight,scrollY:Math.round(window.scrollY)};})()`);
  result.detailScroll = scrolled; console.log('detail geometry ' + JSON.stringify(scrolled));
  await screenshot('ui-forecast-detail.png');
  // 滚到指标卡上方但包含详情标题与过程线。
  await evaluate(`window.scrollBy(0, -60)`); await sleep(200);
  await screenshot('ui-forecast-detail-top.png');

  console.log('5) 记录筛选 + 导出 CSV（浏览器下载）');
  await evaluate(`window.scrollTo(0,0)`); await sleep(100);
  await setValue('#record-status', 'succeeded');
  await waitFor('filter succeeded still shows one row', `document.querySelectorAll('#forecasts-body tbody tr').length===1 && document.getElementById('forecast-total').textContent.includes('成功 1') && document.getElementById('record-status').value==='succeeded'`);
  await setValue('#record-status', 'failed');
  await waitFor('filter failed empty', `document.getElementById('forecasts-body').textContent.includes('暂无预报记录') && document.getElementById('forecast-total').textContent.includes('共 0 条记录')`);
  await setValue('#record-status', '');
  await waitFor('filter all restores one row', `document.querySelectorAll('#forecasts-body tbody tr').length===1`);
  check('记录可按状态筛选并恢复全部', true, 'succeeded=1 / failed=0 / all=1');

  // 重新选中明细，确保导出按钮在当前 DOM 中。
  await evaluate(`document.querySelector('#forecasts-body tbody tr button').click()`); await sleep(200);
  await clickText('#detail-actions', '导出 CSV');
  let downloaded = null;
  for (let i = 0; i < 80; i++) { const files = fs.readdirSync(downloads).filter(f => f.endsWith('.csv')); if (files.length) { const p = path.join(downloads, files[0]); const st = fs.statSync(p); if (st.size > 100) { downloaded = p; break; } } await sleep(150); }
  check('导出 CSV 通过浏览器下载成功', !!downloaded, downloaded);
  const csvText = fs.readFileSync(downloaded, 'utf8'); const csvLines = csvText.split(/\r?\n/).filter(Boolean);
  result.download = { path: downloaded, bytes: fs.statSync(downloaded).size, rows: csvLines.length - 1, header: csvLines[0] };
  check('下载 CSV 为 40 行数据并含首行', csvLines.length === 41 && csvLines[0].includes('period_index'), { rows: csvLines.length - 1, header: csvLines[0] });
  fs.copyFileSync(downloaded, path.join(EVIDENCE, 'ui-forecast-export.csv'));

  console.log('6) 浏览器内快照回放');
  await clickText('#detail-actions', '快照回放');
  await waitFor('replay accepted', `document.getElementById('flash').textContent.includes('已受理快照回放')`, 8000, 80);
  await waitFor('replay succeeded and detail shows it', `(()=>{const b=document.getElementById('detail-body'); return b.textContent.includes('回放来源预报') && b.textContent.includes('成功 1')===false;})()`, 25000, 150).catch(() => {});
  await waitFor('replay record succeeded', `(()=>{const rows=[...document.querySelectorAll('#forecasts-body tbody tr')]; return rows.length===2 && rows.filter(r=>r.innerText.includes('succeeded')).length===2 && document.getElementById('forecast-total').textContent.includes('共 2 条记录');})()`, 25000, 150);
  await waitFor('replay detail rendered', `document.getElementById('detail-body').textContent.includes('回放来源预报')`, 8000, 150);
  const replayUi = await evaluate(`(()=>{const b=document.getElementById('detail-body'); return {total:document.getElementById('forecast-total').textContent,rows:document.querySelectorAll('#forecasts-body tbody tr').length,title:document.getElementById('detail-title').textContent,rowsText:[...document.querySelectorAll('#forecasts-body tbody tr')].map(r=>r.innerText.replace(/\\s+/g,' ')),replaySource:[...b.querySelectorAll('dl.kv')].some(d=>d.innerText.includes('回放来源预报')),metrics:[...b.querySelectorAll('.metric')].slice(0,3).map(m=>m.innerText.replace(/\\n+/g,' | ')),actions:[...document.getElementById('detail-actions').querySelectorAll('button')].map(x=>x.textContent)};})()`);
  result.replayUi = replayUi;
  check('界面回放后记录 2 条且新详情标明回放来源', replayUi.rows === 2 && replayUi.replaySource && replayUi.metrics[0].includes('0.9997'), replayUi.metrics);
  check('回放详情不提供再次回放按钮，仍可导出', !replayUi.actions.includes('快照回放') && replayUi.actions.includes('导出 CSV'), replayUi.actions);
  await evaluate(`document.getElementById('detail-panel').scrollIntoView({block:'start'})`); await sleep(300);
  await evaluate(`window.scrollBy(0, -60)`); await sleep(200);
  await screenshot('ui-forecast-replay.png');

  check('浏览器运行期无 JS 异常', result.runtimeExceptions.length === 0, result.runtimeExceptions);
  check('浏览器控制台无 error', result.consoleErrors.length === 0, result.consoleErrors);
  check('无失败的页面资源请求（favicon 404 单独记录）', result.failedRequests.length === 0, result.failedRequests);
  result.badResponsesNotFavicon = result.badResponses.filter(x => !x.url.endsWith('/favicon.ico'));
  check('无预期外 HTTP 4xx/5xx 资源响应', result.badResponsesNotFavicon.length === 0, result.badResponses);
  result.finished_at = new Date().toISOString(); result.pass = true;
  console.log('\nUI_E2E_OK checks=' + result.checks.length + ' screenshots=' + result.screenshots.length);
}

let exitCode = 0;
try { await main(); } catch (e) { exitCode = 1; result.pass = false; result.failure = e.stack || String(e); console.error('\nUI_E2E_FAILED: ' + (e.stack || e)); }
finally {
  try { if (ws && ws.readyState === 1) await Promise.race([new Cdp(ws).send('Browser.close'), sleep(1500)]); } catch (_) {}
  try { if (browserChild && browserChild.exitCode === null) browserChild.kill(); } catch (_) {}
  for (const { name, child } of children.slice().reverse()) {
    if (name === 'edge') continue;
    try { if (child.exitCode === null) child.kill(); } catch (_) {}
  }
  await sleep(300);
  try { fs.writeFileSync(path.join(EVIDENCE, 'ui-e2e.json'), JSON.stringify(result, null, 2) + '\n', 'utf8'); } catch (e) { console.error('failed to write ui-e2e.json', e); }
  console.log('result written; exit=' + exitCode);
}
process.exit(exitCode);
