"""Create an exact template from a freshly observed native Chrome confirmation."""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import zlib


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--screenshot',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--crop',type=int,nargs=4,required=True,metavar=('X','Y','WIDTH','HEIGHT'));p.add_argument('--panel-width',type=int,required=True)
    p.add_argument('--allow-center',type=int,nargs=2,required=True,metavar=('PANEL_X','WINDOW_Y'))
    args=p.parse_args()
    if args.output.exists():raise FileExistsError('Preserve the previous observed template')
    from PIL import Image
    original=Image.open(args.screenshot).convert('RGB');x,y,w,h=args.crop
    if min(x,y,w,h)<0 or w==0 or h==0 or x+w>original.width or y+h>original.height:raise ValueError('Crop is outside the observed window')
    panel_left=(original.width-args.panel_width)//2
    data={'panel_width':args.panel_width,'crop_offset_x':x-panel_left,'crop_y':y,'width':w,'height':h,'allow_x':args.allow_center[0],'allow_y':args.allow_center[1],
          'rgb_zlib_base64':base64.b64encode(zlib.compress(original.crop((x,y,x+w,y+h)).tobytes())).decode(),
          'source_sha256':hashlib.sha256(args.screenshot.read_bytes()).hexdigest(),'enrolled_at':datetime.now(timezone.utc).isoformat(),'coverage':'one explicitly observed native Chrome remote-debugging dialog only'}
    args.output.write_text(json.dumps(data,indent=2),encoding='utf-8');print(json.dumps({'template':str(args.output),'sha256':hashlib.sha256(args.output.read_bytes()).hexdigest()}))


if __name__=='__main__':main()
