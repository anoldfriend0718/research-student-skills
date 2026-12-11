import test from 'node:test';
import assert from 'node:assert/strict';
import {EventEmitter} from 'node:events';
import {clickNormalLogin,traceLoginSubmission,loginOutcome} from './guard_login.mjs';
const site={trusted_login_hosts:['sso.example.edu']};
const request=(url,method='POST',navigation=true)=>({url:()=>url,method:()=>method,isNavigationRequest:()=>navigation});

test('a native login control is activated exactly once without credential access',async()=>{
 let clicked=0;const control={evaluate:async fn=>fn({click(){clicked++;}})};
 await clickNormalLogin(control);assert.equal(clicked,1);
});
test('an evaluation failure is not followed by another click strategy',async()=>{
 let calls=0;await assert.rejects(()=>clickNormalLogin({evaluate:async()=>{calls++;throw new Error('Detached');}}),/Detached/);assert.equal(calls,1);
});
test('trusted login POST and status are captured without headers, payload or query material',()=>{
 const page=new EventEmitter(),trace=traceLoginSubmission(page,site,'https://sso.example.edu/cas/login?service=private');
 const r=request('https://sso.example.edu/cas/login?ticket=private');page.emit('request',r);page.emit('response',{request:()=>r,status:()=>302});
 const evidence=trace.stop();assert.equal(evidence.login_request_observed,true);assert.deepEqual(evidence.login_response_statuses,[302]);assert.equal(JSON.stringify(evidence).includes('private'),false);
});
test('unrelated campus telemetry and external POSTs do not prove login submission',()=>{
 const page=new EventEmitter(),trace=traceLoginSubmission(page,site,'https://sso.example.edu/cas/login');
 page.emit('request',request('https://sso.example.edu/analytics', 'POST',false));page.emit('request',request('https://attacker.example/cas/login'));
 assert.equal(trace.stop().login_request_observed,false);
});
test('SSO navigation is distinct from a password POST',()=>{
 const page=new EventEmitter(),trace=traceLoginSubmission(page,site,'https://sso.example.edu/cas/login');page.emit('request',request('https://sso.example.edu/cas/login','GET'));
 const evidence=trace.stop();assert.equal(evidence.login_navigation_observed,true);assert.equal(evidence.login_request_observed,false);
});
test('trace cleanup is idempotent and removes both listeners',()=>{
 const page=new EventEmitter(),trace=traceLoginSubmission(page,site,'https://sso.example.edu/cas/login');const first=trace.stop();page.emit('request',request('https://sso.example.edu/cas/login'));assert.deepEqual(trace.stop(),first);assert.equal(page.listenerCount('request'),0);assert.equal(page.listenerCount('response'),0);
});
test('click-only and submitted-but-unrestored outcomes remain separate',()=>{
 const state={authentication:'reauthentication_required'};
 assert.equal(loginOutcome(state,{}),'login_control_no_submission_observed');assert.equal(loginOutcome(state,{login_request_observed:true}),'login_submitted_not_authenticated');
 assert.equal(loginOutcome({authentication:'human_verification_required'},{login_request_observed:true}),'human_verification_required');assert.equal(loginOutcome({authentication:'authenticated_readonly'},{}),'authenticated_ui_restored');
});

import {recoveryEvidence} from './guard_logic.mjs';

test('a real POST and 302 do not pass acceptance when the login UI remains',()=>{
 const page=new EventEmitter(),trace=traceLoginSubmission(page,site,'https://sso.example.edu/cas/login');
 const r=request('https://sso.example.edu/cas/login');page.emit('request',r);page.emit('response',{request:()=>r,status:()=>302});
 const recovery={attempted:true,action:'submit_prefilled_once',readonly_revisit_verified:false,...trace.stop()};
 const after={authentication:'reauthentication_required'};recovery.outcome=loginOutcome(after,recovery);
 assert.equal(recovery.outcome,'login_submitted_not_authenticated');
 assert.equal(recoveryEvidence({id:'example'},{authentication:'reauthentication_required',session_expiry_observed:true},recovery,after).acceptance,'not_verified');
});
test('SSO restored UI still requires revisit and cannot invent a natural-expiry event',()=>{
 const page=new EventEmitter(),trace=traceLoginSubmission(page,site,'https://sso.example.edu/cas/login');page.emit('request',request('https://sso.example.edu/cas/login','GET'));
 const recovery={attempted:true,action:'existing_sso_once',readonly_revisit_verified:false,...trace.stop()};
 const before={authentication:'reauthentication_required',session_expiry_observed:false},after={authentication:'authenticated_readonly'};
 assert.equal(loginOutcome(after,recovery),'authenticated_ui_restored');
 assert.equal(recoveryEvidence({id:'example'},before,recovery,after).acceptance,'not_verified');
 recovery.readonly_revisit_verified=true;
 assert.equal(recoveryEvidence({id:'example'},before,recovery,after).acceptance,'login_recovery_verified_expiry_unproven');
});
