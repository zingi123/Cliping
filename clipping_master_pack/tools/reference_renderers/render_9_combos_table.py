import subprocess, math
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W,H=720,1280; FPS=30; DUR=3.2
GF="/usr/share/fonts/truetype/google-fonts/"
F_ANTON=GF+"ofl/anton/Anton-Regular.ttf"
F_ARCH=GF+"ofl/archivoblack/ArchivoBlack-Regular.ttf"
F_INTER="/usr/share/fonts/opentype/inter/Inter-Black.otf"
F_MONT=GF+"ofl/montserrat/Montserrat[wght].ttf"
F_POP=GF+"Poppins-Bold.ttf"
F_ROB=GF+"ofl/roboto/Roboto[wdth,wght].ttf"
F_LABEL="/usr/share/fonts/opentype/inter/Inter-Regular.otf"

def load(path,size,var=None):
    f=ImageFont.truetype(path,size)
    if var=="mont": f.set_variation_by_axes([900])
    if var=="rob":
        axes=f.get_variation_axes(); vals=[]
        for a in axes:
            n=a['name'].decode().lower()
            vals.append(900 if 'weight' in n else 100)
        f.set_variation_by_axes(vals)
    return f

def eo_back(x,c1=1.70158):
    c3=c1+1; x=min(max(x,0),1); return 1+c3*(x-1)**3+c1*(x-1)**2
def eo_cubic(x): x=min(max(x,0),1); return 1-(1-x)**3
def clamp(x): return min(max(x,0.0),1.0)

# id, label, font path, var, size, case, fill, key(None or color), stroke_w, stroke_col, shadow, glow, tilt, anim, real, note
STYLES=[
 dict(n=1,label="Montserrat Black",path=F_MONT,var="mont",size=74,case="upper",fill="#FFFFFF",active="#FFEB3B",sw=8,sc="#000000",anim="word_pop",real=True),
 dict(n=2,label="Anton",path=F_ANTON,size=112,case="upper",fill="#FFFFFF",key="#FF0000",sw=10,sc="#000000",anim="bounce_in",real=True),
 dict(n=3,label="Bebas Neue",path=F_ANTON,size=112,case="upper",fill="#FFEB3B",sw=8,sc="#000000",anim="slide_up",real=False,sub="Anton"),
 dict(n=4,label="Poppins Bold",path=F_POP,size=76,case="normal",fill="#FFFFFF",sw=0,shadow=(0,6,10,0.4),anim="fade_stretch",real=True),
 dict(n=5,label="Archivo Black",path=F_ARCH,size=74,case="upper",fill="#FFFFFF",sw=6,sc="#000000",glow="#00E676",anim="pop_wobble",real=True),
 dict(n=6,label="Inter Black",path=F_INTER,size=78,case="normal",fill="#FFFFFF",sw=6,sc="#000000",anim="minimal_fade",real=True),
 dict(n=7,label="Roboto Black",path=F_ROB,var="rob",size=80,case="upper",fill="#FFFFFF",sw=8,sc="#000000",anim="typewriter_words",real=True),
 dict(n=8,label="Impact",path=F_ANTON,size=116,case="upper",fill="#FFEB3B",sw=12,sc="#000000",tilt=-3,anim="bounce_out",real=False,sub="Anton"),
 dict(n=9,label="Bangers",path=F_ARCH,size=76,case="upper",fill="#FFFFFF",sw=8,sc="#FF1744",shadow=(7,7,0,1.0),anim="typewriter_bounce",real=False,sub="Archivo Black"),
]
ANIM_NAME={"word_pop":"Word Pop","bounce_in":"Bounce In","slide_up":"Slide Up","fade_stretch":"Fade + Stretch","pop_wobble":"Pop + Wobble","minimal_fade":"Minimal Fade","typewriter_words":"Typewriter (word by word)","bounce_out":"Bounce Out","typewriter_bounce":"Typewriter + Bounce"}
PHRASE=["I","CAN'T","BELIEVE","THIS"]; KEYIDX=2
PAD=46

def hexrgb(h): h=h.lstrip('#'); return tuple(int(h[i:i+2],16) for i in (0,2,4))

