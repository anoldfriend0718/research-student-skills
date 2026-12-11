"""Read-only guardian health, with fail-closed stale fallback if its HTTP endpoint is down."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import urllib.request


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--runtime-root',type=Path,required=True);args=p.parse_args()
    config=json.loads((args.runtime_root/'config.json').read_text(encoding='utf-8'))
    try:
        with urllib.request.urlopen('http://127.0.0.1:'+str(config['health_port'])+'/health',timeout=5) as response:health=json.load(response)
        health['read_source']='live_loopback_http'
    except OSError:
        health=json.loads((args.runtime_root/'state/status.json').read_text(encoding='utf-8'));health['read_source']='file_fallback_guard_unreachable';health['health_stale']=True
        for site in health.get('sites',{}).values():site.update(authentication='stale_unknown',manual_verification='unknown')
    print(json.dumps(health,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
