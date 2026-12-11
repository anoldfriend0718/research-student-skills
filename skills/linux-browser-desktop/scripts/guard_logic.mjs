export function safeLocation(value) {
  try { const u = new URL(value); return u.origin + u.pathname; } catch { return ''; }
}

export function classify(site, observation) {
  const text = observation.text || '';
  const url = safeLocation(observation.url);
  const markers = [];
  const gatewayError = observation.gatewayError === true || observation.httpStatus === 502;
  const strongChallenge = /验证码|滑块|安全验证|二次验证|扫码登录|Scan.*QR|verify you are human|captcha/i.test(observation.challengeText ?? text) && !observation.authenticatedMarker;
  const explicitExpired = /会话.{0,8}(过期|超时)|登录.{0,8}(过期|失效)|请重新登录|session (expired|timed out)/i.test(text);
  const signInForm = observation.passwordFields > 0 || (/\/login|authserver|cas\/login/i.test(url) && observation.loginButtons > 0);
  const matches = expression => new RegExp(expression, 'i').test(text);
  const all = site.authenticated_all || [];
  const any = site.authenticated_any || [];
  let authenticated = (all.length > 0 && all.every(matches)) || (any.length > 0 && any.some(matches));
  let institution = 'not_verified';
  if (authenticated) markers.push('configured_authenticated_ui');
  if (site.institution_pattern && matches(site.institution_pattern)) { institution = 'identity_visible_not_download_tested'; markers.push('configured_institution_identity'); }
  const requiresManual = strongChallenge || explicitExpired || (!authenticated && signInForm);
  let auth = explicitExpired ? 'reauthentication_required' : authenticated ? 'authenticated_readonly' : requiresManual ? 'reauthentication_required' : 'unknown';
  if (strongChallenge) auth = 'human_verification_required';
  if (gatewayError) {auth = 'unknown'; institution = 'not_verified'; markers.push('gateway_error');}
  return {
    reachable: gatewayError ? false : observation.httpStatus ? observation.httpStatus >= 200 && observation.httpStatus < 400 : null,
    gateway_error: gatewayError,
    http_status: observation.httpStatus || null,
    authentication: auth,
    session_expiry_observed: explicitExpired,
    institution_access: institution,
    fulltext_download: 'not_tested',
    manual_verification: gatewayError ? 'unknown' : strongChallenge ? 'required' : requiresManual ? 'may_be_required' : authenticated ? 'not_observed' : 'unknown',
    evidence_markers: markers,
    observed_location: url,
  };
}

export function loginDecision(site, observation, state, now = Date.now()) {
  if (!site.auto_recover || state.authentication === 'authenticated_readonly') return 'none';
  if (/密码错误|密码不正确|账户.{0,6}锁定|账号.{0,6}锁定|incorrect password|invalid credentials/i.test(observation.text || '')) return 'manual_credentials_rejected';
  if (state.authentication === 'human_verification_required') return 'manual_verification';
  if (!['reauthentication_required', 'unknown'].includes(state.authentication)) return 'none';
  if (!trustedLoginHost(site, observation.url)) return 'manual_unknown_login_flow';
  if (observation.passwordFields > 0) return observation.allCredentialsPrefilled && observation.loginButtons === 1 ? 'submit_prefilled_once' : 'manual_credentials';
  return observation.ssoButtons === 1 ? 'existing_sso_once' : 'none';
}

export function trustedLoginHost(site, url) {
  try {
    const host = new URL(url).hostname;
    return (site.trusted_login_hosts || []).some(value => value.startsWith('.') ? host === value.slice(1) || host.endsWith(value) : host === value);
  } catch { return false; }
}

export async function awaitReady(site, observe, attempts = 40, pause = ms => new Promise(resolve => setTimeout(resolve, ms))) {
  let last;
  for (let i = 0; i < attempts; i++) {
    last = await observe();
    const result = classify(site, last);
    // Chrome may fill a restored password form after its controls first appear.
    // Read only readiness booleans while waiting; never fetch or synthesize credentials.
    const awaitingAutofill = last.passwordFields > 0 && !last.allCredentialsPrefilled
      && result.authentication === 'reauthentication_required'
      && !/密码错误|密码不正确|账户.{0,6}锁定|账号.{0,6}锁定|incorrect password|invalid credentials/i.test(last.text || '');
    if (!awaitingAutofill && (result.authentication !== 'unknown' || last.passwordFields > 0)) return last;
    if (i + 1 < attempts) await pause(500);
  }
  return last;
}

