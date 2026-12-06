import argparse, math, subprocess, sys
from array import array
from PIL import Image, ImageDraw, ImageFont, features

p=argparse.ArgumentParser()
p.add_argument('--font',required=True)
p.add_argument('--audio',required=True)
p.add_argument('--output',required=True)
p.add_argument('--seed') # Accepted for compatibility with the preview workflow.
args=p.parse_args()
assert features.check('raqm'), 'Arabic right-to-left shaping unavailable'
W,H,FPS=720,1280,30
duration=13.6
paper=(246,243,235); ink=(28,27,25); red=(159,46,44); night=(28,27,25)
warm=(244,239,225); amber=(227,164,143)
raw=subprocess.check_output(['ffmpeg','-v','error','-i',args.audio,'-ac','1','-ar','8000','-f','s16le','-'])
samples=array('h'); samples.frombytes(raw)
if sys.byteorder!='little': samples.byteswap()
env=[math.sqrt(sum(x*x for x in samples[i:i+160])/160) for i in range(0,len(samples)-160,160)]
def accent(lo,hi,fallback):
    a=max(2,round(lo*50)); b=min(len(env),round(hi*50))
    scores=[(env[i]-(env[i-1]+env[i-2])/2, i) for i in range(a,b)]
    return max(scores)[1]/50 if scores and max(scores)[0]>160 else fallback
hook=accent(.50,1.04,.75)
reveal=accent(2.48,3.12,2.75)
closing=accent(8.8,9.5,9.15)
last=accent(closing+.58,closing+1.18,closing+.78)
def word(txt,size,col):
    font=ImageFont.truetype(args.font,size,layout_engine=ImageFont.Layout.RAQM)
    box=font.getbbox(txt,direction='rtl',language='ar')
    w,h=box[2]-box[0],box[3]-box[1]
    im=Image.new('RGBA',(w+12,h+12)); d=ImageDraw.Draw(im)
    d.text((6-box[0],6-box[1]),txt,fill=col,font=font,direction='rtl',language='ar')
    return im
hook_a=word('مو كل يوم',74,ink)
hook_b=word('سهل',151,red)
ayah_a=word('فَإِنَّ مَعَ الْعُسْرِ يُسْرًا',71,warm)
ayah_b=word('إِنَّ مَعَ الْعُسْرِ يُسْرًا',71,warm)
reference=word('سورة الشرح، الآيتان ٥ و٦',32,amber)
tail_a=word('إذا اليوم ثقيل عليك',57,ink)
tail_b=word('خذها خطوة خطوة',72,red)
handle=word('آية وطمأنينة',28,ink)
def anim(im, dst, y, t, start, speed=.44, dx=0,dy=0,zoom=0):
    u=max(0,min(1,(t-start)/speed))
    if not u: return
    e=1-(1-u)**3
    v=im
    if e<1:
        if zoom:
            z=1+zoom*(1-e)
            v=im.resize((round(im.width*z),round(im.height*z)),Image.Resampling.BICUBIC)
        v=v.copy(); v.putalpha(v.getchannel('A').point(lambda a:round(a*min(1,e*1.18))))
    dst.alpha_composite(v,(round((W-v.width)/2+dx*(1-e)),round(y-v.height/2+dy*(1-e))))
ff=subprocess.Popen(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','rawvideo','-pixel_format','rgb24',
    '-video_size',f'{W}x{H}','-framerate',str(FPS),'-i','pipe:0','-stream_loop','-1','-i',args.audio,
    '-map','0:v','-map','1:a','-af','volume=-5dB,afade=t=in:d=0.12,afade=t=out:st=12.85:d=0.75',
    '-c:a','aac','-b:a','112k','-c:v','libx264','-threads','2','-preset','veryfast','-crf','19',
    '-pix_fmt','yuv420p','-t',str(duration),'-movflags','+faststart',args.output],stdin=subprocess.PIPE)
for fr in range(round(duration*FPS)):
    t=fr/FPS
    im=Image.new('RGBA',(W,H),night if reveal<=t<closing else paper)
    if t<reveal:
        anim(hook_a,im,515,t,-.05,dx=24)
        anim(hook_b,im,674,t,hook,.42,dy=23,zoom=-.10)
    elif t<closing:
        # Fade the verse in as one block. Its letters then stay static and uncut.
        anim(ayah_a,im,532,t,reveal,.28)
        anim(ayah_b,im,638,t,reveal,.28)
        anim(reference,im,754,t,reveal,.28)
    else:
        anim(tail_a,im,523,t,closing,.42,dx=20)
        anim(tail_b,im,650,t,last,.47,dy=20)
        anim(handle,im,840,t,last+.76,.46)
    ff.stdin.write(im.convert('RGB').tobytes())
ff.stdin.close()
if ff.wait()!=0: raise SystemExit('FFmpeg did not finish')
print(f'Typography preview: {duration}s; audio cues {hook:.2f}, {reveal:.2f}, {closing:.2f}, {last:.2f}; verse hold {closing-reveal:.2f}s')
