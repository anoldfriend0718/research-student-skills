"""Validation for observed, non-secret guardian site configurations."""
import json
from pathlib import Path
import re
from urllib.parse import urlsplit, parse_qsl


def validate_site(site, require_evidence=False):
    if not isinstance(site,dict) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,47}',site.get('id','')):
        raise ValueError('Site id must be a short lowercase identifier')
    url=urlsplit(site.get('url',''))
    if url.scheme!='https' or not url.hostname or url.username or url.password:
        raise ValueError('Use an observed HTTPS landing page without embedded credentials')
    if url.path.lower().endswith(('.pdf','.caj','.kdh')) or any(re.search(r'token|signature|x-amz|session|sid|saml|ticket|password',key,re.I) for key,_ in parse_qsl(url.query)):
        raise ValueError('Use a stable landing page, never a signed download/authentication URL')
    patterns=site.get('authenticated_all',[])+site.get('authenticated_any',[])
    if not patterns or not all(isinstance(v,str) and 0<len(v)<=500 for v in patterns):
        raise ValueError('Provide observed, discriminating authenticated UI patterns')
    for value in patterns+[site['institution_pattern']] if site.get('institution_pattern') else patterns:
        re.compile(value,re.I)
    for value in site.get('trusted_login_hosts',[]):
        if not isinstance(value,str) or not re.fullmatch(r'\.?[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+',value):
            raise ValueError('Trusted login hosts are exact observed DNS names or explicitly authorized dot-prefixed suffixes')
    if require_evidence and not isinstance(site.get('evidence'),str):
        raise ValueError('Record the actual UI evidence source when enrolling a new site')
    entries=site.get('fallback_entries',[])
    if not isinstance(entries,list) or len(entries)>2:raise ValueError('Use no more than two observed fallback entries')
    ids=set()
    for entry in entries:
        if not isinstance(entry,dict) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,47}',entry.get('id','')) or entry['id'] in ids:raise ValueError('Fallback entry ids must be unique')
        ids.add(entry['id'])
        portal=urlsplit(entry.get('portal_url',''))
        if portal.scheme!='https' or not portal.hostname or portal.username or portal.password:raise ValueError('Fallback portal must be an observed HTTPS page')
        if any(re.search(r'token|ticket|signature|password|saml|session|sid|x-amz',key,re.I) for key,_ in parse_qsl(portal.query)):raise ValueError('Do not store signed portal URLs')
        if not isinstance(entry.get('link_name'),str) or not 0<len(entry['link_name'])<=120:raise ValueError('Record the exact observed portal link name')
        hosts=entry.get('destination_hosts',[])
        if not isinstance(hosts,list) or not hosts or not all(isinstance(h,str) and re.fullmatch(r'[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+',h) for h in hosts):raise ValueError('Record exact observed destination hosts')
        if 'activate_text' in entry and (not isinstance(entry['activate_text'],str) or not 0<len(entry['activate_text'])<=80):raise ValueError('Portal section label must be short literal text')
        if not isinstance(entry.get('refresh',False),bool):raise ValueError('Portal refresh is boolean')
    return site


def validate_config(config):
    if not isinstance(config,dict):raise ValueError('Configuration object required')
    endpoint=urlsplit(config.get('cdp_endpoint',''))
    if endpoint.scheme not in ('http','https','ws','wss') or endpoint.hostname not in ('127.0.0.1','localhost','::1'):
        raise ValueError('Existing browser CDP endpoint must be loopback-only')
    if not isinstance(config.get('interval_seconds'),int) or config['interval_seconds']<600:
        raise ValueError('Normal keepalive interval must be at least 600 seconds')
    if not 1024<=config.get('health_port',0)<=65535:raise ValueError('Use a nonprivileged local health port')
    if not isinstance(config.get('sites'),list):raise ValueError('sites must be a list')
    ids=[]
    for site in config['sites']:validate_site(site);ids.append(site['id'])
    if len(ids)!=len(set(ids)):raise ValueError('Duplicate site ids')
    for key in ['node','playwright_entry']:
        if not Path(config.get(key,'')).is_absolute():raise ValueError('Provide an observed absolute '+key+' path')
    return config
