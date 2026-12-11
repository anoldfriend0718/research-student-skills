import test from 'node:test';
import assert from 'node:assert/strict';
import { classify as classifyBase, loginDecision as loginBase, safeLocation, publicHealth, awaitReady, awaitRecoveryReady, recoveryEvidence, trustedLoginHost, loginButtonName } from './guard_logic.mjs';
const rules={finance:{authenticated_all:['网上预约报销','退出']},cnki:{authenticated_all:['Example University Library'],institution_pattern:'Example University Library'},sciencedirect:{authenticated_all:['Owner Example']}};
const classify=(site,observation)=>classifyBase({...rules[site.id],...site},observation);
const loginDecision=(site,observation,state)=>loginBase({trusted_login_hosts:['.example.edu'],...site},observation,state);

test('HTTP 200 alone is not authenticated',()=>{const r=classify({id:'finance'},{httpStatus:200,url:'https://webvpn.example.edu/home',text:'Welcome',passwordFields:0});assert.equal(r.authentication,'unknown');assert.equal(r.manual_verification,'unknown');});
test('finance navigation and logout prove read-only authenticated UI',()=>{const r=classify({id:'finance'},{httpStatus:200,url:'https://webvpn.example.edu/home',text:'网上预约报销 退出 当前报销申请'});assert.equal(r.authentication,'authenticated_readonly');assert.equal(r.fulltext_download,'not_tested');});
test('CNKI institution is separate from fulltext proof',()=>{const r=classify({id:'cnki'},{httpStatus:200,url:'https://resources.example.edu/cnki',text:'Example University Library 个人登录'});assert.equal(r.authentication,'authenticated_readonly');assert.equal(r.institution_access,'identity_visible_not_download_tested');assert.equal(r.fulltext_download,'not_tested');});
test('publisher personal account does not assert institution subscription',()=>{const r=classify({id:'sciencedirect'},{httpStatus:200,url:'https://publisher.example',text:'Owner Example Open access'});assert.equal(r.authentication,'authenticated_readonly');assert.equal(r.institution_access,'not_verified');});
test('auth page never equals healthy session',()=>{const r=classify({id:'finance'},{httpStatus:200,url:'https://sso.example.edu/login',text:'请重新登录',passwordFields:1,loginButtons:1});assert.equal(r.authentication,'reauthentication_required');});
test('captcha cannot auto-submit',()=>{const o={httpStatus:200,url:'https://sso.example.edu/login',text:'安全验证 验证码',passwordFields:1,allCredentialsPrefilled:true,loginButtons:1};const r=classify({id:'finance'},o);assert.equal(r.authentication,'human_verification_required');assert.equal(loginDecision({auto_recover:true},o,r),'manual_verification');});
test('prefilled campus credentials permit only one normal submit decision',()=>{const o={url:'https://sso.example.edu/login',text:'登录',passwordFields:1,allCredentialsPrefilled:true,loginButtons:1};assert.equal(loginDecision({auto_recover:true},o,{authentication:'reauthentication_required'}),'submit_prefilled_once');o.allCredentialsPrefilled=false;assert.equal(loginDecision({auto_recover:true},o,{authentication:'reauthentication_required'}),'manual_credentials');});
test('unknown publisher login is not auto-filled',()=>{assert.equal(loginDecision({auto_recover:true},{url:'https://login.example.com',passwordFields:1,allCredentialsPrefilled:true,loginButtons:1},{authentication:'reauthentication_required'}),'manual_unknown_login_flow');});
test('rejected credentials stop automated recovery',()=>{assert.equal(loginDecision({auto_recover:true},{url:'https://sso.example.edu/login',text:'密码错误',passwordFields:1,allCredentialsPrefilled:true,loginButtons:1},{authentication:'reauthentication_required'}),'manual_credentials_rejected');});
test('signed query material is excluded from health location',()=>{assert.equal(safeLocation('https://pdf.example.com/main.pdf?X-Amz-Security-Token=secret#x'),'https://pdf.example.com/main.pdf');});
test('port alive but disconnected makes prior login unknown',()=>{const now=Date.now();const r=publicHealth({checked_at:new Date(now).toISOString(),interval_seconds:600,browser:{port_reachable:true,connected:false},sites:{finance:{checked_at:new Date(now).toISOString(),authentication:'authenticated_readonly',manual_verification:'not_observed'}}},now);assert.equal(r.sites.finance.authentication,'stale_unknown');assert.equal(r.sites.finance.manual_verification,'unknown');});
test('old per-site health cannot be refreshed by another site',()=>{const now=Date.now();const r=publicHealth({checked_at:new Date(now).toISOString(),interval_seconds:600,browser:{connected:true},sites:{finance:{checked_at:new Date(now-2000000).toISOString(),authentication:'authenticated_readonly'}}},now);assert.equal(r.sites.finance.authentication,'stale_unknown');});
test('asynchronous institutional redirect is observed until the real UI arrives',async()=>{let calls=0;const site={authenticated_all:['Institutional Access']};const result=await awaitReady(site,async()=>({httpStatus:200,url:'https://publisher.example/',text:++calls===1?'redirecting':'Institutional Access'}),4,async()=>{});assert.equal(calls,2);assert.equal(result.text,'Institutional Access');});
test('an unknown page has a bounded read-only wait',async()=>{let calls=0;await awaitReady({authenticated_all:['Never shown']},async()=>{calls++;return{httpStatus:200,url:'https://publisher.example/',text:'public page'};},3,async()=>{});assert.equal(calls,3);});

