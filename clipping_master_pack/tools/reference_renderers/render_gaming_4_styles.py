import subprocess, math
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W,H=720,1280; FPS=30; DUR=4.6
GF="/usr/share/fonts/truetype/google-fonts/"
F_MONT=GF+"ofl/montserrat/Montserrat[wght].ttf"
F_ANTON=GF+"ofl/anton/Anton-Regular.ttf"
F_ARCH=GF+"ofl/archivoblack/ArchivoBlack-Regular.ttf"
F_POPBI=GF+"Poppins-BoldItalic.ttf"
F_LABEL="/usr/share/fonts/opentype/inter/Inter-Regular.otf"

def load(path,size,var=None):
    f=ImageFont.truetype(path,size)
    if var=="mont": f.set_variation_by_axes([900])
    return f
def eo_back(x,c1=1.70158):
    c3=c1+1; x=min(max(x,0),1); return 1+c3*(x-1)**3+c1*(x-1)**2
def clamp(x): return min(max(x,0.0),1.0)
def hexrgb(h): h=h.lstrip('#'); return tuple(int(h[i:i+2],16) for i in (0,2,4))

STYLES=[
 dict(n=1,label="Montserrat Black",path=F_MONT,var="mont",size=76,fill="#FFFFFF",active="#FFEB3B",sw=8,sc="#000000",anim="word_pop",real=True),
 dict(n=2,label="Anton",path=F_ANTON,size=116,fill="#FFFFFF",key="#FF0000",sw=10,sc="#000000",anim="bounce_in",real=True),
 dict(n=3,label="Archivo Black",path=F_ARCH,size=76,fill="#FFFFFF",sw=6,sc="#000000",glow="#00E676",anim="pop_wobble",real=True),
 dict(n=4,label="Poppins Italic",path=F_POPBI,size=76,fill="#FFFFFF",key="#FF4D6D",sw=8,sc="#000000",shadow=(5,5,0,1.0),anim="bounce_in",real=False,sub="Poppins Bold Italic"),
]
ANIM_NAME={"word_pop":"Word Pop","bounce_in":"Bounce In","pop_wobble":"Pop + Wobble"}
# phrases: (start time, end time, lines of words, key word index)
PHRASES=[(0.25,1.55,[["NO","WAY"]],1),(1.75,4.35,[["HE","ACTUALLY"],["DID","IT"]],1)]
PAD=46

