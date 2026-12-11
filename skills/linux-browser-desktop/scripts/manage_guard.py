"""Install/check/start one independent Linux guard from observed configuration."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from config_tools import validate_config

SOURCE=Path(__file__).resolve().parent
PUBLIC=['guard.mjs','guard_logic.mjs','guard_routes.mjs','guard_login.mjs','ui_allow.py','supervisor.py','test_guard.mjs','test_routes.mjs','test_login.mjs']


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['init','check','start'])
    p.add_argument('--runtime-root',type=Path,required=True);p.add_argument('--config',type=Path)
    p.add_argument('--allow-template',type=Path);p.add_argument('--enable-autostart',action='store_true')
    args=p.parse_args();root=args.runtime_root.resolve()
    if args.action in ('init','start') and not sys.platform.startswith('linux'):raise RuntimeError('Run the Linux service through the existing authorized Linux channel; not on Windows')
    if args.action=='init':
        if args.config is None:raise ValueError('Provide the observed configuration')
        cfg=validate_config(json.loads(args.config.read_text(encoding='utf-8')))
        if not Path(cfg['node']).is_file() or not Path(cfg['playwright_entry']).is_file():raise FileNotFoundError('The configured existing Node or Playwright entry is unavailable')
        if cfg.get('normal_allow',{}).get('enabled'):
            if args.allow_template is None or not args.allow_template.is_file():raise ValueError('An enabled normal-Allow watcher requires its freshly observed template')
            template=Path(cfg['normal_allow'].get('template','normal-allow-template.json'))
            if template.is_absolute() or len(template.parts)!=1:raise ValueError('Allow template must be a plain filename within the runtime root')
        root.mkdir(parents=True,exist_ok=False,mode=0o700)
        for name in PUBLIC:shutil.copyfile(SOURCE/name,root/name)
        shutil.copyfile(SOURCE.parent/'assets/health.schema.json',root/'health.schema.json')
        (root/'config.json').write_text(json.dumps(cfg,ensure_ascii=False,indent=2),encoding='utf-8')
        if cfg.get('normal_allow',{}).get('enabled'):
            if args.allow_template is None:raise ValueError('An enabled normal-Allow watcher requires its freshly observed template')
            shutil.copyfile(args.allow_template,root/cfg['normal_allow'].get('template','normal-allow-template.json'))
        print(json.dumps({'installed':str(root),'started':False,'sha256':{name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in PUBLIC}}));return
    cfg=validate_config(json.loads((root/'config.json').read_text(encoding='utf-8')))
    if args.action=='check':
        result=subprocess.run([cfg['node'],'--test',str(root/'test_guard.mjs'),str(root/'test_routes.mjs'),str(root/'test_login.mjs')],cwd=root,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
        print(json.dumps({'exit_code':result.returncode,'tests':result.stdout.decode(),'stderr':result.stderr.decode()}));raise SystemExit(result.returncode)
    if args.enable_autostart:
        target=Path.home()/'.config/autostart'/('browser-session-guard-'+hashlib.sha256(str(root).encode()).hexdigest()[:10]+'.desktop')
        if target.exists():raise FileExistsError('Autostart already exists; inspect its existing process rather than duplicating it')
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text('[Desktop Entry]\nType=Application\nName=Browser session guard\nExec='+sys.executable+' '+str(root/'supervisor.py')+'\nX-GNOME-Autostart-enabled=true\nNoDisplay=true\n')
    (root/'state').mkdir(exist_ok=True)
    with (root/'state/launcher.stderr.log').open('ab') as err:
        child=subprocess.Popen([sys.executable,str(root/'supervisor.py')],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=err,start_new_session=True)
    print(json.dumps({'supervisor_pid':child.pid,'runtime_root':str(root),'autostart_enabled_by_this_call':args.enable_autostart,'existing_browser_restarted':False}))


if __name__=='__main__':main()
