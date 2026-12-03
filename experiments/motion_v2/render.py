"""Motion V2 prototype 03: independent deterministic scene compositor."""
import argparse, math, pathlib, subprocess
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFont, features
p=argparse.ArgumentParser()
p.add_argument("--output",default="motion-preview.mp4")
p.add_argument("--font",required=True)
p.add_argument("--audio",type=pathlib.Path)
a=p.parse_args()
assert features.check_feature("raqm")
W,H,FPS,D=1080,1920,60,24
DARK=(16,23,39); IVORY=(239,242,247); GOLD=(185,135,60); GREEN=(38,65,111)
def clamp(x):return max(0,min(1,x))
def smooth(x):x=clamp(x);return x*x*(3-2*x)
def out(x):return 1-(1-clamp(x))**3
def mix(a,b,k):return tuple(round(x+(y-x)*clamp(k)) for x,y in zip(a,b))
@lru_cache(maxsize=128)
def glyph(text,size,color):
    f=ImageFont.truetype(a.font,size)
    while f.getlength(text,direction="rtl")>850:
        size-=2;f=ImageFont.truetype(a.font,size)
    box=f.getbbox(text,direction="rtl")
    im=Image.new("RGBA",(box[2]-box[0]+24,box[3]-box[1]+24))
    ImageDraw.Draw(im).text((12-box[0],12-box[1]),text,font=f,fill=color,direction="rtl",language="ar")
    return im
def text(im,words,y,size,color,t,delay=0,x=540,dx=0,scale=1):
    q=out((t-delay)/.65)
    if q<=0:return
    g=glyph(words,size,color)
    z=scale*(.88+.12*q)
    if abs(z-1)>.002:g=g.resize((max(1,int(g.width*z)),max(1,int(g.height*z))),Image.Resampling.BICUBIC)
    if q<.995:g=g.copy();g.putalpha(g.getchannel("A").point(lambda v:int(v*q)))
    im.paste(g,(round(x+dx*(1-q)-g.width/2),round(y+85*(1-q)-g.height/2)),g)
