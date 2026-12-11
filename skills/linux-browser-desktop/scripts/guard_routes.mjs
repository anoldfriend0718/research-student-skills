import {classify, awaitReady, safeLocation} from './guard_logic.mjs';

export function entryRoutes(site) {
  return [{id:'primary',url:site.url},...(site.fallback_entries || [])];
}

// Resolve a live link from the upstream portal, retaining its normal Referer.
// Only the owned background page changes; no password handling or popup is used.
export async function visitEntry(page, entry) {
  if (!entry.portal_url) return page.goto(entry.url,{waitUntil:'domcontentloaded',timeout:25000});
  await page.goto(entry.portal_url,{waitUntil:'load',timeout:25000});
  if (entry.refresh) await page.reload({waitUntil:'load',timeout:25000});
  await page.waitForLoadState('networkidle',{timeout:3000}).catch(()=>{});
  if (entry.activate_text) {
    const controls=page.getByText(entry.activate_text,{exact:true});
    await controls.first().waitFor({state:'visible',timeout:5000});
    let activated=false;
    for (const control of await controls.all()) {
      if (await control.isVisible()) {await control.evaluate(e=>e.click());activated=true;break;}
    }
    if (!activated) throw new Error('PortalSectionUnavailable');
  }
  const links=page.getByRole('link',{name:entry.link_name,exact:true});
  await links.first().waitFor({state:'visible',timeout:8000});
  if (await links.count()!==1) throw new Error('AmbiguousPortalEntry');
  const href=await links.getAttribute('href');
  const url=new URL(href,page.url());
  if (url.protocol!=='https:' || !(entry.destination_hosts || []).includes(url.hostname)) throw new Error('UnexpectedPortalDestination');
  if ([...url.searchParams.keys()].some(k=>/token|ticket|signature|password|saml|session|sid|x-amz/i.test(k))) throw new Error('SensitivePortalDestination');
  return page.goto(url.href,{waitUntil:'domcontentloaded',timeout:25000,referer:entry.portal_url});
}

// Alternate routes are navigation recovery; a visible human challenge always stops them.
export async function runEntryRoutes(site, services) {
  const trace=[];
  let last;
  for (const entry of entryRoutes(site)) {
    try {
      const response=await services.navigate(entry);
      const observation=await (services.ready || awaitReady)(site,()=>services.observe(response));
      const result=classify(site,observation);
      last={observation,result,entry};
      trace.push({id:entry.id,location:safeLocation(observation.url),authentication:result.authentication,gateway_error:result.gateway_error===true});
      if (['authenticated_readonly','human_verification_required'].includes(result.authentication)) break;
    } catch(error) {
      trace.push({id:entry.id,location:safeLocation(entry.portal_url || entry.url),error_kind:error?.name==='TimeoutError'?'navigation_timeout':'navigation_unavailable'});
    }
  }
  if (!last) throw new Error('AllEntriesUnavailable');
  // A later failed route does not turn an earlier unverified observation into success.
  return {...last,trace};
}

export async function findLiveOwnedPage(cached, pages, wanted, getId) {
  if (cached && !cached.isClosed()) {
    try {if (await getId(cached)===wanted) return cached;} catch { /* A detached CDP wrapper may not yet report closed. */ }
  }
  for (const page of pages) {
    if (page.isClosed()) continue;
    try {if (await getId(page)===wanted) return page;} catch { /* A concurrently closed tab is not a browser-wide failure. */ }
  }
  return null;
}
