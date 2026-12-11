import test from 'node:test';
import assert from 'node:assert/strict';
import {runEntryRoutes,findLiveOwnedPage,visitEntry} from './guard_routes.mjs';
import {classify,publicHealth} from './guard_logic.mjs';

const site={url:'https://gateway.example.edu/live',authenticated_all:['Example University','Database search'],fallback_entries:[{id:'library',portal_url:'https://library.example.edu/',link_name:'Database',destination_hosts:['gateway.example.edu'],refresh:true}]};
const ready=async(_site,observe)=>observe();

test('502 iframe in a 200 wrapper is an upstream failure, not a missing login',()=>{
 const r=classify(site,{url:site.url,httpStatus:200,text:'502 - 网关错误',challengeText:'',gatewayError:true});
 assert.equal(r.authentication,'unknown');assert.equal(r.gateway_error,true);assert.equal(r.reachable,false);assert.equal(r.manual_verification,'unknown');
});
test('a live portal route can recover a failed direct entry',async()=>{
 let current;const visits=[];
 const r=await runEntryRoutes(site,{ready,navigate:async entry=>{current=entry.id;visits.push(current);return null;},observe:async()=>({url:site.url,httpStatus:200,text:current==='primary'?'502 Bad Gateway':'Example University Database search',gatewayError:current==='primary'})});
 assert.deepEqual(visits,['primary','library']);assert.equal(r.result.authentication,'authenticated_readonly');assert.equal(r.trace.length,2);
});
test('a human verification challenge prevents alternate-route retries',async()=>{
 const visits=[];const r=await runEntryRoutes(site,{ready,navigate:async entry=>{visits.push(entry.id);return null;},observe:async()=>({url:site.url,httpStatus:200,text:'Please verify you are human'})});
 assert.deepEqual(visits,['primary']);assert.equal(r.result.authentication,'human_verification_required');
});
test('a personal Sign In option is compatible with an institutional WOS landing',()=>{
 const r=classify(site,{url:site.url,httpStatus:200,text:'Example University Database search Sign In Register'});
 assert.equal(r.authentication,'authenticated_readonly');
});
test('route failures are bounded and do not fabricate authentication',async()=>{
 let visits=0;await assert.rejects(()=>runEntryRoutes(site,{ready,navigate:async()=>{visits++;throw new Error('unavailable');},observe:async()=>{throw new Error('not called');}}),/AllEntriesUnavailable/);assert.equal(visits,2);
});
test('a closed cached page is never returned and concurrent closure is skipped',async()=>{
 const old={isClosed:()=>true},racing={isClosed:()=>false},live={isClosed:()=>false};
 const result=await findLiveOwnedPage(old,[old,racing,live],'owned',async p=>{if(p===racing)throw new Error('Target closed');return 'owned';});
 assert.equal(result,live);assert.equal(await findLiveOwnedPage(old,[old],'owned',async()=>''),null);
});
test('an apparently open but detached cached wrapper is not reused',async()=>{
 const stale={isClosed:()=>false},live={isClosed:()=>false};
 assert.equal(await findLiveOwnedPage(stale,[stale,live],'owned',async p=>{if(p===stale)throw new Error('Detached');return 'owned';}),live);
});
test('ordinary portal navigation uses its live href and upstream Referer without opening tabs',async()=>{
 const calls=[];const link={first(){return this;},async waitFor(){},async count(){return 1;},async getAttribute(){return 'https://gateway.example.edu/go?url=https://database.example/';}};
 const page={async goto(url,options){calls.push({url,options});return null;},async reload(){calls.push({reload:true});},async waitForLoadState(){},getByRole(){return link;},url(){return 'https://library.example.edu/';}};
 await visitEntry(page,{portal_url:'https://library.example.edu/',link_name:'Database',destination_hosts:['gateway.example.edu'],refresh:true});
 assert.equal(calls.length,3);assert.equal(calls[1].reload,true);assert.equal(calls[2].options.referer,'https://library.example.edu/');assert.match(calls[2].url,/gateway\.example\.edu/);
});
test('an unexpected portal destination is not navigated',async()=>{
 const calls=[];const link={first(){return this;},async waitFor(){},async count(){return 1;},async getAttribute(){return 'https://untrusted.example/login';}};
 const page={async goto(url){calls.push(url);},async waitForLoadState(){},getByRole(){return link;},url(){return 'https://library.example.edu/';}};
 await assert.rejects(()=>visitEntry(page,{portal_url:'https://library.example.edu/',link_name:'Database',destination_hosts:['gateway.example.edu']}),/UnexpectedPortalDestination/);assert.equal(calls.length,1);
});
test('old site observations remain stale even if another guard cycle reports an error',()=>{
 const now=Date.now();const r=publicHealth({checked_at:new Date(now).toISOString(),interval_seconds:600,browser:{connected:true,state:'guard_check_error'},sites:{old:{checked_at:new Date(now-2000000).toISOString(),authentication:'authenticated_readonly'}}},now);
 assert.equal(r.sites.old.authentication,'stale_unknown');
});
