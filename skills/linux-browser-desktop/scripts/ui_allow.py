"""Confirm only the exact observed Chrome remote-debugging dialog via normal X11 UI.

No OCR, credentials, cookie files, web form input, generic Allow or security dialog
automation. A changed theme/geometry/text fails closed until re-observed.
"""
import base64
import ctypes as C
import json
import os
import pwd
from pathlib import Path
import re
import subprocess
import time
import zlib

ROOT=Path(__file__).resolve().parent
configuration=json.loads((ROOT/'config.json').read_text()).get('normal_allow',{})
enabled=configuration.get('enabled',False)
template=json.loads((ROOT/configuration.get('template','normal-allow-template.json')).read_text()) if enabled else {}
expected=zlib.decompress(base64.b64decode(template['rgb_zlib_base64'])) if enabled else b''


class XImage(C.Structure):
    _fields_=[('width',C.c_int),('height',C.c_int),('xoffset',C.c_int),('format',C.c_int),('data',C.c_void_p),('byte_order',C.c_int),('bitmap_unit',C.c_int),('bitmap_bit_order',C.c_int),('bitmap_pad',C.c_int),('depth',C.c_int),('bytes_per_line',C.c_int),('bits_per_pixel',C.c_int),('red_mask',C.c_ulong),('green_mask',C.c_ulong),('blue_mask',C.c_ulong)]


x11=C.CDLL('libX11.so.6')
x11.XOpenDisplay.argtypes=[C.c_char_p];x11.XOpenDisplay.restype=C.c_void_p
x11.XGetImage.argtypes=[C.c_void_p,C.c_ulong,C.c_int,C.c_int,C.c_uint,C.c_uint,C.c_ulong,C.c_int];x11.XGetImage.restype=C.POINTER(XImage)
x11.XDestroyImage.argtypes=[C.POINTER(XImage)]
x11.XCloseDisplay.argtypes=[C.c_void_p]


def run(args):
    return subprocess.check_output(args,stderr=subprocess.DEVNULL,timeout=3).decode().strip()


def signature(display,window,x,y,width,height):
    picture=x11.XGetImage(display,int(window),x,y,width,height,C.c_ulong(-1),2)
    if not picture:return None
    try:
        info=picture.contents
        if (info.bits_per_pixel,info.byte_order,info.red_mask,info.green_mask,info.blue_mask)!=(32,0,0xff0000,0xff00,0xff):return None
        raw=C.string_at(info.data,info.bytes_per_line*info.height);rows=[]
        for index in range(info.height):
            bgra=raw[index*info.bytes_per_line:index*info.bytes_per_line+4*info.width]
            rgb=bytearray(3*info.width);rgb[0::3],rgb[1::3],rgb[2::3]=bgra[2::4],bgra[1::4],bgra[0::4];rows.append(rgb)
        return b''.join(rows)
    finally:x11.XDestroyImage(picture)


def tick(state):
    display=x11.XOpenDisplay(None)
    if not display:raise RuntimeError('NoConfiguredDisplay')
    try:
        for window in run(['xdotool','search','--onlyvisible','--class','google-chrome']).splitlines():
            prop=run(['xprop','-id',window,'_NET_WM_PID']);pid=int(prop.rsplit('=',1)[1].strip())
            proc=Path('/proc')/str(pid)
            if proc.stat().st_uid!=os.getuid() or os.readlink(str(proc/'exe'))!=configuration.get('chrome_executable','/opt/google/chrome/chrome'):continue
            geometry=run(['xdotool','getwindowgeometry','--shell',window])
            width=int(re.search(r'^WIDTH=(\d+)$',geometry,re.M).group(1))
            height=int(re.search(r'^HEIGHT=(\d+)$',geometry,re.M).group(1))
            if height<600 or width<1000:continue
            x=(width-template['panel_width'])//2+template['crop_offset_x'];y=template['crop_y']
            if signature(display,window,x,y,template['width'],template['height'])!=expected:continue
            if time.time()-state.get('last_action_epoch',0)<15:continue
            # An exact screenshot signature covers the browser-chrome area as well
            # as the observed title/body. Web content cannot be treated as a match.
            original=run(['xdotool','getmouselocation','--shell'])
            ox=int(re.search(r'^X=(\d+)$',original,re.M).group(1));oy=int(re.search(r'^Y=(\d+)$',original,re.M).group(1))
            subprocess.check_call(['xdotool','windowactivate','--sync',window],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            subprocess.check_call(['xdotool','mousemove','--window',window,str((width-template['panel_width'])//2+template['allow_x']),str(template['allow_y']),'click','1'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            subprocess.check_call(['xdotool','mousemove',str(ox),str(oy)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            state.update(last_action_epoch=time.time(),normal_allow_clicks=state.get('normal_allow_clicks',0)+1,last_action='exact_observed_chrome_remote_debugging_allow')
    finally:x11.XCloseDisplay(display)


def main():
    state={'user':pwd.getpwuid(os.getuid()).pw_name,'uid':os.getuid(),'pid':os.getpid(),'normal_allow_clicks':0,'coverage':'exact_observed_chrome_remote_debugging_dialog_only' if enabled else 'disabled_until_enrolled','other_allow_prompts':'not_enrolled'}
    output=ROOT/'state/normal-allow.json';output.parent.mkdir(parents=True,exist_ok=True)
    while True:
        state['checked_at']=time.time()
        try:
            if enabled:tick(state)
            state['last_check']='ok' if enabled else 'disabled'
        except Exception as error:state['last_check']='unavailable_'+type(error).__name__
        temp=output.with_suffix('.json.new');temp.write_text(json.dumps(state,indent=2));os.replace(str(temp),str(output))
        time.sleep(3)


if __name__=='__main__':main()