class Style:
    def __init__(s,d):
        s.d=d; size=d['size']
        words=[w.lower() if d['case']=="normal" else w for w in PHRASE]
        if d['case']=="normal": words=["I","can't","believe","this"]
        s.words=words
        while True:
            s.font=load(d['path'],size,d.get('var'))
            sp=s.font.getlength(" ")
            wl=[s.font.getlength(w) for w in words]
            l1=wl[0]+sp+wl[1]; l2=wl[2]+sp+wl[3]
            if max(l1,l2)<=600 or size<30: break
            size-=2
        s.sp=sp; s.wl=wl
        lh=int(size*1.25); s.lh=lh
        cy=int(H*0.62)
        ys=[cy-lh//2,cy-lh//2,cy+lh//2,cy+lh//2]
        xs=[]
        x0=(W-l1)/2; xs+= [x0, x0+wl[0]+sp]
        x1=(W-l2)/2; xs+= [x1, x1+wl[2]+sp]
        s.pos=list(zip(xs,ys))   # left x, center y
        s.cache={}
    def layer(s,i,color,nchars=None):
        key=(i,color,nchars)
        if key in s.cache: return s.cache[key]
        d=s.d; w=s.wl[i]; f=s.font
        text=s.words[i] if nchars is None else s.words[i][:nchars]
        LW=int(w+2*PAD+d.get('shadow',(0,0,0,0))[0]*2+20); LH=int(s.lh+2*PAD)
        mid=(PAD,LH//2)
        def txt(fill,sw=0,sc=None,off=(0,0)):
            im=Image.new("RGBA",(LW,LH),(0,0,0,0)); dr=ImageDraw.Draw(im)
            dr.text((mid[0]+off[0],mid[1]+off[1]),text,font=f,fill=fill,anchor="lm",stroke_width=sw,stroke_fill=sc or fill)
            return im
        out=Image.new("RGBA",(LW,LH),(0,0,0,0))
        if 'shadow' in d:
            dx,dy,bl,op=d['shadow']
            sh=txt((0,0,0,int(255*op)),sw=d['sw'],sc=(0,0,0,int(255*op)),off=(dx,dy))
            if bl: sh=sh.filter(ImageFilter.GaussianBlur(bl))
            out=Image.alpha_composite(out,sh)
        if 'glow' in d:
            g=txt(hexrgb(d['glow'])+(255,),sw=d['sw']+8,sc=hexrgb(d['glow'])+(255,)).filter(ImageFilter.GaussianBlur(14))
            g=Image.eval(g,lambda v:v)  # keep
            a=g.split()[3].point(lambda v:int(v*0.9)); g.putalpha(a)
            out=Image.alpha_composite(out,g)
        main=txt(hexrgb(color)+(255,),sw=d['sw'],sc=(hexrgb(d['sc'])+(255,)) if d.get('sc') else None)
        out=Image.alpha_composite(out,main)
        s.cache[key]=(out,PAD)
        return s.cache[key]

def anim_state(d,i,t0,t):
    """returns scale,rot,dy,alpha for word i given time since its start"""
    a=d['anim']; x=t-t0
    if x<0: return None
    if a=="word_pop":
        u=clamp(x/0.2); sc=0.5+0.6*(u/0.6) if u<0.6 else 1.1-0.1*((u-0.6)/0.4)
        return sc,0,0,clamp(x/0.04)
    if a=="bounce_in":
        u=clamp(x/0.25); return 1,0,90*(1-eo_back(u,2.2)),clamp(x/0.05)
    if a=="slide_up":
        u=clamp(x/0.3); return 1,0,40*(1-eo_cubic(u)),clamp(x/0.1)
    if a=="fade_stretch":
        u=clamp(x/0.2); return 0.95+0.05*u,0,0,u
    if a=="pop_wobble":
        u=clamp(x/0.3); sc=0.5+0.5*eo_back(u,1.9); rot=7*math.sin(2*math.pi*2*u)*(1-u)
        return sc,rot,0,clamp(x/0.05)
    if a=="minimal_fade":
        return 1,0,0,clamp(x/0.15)
    if a=="typewriter_words":
        return 1,0,0,1
    if a=="bounce_out":
        u=clamp(x/0.25); sc=0.5+0.5*eo_back(u,2.0)
        return sc,0,0,clamp(x/0.04)
    return 1,0,0,1

def bg_frame(label_txt,sub_txt):
    im=Image.new("RGB",(W,H),(30,30,34)); dr=ImageDraw.Draw(im)
    dr.ellipse([W*0.29,H*0.10,W*0.71,H*0.36],fill=(62,62,68))
    dr.ellipse([W*0.12,H*0.33,W*0.88,H*0.62],fill=(55,55,61))
    f1=ImageFont.truetype(F_LABEL,26); f2=ImageFont.truetype(F_LABEL,20)
    dr.text((W/2,50),label_txt,font=f1,fill=(235,235,235),anchor="mm")
    if sub_txt: dr.text((W/2,84),sub_txt,font=f2,fill=(255,190,90),anchor="mm")
    return im

def render_clip(d,pipe):
    st=Style(d); N=int(DUR*FPS)
    lab=f"{d['n']}  {d['label']}  -  {ANIM_NAME[d['anim']]}"
    sub=None if d['real'] else f"preview font: {d['sub']} (substitute, {d['label']} not installed here)"
    base=bg_frame(lab,sub)
    a=d['anim']
    # word start times
    if a=="typewriter_bounce":
        starts=[]; t=0.3; chars=[]
        for w in st.words:
            starts.append(t); t+=len(w)*0.05+0.08
    elif a=="typewriter_words":
        starts=[0.3+0.5*i for i in range(4)]
    else:
        starts=[0.3+0.38*i for i in range(4)]
    for k in range(N):
        t=k/FPS; fr=base.copy().convert("RGBA")
        visible_until=3.0
        for i in range(4):
            if t<starts[i]: continue
            if t>=visible_until and a!="bounce_out": continue
            if a=="bounce_out" and t>=2.7:
                x=(t-2.7)/0.3
                if x>=1: continue
                sc=1.0+0.2*math.sin(math.pi*min(x*1.0,1))*1.0 if x<0.5 else max(0.0,1.2*(1-(x-0.5)/0.5))
                rot=0;dy=0;al=1.0
            else:
                s=anim_state(d,i,starts[i],t)
                if s is None: continue
                sc,rot,dy,al=s
            color=d['fill']
            if d.get('key') and i==KEYIDX: color=d['key']
            if d.get('active'):
                if starts[i]<=t<starts[i]+0.38: color=d['active']
            nch=None
            if a=="typewriter_bounce":
                n=int((t-starts[i])/0.05)+1; n=min(n,len(st.words[i])); nch=n
                if n>=len(st.words[i]) and i==3:
                    x=(t-(starts[i]+len(st.words[i])*0.05))/0.25
                    if 0<=x<=1: sc=1.0+0.3*math.sin(math.pi*x)
            lay,P=st.layer(i,color,nch)
            lw,lh=lay.size
            # layer center aligns with word center
            cx=st.pos[i][0]+st.wl[i]/2; cy=st.pos[i][1]
            # layer's text left edge at P -> layer center offset
            lcx=P+st.wl[i]/2; lcy=lh/2
            l=lay
            if al<1.0:
                l=l.copy(); alpha=l.split()[3].point(lambda v:int(v*al)); l.putalpha(alpha)
            tilt=d.get('tilt',0)
            if abs(sc-1)>1e-3: l=l.resize((max(1,int(lw*sc)),max(1,int(lh*sc))),Image.BICUBIC)
            rt=rot+tilt
            # tilt about text-line centre: rotate each word around its own centre plus shift along arc
            if abs(rt)>1e-3: l=l.rotate(rt,resample=Image.BICUBIC,expand=True)
            off_x=0;off_y=0
            if tilt:
                dxl=(cx-W/2); off_y=-dxl*math.tan(math.radians(tilt))*-1
            px=int(cx-l.size[0]/2+(P+st.wl[i]/2-lw/2)*0+0); py=int(cy+dy-l.size[1]/2+off_y)
            # left-anchored layers: shift so text centre is at layer centre
            shift=(lw/2-lcx)*sc
            px=int(cx-l.size[0]/2-shift*math.cos(math.radians(rt)))
            fr.alpha_composite(l,(px,py)) if (0<=px and 0<=py and px+l.size[0]<=W and py+l.size[1]<=H) else fr.paste(l,(px,py),l)
        pipe.stdin.write(np.asarray(fr.convert("RGB")).tobytes())

out="/mnt/user-data/outputs/subtitle_animation_preview.mp4"
cmd=["ffmpeg","-y","-loglevel","error","-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}","-r",str(FPS),"-i","-","-c:v","libx264","-pix_fmt","yuv420p","-crf","20","-movflags","+faststart",out]
pipe=subprocess.Popen(cmd,stdin=subprocess.PIPE)
for d in STYLES: render_clip(d,pipe)
pipe.stdin.close(); pipe.wait()
print("done",pipe.returncode)
