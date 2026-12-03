"""Experimental audio-directed Arabic reel; no publishing side effects."""
import argparse, hashlib, json, math, pathlib, random, subprocess
from functools import lru_cache
import numpy as np
from PIL import Image, ImageDraw, ImageFont, features
p=argparse.ArgumentParser()
p.add_argument("--font",required=True)
p.add_argument("--audio",type=pathlib.Path,required=True)
p.add_argument("--output",default="motion-preview.mp4")
p.add_argument("--seed",default="prototype-04")
a=p.parse_args()
assert features.check_feature("raqm")
assert a.audio.is_file() and a.audio.suffix.lower()==".mp3"
W,H,FPS,D=1080,1920,60,26
SR=22050
raw=subprocess.check_output(["ffmpeg","-v","error","-stream_loop","-1","-i",str(a.audio),"-t",str(D),"-ac","1","-ar",str(SR),"-f","f32le","-"])
samples=np.frombuffer(raw,dtype=np.float32)
assert len(samples)>=SR*D-1024 and np.max(np.abs(samples))>1e-5,"Audio missing or silent"
hop=220; nfft=1024
pad=np.pad(samples,(512,1024))
frames=np.lib.stride_tricks.sliding_window_view(pad,nfft)[::hop]
rms=np.sqrt(np.mean(frames**2,axis=1))
spec=np.abs(np.fft.rfft(frames*np.hanning(nfft),axis=1))
flux=np.maximum(0,np.diff(np.log1p(spec),axis=0,prepend=np.log1p(spec[:1]))).mean(axis=1)
def norm(v):
    return np.clip((v-np.percentile(v,10))/max(1e-8,np.percentile(v,95)-np.percentile(v,10)),0,1)
energy=norm(rms); bass=norm(spec[:,2:12].mean(axis=1)); treble=norm(spec[:,90:250].mean(axis=1))
strength=norm(flux)
threshold=max(.22,float(np.percentile(strength,78)))
onsets=[]
for j in range(2,len(strength)-2):
    if strength[j]>threshold and strength[j]>=max(strength[j-2:j+3]) and (not onsets or j*hop/SR-onsets[-1]>.20):
        onsets.append(j*hop/SR)
def audio(t):
    j=min(len(energy)-1,max(0,round(t*SR/hop)))
    last=max((v for v in onsets if v<=t),default=-10)
    return float(energy[j]),float(bass[j]),float(treble[j]),math.exp(-9*(t-last))
rng=random.Random(int(hashlib.sha256((a.seed+hashlib.sha256(raw).hexdigest()).encode()).hexdigest()[:16],16))
def snap(x,window=.45):
    pool=[v for v in onsets if abs(v-x)<=window]
    return min(pool,key=lambda v:abs(v-x)) if pool else x
starts=[0]+[snap(x) for x in [4.5,11,16,21]]
durations=[b-c for c,b in zip(starts,starts[1:]+[D])]
motifs=rng.sample(["orbit","ribbons","matrix","radial","wave","petals","steps","constellation"],5)
entries=rng.sample(["rise","slide","scale","reveal","settle","drop","fade"],5)
transitions=rng.sample(["iris","shutter","crossfade","slide","curtain","zoom"],4)
palette=rng.choice([
    [(15,25,34),(239,233,214),(195,157,88),(35,68,74)],
    [(25,24,40),(242,235,227),(191,145,112),(76,55,92)],
    [(16,33,30),(237,240,226),(185,153,78),(38,80,62)]])
dark,light,accent,mid=palette
story=[
    [("لما تتعب من الانتظار",94),("تذكّر وعد الله",125)],
    [("إِنَّ اللَّهَ مَعَ الصَّابِرِينَ",105),("سورة البقرة · من الآية ١٥٣",48)],
    [("الصبر ليس استسلاماً",108),("بل ثبات مع الأخذ بالأسباب",74)],
    [("الله يعلم ما تمرّ به",100),("فاستعن به ولا تفقد الرجاء",78)],
    [("واصبر مستعيناً بالله",112),("فمعيّة الله للصابرين",72),("تأمّل في سورة البقرة · ١٥٣",43)]]
