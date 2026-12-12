// Drives a local headless Chrome over its debugging port (Node's built-in WebSocket, no packages) at the Start here page.
// Usage: node browser_check.mjs <chrome binary> <page url>   Prints one JSON line.
// WIDTH/HEIGHT: another size (a phone when WIDTH is not set). SHOT_DIR: save screenshots there.
// The sample data it expects is in data/ (test_browser.py says what the page must show).
import { spawn } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const [chromeBin, base] = process.argv.slice(2);
const dir = mkdtempSync(join(tmpdir(), 'start-check-'));
const headless = /headless[-_]shell/.test(chromeBin) ? [] : ['--headless=new'];     // full Chrome needs the flag, the headless shell does not
const chrome = spawn(chromeBin, [...headless, '--disable-gpu', '--no-first-run', '--no-sandbox',
  '--remote-debugging-port=0', '--remote-allow-origins=*', '--user-data-dir=' + dir, 'about:blank'],
  { stdio: 'ignore' });
const dbg = (...a) => process.env.DBG && console.error(...a);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// Chrome picks a free debugging port (port 0) and writes it to DevToolsActivePort in its profile folder, so two
// checks running at once never share a browser (issue #56).
async function devtoolsPort() {
  for (let i = 0; i < 60; i++) {
    try {
      const p = Number(readFileSync(join(dir, 'DevToolsActivePort'), 'utf8').split('\n')[0]);
      if (p > 0) return p;
    } catch (e) { /* not written yet */ }
    if (chrome.exitCode !== null) break;                      // Chrome quit by itself: no point waiting
    await sleep(250);
  }
  throw new Error('Chrome did not open a debugging port');
}
// Stop Chrome and wait for it to exit before removing its profile; a cleanup problem never fails the check (issue #56).
async function cleanup() {
  if (chrome.exitCode === null && chrome.signalCode === null) {
    const gone = new Promise((r) => chrome.once('exit', r));
    chrome.kill();
    await Promise.race([gone, sleep(5000)]);
  }
  try { rmSync(dir, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }); } catch (e) { /* left in temp */ }
}
const START_HELPERS = `var q = function (s) { return Array.prototype.slice.call(document.querySelectorAll(s)); };
  var $ = function (s) { return document.getElementById(s); };
  var text = function (s) { return q(s).map(function (n) { return n.textContent; }); };
  var visible = function (n) { return !!(n.offsetWidth || n.offsetHeight); };
  var keys = function (s) { return q(s + ' [data-key]').map(function (n) { return n.getAttribute('data-key'); }); };
  var shown = function () { return ['start-all', 'start-project', 'start-results'].filter(function (i) { return visible($(i)); }); };
  var nav = function () { return q('#start-nav .side-row').map(function (b) { return [b.getAttribute('data-project'),
    b.querySelector('.name').textContent, b.querySelector('.cnt').textContent, b.classList.contains('dim'), b.getAttribute('aria-current') === 'page']; }); };
  var table = function () { return q('#start-table tbody tr').map(function (r) { return [r.getAttribute('data-project')].concat(
    Array.prototype.map.call(r.cells, function (c) { return c.textContent; })); }); };
  var side = function (p) { document.querySelector('#start-nav .side-row[data-project="' + p + '"]').click(); };
  var page = function () { var parts = {}; q('#start-project [data-part]').forEach(function (n) {
      parts[n.getAttribute('data-part')] = Array.prototype.map.call(n.querySelectorAll('[data-key]'), function (k) { return k.getAttribute('data-key'); }); });
    var tags = {}; q('#start-project [data-key] .ptag').forEach(function (t) { tags[t.closest('[data-key]').getAttribute('data-key')] = t.textContent; });
    return { hash: location.hash, shown: shown(), title: ($('start-project').querySelector('h2') || {}).textContent, parts: parts,
      order: q('#start-project [data-part]').map(function (n) { return n.getAttribute('data-part'); }), tags: tags,
      open: q('#start-project details[open]').map(function (n) { return n.getAttribute('data-key') || n.getAttribute('data-part'); }),
      hit: q('#start-project .hit').map(function (n) { return n.getAttribute('data-key'); }),
      current: nav().filter(function (r) { return r[4]; }).map(function (r) { return r[0]; }), search: $('start-search').value,
      scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth }; };
  var search = function (v) { $('start-search').value = v; $('start-search').dispatchEvent(new Event('input')); };
  var found = function () { var g = {}; q('#start-results [data-found]').forEach(function (n) {
      g[n.getAttribute('data-found')] = Array.prototype.map.call(n.querySelectorAll('[data-match]'), function (k) { return k.getAttribute('data-match'); }); });
    var c = document.querySelector('#start-results .found-count');
    return { shown: shown(), hash: location.hash, groups: g, count: c ? c.textContent : '',
      decided: text('#start-results [data-found="decided"] li'), tags: text('#start-results [data-match] .ptag'),
      empty: text('#start-results > .empty'), scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth }; };
  var match = function (k) { document.querySelector('#start-results [data-match="' + k + '"] button').click(); };`;


