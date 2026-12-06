import argparse, math, subprocess, sys
from array import array
from PIL import Image, ImageDraw, ImageFont, features

p=argparse.ArgumentParser()
p.add_argument('--font',required=True)
p.add_argument('--audio',required=True)
p.add_argument('--output',required=True)
p.add_argument('--seed')
args=p.parse_args()
assert features.check('raqm')
W,H,FPS=720,1280,30
L=16.0
paper='#F6F1E6'; ink='#1C1B19'; red='#A52E36'; light='#F6F1E6'; rose='#F4B7AE'; dark='#191919'
pcm=subprocess.check_output(['ffmpeg','-v','error','-i',args.audio,'-ac','1','-ar','8000','-f','s16le','-'])
samples=array('h'); samples.frombytes(pcm)
if sys.byteorder!='little': samples.byteswap()
env=[math.sqrt(sum(s*s for s in samples[i:i+160])/160) for i in range(0,len(samples)-160,160)]
def cue(lo,hi,default):
    candidates=[(env[i]-(env[i-1]+env[i-2])/2,i) for i in range(max(2,round(lo*50)),min(len(env),round(hi*50)))]
    delta,i=max(candidates,default=(0,0))
    return i/50 if delta>130 else default
road_at=cue(.45,.75,.58)
question_at=cue(1.72,2.18,1.98)
verse_at=cue(3.38,3.75,3.55)
reply_at=cue(10.04,10.38,10.2)
turn_at=cue(11.70,12.1,11.87)
next_at=cue(12.85,13.25,13.01)
def txt(s,sz,color):
    font=ImageFont.truetype(args.font,sz,layout_engine=ImageFont.Layout.RAQM)
    d=ImageDraw.Draw(Image.new('RGBA',(1,1)))
    a,b,c,e=d.textbbox((0,0),s,font=font,direction='rtl',language='ar')
    im=Image.new('RGBA',(c-a+16,e-b+16))
    ImageDraw.Draw(im).text((8-a,8-b),s,font=font,fill=color,direction='rtl',language='ar')
    assert im.width<W-62,(s,im.width)
    return im
lead=txt('إذا ما تشوف كل',60,ink)
road=txt('الطريق',146,red)
question=txt('شلون تبدي؟',97,ink)
v1=txt('فَإِنَّ مَعَ الْعُسْرِ يُسْرًا',75,light)
v2=txt('إِنَّ مَعَ الْعُسْرِ يُسْرًا',75,light)
ref=txt('سورة الشرح، الآيتان ٥ و٦',32,rose)
reprise=txt('مو لازم تشوف كل',55,ink)
one=txt('خطوة وحدة',118,red)
end=txt('تكفي حتى تبدي',64,ink)
signature=txt('آية وطمأنينة',26,ink)
def ease(q): return 1-(1-min(1,max(0,q)))**3
def smooth(q):
    q=min(1,max(0,q))
    return q*q*(3-2*q)
def draw(frame,im,x,y,scale=1,wide=1,reveal=1):
    if reveal<=0 or wide<=.008: return
    if abs(scale-1)>.001 or abs(wide-1)>.001:
        im=im.resize((max(1,round(im.width*scale*wide)),max(1,round(im.height*scale))),Image.Resampling.BICUBIC)
    left=round(x-im.width/2); top=round(y-im.height/2)
    if reveal<.999:
        cut=round(im.width*(1-reveal))
        im=im.crop((cut,0,im.width,im.height))
        left+=cut
    frame.alpha_composite(im,(left,top))
ff=subprocess.Popen(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','rawvideo','-pixel_format','rgb24',
    '-video_size',f'{W}x{H}','-framerate',str(FPS),'-i','pipe:0','-stream_loop','-1','-i',args.audio,
    '-map','0:v','-map','1:a','-af','volume=-5dB,afade=t=in:d=0.10,afade=t=out:st=15.18:d=0.82',
    '-c:a','aac','-b:a','112k','-c:v','libx264','-threads','2','-preset','veryfast','-crf','18',
    '-pix_fmt','yuv420p','-t',str(L),'-movflags','+faststart',args.output],stdin=subprocess.PIPE)
for n in range(round(L*FPS)):
    t=n/FPS
    frame=Image.new('RGBA',(W,H),dark if verse_at<=t<reply_at else paper)
    if t<question_at:
        draw(frame,lead,360,465,reveal=ease((t+.1)/.43))
        a=ease((t-road_at)/.54)
        draw(frame,road,360+115*(1-a),605,scale=.88+.12*a,reveal=a)
    elif t<verse_at:
        a=smooth((t-question_at)/.47)
        # Keep the actual word on screen, shift it sideways into the question.
        draw(frame,road,360+136*a,605-103*a,scale=1-.40*a)
        b=ease((t-question_at-.09)/.48)
        draw(frame,question,360-35*(1-b),645,reveal=b)
    elif t<reply_at:
        # Immediate editorial cut to a static, complete verse block.
        draw(frame,v1,360,528)
        draw(frame,v2,360,648)
        draw(frame,ref,360,770)
    else:
        a=ease((t-reply_at)/.42)
        if t<turn_at+.24:
            fold=smooth((t-turn_at)/.24)
            draw(frame,reprise,360,474,reveal=a*(1-fold))
            draw(frame,road,360+136*(1-a),605-103*(1-a),scale=.6+.4*a,wide=1-fold)
        else:
            unfold=smooth((t-turn_at-.24)/.27)
            draw(frame,one,360,605,wide=unfold)
            c=ease((t-next_at)/.45)
            draw(frame,end,360,750,reveal=c)
            draw(frame,signature,360,933,reveal=ease((t-14.2)/.35))
    if ff.stdin.write(frame.convert('RGB').tobytes()) is None:
        raise SystemExit('Encoder input failed')
ff.stdin.close()
if ff.wait()!=0: raise SystemExit('FFmpeg failed')
print(f'Narrative typography: {L:.2f}s | road {road_at:.2f} | question {question_at:.2f} | verse {verse_at:.2f}-{reply_at:.2f} | word turn {turn_at:.2f} | answer {next_at:.2f}')
