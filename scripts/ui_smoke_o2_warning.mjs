// O2 超警预警面板真实浏览器取证：复用阶段 28 全链回归，并以 event2 触发默认阈值预警后截图。
import { spawn } from 'node:child_process';
import net from 'node:net';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const WORK = process.env.QINGHE_UI_WORK_DIR ? path.resolve(process.env.QINGHE_UI_WORK_DIR) : path.join(ROOT, '_probe', 'o2_warning_browser');
const EVIDENCE = process.env.QINGHE_EVIDENCE_DIR ? path.resolve(process.env.QINGHE_EVIDENCE_DIR) : path.join(ROOT, '_evidence', 'o2-warning-ui');
// 预报落库按 Asia/Shanghai 业务日归属；复跑时默认取机器当前业务日，也可显式指定。
const BUSINESS_DATE = process.env.QINGHE_UI_MONITOR_DATE || new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Shanghai' }).format(new Date());
fs.mkdirSync(WORK, { recursive: true });
fs.mkdirSync(EVIDENCE, { recursive: true });
fs.writeFileSync(path.join(WORK, 'sitecustomize.py'), [
  'import hashlib',
  'if not hasattr(hashlib, "file_digest"):',
  '    def file_digest(fileobj, digest):',
  '        h = hashlib.new(digest)',
  '        for chunk in iter(lambda: fileobj.read(65536), b""):',
  '            h.update(chunk)',
  '        return h',
  '    hashlib.file_digest = file_digest',
].join('\n') + '\n', 'utf8');
const PYTHON = process.env.QINGHE_TEST_PYTHON || 'python';
const EDGE = process.env.QINGHE_EDGE_PATH || 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
const TOKEN = 'day28-browser-internal-token-not-for-production';
const BOOTSTRAP = 'Day28-browser-bootstrap-pass';
const sleep = ms => new Promise(r => setTimeout(r, ms));
const freePort = () => new Promise((resolve, reject) => {
  const s = net.createServer(); s.once('error', reject);
  s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => resolve(p)); });
});
const children = [];
let ws = null, browserChild = null;
const result = {
  date: process.env.QINGHE_UI_DATE || '业务闭环阶段', business_date: BUSINESS_DATE, kind: 'edge-headless-cdp-ui-e2e', started_at: new Date().toISOString(),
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
    ...process.env, PYTHONPATH: WORK + path.delimiter + path.join(ROOT, 'src'), PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8',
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
    // 受限自动化会话中 Chromium 子进程无法创建命名管道；一次性测试配置使用 --no-sandbox。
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
  await waitFor('initial forecast empty state', `document.getElementById('forecasts-body').textContent.includes('暂无预报记录') && document.getElementById('forecast-total').textContent.includes('共 0 条记录')`);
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
  const swappedA = await rowState('青河一期率定方案'), swappedB = await rowState('青河应急对比方案');
  check('界面切换 B 后仅 B active，A 被置换为 inactive/rev3', swappedA[4].includes('inactive') && swappedA[5] === '3' && swappedB[4].includes('active') && swappedB[5] === '2', { a: swappedA, b: swappedB });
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

  console.log('3) 值班长退回草案：不产生产品，记录保留并留痕');
  async function relogin(username) {
    await evaluate(`document.getElementById('logout').click()`);
    await waitFor('logout to login view', `!document.getElementById('login-view').hidden && document.getElementById('app-view').hidden && sessionStorage.getItem('qh_token')===null`);
    const role = await login(username, BOOTSTRAP);
    await waitFor(`${username} forecast workbench`, `!document.getElementById('page-forecast').hidden && document.querySelectorAll('#forecasts-body tbody tr').length>0`);
    return role;
  }
  const firstForecastId = await evaluate(`state.selectedForecast`);
  check('首报编号已冻结在详情中', /^fc_[0-9a-f]{16}$/.test(firstForecastId), firstForecastId);
  const chiefRole = await relogin('chief');
  check('值班长登录，角色标签正确', chiefRole.includes('chief'), chiefRole);
  await evaluate(`document.querySelector('#forecasts-body tbody tr button').click()`);
  await waitFor('chief sees draft actions', `document.getElementById('detail-body').textContent.includes('逐时段结果（40 个时段') && document.getElementById('detail-actions').textContent.includes('退回') && document.getElementById('detail-actions').textContent.includes('签发')`);
  dialogPrompts.push('复核退回：请核对输入与过程线后重新起报。');
  await clickText('#detail-actions', '退回');
  const returnedFlash = await waitFor('return feedback', `(()=>{const t=document.getElementById('flash').textContent; return t.includes('已退回')?t:'';})()`, 10000, 100);
  await waitFor('row returned and no product view', `(()=>{const r=document.querySelector('#forecasts-body tbody tr'); return r && r.innerText.includes('returned') && !document.getElementById('product-view');})()`, 10000, 120);
  const returnedState = await evaluate(`(()=>{const f=state.forecastItems.find(x=>x.forecast_id===${JSON.stringify(firstForecastId)}); return {publishStatus:f && f.publish_status,productView:!!document.getElementById('product-view'),table:document.querySelector('#forecasts-body tbody tr').innerText.replace(/\\s+/g,' ')};})()`);
  result.returnFlow = { forecastId: firstForecastId, flash: returnedFlash, state: returnedState };
  check('退回为 returned 且页面无产品视图、无已签发状态', returnedState.publishStatus === 'returned' && !returnedState.productView && returnedState.table.includes('returned') && !returnedState.table.includes('issued'), returnedState);
  check('退回意见经由浏览器 prompt 提交并留痕提示', returnedFlash.includes('returned'), returnedFlash);
  const returnedActions = await evaluate(`[...document.querySelectorAll('#detail-actions button')].map(b=>b.textContent)`);
  const returnedNotice = await textOf('#detail-actions');
  check('已退回预报只读留存，不提供再次签发/更正入口', !returnedActions.includes('签发') && !returnedActions.includes('签发更正产品') && returnedNotice.includes('请重新起报'), { returnedActions, returnedNotice });

  console.log('4) 巡检员确认缺测 P1；未经确认前不可正式签发');
  const inspectorRole = await relogin('inspector');
  check('巡检员登录', inspectorRole.includes('inspector'), inspectorRole);
  await evaluate(`document.querySelector('.nav[data-page="qc"]').click()`);
  await waitFor('qc alert rows ready', `!document.getElementById('page-qc').hidden && document.querySelectorAll('#alerts-body tbody tr').length>=1`);
  const qcBefore = await evaluate(`(()=>{const rows=[...document.querySelectorAll('#alerts-body tbody tr')]; return {total:document.getElementById('alert-total').textContent,rows:rows.map(r=>r.innerText.replace(/\\s+/g,' ')),openButtons:document.querySelectorAll('#alerts-body button').length};})()`);
  dialogPrompts.push('巡检已核实缺测告警，确认继续跟踪；原始观测不改写。');
  const ackResult = await evaluate(`(()=>{const rows=[...document.querySelectorAll('#alerts-body tbody tr')]; const row=rows.find(r=>r.innerText.includes('missing_value') && r.innerText.includes('P1') && r.querySelector('button')); if(!row) throw new Error('missing P1 alert row not found'); const txt=row.innerText.replace(/\\s+/g,' '); row.querySelector('button').click(); return txt;})()`);
  const ackFlash = await waitFor('alert acknowledged feedback', `(()=>{const t=document.getElementById('flash').textContent; return t.includes('已确认')?t:'';})()`, 10000, 100);
  await waitFor('qc acknowledged state rendered', `(()=>{const rows=[...document.querySelectorAll('#alerts-body tbody tr')]; return rows.some(r=>r.innerText.includes('missing_value') && r.innerText.includes('已确认') && r.innerText.includes('巡检已核实缺测告警'));})()`);
  const qcAfter = await evaluate(`(()=>{const rows=[...document.querySelectorAll('#alerts-body tbody tr')]; return {rows:rows.map(r=>r.innerText.replace(/\\s+/g,' ')),openButtons:document.querySelectorAll('#alerts-body button').length};})()`);
  result.qcAck = { before: qcBefore, target: ackResult, after: qcAfter, flash: ackFlash };
  const ackedRow = qcAfter.rows.find(r => r.includes('missing_value') && r.includes('P1') && r.includes('已确认'));
  check('巡检通过确认按钮+prompt确认 P1 缺测告警，确认说明/操作者状态出现', ackFlash.includes('acknowledged') && qcAfter.openButtons === qcBefore.openButtons - 1 && !!ackedRow && ackedRow.includes('usr_inspector_01') && ackedRow.includes('巡检已核实缺测告警'), { flash: ackFlash, ackedRow });
  await screenshot('ui-alerts-acknowledged.png');

  console.log('5) 预报员重新起报：已退回预报是终态，新的成功草稿才可签发');
  await relogin('forecaster');
  await setValue('#f-event', 'event1');
  await evaluate(`document.getElementById('start-button').click()`);
  const resubmitFlash = await waitFor('resubmission accepted', `(()=>{const t=document.getElementById('flash').textContent; return t.includes('已受理起报')?t:'';})()`, 8000, 80);
  const resubmitted = await waitFor('fresh success draft ready', `(()=>{const rows=[...document.querySelectorAll('#forecasts-body tbody tr')]; const b=document.getElementById('detail-body'); return rows.length===2 && state.selectedForecast && state.selectedForecast!==${JSON.stringify(firstForecastId)} && rows.some(r=>r.innerText.includes('draft')&&r.innerText.includes('succeeded')) && b.textContent.includes('逐时段结果（40 个时段') ? {forecastId:state.selectedForecast,rows:rows.map(r=>r.innerText.replace(/\\s+/g,' '))} : null;})()`, 25000, 150);
  const secondDraftId = resubmitted.forecastId;
  result.resubmit = { flash: resubmitFlash, ...resubmitted };
  check('重新起报生成另一条成功草稿，原退回记录保留', /^fc_[0-9a-f]{16}$/.test(secondDraftId) && secondDraftId !== firstForecastId && resubmitted.rows.some(r=>r.includes('returned')&&r.includes('0.9997')) && resubmitted.rows.some(r=>r.includes('draft')&&r.includes('succeeded')), resubmitted.rows);
  check('重新起报得到受理反馈', resubmitFlash.includes('queued'), resubmitFlash);
  console.log('6) 值班长签发新草稿：写入不可变只读产品、冻结 SHA-256、出箱通知');
  await relogin('chief');
  const secondDraftClicked = await evaluate(`(()=>{const row=[...document.querySelectorAll('#forecasts-body tbody tr')].find(r=>r.querySelector('span.mono') && r.querySelector('span.mono').title===${JSON.stringify(secondDraftId)}); if(!row) throw new Error('fresh draft row not found'); row.querySelector('button').click(); return row.innerText.replace(/\\s+/g,' ');})()`);
  await waitFor('fresh draft ready for issue', `state.selectedForecast===${JSON.stringify(secondDraftId)} && document.getElementById('detail-body').textContent.includes('逐时段结果（40 个时段') && [...document.querySelectorAll('#detail-actions button')].some(b=>b.textContent==='签发')`);
  dialogPrompts.push('复核通过，同意签发正式产品。');
  await evaluate(`([...document.querySelectorAll('#detail-actions button')].find(b=>b.textContent==='签发')).click()`);
  const issueFlash = await waitFor('product issued feedback', `(()=>{const t=document.getElementById('flash').textContent; return t.includes('已签发产品')?t:'';})()`, 12000, 100);
  const issued = await waitFor('immutable product view rendered', `(()=>{const dds=[...document.querySelectorAll('#product-view dl.kv dd')]; if(dds.length<4 || !dds[0].textContent.includes('prd_')) return null; return {productId:dds[0].textContent.split(' / ')[0].trim(),forecastId:dds[0].textContent.split(' / ')[1].trim(),sha256:dds[2].textContent.trim(),supersedes:dds[3].textContent.trim(),opinion:document.querySelector('#product-view .product-opinion').textContent.replace(/^签发意见：/,''),headline:document.querySelector('#product-view h4').textContent};})()`, 12000, 120);
  result.issuedProduct = issued;
  check('首版产品在页面只读展示，SHA-256 为64位且无前序产品', /^prd_[0-9a-f]{16}$/.test(issued.productId) && /^[0-9a-f]{64}$/.test(issued.sha256) && issued.supersedes === '—' && issued.forecastId === secondDraftId, {sha256:issued.sha256, clicked:secondDraftClicked});
  await evaluate(`document.getElementById('detail-panel').scrollIntoView({block:'start'})`); await sleep(350);
  await screenshot('ui-product-issued.png');

  console.log('7) 预报员界面快照回放，生成新草案');
  await relogin('forecaster');
  await evaluate(`document.querySelector('#forecasts-body tbody tr button').click()`);
  await waitFor('first forecast replay button ready', `document.getElementById('detail-actions').textContent.includes('快照回放')`);
  await clickText('#detail-actions', '快照回放');
  const replayFlash = await waitFor('replay accepted', `(()=>{const t=document.getElementById('flash').textContent; return t.includes('已受理快照回放')?t:'';})()`, 10000, 100);
  const replayDetail = await waitFor('replay task succeeded in detail', `(()=>{const b=document.getElementById('detail-body'); return b.textContent.includes('回放来源预报') && b.textContent.includes('逐时段结果（40 个时段') && document.querySelectorAll('#forecasts-body tbody tr').length===3 ? true : false;})()`, 26000, 180);
  const replayState = await evaluate(`(()=>{const rows=[...document.querySelectorAll('#forecasts-body tbody tr')]; const sel=document.querySelector('#forecasts-body tbody tr.sel'); return {rows:rows.map(r=>r.innerText.replace(/\\s+/g,' ')),selected:state.selectedForecast,detailTitle:document.getElementById('detail-title').textContent,flash:document.getElementById('flash').textContent};})()`);
  result.replay = { flash: replayFlash, state: replayState };
  check('回放是新预报草案，具备发布状态 draft/回放来源，保留原已签发产品', replayState.selected !== firstForecastId && replayState.rows.some(r=>r.includes('回放自')&&r.includes('draft')) && replayDetail, replayState);
  const secondForecastId = replayState.selected;
  await screenshot('ui-replay-draft.png');

  console.log('8) 值班长对回放草案签发更正产品；原产品保持不变');
  await relogin('chief');
  const secondRowClicked = await evaluate(`(()=>{const row=[...document.querySelectorAll('#forecasts-body tbody tr')].find(r=>r.querySelector('span.mono') && r.querySelector('span.mono').title===${JSON.stringify(secondForecastId)}); if(!row) throw new Error('second forecast row not found'); row.querySelector('button').click(); return row.innerText.replace(/\\s+/g,' ');})()`);
  await waitFor('replay draft selected for correction', `state.selectedForecast===${JSON.stringify(secondForecastId)} && document.getElementById('detail-body').textContent.includes('回放来源预报') && document.getElementById('detail-actions').textContent.includes('签发更正产品')`, 10000, 120);
  dialogPrompts.push('经复核，更正说明解释与冻结时段长度。');
  dialogPrompts.push(issued.productId);
  await clickText('#detail-actions', '签发更正产品');
  const correctionFlash = await waitFor('correction issued feedback', `(()=>{const t=document.getElementById('flash').textContent; return t.includes('已签发更正产品')?t:'';})()`, 12000, 100);
  const corrected = await waitFor('correction product view rendered', `(()=>{const dds=[...document.querySelectorAll('#product-view dl.kv dd')]; if(dds.length<4 || !dds[0].textContent.includes('prd_') || dds[3].textContent.trim()!==${JSON.stringify(issued.productId)}) return null; return {productId:dds[0].textContent.split(' / ')[0].trim(),forecastId:dds[0].textContent.split(' / ')[1].trim(),sha256:dds[2].textContent.trim(),supersedes:dds[3].textContent.trim(),opinion:document.querySelector('#product-view .product-opinion').textContent.replace(/^签发意见：/,''),headline:document.querySelector('#product-view h4').textContent};})()`, 12000, 120);
  const originalAfter = await evaluate(`api('/api/v1/forecasts/${secondDraftId}/product').then(p=>({productId:p.product_id,sha256:p.content_sha256,supersedes:p.supersedes_product_id,forecastId:p.forecast_id,opinion:p.opinion}))`);
  const correctedDetail = await evaluate(`api('/api/v1/forecasts/${secondForecastId}/product').then(p=>({productId:p.product_id,sha256:p.content_sha256,supersedes:p.supersedes_product_id,forecastId:p.forecast_id}))`);
  result.correction = { secondRow: secondRowClicked, flash: correctionFlash, product: corrected, originalAfter, correctedDetail };
  check('更正产品指向首版、新的不可变摘要不同；首版产品内容/哈希/意见保持不变', corrected.supersedes === issued.productId && corrected.sha256 !== issued.sha256 && originalAfter.sha256 === issued.sha256 && originalAfter.productId===issued.productId && originalAfter.opinion===issued.opinion && correctedDetail.productId===corrected.productId, corrected.sha256);
  await evaluate(`document.getElementById('detail-panel').scrollIntoView({block:'start'})`); await sleep(350);
  await screenshot('ui-product-corrected.png');

  console.log('9) 管理员日度监控、通知投递健康与全链审计');
  const adminRoleAgain = await relogin('admin');
  check('管理员二登成功', adminRoleAgain.includes('admin'), adminRoleAgain);
  await evaluate(`document.querySelector('.nav[data-page="monitoring"]').click()`);
  await waitFor('monitoring page rendered', `!document.getElementById('page-monitoring').hidden && document.querySelectorAll('#monitor-summary .metric').length===6 && document.querySelectorAll('#notify-body .metric').length===5`);
  await setValue('#monitor-date', BUSINESS_DATE);
  await evaluate(`document.getElementById('monitor-refresh').click()`);
  const notifyHealth = await waitFor('outbox delivery settled to 7', `(()=>api('/health').then(h=>{const n=h.checks.notification_delivery; return n.status==='ok' && n.delivered===7 && n.pending===0 && n.failed===0 ? n : null;}).catch(()=>null))()`, 20000, 250);
  await evaluate(`document.getElementById('notify-refresh').click()`); await sleep(350);
  const monitoringUi = await evaluate(`(()=>({meta:document.getElementById('monitor-meta').textContent,summary:[...document.querySelectorAll('#monitor-summary .metric')].map(m=>m.innerText.replace(/\\s+/g,' ')),notify:[...document.querySelectorAll('#notify-body .metric')].map(m=>m.innerText.replace(/\\s+/g,' ')),health:${JSON.stringify(notifyHealth)}}))()`);
  result.monitoring = monitoringUi;
  check('界面日度监控成功3/3=100%，平均耗时、缺测/到达率/7日滚动DC均有真实值', monitoringUi.meta.includes(BUSINESS_DATE) && monitoringUi.summary.some(x=>x.includes('预报成功率')&&x.includes('100.0%')) && monitoringUi.summary.some(x=>x.includes('3 / 全部 3')) && monitoringUi.summary.some(x=>/^平均任务耗时 \d+ ms/.test(x)) && monitoringUi.summary.some(x=>x.includes('缺测数 0 ')) && monitoringUi.summary.some(x=>x.includes('数据到达率 —')) && monitoringUi.summary.some(x=>x.includes('7 日滚动 DC 0.9997')), monitoringUi.summary);
  const notify = monitoringUi.health;
  check('通知投递健康为正常，已送达7/待投递0/待重试失败0，界面显示一致', monitoringUi.notify.some(x=>x.includes('投递状态')&&x.includes('正常')) && monitoringUi.notify.some(x=>x.includes('已送达 7 ')) && monitoringUi.notify.some(x=>x.includes('待投递 0 ')) && monitoringUi.notify.some(x=>x.includes('待重试失败 0 ')) && notify.delivered===7 && notify.pending===0 && notify.failed===0, { health: notify, notify: monitoringUi.notify });
  await evaluate(`window.scrollTo(0,0)`); await sleep(250);
  await screenshot('ui-monitoring.png');

  await evaluate(`document.querySelector('.nav[data-page="audit"]').click()`);
  await waitFor('audit rows rendered', `!document.getElementById('page-audit').hidden && document.querySelectorAll('#audit-body tbody tr').length>0`);
  const auditAll = await evaluate(`(()=>({total:document.querySelector('#audit-body .tag').textContent,actions:[...document.querySelectorAll('#audit-body tbody tr')].map(r=>r.cells[2].innerText.trim()),rows:[...document.querySelectorAll('#audit-body tbody tr')].slice(0,20).map(r=>r.innerText.replace(/\\s+/g,' ').slice(0,500))}))()`);
  result.audit = { total: auditAll.total, actions: [...new Set(auditAll.actions)] };
  const mustAudit = ['SCHEME_CREATED','SCHEME_ACTIVATED','SCHEME_ROLLED_BACK','FORECAST_REQUESTED','FORECAST_SUCCEEDED','FORECAST_REPLAYED','FORECAST_RETURNED','QC_ALERT_ACKNOWLEDGED','PRODUCT_ISSUED','PRODUCT_CORRECTION_ISSUED'];
  check('管理员全链审计含方案、起报、退回、巡检确认、签发与更正动作', mustAudit.every(a=>auditAll.actions.includes(a)), result.audit);
  await setValue('#audit-action', 'PRODUCT_CORRECTION_ISSUED');
  await evaluate(`document.querySelector('#audit-filter button[type="submit"]').click()`);
  await waitFor('audit filter correction', `document.querySelectorAll('#audit-body tbody tr').length===1 && document.getElementById('audit-body').innerText.includes('PRODUCT_CORRECTION_ISSUED') && document.getElementById('audit-body').innerText.includes('更正说明')`);
  const auditFiltered = await evaluate(`document.querySelector('#audit-body tbody tr').innerText.replace(/\\s+/g,' ')`);
  check('审计可筛选更正动作，理由、操作者、实体迁移与哈希链可读', auditFiltered.includes(corrected.productId) && auditFiltered.includes('chief') && auditFiltered.includes('draft') && auditFiltered.includes('returned')===false && auditFiltered.includes('prev'), auditFiltered.slice(0,240));
  await evaluate(`window.scrollTo(0,0)`); await sleep(250);
  await screenshot('ui-audit.png');


  console.log('10) O2 超警预警面板：event2 触发默认阈值，巡检员查看并确认');
  await relogin('forecaster');
  const o2Forecast = await evaluate(`(()=>api('/api/v1/schemes').then(d=>{const a=d.items.find(s=>s.status==='active'); if(!a) throw new Error('no active scheme'); return api('/api/v1/forecasts',{method:'POST',headers:{'Idempotency-Key':newKey()},body:JSON.stringify({scheme_id:a.scheme_id,forecast_kind:'historical_replay',priority:'normal',input:{event_id:'event2'}})});}).then(r=>({forecast_id:r.forecast_id,task_status:r.task_status})))()`);
  check('event2 预报已受理用于触发超警', /^fc_[0-9a-f]{16}$/.test(o2Forecast.forecast_id) && o2Forecast.task_status === 'queued', o2Forecast);
  const o2Done = await waitFor('event2 forecast succeeded', `(()=>api('/api/v1/forecasts/${o2Forecast.forecast_id}').then(f=>f.task_status==='succeeded'?{task_status:f.task_status,publish_status:f.publish_status}:null).catch(()=>null))()`, 30000, 200);
  result.o2Forecast = { ...o2Forecast, ...o2Done };
  check('event2 预报执行成功并进入草稿态', o2Done.task_status === 'succeeded' && o2Done.publish_status === 'draft', o2Done);
  const inspRole = await relogin('inspector');
  check('巡检员登录以查看超警预警', inspRole.includes('inspector'), inspRole);
  await evaluate(`document.querySelector('.nav[data-page="monitoring"]').click()`);
  await waitFor('warnings panel table rendered', `!document.getElementById('page-monitoring').hidden && document.querySelectorAll('#warnings-body table tbody tr').length>=1`);
  const warningsOpen = await evaluate(`(()=>{const rows=[...document.querySelectorAll('#warnings-body table tbody tr')]; return {rows:rows.map(r=>r.innerText.replace(/\\s+/g,' ')),buttons:document.querySelectorAll('#warnings-body button').length,panelText:document.querySelector('#warnings-body').innerText.replace(/\\s+/g,' ').slice(0,1200)};})()`);
  result.o2WarningsOpen = warningsOpen;
  check('O2 超警预警面板展示预警行、峰值/阈值与通知渠道，巡检员可见确认按钮', warningsOpen.rows.some(r=>/P1/.test(r) && /m³\/s/.test(r) && /待确认/.test(r) && /确认预警/.test(r)) && warningsOpen.buttons >= 1 && /警戒|保证/.test(warningsOpen.panelText), warningsOpen.rows);
  await evaluate(`document.getElementById('warnings-body').closest('.panel').scrollIntoView({block:'center'})`); await sleep(350);
  await screenshot('ui-o2-warnings-open.png');
  dialogPrompts.push('已核实超警预警，转入值守跟踪。');
  await evaluate(`(()=>{const b=document.querySelector('#warnings-body button'); if(!b) throw new Error('no ack button'); b.click(); return true;})()`);
  const ackFlash2 = await waitFor('warning acknowledged feedback', `(()=>{const t=document.getElementById('flash').textContent; return t.includes('已确认')?t:'';})()`, 12000, 100);
  await waitFor('warning acknowledged rendered', `(()=>{const rows=[...document.querySelectorAll('#warnings-body table tbody tr')]; return rows.some(r=>r.innerText.includes('已确认'));})()`, 12000, 120);
  const warningsAck = await evaluate(`(()=>{const rows=[...document.querySelectorAll('#warnings-body table tbody tr')]; return {rows:rows.map(r=>r.innerText.replace(/\\s+/g,' ')),flash:document.getElementById('flash').textContent};})()`);
  result.o2WarningsAck = { flash: ackFlash2, rows: warningsAck.rows };
  check('巡检员确认超警预警后界面显示已确认与备注，列表保留', ackFlash2.includes('已确认') && warningsAck.rows.some(r=>r.includes('已确认') && r.includes('已核实超警预警')), warningsAck.rows);
  await evaluate(`document.getElementById('warnings-body').closest('.panel').scrollIntoView({block:'center'})`); await sleep(350);
  await screenshot('ui-o2-warnings-ack.png');

  check('浏览器运行期无 JS 异常', result.runtimeExceptions.length === 0, result.runtimeExceptions);
  check('浏览器控制台无 error', result.consoleErrors.length === 0, result.consoleErrors);
  check('无失败的页面资源请求', result.failedRequests.length === 0, result.failedRequests);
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
