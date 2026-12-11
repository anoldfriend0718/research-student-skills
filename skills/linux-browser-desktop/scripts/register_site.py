"""Enroll one observed website without dropping existing configuration or state."""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import uuid
from config_tools import validate_config, validate_site


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config',type=Path,required=True);p.add_argument('--site',type=Path,required=True)
    p.add_argument('--receipt',type=Path,required=True);p.add_argument('--replace',action='store_true')
    args=p.parse_args()
    if args.receipt.exists():raise FileExistsError('Use a new receipt path')
    raw=args.config.read_bytes();config=validate_config(json.loads(raw));site=validate_site(json.loads(args.site.read_text(encoding='utf-8')),True)
    prior=[s for s in config['sites'] if s['id']==site['id']]
    if prior and not args.replace:raise ValueError('Site already exists; inspect it and explicitly use --replace for an authorized update')
    config['sites']=[s for s in config['sites'] if s['id']!=site['id']]+[site]
    validate_config(config)
    backup=args.config.with_name(args.config.name+'.before-site-'+site['id']+'-'+uuid.uuid4().hex[:8])
    if args.config.read_bytes()!=raw:raise RuntimeError('Concurrent configuration change')
    with backup.open('xb') as stream:stream.write(raw)
    temp=args.config.with_name(args.config.name+'.enroll-new');temp.write_text(json.dumps(config,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');os.replace(str(temp),str(args.config))
    report={'site_id':site['id'],'changed_at':datetime.now().astimezone().isoformat(),'backup':str(backup),'before_sha256':hashlib.sha256(raw).hexdigest(),'after_sha256':hashlib.sha256(args.config.read_bytes()).hexdigest(),'guard_or_browser_restarted':False}
    args.receipt.parent.mkdir(parents=True,exist_ok=True)
    with args.receipt.open('x',encoding='utf-8') as stream:json.dump(report,stream,ensure_ascii=False,indent=2)
    print(json.dumps(report,ensure_ascii=True))


if __name__=='__main__':main()