def clamp(x):return max(0,min(1,x))
def smooth(x):x=clamp(x);return x*x*(3-2*x)
def mix(c,d,k):return tuple(round(x+(y-x)*clamp(k)) for x,y in zip(c,d))
@lru_cache(maxsize=256)
def glyph(s,size,color):
    f=ImageFont.truetype(a.font,size)
    while f.getlength(s,direction="rtl")>850:
        size-=2;f=ImageFont.truetype(a.font,size)
    b=f.getbbox(s,direction="rtl")
    g=Image.new("RGBA",(b[2]-b[0]+20,b[3]-b[1]+20))
    ImageDraw.Draw(g).text((10-b[0],10-b[1]),s,font=f,fill=color,direction="rtl",language="ar")
    return g
def draw_text(im,s,size,color,y,u,mode):
    q=1-(1-clamp(u/.65))**3
    if q<=0:return
    g=glyph(s,size,color)
    dx=0;dy=0;z=1
    if mode=="rise":dy=120*(1-q)
    elif mode=="drop":dy=-100*(1-q)
    elif mode=="slide":dx=190*(1-q)
    elif mode=="scale":z=.72+.28*q
    elif mode=="settle":z=1+.12*math.sin(q*math.pi)
    elif mode=="reveal":
        # Reveal entire shaped phrase with an opacity mask; do not split glyphs.
        dy=35*(1-q)
    if abs(z-1)>.001:g=g.resize((max(1,round(g.width*z)),max(1,round(g.height*z))),Image.Resampling.BICUBIC)
    if q<.999:
        g=g.copy();g.putalpha(g.getchannel("A").point(lambda v:round(v*q)))
    im.paste(g,(round(540+dx-g.width/2),round(y+dy-g.height/2)),g)
def scene(i,t):
    u=max(0,t-starts[i]); e,b,h,pulse=audio(t)
    bg=[dark,light,mid,dark,light][i]; ink=dark if i in (1,4) else light
    im=Image.new("RGB",(W,H),bg);d=ImageDraw.Draw(im)
    c=mix(bg,accent,.45+.45*pulse); y0=440; mode=motifs[i]
    # Motion responds to measured bands; avoid placing ornament behind verse.
    if mode=="orbit":
        for j in range(7):
            r=35+j*28+25*b+13*pulse
            angle=t*35+j*40
            d.arc((540-r,y0-r,540+r,y0+r),angle,angle+150+70*e,fill=c,width=3+round(3*pulse))
    elif mode=="ribbons":
        for j in range(9):
            pts=[(110+k*10,y0+(j-4)*20+math.sin(k*.13+t*3+j*.5)*(10+32*b)) for k in range(87)]
            d.line(pts,fill=mix(bg,accent,.25+.6*h),width=3)
    elif mode=="matrix":
        for j in range(15):
            for k in range(7):
                x=120+j*60;y=260+k*48
                rr=2+8*b*(.5+.5*math.sin(j*.7+k+t*4))+4*pulse
                d.ellipse((x-rr,y-rr,x+rr,y+rr),fill=c)
    elif mode=="radial":
        for j in range(36):
            ang=j*math.tau/36+t*.25
            r=70+15*b; r2=r+40+100*e*(.5+.5*math.sin(j*.7+t*4))
            d.line((540+r*math.cos(ang),y0+r*math.sin(ang),540+r2*math.cos(ang),y0+r2*math.sin(ang)),fill=c,width=4)
    elif mode=="wave":
        for j in range(41):
            x=140+j*20; height=12+140*e*(.5+.5*math.sin(j*.4+t*5))
            d.rounded_rectangle((x,y0-height,x+7,y0+height),3,fill=c)
    elif mode=="petals":
        for j in range(10):
            angle=j*math.tau/10+t*.2
            x=540+120*math.cos(angle); y=y0+120*math.sin(angle)
            r=25+35*b+10*pulse
            d.ellipse((x-r,y-r,x+r,y+r),outline=c,width=4)
    elif mode=="steps":
        for j in range(10):
            x=140+j*80;y=y0+50-j*12
            height=25+85*e*(.5+.5*math.cos(j+t*3))
            d.rectangle((x,y-height,x+50,y),fill=mix(bg,accent,.2+.65*pulse))
    else:
        pts=[(540+(90+80*b)*math.cos(j*2.4+t*.3),y0+(90+80*b)*math.sin(j*2.4+t*.3)) for j in range(14)]
        d.line(pts,fill=mix(bg,accent,.45),width=2)
        for x,y in pts:
            r=4+8*pulse;d.ellipse((x-r,y-r,x+r,y+r),fill=c)
    lines=story[i]
    for j,(s,size) in enumerate(lines):
        delay=0 if j==0 else min(.7+j*.23,max(.4,durations[i]-2.8))
        # Quran stays legible and still after entrance.
        mode="fade" if i==1 else entries[i]
        draw_text(im,s,size,ink if j==0 else mix(ink,accent,.28),850+j*170,u-delay,mode)
    d.line((130,1450,950,1450),fill=mix(bg,ink,.18),width=2)
    end=130+820*clamp(u/durations[i])
    d.line((130,1450,end,1450),fill=c,width=4+round(3*pulse))
    return im
