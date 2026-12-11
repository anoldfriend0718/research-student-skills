import {trustedLoginHost, safeLocation} from './guard_logic.mjs';

// Native DOM activation stays within the one already verified login control.
// It avoids coordinate dispatch against an inactive browser tab.
export async function clickNormalLogin(control) {
  await control.evaluate(element => element.click());
}

export function traceLoginSubmission(page, site, initialUrl) {
  const initial=safeLocation(initialUrl);
  let requestObserved=false,navigationObserved=false;
  const statuses=[];
  const related=request=>{
    if(!trustedLoginHost(site,request.url()))return false;
    const u=new URL(request.url());
    return safeLocation(u.href)===initial || /\/(?:cas\/|authserver\/|login\b|authenticate\b)/i.test(u.pathname);
  };
  const onRequest=request=>{
    if(!related(request))return;
    if(request.method()==='POST')requestObserved=true;
    if(request.isNavigationRequest())navigationObserved=true;
  };
  const onResponse=response=>{
    if(response.request().method()==='POST'&&related(response.request())){
      requestObserved=true;
      if(statuses.length<5)statuses.push(response.status());
    }
  };
  page.on('request',onRequest);page.on('response',onResponse);
  let stopped=false;
  return {stop(){
    if(!stopped){page.off('request',onRequest);page.off('response',onResponse);stopped=true;}
    return {login_request_observed:requestObserved,login_navigation_observed:navigationObserved,login_response_statuses:[...statuses]};
  }};
}

export function loginOutcome(state,recovery) {
  if(state.authentication==='authenticated_readonly')return 'authenticated_ui_restored';
  if(state.authentication==='human_verification_required')return 'human_verification_required';
  if(recovery.login_request_observed)return 'login_submitted_not_authenticated';
  if(recovery.outcome==='submission_outcome_unknown')return recovery.outcome;
  return 'login_control_no_submission_observed';
}