// A submitted form can remain visible while the real SSO redirect is in flight.
export async function awaitRecoveryReady(site, observe, attempts = 60, pause = ms => new Promise(resolve => setTimeout(resolve, ms))) {
  let last;
  for (let i = 0; i < attempts; i++) {
    last = await observe();
    const state = classify(site, last);
    if (['authenticated_readonly', 'human_verification_required'].includes(state.authentication) || /密码错误|密码不正确|账户.{0,6}锁定|账号.{0,6}锁定|incorrect password|invalid credentials/i.test(last.text || '')) return last;
    if (i + 1 < attempts) await pause(500);
  }
  return last;
}

export function recoveryEvidence(site, before, recovery, after, timestamp = new Date().toISOString()) {
  const restored = recovery.attempted === true && recovery.readonly_revisit_verified === true && after.authentication === 'authenticated_readonly';
  return {
    site_id: site.id, observed_at: timestamp,
    before_authentication: before.authentication,
    explicit_expiry_observed: before.session_expiry_observed === true,
    action: recovery.action, attempted: recovery.attempted,
    outcome: recovery.outcome,
    after_authentication: after.authentication,
    readonly_revisit_verified: recovery.readonly_revisit_verified === true,
    acceptance: restored ? (before.session_expiry_observed === true ? 'real_expiry_recovery_verified' : 'login_recovery_verified_expiry_unproven') : 'not_verified',
  };
}

export function publicHealth(state, now = Date.now()) {
  const copy = JSON.parse(JSON.stringify(state));
  const age = copy.checked_at ? now - Date.parse(copy.checked_at) : Infinity;
  copy.health_stale = age > Math.max(1800000, (copy.interval_seconds || 600) * 3000);
  for (const value of Object.values(copy.sites || {})) {
    const siteAge = value.checked_at ? now - Date.parse(value.checked_at) : Infinity;
    if (copy.health_stale || copy.browser?.connected !== true || siteAge > (copy.interval_seconds || 600) * 2000 + 60000) {
      value.last_observed_authentication = value.authentication;
      value.authentication = 'stale_unknown';
      value.manual_verification = 'unknown';
    }
  }
  return copy;
}


// Use the same exact labels for observation and the eventual normal UI click.
export const loginButtonName = /^(立即\s*登\s*录|登\s*录|Sign in|Log in)$/i;

// Passed to frame.evaluate: self-contained, with no module variables or credentials returned.
export function observeFrame(loginPatternSource) {
  const visible = e => typeof e.checkVisibility === 'function'
    ? e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})
    : !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length) && getComputedStyle(e).visibility !== 'hidden';
  const passwords = [...document.querySelectorAll('input[type=password]')].filter(visible);
  const usernames = [...document.querySelectorAll('input')].filter(e => ['text','email'].includes(e.type) && visible(e));
  const buttons = [...document.querySelectorAll('button,input[type=submit],a')].filter(visible);
  const label = e => (e.innerText || e.value || '').trim();
  const loginPattern = new RegExp(loginPatternSource, 'i');
  // Alternate OTP/QR tabs advertise available methods; only a selected method is active.
  // Actual challenge instructions and controls elsewhere remain in the challenge text.
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const challengeParts = [];
  while (walker.nextNode()) {
    const parent = walker.currentNode.parentElement;
    if (!parent || !visible(parent) || parent.closest('[role=tab],[role=tablist],script,style')) continue;
    const value = walker.currentNode.textContent.trim();
    if (value) challengeParts.push(value);
  }
  for (const selected of document.querySelectorAll('[role=tab][aria-selected=true]')) {
    if (visible(selected)) challengeParts.push(label(selected));
  }
  // A visible verification input can require user action even without adjacent text.
  for (const input of document.querySelectorAll('input')) {
    if (visible(input) && /验证码|captcha|otp|one.time|verification.?code/i.test([input.placeholder,input.name,input.id,input.autocomplete].join(' '))) challengeParts.push('验证码');
  }
  return {
    text: (document.body?.innerText || '').slice(0, 110000),
    challengeText: challengeParts.join('\n').slice(0, 110000),
    gatewayError: /^(?:502\b|Bad Gateway)/i.test((document.body?.innerText || '').trim()) || /502.{0,20}(网关错误|Bad Gateway)/i.test(document.title),
    passwordFields: passwords.length,
    allCredentialsPrefilled: passwords.length > 0 && passwords.every(e => e.value.length > 0) && usernames.some(e => e.value.length > 0),
    loginButtons: buttons.filter(e => loginPattern.test(label(e))).length,
    ssoButtons: buttons.filter(e => /^(统一身份认证登录|使用统一身份认证登录|校园统一身份认证)$/i.test(label(e))).length,
  };
}
