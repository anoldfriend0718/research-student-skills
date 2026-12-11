"""Capture a known X11 window directly, avoiding GNOME screenshot focus races."""
import ctypes as C
import struct
import sys
import argparse
p = argparse.ArgumentParser()
p.add_argument("--window", required=True)
p.add_argument("--output", required=True)
a = p.parse_args()
sys.argv = [sys.argv[0], a.window, a.output]
import zlib
from pathlib import Path

class XImage(C.Structure):
    _fields_ = [('width', C.c_int), ('height', C.c_int), ('xoffset', C.c_int),
                ('format', C.c_int), ('data', C.c_void_p), ('byte_order', C.c_int),
                ('bitmap_unit', C.c_int), ('bitmap_bit_order', C.c_int),
                ('bitmap_pad', C.c_int), ('depth', C.c_int),
                ('bytes_per_line', C.c_int), ('bits_per_pixel', C.c_int),
                ('red_mask', C.c_ulong), ('green_mask', C.c_ulong),
                ('blue_mask', C.c_ulong)]

x11 = C.CDLL('libX11.so.6')
x11.XOpenDisplay.argtypes = [C.c_char_p]
x11.XOpenDisplay.restype = C.c_void_p
x11.XGetGeometry.argtypes = [C.c_void_p, C.c_ulong, C.POINTER(C.c_ulong),
                            C.POINTER(C.c_int), C.POINTER(C.c_int),
                            C.POINTER(C.c_uint), C.POINTER(C.c_uint),
                            C.POINTER(C.c_uint), C.POINTER(C.c_uint)]
x11.XGetImage.argtypes = [C.c_void_p, C.c_ulong, C.c_int, C.c_int,
                         C.c_uint, C.c_uint, C.c_ulong, C.c_int]
x11.XGetImage.restype = C.POINTER(XImage)
x11.XDestroyImage.argtypes = [C.POINTER(XImage)]
x11.XCloseDisplay.argtypes = [C.c_void_p]
display = x11.XOpenDisplay(None)
if not display:
    raise RuntimeError('Cannot connect to the configured X display')
window = int(sys.argv[1], 0)
if Path(sys.argv[2]).exists():
    raise FileExistsError("Refusing to overwrite screenshot: " + sys.argv[2])
root, x, y = C.c_ulong(), C.c_int(), C.c_int()
width, height, border, depth = C.c_uint(), C.c_uint(), C.c_uint(), C.c_uint()
if not x11.XGetGeometry(display, window, C.byref(root), C.byref(x), C.byref(y),
                       C.byref(width), C.byref(height), C.byref(border), C.byref(depth)):
    raise RuntimeError('Unknown window')
picture = x11.XGetImage(display, window, 0, 0, width.value, height.value, C.c_ulong(-1), 2)
if not picture:
    raise RuntimeError('Window image unavailable')
info = picture.contents
if (info.bits_per_pixel, info.byte_order, info.red_mask, info.green_mask, info.blue_mask) != (32, 0, 0xff0000, 0xff00, 0xff):
    raise RuntimeError('Unexpected X11 pixel format')
data = C.string_at(info.data, info.bytes_per_line * info.height)
rows = bytearray()
for row in range(info.height):
    pixels = data[row * info.bytes_per_line:row * info.bytes_per_line + 4 * info.width]
    rgb = bytearray(3 * info.width)
    rgb[0::3], rgb[1::3], rgb[2::3] = pixels[2::4], pixels[1::4], pixels[0::4]
    rows.append(0)
    rows.extend(rgb)
def chunk(kind, payload):
    return struct.pack('!I', len(payload)) + kind + payload + struct.pack('!I', zlib.crc32(kind + payload) & 0xffffffff)
png = b'\x89PNG\r\n\x1a\n'
png += chunk(b'IHDR', struct.pack('!IIBBBBB', info.width, info.height, 8, 2, 0, 0, 0))
png += chunk(b'IDAT', zlib.compress(bytes(rows))) + chunk(b'IEND', b'')
Path(sys.argv[2]).write_bytes(png)
x11.XDestroyImage(picture)
x11.XCloseDisplay(display)
print('Captured known X11 window.')
