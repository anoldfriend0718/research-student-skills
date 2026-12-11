import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import http from 'node:http';
import net from 'node:net';
import crypto from 'node:crypto';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { classify, loginDecision, publicHealth, safeLocation, awaitReady, awaitRecoveryReady, recoveryEvidence, trustedLoginHost, observeFrame, loginButtonName } from './guard_logic.mjs';

import {visitEntry, runEntryRoutes, findLiveOwnedPage} from './guard_routes.mjs';
import {clickNormalLogin, traceLoginSubmission, loginOutcome} from './guard_login.mjs';

const ROOT = path.dirname(fileURLToPath(import.meta.url));
let config = JSON.parse(fs.readFileSync(path.join(ROOT, 'config.json'), 'utf8'));
const require = createRequire(config.playwright_entry);
const { chromium } = require('playwright-core');
const statusPath = path.join(ROOT, 'state/status.json');
fs.mkdirSync(path.dirname(statusPath), { recursive: true, mode: 0o700 });
const evidencePath = path.join(ROOT, 'state/recovery-evidence.json');
let recoveryEvents = fs.existsSync(evidencePath) ? JSON.parse(fs.readFileSync(evidencePath, 'utf8')) : [];
const digest = name => crypto.createHash('sha256').update(fs.readFileSync(path.join(ROOT, name))).digest('hex');
let state = {
  schema_version: '1.0', checked_at: null, interval_seconds: config.interval_seconds,
  execution: { user: os.userInfo().username, uid: process.getuid(), hostname: os.hostname(), pid: process.pid, node: process.version, playwright: require('playwright-core/package.json').version },
  changes: { guard_sha256: digest('guard.mjs'), logic_sha256: digest('guard_logic.mjs'), routes_sha256: digest('guard_routes.mjs'), login_sha256: digest('guard_login.mjs'), config_sha256: digest('config.json') },
  browser: { port_reachable: null, connected: false, state: 'starting' },
  policy: { existing_browser_only: true, background_owned_tab_only: true, credentials_exported: false, auto_login: 'existing_sso_or_prefilled_once', captcha_bypass: false, business_submissions: false, browser_restart: false, model_calls: 0 },
  sites: {}, cycle_count: 0, uncovered: config.uncovered,
  recovery_evidence: recoveryEvents,
};
let browser = null;
let tab = null;
let ownedTarget = null;
let lastNavigationResponse = null;
let stopped = false;
let wake = null;
const pendingLoginTraces = new WeakMap();
const retryPath = path.join(ROOT, 'state/recovery-budget.json');
const retryAt = new Map(fs.existsSync(retryPath) ? JSON.parse(fs.readFileSync(retryPath, 'utf8')) : []);
const persist = () => {
  const temp = statusPath + '.new';
  fs.writeFileSync(temp, JSON.stringify(publicHealth(state), null, 2), { mode: 0o600 });
  fs.renameSync(temp, statusPath);
};
http.createServer((req, res) => {
  if (req.method !== 'GET' || !['/health', '/schema'].includes(req.url)) { res.writeHead(404); return res.end(); }
  res.setHeader('content-type', 'application/json; charset=utf-8');
  res.setHeader('cache-control', 'no-store');
  const publicState = publicHealth(state);
  const allowPath = path.join(ROOT, 'state/normal-allow.json');
  if (fs.existsSync(allowPath)) { try { publicState.normal_allow = JSON.parse(fs.readFileSync(allowPath, 'utf8')); } catch {} }
  res.end(req.url === '/schema' ? fs.readFileSync(path.join(ROOT, 'health.schema.json')) : JSON.stringify(publicState));
}).listen(config.health_port, '127.0.0.1');

async function targetId(page) {
  const c = await page.context().newCDPSession(page);
  try { return (await c.send('Target.getTargetInfo')).targetInfo.targetId; } finally { await c.detach(); }
}