def scene(i,t):
    bg=[IVORY,DARK,GREEN,IVORY,DARK][i]; ink=[DARK,IVORY,IVORY,DARK,IVORY][i]
    im=Image.new("RGB",(W,H),bg);d=ImageDraw.Draw(im)
    # Editorial grid and animated motif stay outside the Arabic text safe area.
    for j in range(9):
        for k in range(17):
            x=108+j*108;y=200+k*88
            if 570<y<1370:continue
            v=(1+math.sin(j*.6+k*.45-t*3))/2
            rr=1+3*v
            d.ellipse((x-rr,y-rr,x+rr,y+rr),fill=mix(bg,ink,.07+.13*v))
    d.line((105,300,975,300),fill=mix(bg,ink,.20),width=2)
    d.line((105,1530,975,1530),fill=mix(bg,ink,.20),width=2)
    for j in range(5):
        x=110+j*35;d.ellipse((x,320,x+10,330),fill=GOLD if j==i else mix(bg,ink,.25))
    if i==0:
        # Compression motif: opposing blocks close, then release.
        q=out(t/1.2);gap=100+190*(1-q)
        for j in range(5):
            y=420+j*23
            d.rounded_rectangle((105,y,540-gap,y+10),5,fill=mix(bg,ink,.25+j*.12))
            d.rounded_rectangle((540+gap,y,975,y+10),5,fill=mix(bg,ink,.25+j*.12))
        text(im,"حين يثقل قلبك الهم",760,98,ink,t,.12,dx=130)
        text(im,"أين تجد",935,112,ink,t,.65,dx=-130)
        text(im,"الطمأنينة؟",1120,190,GREEN,t,1.05)
    elif i==1:
        # Exact Quranic excerpt, explicitly labeled as part of verse 28.
        q=out(t/1.2)
        for j in range(4):
            r=100+j*57+q*35
            d.arc((540-r,450-r,540+r,450+r),-90+t*35+j*40,100+t*35+j*40,fill=mix(bg,GOLD,.35+j*.15),width=4)
        text(im,"أَلَا بِذِكْرِ اللَّهِ تَطْمَئِنُّ الْقُلُوبُ",945,86,ink,t,.15)
        text(im,"سورة الرعد · من الآية ٢٨",1150,49,GOLD,t,.7)
    elif i==2:
        # Split-screen typography with kinetic bars and a widening path.
        q=smooth(t/2)
        for j in range(7):
            y=400+j*20; length=35+j*22+q*170
            d.rounded_rectangle((540-length,y,540+length,y+9),4,fill=mix(bg,GOLD,.25+j*.09))
        text(im,"وسط ضجيج الحياة",750,110,ink,t,.1,dx=170)
        text(im,"عد إلى ذكر الله",930,114,ink,t,.6,dx=-170)
        text(im,"واستعن به في كل أمر",1140,65,ink,t,1.25)
    elif i==3:
        q=out(t/1.5)
        for j in range(8):
            x=540+(j-3.5)*85*q;y=470+40*math.cos(j*.7+t)
            d.ellipse((x-10,y-10,x+10,y+10),fill=mix(bg,GREEN,.45+.06*j))
        text(im,"الله قريب من عباده",780,113,GREEN,t,.1)
        text(im,"اذكره بقلب حاضر",1000,92,ink,t,.7,dx=120)
        text(im,"وادعه بثقة ورجاء",1180,65,ink,t,1.25,dx=-120)
    else:
        q=smooth(t/2)
        for j in range(4):
            r=45+j*42+q*70
            d.arc((540-r,470-r,540+r,470+r),t*25+j*40,t*25+j*40+235,fill=mix(bg,GOLD,.35+j*.15),width=3)
        text(im,"أَلَا بِذِكْرِ اللَّهِ تَطْمَئِنُّ الْقُلُوبُ",850,86,ink,t,.05)
        text(im,"سورة الرعد · من الآية ٢٨",1030,48,GOLD,t,.35)
        text(im,"اجعل لذكر الله نصيباً من يومك",1210,61,ink,t,.8)
    # Continuous moving accent and progress line.
    x=110+860*clamp(t/[4,5.5,5,5,4.5][i])
    d.line((110,1550,x,1550),fill=GOLD,width=5)
    d.ellipse((x-8,1542,x+8,1558),fill=GOLD)
    return im
starts=[0,4,9.5,14.5,19.5]
def frame(t):
    i=max(j for j,s in enumerate(starts) if t>=s)
    u=t-starts[i]
    im=scene(i,u)
    # Directional editorial wipes between complete scenes, no interrupted verse hold.
    if i and u<.38:
        old=scene(i-1,starts[i]-starts[i-1])
        q=smooth(u/.38); edge=round(W*q)
        if i%2:
            old.paste(im.crop((0,0,edge,H)),(0,0)); x=edge
        else:
            old.paste(im.crop((W-edge,0,W,H)),(W-edge,0));x=W-edge
        ImageDraw.Draw(old).rectangle((max(0,x-7),0,min(W,x+7),H),fill=GOLD)
        return old
    return im
cmd=["ffmpeg","-y","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}","-r",str(FPS),"-i","-"]
if a.audio:
    if not a.audio.is_file() or a.audio.suffix.lower()!=".mp3":raise ValueError("Approved MP3 required")
    cmd+=["-stream_loop","-1","-i",str(a.audio),"-map","0:v","-map","1:a","-c:a","aac","-af","afade=t=in:d=0.5,afade=t=out:st=23:d=1"]
else:cmd+=["-an"]
cmd+=["-t",str(D),"-c:v","libx264","-preset","fast","-crf","19","-pix_fmt","yuv420p","-movflags","+faststart",a.output]
proc=subprocess.Popen(cmd,stdin=subprocess.PIPE)
try:
    for n in range(FPS*D):proc.stdin.write(frame(n/FPS).tobytes())
finally:proc.stdin.close()
if proc.wait():raise SystemExit("render failed")
