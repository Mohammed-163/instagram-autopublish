"""Standalone preview: no API credentials, publication or database writes."""
import math, subprocess, pathlib, argparse, random
from PIL import Image, ImageDraw, ImageFont, features
P=argparse.ArgumentParser()
P.add_argument("--output",default="motion-preview.mp4")
P.add_argument("--audio",type=pathlib.Path)
P.add_argument("--font",default="/usr/share/fonts/truetype/fonts-hosny-amiri/Amiri-Regular.ttf")
a=P.parse_args()
assert features.check_feature("raqm"), "Arabic shaping requires RAQM"
W,H,FPS,D=1080,1920,60,18
bg=(17,23,22); fg=(247,239,216); gold=(211,174,101)
fonts={}
def font(s):
    if s not in fonts: fonts[s]=ImageFont.truetype(a.font,s)
    return fonts[s]
def ease(x):
    x=max(0,min(1,x));return x*x*(3-2*x)
def mix(c,d,k):return tuple(round(x+(y-x)*k) for x,y in zip(c,d))
def label(draw,txt,x,y,s,c,alpha=1):
    draw.text((x,y),txt,font=font(s),fill=mix(bg,c,alpha),anchor="mm",direction="rtl",language="ar")
def frame(t):
    im=Image.new("RGB",(W,H),bg);d=ImageDraw.Draw(im)
    reveal=ease(t/1.1)
    expansion=ease((t-6)/3)
    for j in range(18):
        for i in range(11):
            x=90+i*90;y=195+j*90
            dist=math.hypot(x-540,y-960)
            wave=(1+math.sin(dist/95-t*2.4))/2
            radius=1+3*wave+3*expansion
            opacity=(.07+.22*wave)*reveal*(.45+.55*(1-expansion))
            d.ellipse((x-radius,y-radius,x+radius,y+radius),fill=mix(bg,gold,opacity))
    phase=ease((t-1)/5)
    for i in range(4):
        r=160+i*75+130*expansion
        d.arc((540-r,960-r,540+r,960+r),start=(t*36+i*75)%360,end=(t*36+i*75)%360+95+phase*80,fill=mix(bg,gold,.25+.1*i),width=2)
    # Solid panel protects Quranic text from visual clutter.
    d.rounded_rectangle((65,730,1015,1190),radius=48,fill=bg)
    d.line((370,775,710,775),fill=mix(bg,gold,.7),width=2)
    dotx=370+340*ease((t-.3)/2)
    d.ellipse((dotx-7,768,dotx+7,782),fill=gold)
    # Complete verse shown together; never morph or break Arabic glyphs.
    k=ease((t-1.2)/1.2)
    y=955+60*(1-k)
    label(d,"فَإِنَّ مَعَ الْعُسْرِ",540,y-66,100,fg,k)
    label(d,"يُسْرًا",540,y+82,155,mix(fg,gold,ease((t-5)/2)),k)
    label(d,"سورة الشرح · ٥",540,1300,52,gold,ease((t-3)/1))
    for i in range(3):
        x=540+(i-1)*40
        r=4+3*math.sin(t*2+i)**2
        d.ellipse((x-r,1450-r,x+r,1450+r),fill=mix(bg,gold,.65))
    return im
cmd=["ffmpeg","-y","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}","-r",str(FPS),"-i","-"]
if a.audio:
    if not a.audio.is_file() or a.audio.suffix.lower()!=".mp3":raise ValueError("Supply an approved MP3")
    cmd+=["-stream_loop","-1","-i",str(a.audio),"-map","0:v","-map","1:a","-c:a","aac","-af","afade=t=in:d=0.5,afade=t=out:st=17:d=1"]
else:cmd+=["-an"]
cmd+=["-t",str(D),"-c:v","libx264","-preset","fast","-crf","19","-pix_fmt","yuv420p","-movflags","+faststart",a.output]
p=subprocess.Popen(cmd,stdin=subprocess.PIPE)
try:
    for n in range(FPS*D):p.stdin.write(frame(n/FPS).tobytes())
finally:p.stdin.close()
if p.wait():raise SystemExit("FFmpeg render failed")