async function ownedPage() {
  const context = browser.contexts()[0];
  if (!context) throw new Error('NoExistingBrowserContext');
  const previous = fs.existsSync(path.join(ROOT, 'state/target.json')) ? JSON.parse(fs.readFileSync(path.join(ROOT, 'state/target.json'))) : null;
  const existing = await findLiveOwnedPage(tab, context.pages(), ownedTarget || previous?.target_id, targetId);
  if (existing) {
    if (existing !== tab) {tab = existing; ownedTarget = await targetId(existing); preparePage(tab);}
    return existing;
  }
  // A closed object must not satisfy the creation loop's truthy-page test.
  tab = null; ownedTarget = null; lastNavigationResponse = null;
  const c = await browser.newBrowserCDPSession();
  try { ownedTarget = (await c.send('Target.createTarget', { url: 'about:blank', background: true })).targetId; }
  finally { await c.detach(); }
  for (let attempt = 0; attempt < 40; attempt++) {
    tab = await findLiveOwnedPage(null, context.pages(), ownedTarget, targetId);
    if (tab) break;
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  if (!tab) throw new Error('OwnedTabUnavailable');
  fs.writeFileSync(path.join(ROOT, 'state/target.json'), JSON.stringify({ target_id: ownedTarget }), { mode: 0o600 });
  return preparePage(tab);
}

function preparePage(page) {
  page.setDefaultTimeout(5000);
  page.on('response', response => {
    if (response.request().isNavigationRequest() && response.frame() === page.mainFrame()) lastNavigationResponse = response;
  });
  return page;
}

async function observe(page, response) {
  const frames = [];
  for (const frame of page.frames()) {
    try {
      if (frame !== page.mainFrame() && !await (await frame.frameElement()).isVisible()) continue;
      frames.push(await frame.evaluate(observeFrame, loginButtonName.source));
    } catch { /* An inaccessible frame is unknown, never authenticated by assumption. */ }
  }
  return {
    url: page.url(), httpStatus: response?.status() || 0,
    text: frames.map(x => x.text).join('\n'),
    challengeText: frames.map(x => x.challengeText).join('\n'),
    gatewayError: frames.some(x => x.gatewayError),
    passwordFields: frames.reduce((s, x) => s + x.passwordFields, 0),
    allCredentialsPrefilled: frames.some(x => x.allCredentialsPrefilled),
    loginButtons: frames.reduce((s, x) => s + x.loginButtons, 0),
    ssoButtons: frames.reduce((s, x) => s + x.ssoButtons, 0),
  };
}

async function recover(page, site, observation, result) {
  const decision = loginDecision(site, observation, result);
  const recovery = { action: decision, attempted: false, outcome: 'not_attempted' };
  if (!['submit_prefilled_once', 'existing_sso_once'].includes(decision)) return recovery;
  if (Date.now() < (retryAt.get(site.id) || 0)) return { ...recovery, outcome: 'cooldown' };
  const expression = decision === 'submit_prefilled_once' ? loginButtonName : /^(统一身份认证登录|使用统一身份认证登录|校园统一身份认证)$/i;
  const matches = [];
  for (const frame of page.frames()) {
    if (!trustedLoginHost(site, frame.url())) continue;
    if (decision === 'submit_prefilled_once') {
      const ready = await frame.evaluate(() => {
        const visible = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
        const passwords = [...document.querySelectorAll('input[type=password]')].filter(visible);
        return passwords.length > 0 && passwords.every(e => e.value.length > 0) && [...document.querySelectorAll('input')].some(e => ['text','email'].includes(e.type) && visible(e) && e.value.length > 0);
      }).catch(() => false);
      if (!ready) continue;
    }
    const elements = await frame.getByRole('button', { name: expression }).all();
    for (const element of elements) if (await element.isVisible()) matches.push(element);
    if (decision === 'existing_sso_once') {
      for (const element of await frame.getByRole('link', { name: expression }).all()) if (await element.isVisible()) matches.push(element);
    }
  }
  if (matches.length !== 1) return { ...recovery, outcome: 'ambiguous_control_manual_required' };
  // Freeze a persistent retry budget only after a unique normal control is ready.
  retryAt.set(site.id, Date.now() + 1800000);
  const temp = retryPath + '.new';
  fs.writeFileSync(temp, JSON.stringify([...retryAt]), { mode: 0o600 });
  fs.renameSync(temp, retryPath);
  recovery.attempted = true;
  pendingLoginTraces.set(recovery, traceLoginSubmission(page, site, page.url()));
  recovery.click_method = 'native_dom_control';
  try { await clickNormalLogin(matches[0]); }
  catch { recovery.outcome = 'submission_outcome_unknown'; return recovery; }
  await page.waitForLoadState('domcontentloaded', { timeout: 15000 }).catch(() => {});
  recovery.outcome = 'submitted_once_requires_readback';
  return recovery;
}

async function cycle() {
  config = JSON.parse(fs.readFileSync(path.join(ROOT, 'config.json'), 'utf8'));
  state.changes.config_sha256 = digest('config.json');
  state.checked_at = new Date().toISOString();
  if (!browser?.isConnected()) {
    state.browser = { port_reachable: null, connected: false, state: 'connecting_existing_browser' }; persist();
    const endpoint = new URL(config.cdp_endpoint);
    state.browser.port_reachable = await new Promise(resolve => {
      const socket = net.createConnection({ host: endpoint.hostname, port: Number(endpoint.port) });
      let finished = false;
      const finish = value => { if (!finished) { finished = true; socket.destroy(); resolve(value); } };
      socket.once('connect', () => finish(true)); socket.once('error', () => finish(false));
      socket.setTimeout(1500, () => finish(false));
    });
    const portReachable = state.browser.port_reachable;
    try {
      // Existing user profile only; leave download, focus and media defaults intact.
      browser = await chromium.connectOverCDP(config.cdp_endpoint, { timeout: 20000, noDefaults: true });
      tab = null; ownedTarget = null;
      state.browser = { port_reachable: true, connected: true, state: 'connected' };
    } catch {
      state.browser = { port_reachable: portReachable, connected: false, state: portReachable ? 'port_only_connection_or_allow_required' : 'browser_endpoint_unavailable' };
      persist(); return;
    }
  }
  const page = await ownedPage();
  const c = await page.context().newCDPSession(page);
  let active = false;
  try { active = (await c.send('Target.getTargetInfo')).targetInfo.targetId === ownedTarget && await page.evaluate(() => document.visibilityState === 'visible'); }
  finally { await c.detach(); }
  if (active) { state.browser.state = 'guard_tab_visible_skip_navigation'; persist(); return; }
  state.browser.state = 'connected';
  for (const site of config.sites) {
    const checkedAt = new Date().toISOString();
    let recovery = null;
    try {
      const walked = await runEntryRoutes(site, {
        navigate: async entry => {
          lastNavigationResponse = null;
          const response = await visitEntry(page, entry);
          await page.waitForLoadState('load', { timeout: 6000 }).catch(() => {});
          return response;
        },
        observe: response => observe(page, lastNavigationResponse || response),
      });
      let observation = walked.observation;
      let result = walked.result;
      const response = lastNavigationResponse;
      const beforeRecovery = result;
      recovery = await recover(page, site, observation, result);
      if (recovery.attempted) {
        observation = await awaitRecoveryReady(site, () => observe(page, lastNavigationResponse || response));
        result = classify(site, observation);
        if (result.authentication === 'authenticated_readonly') {
          try {
            const revisit = await visitEntry(page, walked.entry);
            observation = await awaitRecoveryReady(site, () => observe(page, lastNavigationResponse || revisit));
            result = classify(site, observation);
            recovery.readonly_revisit_verified = result.authentication === 'authenticated_readonly';
          } catch { recovery.readonly_revisit_verified = false; result = { ...result, authentication: 'unknown', manual_verification: 'unknown' }; }
        }
        const trace = pendingLoginTraces.get(recovery);
        if (trace) {Object.assign(recovery, trace.stop()); pendingLoginTraces.delete(recovery);}
        recovery.outcome = loginOutcome(result, recovery);
      }
      if (recovery.attempted || ['reauthentication_required', 'human_verification_required'].includes(beforeRecovery.authentication)) {
        const event = recoveryEvidence(site, beforeRecovery, recovery, result);
        recoveryEvents = [...recoveryEvents, event].slice(-50);
        state.recovery_evidence = recoveryEvents;
        const temp = evidencePath + '.new';
        fs.writeFileSync(temp, JSON.stringify(recoveryEvents, null, 2), { mode: 0o600 });
        fs.renameSync(temp, evidencePath);
      }
      state.sites[site.id] = { ...result, checked_at: checkedAt, recovery, entry_route: walked.entry.id, entry_trace: walked.trace };
    } catch {
      state.sites[site.id] = { checked_at: checkedAt, reachable: null, http_status: null, authentication: 'unknown', institution_access: 'not_verified', fulltext_download: 'not_tested', manual_verification: 'unknown', observed_location: safeLocation(site.url), error_kind: 'navigation_or_render_unavailable' };
    } finally {
      if (recovery) {pendingLoginTraces.get(recovery)?.stop(); pendingLoginTraces.delete(recovery);}
    }
    persist();
  }
  state.cycle_count++;
  state.next_check_at = new Date(Date.now() + config.interval_seconds * 1000).toISOString();
  persist();
}

process.on('SIGTERM', () => { stopped = true; state.browser.state = 'guard_stopped_user_browser_untouched'; persist(); process.exit(0); });
process.on('SIGUSR1', () => { if (wake) wake(); });
persist();
while (!stopped) {
  try { await cycle(); } catch(error) { state.browser.state = 'guard_check_error'; state.browser.error_kind = error?.name === 'TimeoutError' ? 'page_timeout' : 'page_or_connection_unavailable'; tab = null; state.checked_at = new Date().toISOString(); persist(); }
  await new Promise(resolve => {
    const timer = setTimeout(() => { wake = null; resolve(); }, config.interval_seconds * 1000);
    wake = () => { clearTimeout(timer); wake = null; resolve(); };
  });
}
