"""Single-owner guard launcher; restarts only its own children, never user apps."""
import fcntl
import json
import os
import pwd
from pathlib import Path
import subprocess
import signal
import ctypes
import time

ROOT=Path(__file__).resolve().parent


def main():
    os.umask(0o077)
    (ROOT/'state').mkdir(exist_ok=True)
    with (ROOT/'state/supervisor.lock').open('a+') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:return
        config=json.loads((ROOT/'config.json').read_text());children={};failures={};next_start={}
        commands={'normal_allow':['/usr/bin/python3',str(ROOT/'ui_allow.py')],'session_guard':[config['node'],str(ROOT/'guard.mjs')]}
        stopping=[False]
        signal.signal(signal.SIGTERM,lambda *_:stopping.__setitem__(0,True))
        def child_setup():
            ctypes.CDLL(None).prctl(1,signal.SIGTERM)
        while not stopping[0]:
            status={'checked_at':time.time(),'user':pwd.getpwuid(os.getuid()).pw_name,'uid':os.getuid(),'pid':os.getpid(),'browser_restarted':False,'business_restarted':False,'model_calls':0,'children':{}}
            for name,args in commands.items():
                child=children.get(name)
                if (child is None or child.poll() is not None) and time.time()>=next_start.get(name,0):
                    failures[name]=failures.get(name,0)+(1 if child is not None else 0)
                    if failures[name]>=3:next_start[name]=time.time()+1800
                    else:next_start[name]=time.time()+60
                    with (ROOT/'state'/ (name+'.stderr.log')).open('ab') as err:
                        children[name]=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=err,cwd=str(ROOT),preexec_fn=child_setup)
                    child=children[name]
                status['children'][name]={'pid':child.pid if child else None,'alive':child is not None and child.poll() is None,'own_child_restarts':failures.get(name,0)}
            temp=ROOT/'state/supervisor.json.new';temp.write_text(json.dumps(status,indent=2));os.replace(str(temp),str(ROOT/'state/supervisor.json'))
            time.sleep(10)
        for child in children.values():
            if child.poll() is None:child.terminate()


if __name__=='__main__':main()