test('expired overlay overrides stale authenticated UI markers',()=>{const r=classify({id:'finance'},{text:'网上预约报销 退出 会话已过期 请重新登录',httpStatus:200,url:'https://finance.example.edu/'});assert.equal(r.authentication,'reauthentication_required');assert.equal(r.session_expiry_observed,true);});
test('login readback waits past the old form for an asynchronous redirect',async()=>{let calls=0;const r=await awaitRecoveryReady({authenticated_all:['Account Example','Sign out']},async()=>++calls<3?{text:'请重新登录',passwordFields:1,url:'https://sso.example.edu/login'}:{text:'Account Example Sign out',url:'https://portal.example.edu/'},5,async()=>{});assert.equal(calls,3);assert.match(r.text,/Sign out/);});
test('recovery readback stops on rejected credentials without another submission',async()=>{let calls=0;const r=await awaitRecoveryReady({},async()=>{calls++;return{text:'密码错误',passwordFields:1,url:'https://sso.example.edu/login'};},5,async()=>{});assert.equal(calls,1);assert.equal(r.text,'密码错误');});
test('success requires a second protected-page visit and explicit expiry proof',()=>{const before={authentication:'reauthentication_required',session_expiry_observed:true};const recovery={action:'submit_prefilled_once',attempted:true,readonly_revisit_verified:false,outcome:'authenticated_ui_restored'};const after={authentication:'authenticated_readonly'};assert.equal(recoveryEvidence({id:'finance'},before,recovery,after).acceptance,'not_verified');recovery.readonly_revisit_verified=true;assert.equal(recoveryEvidence({id:'finance'},before,recovery,after).acceptance,'real_expiry_recovery_verified');before.session_expiry_observed=false;assert.equal(recoveryEvidence({id:'finance'},before,recovery,after).acceptance,'login_recovery_verified_expiry_unproven');});
test('a login frame outside the configured host cannot receive a submit',()=>{const site={trusted_login_hosts:['.example.edu']};assert.equal(trustedLoginHost(site,'https://sso.example.edu/login'),true);assert.equal(trustedLoginHost(site,'https://example.edu.attacker.test/login'),false);assert.equal(trustedLoginHost(site,'about:blank'),false);});


test('alternative OTP and QR tabs do not block prefilled password login',()=>{
  const o={url:'https://sso.example.edu/cas/login',text:'用户名密码 短信验证码 邮件验证码 i北理扫码 立即登录',challengeText:'用户名密码 立即登录',passwordFields:1,allCredentialsPrefilled:true,loginButtons:1};
  const r=classify({id:'finance'},o);
  assert.equal(r.authentication,'reauthentication_required');
  assert.equal(loginDecision({auto_recover:true},o,r),'submit_prefilled_once');
});
test('an active CAPTCHA remains blocked with prefilled credentials',()=>{
  const o={url:'https://sso.example.edu/login',text:'用户名密码 立即登录',challengeText:'请完成安全验证',passwordFields:1,allCredentialsPrefilled:true,loginButtons:1};
  const r=classify({id:'finance'},o);
  assert.equal(r.authentication,'human_verification_required');
  assert.equal(loginDecision({auto_recover:true},o,r),'manual_verification');
});
test('selected OTP or QR method still requires user verification',()=>{
  for(const challengeText of ['短信验证码','扫码登录']){
    const o={url:'https://sso.example.edu/login',text:'用户名密码 短信验证码 扫码登录',challengeText,passwordFields:0,loginButtons:1};
    const r=classify({id:'finance'},o);
    assert.equal(r.authentication,'human_verification_required');
    assert.equal(loginDecision({auto_recover:true},o,r),'manual_verification');
  }
});
test('immediate login has the same exact match used for observation and clicking',()=>{
  for(const label of ['立即登录','立即 登 录','登 录','Sign in','Log in'])assert.equal(loginButtonName.test(label),true,label);
  for(const label of ['登录帮助','重新登录说明','取消登录','立即支付'])assert.equal(loginButtonName.test(label),false,label);
});
test('missing credentials cannot be overridden by the challenge-menu correction',()=>{
  const o={url:'https://sso.example.edu/login',text:'短信验证码 立即登录',challengeText:'立即登录',passwordFields:1,allCredentialsPrefilled:false,loginButtons:1};
  assert.equal(loginDecision({auto_recover:true},o,classify({id:'finance'},o)),'manual_credentials');
});

test('password login waits for delayed browser autofill before deciding credentials missing',async()=>{
  let calls=0;
  const o=await awaitReady({},async()=>({url:'https://sso.example.edu/login',text:'立即登录',challengeText:'立即登录',passwordFields:1,allCredentialsPrefilled:++calls>=3,loginButtons:1}),5,async()=>{});
  assert.equal(calls,3);assert.equal(o.allCredentialsPrefilled,true);
});
test('missing autofill remains bounded and a real challenge stops the wait',async()=>{
  let calls=0;
  await awaitReady({},async()=>{calls++;return{url:'https://sso.example.edu/login',text:'立即登录',passwordFields:1,allCredentialsPrefilled:false};},3,async()=>{});
  assert.equal(calls,3);calls=0;
  await awaitReady({},async()=>{calls++;return{url:'https://sso.example.edu/login',text:'验证码',passwordFields:1,allCredentialsPrefilled:false};},3,async()=>{});
  assert.equal(calls,1);
});