def frame(t):
    i=max(j for j,x in enumerate(starts) if t>=x)
    im=scene(i,t)
    u=t-starts[i]
    if i==0 or u>=.38:return im
    old=scene(i-1,starts[i]-.001)
    q=smooth(u/.38);mode=transitions[i-1]
    if mode=="crossfade":return Image.blend(old,im,q)
    if mode=="slide":
        x=round(W*q);old.paste(im.crop((0,0,x,H)),(W-x,0));return old
    if mode=="zoom":
        z=1+.15*(1-q);g=im.resize((round(W*z),round(H*z)))
        g=g.crop(((g.width-W)//2,(g.height-H)//2,(g.width+W)//2,(g.height+H)//2))
        return Image.blend(old,g,q)
    mask=Image.new("L",(W,H));d=ImageDraw.Draw(mask)
    if mode=="iris":
        r=math.hypot(W,H)*q/2;d.ellipse((W/2-r,H/2-r,W/2+r,H/2+r),fill=255)
    elif mode=="shutter":
        for j in range(8):
            y=round(j*H/8);d.rectangle((0,y,W,y+round(H/8*q)),fill=255)
    else:d.rectangle((0,0,round(W*q),H),fill=255)
    return Image.composite(im,old,mask)
report={"seed":a.seed,"audio":str(a.audio),"onsets":onsets,"scene_starts":starts,"durations":durations,"motifs":motifs,"entries":entries,"transitions":transitions,"energy_range":[float(rms.min()),float(rms.max())],"audio_reactive":True}
pathlib.Path("preview-motion-report.json").write_text(json.dumps(report,indent=2))
print("Motion plan:",json.dumps(report),flush=True)
cmd=["ffmpeg","-y","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}","-r",str(FPS),"-i","-","-stream_loop","-1","-i",str(a.audio),"-map","0:v","-map","1:a","-t",str(D),"-c:v","libx264","-preset","fast","-crf","19","-pix_fmt","yuv420p","-c:a","aac","-af","afade=t=in:d=0.4,afade=t=out:st=25:d=1","-movflags","+faststart",a.output]
proc=subprocess.Popen(cmd,stdin=subprocess.PIPE)
try:
    for n in range(FPS*D):proc.stdin.write(frame(n/FPS).tobytes())
finally:proc.stdin.close()
if proc.wait():raise SystemExit("render failed")