class Fit:
    def __init__(s,d,words_lines):
        size=d['size']
        while True:
            s.font=load(d['path'],size,d.get('var'))
            sp=s.font.getlength(" ")
            widths=[[s.font.getlength(w) for w in ln] for ln in words_lines]
            lw=[sum(r)+sp*(len(r)-1) for r in widths]
            if max(lw)<=600 or size<30: break
            size-=2
        s.sp=sp; s.widths=widths; s.lh=int(size*1.2); s.size=size
        s.pos=[]
        cy=int(H*0.62); n=len(words_lines)
        for li,r in enumerate(widths):
            x=(W-(sum(r)+sp*(len(r)-1)))/2
            y=cy+(li-(n-1)/2)*s.lh
            row=[]
            for w in r: row.append((x,y)); x+=w+sp
            s.pos.append(row)
        s.cache={}
    def layer(s,d,text,w,color):
        key=(text,color)
        if key in s.cache: return s.cache[key]
        f=s.font
        sh=d.get('shadow',(0,0,0,0))
        LW=int(w+2*PAD+sh[0]*2+20); LH=int(s.lh+2*PAD); mid=(PAD,LH//2)
        def txt(fill,sw=0,sc=None,off=(0,0)):
            im=Image.new("RGBA",(LW,LH),(0,0,0,0)); dr=ImageDraw.Draw(im)
            dr.text((mid[0]+off[0],mid[1]+off[1]),text,font=f,fill=fill,anchor="lm",stroke_width=sw,stroke_fill=sc or fill)
            return im
        out=Image.new("RGBA",(LW,LH),(0,0,0,0))
        if 'shadow' in d:
            dx,dy,bl,op=d['shadow']
            out=Image.alpha_composite(out,txt((0,0,0,int(255*op)),sw=d['sw'],sc=(0,0,0,int(255*op)),off=(dx,dy)))
        if 'glow' in d:
            g=txt(hexrgb(d['glow'])+(255,),sw=d['sw']+8,sc=hexrgb(d['glow'])+(255,)).filter(ImageFilter.GaussianBlur(14))
            a=g.split()[3].point(lambda v:int(v*0.9)); g.putalpha(a)
            out=Image.alpha_composite(out,g)
        out=Image.alpha_composite(out,txt(hexrgb(color)+(255,),sw=d['sw'],sc=hexrgb(d['sc'])+(255,)))
        s.cache[key]=(out,PAD); return s.cache[key]

def anim_state(a,x):
    if x<0: return None
    if a=="word_pop":
        u=clamp(x/0.2); sc=0.5+0.6*(u/0.6) if u<0.6 else 1.1-0.1*((u-0.6)/0.4)
        return sc,0,0,clamp(x/0.04)
    if a=="bounce_in":
        u=clamp(x/0.25); return 1,0,90*(1-eo_back(u,2.2)),clamp(x/0.05)
    if a=="pop_wobble":
        u=clamp(x/0.3); return 0.5+0.5*eo_back(u,1.9),7*math.sin(2*math.pi*2*u)*(1-u),0,clamp(x/0.05)
    return 1,0,0,1

def bg(t,label,sub):
    im=Image.new("RGB",(W,H),(24,24,28)); d=ImageDraw.Draw(im)
    # facecam (top half)
    d.rectangle([0,0,W,640],fill=(58,46,92))
    d.ellipse([W*0.34,110,W*0.66,330],fill=(96,82,140))
    d.ellipse([W*0.18,300,W*0.82,640+120],fill=(84,70,126))
    d.rectangle([0,640,W,H],fill=(20,66,50))
    # simple moving "gameplay" objects
    for i in range(6):
        x=(t*90*(1+i*0.3)+i*140)%(W+80)-40; y=700+i*85
        d.rectangle([x,y,x+60,y+36],fill=(40+i*18,120,90))
    cx=W/2+math.sin(t*2.2)*160; cy=900+math.cos(t*1.7)*60
    d.ellipse([cx-18,cy-18,cx+18,cy+18],outline=(240,240,240),width=3)
    d.line([cx-30,cy,cx+30,cy],fill=(240,240,240),width=2); d.line([cx,cy-30,cx,cy+30],fill=(240,240,240),width=2)
    d.line([0,640,W,640],fill=(10,10,12),width=4)
    f1=ImageFont.truetype(F_LABEL,26); f2=ImageFont.truetype(F_LABEL,20)
    d.text((W/2,40),label,font=f1,fill=(240,240,240),anchor="mm")
    if sub: d.text((W/2,74),sub,font=f2,fill=(255,190,90),anchor="mm")
    d.text((16,H-40),"GAMEPLAY",font=f2,fill=(150,220,190),anchor="lm")
    d.text((16,610),"FACECAM",font=f2,fill=(200,190,240),anchor="lm")
    return im

def render(d,pipe):
    N=int(DUR*FPS)
    fits=[Fit(d,ph[2]) for ph in PHRASES]
    lab=f"{d['n']}  {d['label']}  -  {ANIM_NAME[d['anim']]}"
    sub=None if d['real'] else f"preview font: {d['sub']} (ExtraBold Italic not installed here)"
    for k in range(N):
        t=k/FPS; fr=bg(t,lab,sub).convert("RGBA")
        for pi,(t0,t1,lines,key) in enumerate(PHRASES):
            if not (t0<=t<t1): continue
            fit=fits[pi]; wi=0
            for li,ln in enumerate(lines):
                for ci,w in enumerate(ln):
                    st=t0+0.3*wi
                    s=anim_state(d['anim'],t-st)
                    gi=wi; wi+=1
                    if s is None: continue
                    sc,rot,dy,al=s
                    color=d['fill']
                    if d.get('key') and gi==key: color=d['key']
                    if d.get('active') and st<=t<st+0.3: color=d['active']
                    lay,P=fit.layer(d,w,fit.widths[li][ci],color)
                    lw,lh=lay.size; l=lay
                    if al<1.0:
                        l=l.copy(); l.putalpha(l.split()[3].point(lambda v:int(v*al)))
                    if abs(sc-1)>1e-3: l=l.resize((max(1,int(lw*sc)),max(1,int(lh*sc))),Image.BICUBIC)
                    if abs(rot)>1e-3: l=l.rotate(rot,resample=Image.BICUBIC,expand=True)
                    x,y=fit.pos[li][ci]; cx=x+fit.widths[li][ci]/2
                    shift=(lw/2-(P+fit.widths[li][ci]/2))*sc
                    px=int(cx-l.size[0]/2-shift); py=int(y+dy-l.size[1]/2)
                    fr.paste(l,(px,py),l)
        pipe.stdin.write(np.asarray(fr.convert("RGB")).tobytes())

out="/mnt/user-data/outputs/gaming_subtitle_styles_preview.mp4"
cmd=["ffmpeg","-y","-loglevel","error","-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}","-r",str(FPS),"-i","-","-c:v","libx264","-pix_fmt","yuv420p","-crf","20","-movflags","+faststart",out]
pipe=subprocess.Popen(cmd,stdin=subprocess.PIPE)
for d in STYLES: render(d,pipe)
pipe.stdin.close(); pipe.wait(); print("done",pipe.returncode)
