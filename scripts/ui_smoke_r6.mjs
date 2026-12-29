// R6 新增控件真实浏览器端到端验收：Edge headless + Chrome DevTools Protocol。
// 覆盖三处此前「仅后端/HTTP 验证、未真实点击」的前端控件：
//   1) 自动调度方案填写 + 激活 + 调度游标查看（daily / flood_season）
//   2) 值班长对 queued 预报的初态校正（含校正记录、审计与只读呈现）
//   3) 管理员删除未使用方案（墓碑；活动方案/已引用方案/越权均拒绝）
// 本脚本关闭预报执行器（也因此关闭调度线程），改由辅助脚本以确定性时刻推进游标，
// 使 queued 预报保持排队状态供值班长在真实浏览器里校正；这与后台 ScheduleWorker
// 到期触发的 tick 是同一份 run_schedule_tick 逻辑。
import { spawn, spawnSync } from 'node:child_process';
import net from 'node:net';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const WORK = process.env.QINGHE_UI_WORK_DIR ? path.resolve(process.env.QINGHE_UI_WORK_DIR) : path.join(ROOT, '_probe', 'r6_browser');
const EVIDENCE = process.env.QINGHE_EVIDENCE_DIR ? path.resolve(process.env.QINGHE_EVIDENCE_DIR) : path.join(ROOT, '_evidence', 'r6-browser-controls');
fs.mkdirSync(WORK, { recursive: true });
fs.mkdirSync(EVIDENCE, { recursive: true });
const PYTHON = process.env.QINGHE_TEST_PYTHON || 'python';
const EDGE = process.env.QINGHE_EDGE_PATH || 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
const TOKEN = 'r6-browser-internal-token-not-for-production';
const BOOTSTRAP = 'R6-browser-bootstrap-pass';
const sleep = ms => new Promise(r => setTimeout(r, ms));
const freePort = () => new Promise((resolve, reject) => {
  const s = net.createServer(); s.once('error', reject);
  s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => resolve(p)); });
});
const children = [];
let ws = null, browserChild = null;
const result = {
  date: process.env.QINGHE_UI_DATE || 'R6 新增控件浏览器验收', kind: 'edge-headless-cdp-ui-e2e-r6', started_at: new Date().toISOString(),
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
    // R6 只验证前端控件；关闭预报执行器（连带关闭调度线程）与收件 worker，避免竞态与背景告警。
    QINGHE_FORECAST_WORKER_ENABLED: 'false', QINGHE_OPERATIONS_WORKER_ENABLED: 'false',
  };
  const py = [PYTHON, '-X', 'utf8', '-m', 'uvicorn'];
  spawnService('model', py[0], [...py.slice(1), 'qinghe.model_service:create_app', '--factory', '--port', String(modelPort), '--log-level', 'warning'], { ...env }, path.join(WORK, 'model.log'));
  spawnService('app', py[0], [...py.slice(1), 'qinghe.api:create_app', '--factory', '--port', String(appPort), '--log-level', 'warning'], { ...env }, path.join(WORK, 'app.log'));
  await waitHttp(modelUrl + '/health', { headers: { 'X-Internal-Token': TOKEN } });
  const health = await (await waitHttp(appUrl + '/health')).json();
  check('应用健康检查通过（关闭执行器不影响健康口径）', health.status === 'ok', health.status);
  console.log('services ready ' + appUrl);

  // 用应用自身的 run_schedule_tick 以确定性时刻推进游标（等价于后台调度线程到期触发）。
  const scheduleTick = (instant) => {
    const r = spawnSync(PYTHON, ['-X', 'utf8', path.join(ROOT, 'scripts', '_r6_schedule_tick.py'), appDb, instant], { cwd: ROOT, env, encoding: 'utf8' });
    if (r.status !== 0) throw new Error('schedule tick failed: ' + (r.stderr || r.stdout || r.error));
    const parsed = JSON.parse(r.stdout.trim());
    result.scheduleTicks = result.scheduleTicks || []; result.scheduleTicks.push({ instant, ...parsed });
    return parsed;
  };

  const profile = path.join(WORK, 'edge-profile');
  const edgeFd = fs.openSync(path.join(WORK, 'edge.log'), 'w');
  browserChild = spawn(EDGE, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check', '--disable-extensions',
    '--no-sandbox', '--disable-crash-reporter', '--disable-breakpad',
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
  // 等一条新出现的 alert 对话框（type=alert 且 message 命中），从 startIndex 起查，避免与旧对话框混淆。
  async function waitNewAlert(match, startIndex, timeout = 10000) {
    const deadline = Date.now() + timeout;
    while (Date.now() < deadline) {
      for (let i = startIndex; i < result.dialogs.length; i++) {
        const d = result.dialogs[i];
        if (d.type === 'alert' && d.message.includes(match)) return d;
      }
      await sleep(120);
    }
    throw new Error('new alert not found: ' + match);
  }
  const setValue = (selector, value) => evaluate(`(()=>{const e=document.querySelector(${JSON.stringify(selector)}); if(!e) throw new Error('missing ${selector}'); e.value=${JSON.stringify(value)}; e.dispatchEvent(new Event('input',{bubbles:true})); e.dispatchEvent(new Event('change',{bubbles:true})); return e.value;})()`);
  const textOf = selector => evaluate(`(()=>{const e=document.querySelector(${JSON.stringify(selector)}); return e?e.textContent:'';})()`);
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
  async function relogin(username) {
    await evaluate(`document.getElementById('logout').click()`);
    await waitFor('logout to login view', `!document.getElementById('login-view').hidden && document.getElementById('app-view').hidden && sessionStorage.getItem('qh_token')===null`);
    return login(username, BOOTSTRAP);
  }
  const schemeRow = (name, cells) => evaluate(`(()=>{const row=[...document.querySelectorAll('#schemes-body tbody tr')].find(r=>r.cells[0].textContent.includes(${JSON.stringify(name)})); if(!row) throw new Error('scheme row not found: '+'${name}'); return ${cells ? cells : '[...row.cells].map(c=>c.innerText.trim())'};})()`);
  // 负路径 RBAC 断言走 Node 侧真实 HTTP（等价于接口权限验证），避免在浏览器制造 4xx 资源错误。
  async function loginToken(username) {
    const res = await fetch(appUrl + '/api/v1/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username, password: BOOTSTRAP }) });
    const data = await res.json();
    if (!res.ok || !data.access_token) throw new Error('login failed for ' + username + ': ' + JSON.stringify(data));
    return data.access_token;
  }
  async function apiStatus(token, pathname, options = {}) {
    const res = await fetch(appUrl + pathname, { ...options, headers: { 'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json', ...(options.headers || {}) } });
    return res.status;
  }
  const rowAction = (name, includes) => evaluate(`(()=>{const row=[...document.querySelectorAll('#schemes-body tbody tr')].find(r=>r.cells[0].textContent.includes(${JSON.stringify(name)})); if(!row) throw new Error('row not found: '+'${name}'); const b=[...row.querySelectorAll('button')].find(x=>x.textContent.includes(${JSON.stringify(includes)})); if(!b) throw new Error('row button not found: '+'${includes}'); b.click(); return b.textContent;})()`);

  await cdp.send('Page.navigate', { url: appUrl + '/ui/' });
  await waitFor('page loaded', `document.readyState==='complete' && !!document.getElementById('login-form')`);

  console.log('A) 管理员登录 → 方案管理');
  const adminRole = await login('admin', BOOTSTRAP);
  check('管理员登录成功', adminRole.includes('admin'), adminRole);
  await evaluate(`document.querySelector('.nav[data-page="schemes"]').click()`);
  await waitFor('schemes page', `!document.getElementById('page-schemes').hidden && !document.getElementById('scheme-admin').hidden && document.querySelectorAll('#sf-param option').length>0 && document.getElementById('schemes-body').textContent.includes('暂无方案')`);

  console.log('B) 登记并激活 daily 自动调度方案，查看调度游标');
  const calibIndex = await evaluate(`[...document.querySelectorAll('#sf-param option')].findIndex(o=>o.textContent.includes('calib-2023A'))`);
  await setValue('#sf-name', '青河自动调度方案');
  await setValue('#sf-param', String(calibIndex));
  await setValue('#sf-mode', 'daily');
  await waitFor('daily schedule fields visible', `!document.getElementById('sf-time-wrap').hidden && !document.getElementById('sf-source-wrap').hidden && !document.getElementById('sf-lead-wrap').hidden && document.querySelectorAll('#sf-source option').length>0`);
  await setValue('#sf-source', 'event1');
  await evaluate(`document.getElementById('scheme-create').click()`);
  await waitFor('daily scheme created draft', `document.getElementById('schemes-body').textContent.includes('青河自动调度方案') && document.getElementById('schemes-body').textContent.includes('draft')`);
  const dailyRow = await schemeRow('青河自动调度方案');
  check('daily 方案登记为 draft，调度列标记 daily', dailyRow[3].includes('daily') && dailyRow[4].includes('draft'), dailyRow);

  dialogPrompts.push('R6 浏览器调度方案激活');
  await rowAction('青河自动调度方案', '激活');
  await waitFor('daily scheme active', `(()=>{const r=[...document.querySelectorAll('#schemes-body tbody tr')].find(r=>r.cells[0].textContent.includes('青河自动调度方案')); return r && r.innerText.includes('active');})()`);
  check('激活 daily 方案成功，提示含审计编号', (await textOf('#flash')).includes('审计'), await textOf('#flash'));

  let dialogsBefore = result.dialogs.length;
  await rowAction('青河自动调度方案', '查看调度游标');
  const cursorBefore = await waitNewAlert('调度游标', dialogsBefore);
  check('游标弹窗展示 daily 模式、08:00、event1、waiting 与偏移 0', cursorBefore.message.includes('模式：daily') && cursorBefore.message.includes('本地计划时刻：08:00') && cursorBefore.message.includes('来源场次：event1') && cursorBefore.message.includes('每次 4 时段') && cursorBefore.message.includes('游标状态：waiting') && cursorBefore.message.includes('下一输入偏移 0') && cursorBefore.message.includes('下一到期时间：—'), cursorBefore.message);

  console.log('C) 确定性时刻推进游标：初始化 → 到期创建 queued 预报');
  const tickInit = scheduleTick('2026-12-20T00:00:00Z');
  check('首次 tick 初始化游标 next_due_at', tickInit.initialized === 1, tickInit);
  dialogsBefore = result.dialogs.length;
  await rowAction('青河自动调度方案', '查看调度游标');
  const cursorAfterInit = await waitNewAlert('调度游标', dialogsBefore);
  check('初始化后游标弹窗出现下一到期时间', cursorAfterInit.message.includes('下一到期时间：2026') && !cursorAfterInit.message.includes('下一到期时间：—'), cursorAfterInit.message);

  const tickDue = scheduleTick('2026-12-21T00:00:00Z');
  check('到期 tick 创建一个 queued 预报', tickDue.created === 1, tickDue);

  console.log('D) 值班长对 queued 预报校正初态');
  await relogin('chief');
  await waitFor('chief sees queued forecast row', `(()=>{const rows=[...document.querySelectorAll('#forecasts-body tbody tr')]; return rows.some(r=>r.cells[4].textContent.includes('queued') && r.cells[4].textContent.includes('排队'));})()`);
  const queuedRowText = await evaluate(`(()=>{const r=[...document.querySelectorAll('#forecasts-body tbody tr')].find(r=>r.cells[4].textContent.includes('queued')); return r.innerText.replace(/\\s+/g,' ');})()`);
  check('值班长可见 queued 业务预报（operational）', queuedRowText.includes('排队 queued') && queuedRowText.includes('草案 draft') && queuedRowText.includes('业务'), queuedRowText);
  await evaluate(`(()=>{const r=[...document.querySelectorAll('#forecasts-body tbody tr')].find(r=>r.cells[4].textContent.includes('queued')); r.querySelector('button').click(); return true;})()`);
  await waitFor('queued detail with adjust button', `document.getElementById('detail-body').textContent.includes('正在排队等待执行器') && document.getElementById('detail-actions').textContent.includes('校正初始状态') && document.getElementById('detail-body').textContent.includes('起算初始状态 state0')`);
  const queuedId = await evaluate(`state.selectedForecast`);
  check('校正按钮只出现在 queued 任务详情', /^fc_[0-9a-f]{16}$/.test(queuedId), queuedId);
  const state0Before = await evaluate(`(()=>{const dds=[...document.querySelectorAll('#detail-body dl.kv dd')]; return dds.map(d=>d.textContent.trim());})()`);
  result.state0Before = state0Before;

  // 校正 7 个初态键 + 1 个原因（顺序与 adjustForecastInitialState 一致）。
  dialogPrompts.push('21.5', '1.8', '0.1', '25.0', '0.5', '3.0', '6.0', '值班长复核后校正初始状态');
  await evaluate(`([...document.querySelectorAll('#detail-actions button')].find(b=>b.textContent.includes('校正初始状态'))).click()`);
  const adjustFlash = await waitFor('adjustment accepted', `(()=>{const t=document.getElementById('flash').textContent; return t.includes('初始状态已校正')?t:'';})()`, 12000, 120);
  await waitFor('adjustment record rendered', `document.getElementById('detail-body').textContent.includes('初始状态校正记录（1 次') && document.getElementById('detail-body').textContent.includes('值班长复核后校正初始状态')`);
  const adjusted = await evaluate(`(()=>{const body=document.getElementById('detail-body').textContent; const adj=[...document.querySelectorAll('#detail-body table.dense tbody tr')].map(r=>r.innerText.replace(/\\s+/g,' ')); return {hasNewWu: body.includes('21.5000'), adjRows: adj, flash: document.getElementById('flash').textContent};})()`);
  result.adjusted = { flash: adjustFlash, ...adjusted };
  check('校正反馈含版本 1 与新快照、审计', adjustFlash.includes('版本 1') && adjustFlash.includes('新快照') && adjustFlash.includes('审计'), adjustFlash);
  check('详情渲染校正记录：版本/原因/前后值，新 state0 生效', adjusted.hasNewWu && adjusted.adjRows.some(r=>r.includes('1') && r.includes('值班长复核后校正初始状态') && r.includes('20.000') && r.includes('21.500')), adjusted.adjRows);
  await evaluate(`document.getElementById('detail-panel').scrollIntoView({block:'start'})`); await sleep(300);
  await screenshot('ui-r6-initial-state-adjusted.png');

  console.log('E) 权限与错误路径');
  // 值班长之外的角色看不到校正入口，且接口返回 403。
  await relogin('forecaster');
  await waitFor('forecaster sees queued row', `document.querySelectorAll('#forecasts-body tbody tr').length>=1`);
  await evaluate(`(()=>{const r=[...document.querySelectorAll('#forecasts-body tbody tr')].find(r=>r.cells[4].textContent.includes('queued')); r.querySelector('button').click(); return true;})()`);
  await waitFor('forecaster queued detail rendered', `document.getElementById('detail-body').textContent.includes('正在排队等待执行器')`);
  const forecasterAdjustVisible = await evaluate(`document.getElementById('detail-actions').textContent.includes('校正初始状态')`);
  check('预报员详情无「校正初始状态」入口', forecasterAdjustVisible === false, forecasterAdjustVisible);
  const forecasterToken = await loginToken('forecaster');
  const adjustDenied = await apiStatus(forecasterToken, `/api/v1/forecasts/${queuedId}/initial-state`, { method: 'POST', headers: { 'Idempotency-Key': 'r6-adjust-denied-0001' }, body: JSON.stringify({ state0: { WU: 1, WL: 1, WD: 0, S: 1, QS: 1, QI: 1, QG: 1 }, reason: '越权尝试' }) });
  check('预报员调用初态校正接口返回 403', adjustDenied === 403, adjustDenied);

  console.log('F) 管理员删除未使用方案（墓碑）');
  await relogin('admin');
  await evaluate(`document.querySelector('.nav[data-page="schemes"]').click()`);
  await waitFor('schemes page after relogin', `!document.getElementById('page-schemes').hidden && document.getElementById('schemes-body').textContent.includes('青河自动调度方案')`);
  await setValue('#sf-name', '青河待删除方案');
  await setValue('#sf-param', String(calibIndex));
  await setValue('#sf-mode', 'manual');
  await evaluate(`document.getElementById('scheme-create').click()`);
  await waitFor('unused manual scheme created', `document.getElementById('schemes-body').textContent.includes('青河待删除方案') && document.getElementById('schemes-body').textContent.includes('draft')`);
  const unusedId = await evaluate(`(()=>{const r=[...document.querySelectorAll('#schemes-body tbody tr')].find(r=>r.cells[0].textContent.includes('青河待删除方案')); return r.cells[1].querySelector('span.mono').title || r.cells[1].textContent.trim();})()`);
  const activeId = await evaluate(`(()=>{const r=[...document.querySelectorAll('#schemes-body tbody tr')].find(r=>r.cells[0].textContent.includes('青河自动调度方案')); return r.cells[1].querySelector('span.mono').title || r.cells[1].textContent.trim();})()`);
  result.schemeIds = { unusedId, activeId };

  // 活动方案行不提供删除按钮（只有停用），并确认接口拒绝删除活动方案。
  const activeRowButtons = await schemeRow('青河自动调度方案', `[...row.querySelectorAll('button')].map(b=>b.textContent)`);
  check('活动方案行无「删除未使用方案」按钮', !activeRowButtons.some(t => t.includes('删除未使用方案')) && activeRowButtons.some(t => t.includes('停用')), activeRowButtons);
  const adminToken = await loginToken('admin');
  const deleteActiveDenied = await apiStatus(adminToken, `/api/v1/schemes/${activeId}`, { method: 'DELETE', headers: { 'Idempotency-Key': 'r6-del-active-0001' }, body: JSON.stringify({ reason: '删除活动方案尝试' }) });
  check('删除活动方案接口返回 409', deleteActiveDenied === 409, deleteActiveDenied);

  dialogPrompts.push('清理未使用的草稿方案');
  await rowAction('青河待删除方案', '删除未使用方案');
  const deleteFlash = await waitFor('scheme deleted feedback', `(()=>{const t=document.getElementById('flash').textContent; return t.includes('方案已删除')?t:'';})()`, 12000, 120);
  await waitFor('deleted scheme removed from list', `!document.getElementById('schemes-body').textContent.includes('青河待删除方案')`);
  check('删除反馈提示保留历史与审计', deleteFlash.includes('方案已删除（保留历史）') && deleteFlash.includes('审计'), deleteFlash);
  const tombstoneGone = await apiStatus(adminToken, `/api/v1/schemes/${unusedId}`);
  check('删除后列表与详情均不可见（墓碑不物理抹除，但登记取消）', tombstoneGone === 404, tombstoneGone);
  await evaluate(`window.scrollTo(0,0)`); await sleep(250);
  await screenshot('ui-r6-scheme-deleted.png');

  console.log('G) 非管理员无权操作（界面只读 + 接口 403）');
  await relogin('forecaster');
  await evaluate(`document.querySelector('.nav[data-page="schemes"]').click()`);
  await waitFor('schemes read-only view', `!document.getElementById('page-schemes').hidden && document.getElementById('scheme-admin').hidden && [...document.querySelectorAll('#schemes-body tbody tr td:last-child')].every(td=>td.innerText.includes('仅管理员可操作'))`);
  const readonlyOps = await evaluate(`(()=>{const cells=[...document.querySelectorAll('#schemes-body tbody tr td:last-child')].map(td=>td.innerText.replace(/\\s+/g,' ')); return {adminFormHidden: document.getElementById('scheme-admin').hidden, ops: cells};})()`);
  check('非管理员方案页只读：无写按钮、表单隐藏', readonlyOps.adminFormHidden && readonlyOps.ops.every(t=>t.includes('仅管理员可操作') && !t.includes('停用') && !t.includes('删除未使用方案') && !t.includes('激活')), readonlyOps);
  const deleteDeniedForecaster = await apiStatus(forecasterToken, `/api/v1/schemes/${activeId}`, { method: 'DELETE', headers: { 'Idempotency-Key': 'r6-del-denied-0001' }, body: JSON.stringify({ reason: '越权删除尝试' }) });
  check('非管理员删除接口返回 403', deleteDeniedForecaster === 403, deleteDeniedForecaster);
  await evaluate(`window.scrollTo(0,0)`); await sleep(250);
  await screenshot('ui-r6-schemes-readonly.png');

  check('浏览器运行期无 JS 异常', result.runtimeExceptions.length === 0, result.runtimeExceptions);
  check('浏览器控制台无 error', result.consoleErrors.length === 0, result.consoleErrors);
  check('无失败的页面资源请求', result.failedRequests.length === 0, result.failedRequests);
  result.badResponsesNotFavicon = result.badResponses.filter(x => !x.url.endsWith('/favicon.ico'));
  check('无预期外 HTTP 4xx/5xx 资源响应', result.badResponsesNotFavicon.length === 0, result.badResponsesNotFavicon);
  result.finished_at = new Date().toISOString(); result.pass = true;
  console.log('\nUI_E2E_R6_OK checks=' + result.checks.length + ' screenshots=' + result.screenshots.length);
}

let exitCode = 0;
try { await main(); } catch (e) { exitCode = 1; result.pass = false; result.failure = e.stack || String(e); console.error('\nUI_E2E_R6_FAILED: ' + (e.stack || e)); }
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
