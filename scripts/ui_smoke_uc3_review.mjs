// UC3 预报复盘真实浏览器验收：Edge headless + Chrome DevTools Protocol。
// 验证：两条不同方案预报 → 选择对比 → 逐点/逐指标差值过程线与差值表 → 误差分析 CSV 下载 → 页面无异常。
import { spawn } from 'node:child_process';
import net from 'node:net';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const WORK = process.env.QINGHE_UI_WORK_DIR ? path.resolve(process.env.QINGHE_UI_WORK_DIR) : path.join(ROOT, '_probe', 'uc3_browser');
const EVIDENCE = process.env.QINGHE_EVIDENCE_DIR ? path.resolve(process.env.QINGHE_EVIDENCE_DIR) : path.join(ROOT, '_evidence', 'forecast-review');
fs.mkdirSync(WORK, { recursive: true });
fs.mkdirSync(EVIDENCE, { recursive: true });
const PYTHON = process.env.QINGHE_TEST_PYTHON || 'python';
const EDGE = process.env.QINGHE_EDGE_PATH || 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
const TOKEN = 'uc3-browser-internal-token-not-for-production';
const BOOTSTRAP = 'Uc3-browser-bootstrap-pass';
const sleep = ms => new Promise(r => setTimeout(r, ms));
const freePort = () => new Promise((resolve, reject) => {
  const s = net.createServer(); s.once('error', reject);
  s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => resolve(p)); });
});
const children = [];
let ws = null, browserChild = null;
const result = {
  date: '预报复盘阶段', kind: 'edge-headless-cdp-ui-e2e', started_at: new Date().toISOString(),
  checks: [], consoleErrors: [], runtimeExceptions: [], badResponses: [], failedRequests: [], dialogs: [], screenshots: [], pass: false,
};
const check = (name, condition, detail) => {
  const item = { name, ok: Boolean(condition), detail };
  result.checks.push(item);
  if (!condition) throw new Error('CHECK FAILED: ' + name + ' :: ' + JSON.stringify(detail));
  console.log('  OK ' + name + (detail === undefined ? '' : ' :: ' + String(typeof detail === 'string' ? detail : JSON.stringify(detail)).slice(0, 220)));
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
    cdp.send('Page.handleJavaScriptDialog', { accept: true, promptText: dialogPrompts.shift() || undefined }).catch(e => result.runtimeExceptions.push(String(e)));
  });
  cdp.on('Runtime.exceptionThrown', p => result.runtimeExceptions.push(p.exceptionDetails?.exception?.description || p.exceptionDetails?.text || 'unknown'));
  cdp.on('Log.entryAdded', p => { if (p.entry?.level === 'error') result.consoleErrors.push(p.entry.text); });
  cdp.on('Runtime.consoleAPICalled', p => { if (p.type === 'error') result.consoleErrors.push((p.args || []).map(a => a.value || a.description || '').join(' ')); });
  cdp.on('Network.responseReceived', p => { if (p.response.status >= 400) result.badResponses.push({ url: p.response.url, status: p.response.status, type: p.type }); });
  cdp.on('Network.loadingFailed', p => { if (!p.canceled) result.failedRequests.push({ errorText: p.errorText, type: p.type }); });
  await cdp.send('Page.enable'); await cdp.send('Runtime.enable'); await cdp.send('Log.enable'); await cdp.send('Network.enable');
  await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1200, deviceScaleFactor: 1, mobile: false });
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
  async function logout() {
    await evaluate(`document.getElementById('logout').click()`);
    await waitFor('logout to login view', `!document.getElementById('login-view').hidden && document.getElementById('app-view').hidden && sessionStorage.getItem('qh_token')===null`);
  }
  async function rowButton(name, includes) {
    return evaluate(`(()=>{const row=[...document.querySelectorAll('#schemes-body tbody tr')].find(r=>r.cells[0].textContent.includes(${JSON.stringify(name)})); if(!row) throw new Error('row not found'); const b=[...row.querySelectorAll('button')].find(x=>x.textContent.includes(${JSON.stringify(includes)})); if(!b) throw new Error('row button not found'); b.click(); return true;})()`);
  }
  async function createScheme(name, paramText) {
    await evaluate(`document.querySelector('.nav[data-page="schemes"]').click()`);
    await waitFor('schemeable', `!document.getElementById('page-schemes').hidden && !document.getElementById('scheme-admin').hidden && document.querySelectorAll('#sf-param option').length>0`);
    const idx = await evaluate(`[...document.querySelectorAll('#sf-param option')].findIndex(o=>o.textContent.includes(${JSON.stringify(paramText)}))`);
    if (idx < 0) throw new Error('param option not found: ' + paramText);
    await setValue('#sf-name', name); await setValue('#sf-param', String(idx));
    await evaluate(`document.getElementById('scheme-create').click()`);
    await waitFor('scheme created ' + name, `document.getElementById('schemes-body').textContent.includes(${JSON.stringify(name)})`);
  }
  async function activateScheme(name, promptText, action = '激活 / 切换') {
    dialogPrompts.push(promptText);
    await rowButton(name, action);
    await waitFor('scheme active ' + name, `(()=>{const r=[...document.querySelectorAll('#schemes-body tbody tr')].find(r=>r.cells[0].textContent.includes(${JSON.stringify(name)})); return r && r.cells[4].innerText.includes('活动 active');})()`);
  }
  async function submitForecast(expectedScheme, expectedCount) {
    await waitFor('forecaster workbench ' + expectedScheme, `!document.getElementById('page-forecast').hidden && !document.getElementById('start-button').disabled && document.getElementById('forecast-role-note').hidden`);
    const options = await evaluate(`[...document.querySelectorAll('#f-scheme option')].map(o=>o.textContent)`);
    check('预报员只看到当前活动方案：' + expectedScheme, options.length === 1 && options[0].includes(expectedScheme), options);
    await setValue('#f-event', 'event1');
    await evaluate(`document.getElementById('start-button').click()`);
    const flash = await waitFor('submission accepted', `(()=>{const t=document.getElementById('flash').textContent; return t.includes('已受理起报')?t:'';})()`, 8000, 80);
    check('起报得到 202 受理反馈', flash.includes('queued'), flash);
    await waitFor('forecast succeeded and detail rendered', `(()=>{const b=document.getElementById('detail-body'); return !!b && state.page==='forecast' && state.forecastItems.length===${expectedCount} && state.forecastItems.filter(x=>x.task_status==='succeeded').length===${expectedCount} && state.forecastItems.find(x=>x.forecast_id===state.selectedForecast)?.task_status==='succeeded' && b.textContent.includes('DC · 确定性系数') && b.textContent.includes('逐时段结果（40 个时段') && document.getElementById('compare-run');})()`, 25000, 150);
    return evaluate(`state.selectedForecast`);
  }

  await cdp.send('Page.navigate', { url: appUrl + '/ui/' });
  await waitFor('page loaded', `document.readyState==='complete' && !!document.getElementById('login-form')`);
  console.log('1) 管理员登记并激活两个方案（A=率定参数，B=初始对照参数）');
  await login('admin', BOOTSTRAP);
  await createScheme('青河一期率定方案', 'calib-2023A');
  await activateScheme('青河一期率定方案', 'UC3 浏览器验收激活方案 A');
  await createScheme('青河初值对照方案', 'initial-v0');
  await activateScheme('青河初值对照方案', 'UC3 浏览器验收激活方案 B');

  console.log('2) 预报员用方案 B 起报历史场次 event1');
  await logout();
  await login('forecaster', BOOTSTRAP);
  const firstId = await submitForecast('青河初值对照方案', 1);
  check('方案 B 预报编号已冻结', /^fc_[0-9a-f]{16}$/.test(firstId), firstId);

  console.log('3) 管理员回滚并切换到方案 A，预报员再次对 event1 起报');
  await logout();
  await login('admin', BOOTSTRAP);
  await evaluate(`document.querySelector('.nav[data-page="schemes"]').click()`);
  await waitFor('schemes page visible', `!document.getElementById('page-schemes').hidden`);
  await sleep(600);
  console.log('  schemes rows: ' + JSON.stringify(await evaluate(`[...document.querySelectorAll('#schemes-body tbody tr')].map(r=>[...r.cells].slice(0,5).map(c=>c.innerText.trim()))`)));
  await waitFor('schemes page ready', `!document.getElementById('page-schemes').hidden && document.querySelectorAll('#schemes-body tbody tr').length>=2`);
  await activateScheme('青河一期率定方案', 'UC3 浏览器验收回滚到率定方案 A', '回滚');
  await logout();
  await login('forecaster', BOOTSTRAP);
  const secondId = await submitForecast('青河一期率定方案', 2);
  check('方案 A 预报编号已冻结且不同于方案 B', /^fc_[0-9a-f]{16}$/.test(secondId) && secondId !== firstId, { firstId, secondId });
  check('对比/误差分析/导出动作按钮均在详情动作区', await evaluate(`(()=>{const a=[...document.querySelectorAll('#detail-actions button')].map(x=>x.textContent); return ['导出 CSV','导出误差分析 CSV','快照回放'].every(t=>a.some(x=>x.includes(t)));})()`), await evaluate(`[...document.querySelectorAll('#detail-actions button')].map(x=>x.textContent)`));

  console.log('4) 在详情内选择另一条成功预报并生成对比');
  await waitFor('compare controls ready', `(()=>{const s=document.getElementById('compare-other'); return s && !s.disabled && [...s.options].some(o=>o.value===${JSON.stringify(firstId)}) && !document.getElementById('compare-run').disabled;})()`);
  const compareOptions = await evaluate(`[...document.querySelectorAll('#compare-other option')].map(o=>({value:o.value,text:o.textContent}))`);
  check('对比下拉仅列出另一条已成功预报', compareOptions.length === 1 && compareOptions[0].value === firstId, compareOptions);
  await setValue('#compare-other', firstId);
  await evaluate(`document.getElementById('compare-run').click()`);
  await waitFor('comparison rendered', `(()=>{const b=document.getElementById('compare-result'); return b && b.textContent.includes('指标差值（对比预报 − 本预报）') && b.querySelectorAll('svg path.fcother').length===1 && b.querySelectorAll('svg path.fcsim').length===1 && b.querySelectorAll('svg path.fcobs').length===1 && b.querySelectorAll('table.dense').length===2;})()`, 20000, 120);
  const compare = await evaluate(`(()=>{
    const host=document.getElementById('compare-result');
    const tables=[...host.querySelectorAll('table.dense')];
    const rows=t=>[...t.querySelectorAll('tbody tr')].map(r=>[...r.cells].map(c=>c.innerText.trim()));
    const metricRows=rows(tables[0]), pointRows=rows(tables[1]);
    const svg=host.querySelector('svg');
    return {
      summary:[...host.querySelectorAll('.compare-side')].map(x=>x.innerText.replace(/\\n+/g,' | ')),
      metricRows, metricHead:[...tables[0].querySelectorAll('thead th')].map(x=>x.innerText.trim()),
      pointRows:pointRows.length, firstPoint:pointRows[0], lastPoint:pointRows[pointRows.length-1],
      pointHead:[...tables[1].querySelectorAll('thead th')].map(x=>x.innerText.trim()),
      svg:{viewBox:svg.getAttribute('viewBox'), label:svg.getAttribute('aria-label'), sim:host.querySelector('svg path.fcsim').getAttribute('d').length, other:host.querySelector('svg path.fcother').getAttribute('d').length, obs:host.querySelector('svg path.fcobs').getAttribute('d').length, axis:host.querySelectorAll('svg text.fcaxis').length},
      deltaPos:host.querySelectorAll('.delta-pos').length, deltaNeg:host.querySelectorAll('.delta-neg').length,
      legend:host.querySelector('.legend')?host.querySelector('.legend').innerText.replace(/\\s+/g,' '):'',
      flash:document.getElementById('flash').textContent,
      stateCompare:{baseId:state.compare&&state.compare.baseId,otherId:state.compare&&state.compare.otherId,loading:state.compare&&state.compare.loading,hasData:!!(state.compare&&state.compare.data)},
      forecastRows:document.querySelectorAll('#forecasts-body tbody tr').length,
      total:document.getElementById('forecast-total').textContent
    };})()`);
  result.compare = compare;
  const metricDeltaTexts = compare.metricRows.map(r=>r[3]);
  check('对比两侧摘要包含两条已成功预报与快照场次', compare.summary.length === 2 && compare.summary[0].includes('历史复盘') && compare.summary[0].includes('event1') && compare.summary[1].includes('event1'), compare.summary);
  check('指标差值表 10 项，表头为 本预报/对比预报/差值 Δ 且含非零差值', compare.metricRows.length === 10 && compare.metricHead.join('|').includes('差值 Δ') && metricDeltaTexts.some(t=>t!=='' && t!=='—' && !/^[+-]?0(?:\.0+)?$/.test(t)), compare.metricRows);
  check('逐时段对比表 40 行，含实测/本预报/对比预报/差值，存在非零逐点差值', compare.pointRows === 40 && compare.pointHead.length === 6 && compare.firstPoint.length === 6 && /^[+-]?\d/.test(compare.firstPoint[5]||'') && compare.deltaPos + compare.deltaNeg > 0, { head: compare.pointHead, first: compare.firstPoint, last: compare.lastPoint, deltaPos: compare.deltaPos, deltaNeg: compare.deltaNeg });
  check('对比 SVG 同图绘制本预报、对比预报、实测三条线且含坐标轴', compare.svg.viewBox === '0 0 980 360' && compare.svg.sim > 100 && compare.svg.other > 100 && compare.svg.obs > 100 && compare.svg.axis > 3 && compare.legend.includes('本预报') && compare.legend.includes('对比预报') && compare.legend.includes('实测'), compare.svg);
  check('对比完成提示为只读，状态记录 base/other 且预报记录仍为 2 条', compare.flash.includes('只读') && compare.stateCompare.baseId === secondId && compare.stateCompare.otherId === firstId && compare.stateCompare.loading === false && compare.stateCompare.hasData === true && compare.forecastRows === 2 && compare.total.includes('共 2 条记录'), compare.stateCompare);
  await evaluate(`document.getElementById('detail-panel').scrollIntoView({block:'start'})`); await sleep(250);
  await evaluate(`document.querySelector('.comparebox').scrollIntoView({block:'start'})`); await sleep(350);
  await screenshot('ui-forecast-compare.png');

  console.log('5) 下载误差分析 CSV 并核对文件内容');
  await evaluate(`document.querySelector('#detail-actions button[data-action="export-error-analysis"]').click()`);
  const csvName = `forecast-${secondId}-error-analysis.csv`;
  const csvPath = path.join(downloads, csvName);
  let csvReady = false;
  for (let i = 0; i < 160; i++) { if (fs.existsSync(csvPath) && fs.statSync(csvPath).size > 100) { csvReady = true; break; } await sleep(100); }
  check('误差分析 CSV 已按 forecast-{id}-error-analysis.csv 下载', csvReady, csvReady ? fs.readdirSync(downloads) : 'missing ' + csvName);
  const csvRaw = fs.readFileSync(csvPath, 'utf8');
  check('误差分析 CSV 带 UTF-8 BOM', csvRaw.charCodeAt(0) === 0xFEFF, csvRaw.charCodeAt(0));
  const csvLines = csvRaw.replace(/^\uFEFF/, '').replace(/\r\n/g, '\n').split('\n');
  const blank = csvLines.indexOf('');
  const pointLines = csvLines.slice(1, blank).filter(Boolean), summaryLines = csvLines.slice(blank + 1).filter(Boolean);
  check('误差分析 CSV 表头与 40 个时段逐点行完整', csvLines[0] === 'period_index,timestamp,observed_q_m3s,sim_q_m3s,error_q_m3s,abs_error_q_m3s,relative_error_pct' && pointLines.length === 40 && pointLines.every(l=>l.split(',').length === 7), { header: csvLines[0], points: pointLines.length, blank });
  check('误差分析 CSV 指标汇总含 10 项指标与 na_reason', summaryLines[0] === 'metric,value' && summaryLines.length === 12 && ['dc','rmse','kge','peak_obs_m3s','peak_sim_m3s','peak_err_pct','peak_time_err_h','runoff_depth_obs_mm','runoff_depth_sim_mm','runoff_depth_err_pct','na_reason'].every(k=>summaryLines.some(l=>l.startsWith(k + ','))), summaryLines.map(l=>l.split(',')[0]));
  const flashCsv = await textOf('#flash');
  check('导出反馈提示为只读导出，不产生新预报', flashCsv.includes('已下载误差分析 CSV') && flashCsv.includes('只读导出') && (await evaluate(`state.forecastItems.length`)) === 2, flashCsv);
  result.csv = { file: csvName, header: csvLines[0], pointLines: pointLines.length, metricLines: summaryLines.length };

  result.runtimeExceptions = result.runtimeExceptions.filter(x=>!String(x).includes('favicon'));
  result.consoleErrors = result.consoleErrors.filter(x=>!String(x).includes('favicon'));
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