// Click through the page: every project, the count table, search, and the address bar.
async function deep(send, evaluate) {
  const inPage = async (body) => JSON.parse(await evaluate(`(function () { ${START_HELPERS} ${body} })()`) || 'null');
  const shot = async (name) => {
    if (!process.env.SHOT_DIR) return;
    const r = await send('Page.captureScreenshot', { format: 'png' });
    (await import('node:fs')).writeFileSync(process.env.SHOT_DIR + '/' + name + '.png', Buffer.from(r.result.data, 'base64'));
  };
  const d = {};
  await shot('all');
  d.projects = await inPage(`var o = {}; nav().slice(1).forEach(function (r) { side(r[0]); o[r[0]] = page(); }); return JSON.stringify(o);`);
  d.backToAll = await inPage(`side(''); return JSON.stringify({ hash: location.hash, shown: shown() });`);
  d.tableName = await inPage(`document.querySelector('#start-table tr[data-project="docs"] td button').click(); var p = page(); side(''); return JSON.stringify(p);`);
  d.tableCount = await inPage(`document.querySelectorAll('#start-table tr[data-project="mobile"] td button')[2].click(); return JSON.stringify(page());`);
  await shot('project');
  // a card that was opened stays open after going elsewhere and back
  await inPage(`document.querySelector('#start-project details[data-key="need:N10"]').open = true; return '1';`);
  await sleep(200);
  d.reopened = await inPage(`side('api'); side('mobile'); return JSON.stringify(page());`);
  d.issueSearch = await inPage(`search('125'); return JSON.stringify(found());`);
  await shot('search');
  d.hashSearch = await inPage(`search('#125'); return JSON.stringify(found());`);
  d.cleared = await inPage(`search(''); return JSON.stringify(page());`);
  await inPage(`side(''); return '1';`);
  d.issueClick = await inPage(`search('125'); match('issue:125'); return JSON.stringify(page());`);
  d.needClick = await inPage(`side(''); search('push notification provider'); var f = found(); match('need:N3'); return JSON.stringify({ found: f, page: page() });`);
  d.reviewClick = await inPage(`search('share link'); match('issue:129'); return JSON.stringify(page());`);
  d.looseSearch = await inPage(`search('le-4'); return JSON.stringify(found());`);
  d.runSearch = await inPage(`search('search-index'); return JSON.stringify(found());`);
  d.decidedSearch = await inPage(`search('MIT, so other'); return JSON.stringify(found());`);
  d.noMatch = await inPage(`search('zzzz nothing'); return JSON.stringify(found());`);
  d.sideWhileSearching = await inPage(`side('api'); return JSON.stringify(page());`);
  d.select = await inPage(`$('start-select').value = 'docs'; $('start-select').dispatchEvent(new Event('change')); return JSON.stringify(page());`);
  // the sidebar stays in view while the All page scrolls
  await inPage(`side(''); window.scrollTo(0, document.documentElement.scrollHeight); return '1';`);
  await sleep(200);
  d.scrolled = await inPage(`var r = document.querySelector('.start-side').getBoundingClientRect(); return JSON.stringify({ y: window.scrollY,
    top: r.top, head: document.querySelector('header.top').offsetHeight });`);
  // loading an address
  const base = await evaluate('location.origin + location.pathname');
  d.loads = {};
  for (const h of ['#start/web', '#start/unsorted', '#start/nope', '#start/%zz', '#start']) {
    await send('Page.navigate', { url: 'about:blank' });
    await sleep(200);
    await send('Page.navigate', { url: base + h });
    for (let i = 0; i < 80; i++) { await sleep(250); if (await evaluate("document.querySelectorAll('#start-decided li').length > 0")) break; }
    await sleep(200);
    d.loads[h] = await inPage(`return JSON.stringify(page());`);
  }
  // the address bar changed by hand while the page is open
  await evaluate("location.hash = '#start/api'");
  await sleep(300);
  d.hashChange = await inPage(`return JSON.stringify(page());`);
  return d;
}
let port = 0;
async function main() {
  port = await devtoolsPort();
  const out = { errors: [] };
  let targets = null;
  for (let i = 0; i < 60 && !targets; i++) {
    try { targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json(); } catch (e) { await sleep(250); }
  }
  const page = targets.find((t) => t.type === 'page' && t.url === 'about:blank') || targets.find((t) => t.type === 'page');
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((r) => (ws.onopen = r));
  let id = 0; const wait = {};
  ws.onmessage = (m) => {
    const d = JSON.parse(m.data);
    if (d.method === 'Runtime.exceptionThrown') out.errors.push(JSON.stringify(d.params.exceptionDetails.exception && d.params.exceptionDetails.exception.description || d.params.exceptionDetails.text).slice(0, 300));
    if (d.id && wait[d.id]) { wait[d.id](d); delete wait[d.id]; }
  };
  const send = (method, params = {}) => new Promise((r) => { const n = ++id; wait[n] = r; ws.send(JSON.stringify({ id: n, method, params })); });
  const evaluate = async (expr) => (await send('Runtime.evaluate', { expression: expr, returnByValue: true })).result.result.value;
  await send('Emulation.setDeviceMetricsOverride', { width: +(process.env.WIDTH || 390), height: +(process.env.HEIGHT || 844), deviceScaleFactor: 1, mobile: !process.env.WIDTH });
  await send('Page.enable');
  await send('Runtime.enable');
  if (process.env.SCHEME) await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: process.env.SCHEME }] });
  await send('Page.navigate', { url: 'about:blank' });
  await sleep(200);
  await send('Page.navigate', { url: base + '#start' });
  let ok = false;
  for (let i = 0; i < 80 && !ok; i++) {
    await sleep(250);
    ok = await evaluate("document.querySelectorAll('#start-decided li').length > 0 || document.getElementById('start-sources').textContent.indexOf('not available') >= 0");
  }
  await sleep(300);
  out.ready = ok;
  out.scrollWidth = await evaluate('document.documentElement.scrollWidth');
  out.innerWidth = await evaluate('window.innerWidth');
  out.start = JSON.parse(await evaluate(`(function () { ${START_HELPERS}
    return JSON.stringify({ topHidden: $('start-top-wrap').hidden, top: text('#start-top li'),
      allFirst: $('start-all').firstElementChild.id, nav: nav(), table: table(), running: keys('#start-running'),
      shown: shown(), navShown: visible($('start-nav')), selectShown: visible($('start-select')),
      options: q('#start-select option').map(function (o) { return o.value; }),
      stale: { shown: !$('start-stale').hidden, text: $('start-stale').textContent },
      sources: text('#start-sources div'), decided: q('#start-decided li').length, log: q('#start-log li').length,
      hasTextOnly: q('#start-all script, #start-all img, #start-all iframe').length }); })()`));
  if (process.env.SHOT_DIR) { const r = await send('Page.captureScreenshot', { format: 'png' }); (await import('node:fs')).writeFileSync(process.env.SHOT_DIR + '/all_top.png', Buffer.from(r.result.data, 'base64')); }
  out.deep = await deep(send, evaluate);
  console.log(JSON.stringify(out));
  ws.close();
}
main().then(async () => { await cleanup(); process.exit(0); },
  async (e) => { console.log(JSON.stringify({ error: String(e) })); await cleanup(); process.exit(1); });
