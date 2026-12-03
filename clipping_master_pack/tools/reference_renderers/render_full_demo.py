import sys, json, math, subprocess, random, os
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

PACK="/home/claude/clipping_master_pack"
sys.path.insert(0,PACK+"/tools")
import pick_combo

W,H=720,1280; FPS=30; CLIP=7.0; S=W/1080; SR=44100
LAY={l["id"]:l for l in json.load(open(PACK+"/config/layouts.json"))["layouts"]}
STY={s["id"]:s for s in json.load(open(PACK+"/config/subtitle_styles.json"))["styles"]}
SFXDIR=PACK+"/assets/sfx/"
LABEL="/usr/share/fonts/opentype/inter/Inter-Regular.otf"
LABELB="/usr/share/fonts/opentype/inter/Inter-Bold.otf" if os.path.exists("/usr/share/fonts/opentype/inter/Inter-Bold.otf") else LABEL
def hexrgb(h): h=h.lstrip('#'); return tuple(int(h[i:i+2],16) for i in (0,2,4))
def clamp(x): return min(max(x,0.0),1.0)
def eo_back(x,c1=1.70158):
    c3=c1+1; x=clamp(x); return 1+c3*(x-1)**3+c1*(x-1)**2

# ---------------- recipes from the pack's random picker ----------------
MOMENTS=["gameplay_action","face_reaction","punchline"]
for seed in range(500):
    REC,ok=pick_combo.make_batch(3,moments=MOMENTS,seed=seed)
    ls=[r['layout'] for r in REC]; ss=[r['style'] for r in REC]
    if ok and len(set(ls))==3 and len(set(ss))==3 and ({'cam_circle','player_big','cam_corner'} & set(ls)): break
print("seed",seed,[(r['layout'],r['style']) for r in REC])

# ---------------- clip scripts ----------------
P0=4.5   # punchline time
CLIPS=[
 dict(ph=[(0.35,2.0,[["ONE","BULLET"],["LEFT"]],1),(2.2,3.9,[["HE'S","RIGHT"],["BEHIND","ME"]],2),(P0,6.4,[["NO","WAY!"]],1)],meme="shock",react="record_scratch",bw=False),
 dict(ph=[(0.35,2.0,[["CHAT","IS"],["THIS","REAL"]],3),(2.2,3.9,[["HE","REALLY"],["DID","IT"]],1),(P0,6.4,[["BRUH"]],0)],meme="bruh",react="crickets",bw=False),
 dict(ph=[(0.35,2.0,[["WATCH","THIS"],["ONE"]],2),(2.2,3.9,[["TRIPLE","KILL"],["INCOMING"]],1),(P0,6.4,[["OH","NO"],["NO","NO"]],1)],meme="skull",react="sad_trombone",bw=True)]

# ---------------- art: face, game, memes (all original drawings) ----------------
def face(w,h,t,shock,bg=None):
    im=Image.new("RGBA",(w,h),bg if bg else (0,0,0,0)); d=ImageDraw.Draw(im)
    m=min(w,h); cx=w/2; cy=h*0.45; r=m*0.27; lw=max(2,int(r*0.05))
    d.ellipse([cx-r*1.7,cy+r*0.9,cx+r*1.7,cy+r*3.2],fill=(70,110,200))
    d.rectangle([cx-r*0.3,cy+r*0.7,cx+r*0.3,cy+r*1.1],fill=(224,180,140))
    d.ellipse([cx-r,cy-r*1.1,cx+r,cy+r*1.1],fill=(240,200,160))
    d.pieslice([cx-r*1.05,cy-r*1.25,cx+r*1.05,cy+r*0.5],180,360,fill=(40,30,30))
    d.arc([cx-r*1.15,cy-r*1.35,cx+r*1.15,cy+r*0.9],190,350,fill=(30,30,30),width=int(r*0.12))
    for sx in (-1,1): d.ellipse([cx+sx*r*1.05-r*0.18,cy-r*0.15,cx+sx*r*1.05+r*0.18,cy+r*0.35],fill=(30,30,36))
    ex=r*0.42; ey=cy-r*0.1; blink=(t%2.6)<0.12; er=r*(0.30 if shock else 0.22)
    for sx in (-1,1):
        x=cx+sx*ex
        if blink and not shock: d.line([x-er,ey,x+er,ey],fill=(20,20,20),width=lw)
        else:
            d.ellipse([x-er,ey-er,x+er,ey+er],fill=(255,255,255),outline=(20,20,20),width=lw)
            pr=er*(0.32 if shock else 0.5); px=x+(0 if shock else math.sin(t*1.3)*er*0.25)
            d.ellipse([px-pr,ey-pr,px+pr,ey+pr],fill=(20,20,20))
        by=ey-er*(2.0 if shock else 1.5); tilt=0 if shock else r*0.05*sx
        d.line([x-er,by+tilt,x+er,by-tilt],fill=(40,30,30),width=max(2,int(r*0.07)))
    my=cy+r*0.55
    if shock:
        mw=r*0.30; mh=r*0.45
        d.ellipse([cx-mw,my-mh*0.3,cx+mw,my+mh],fill=(120,30,40),outline=(60,10,20),width=lw)
        d.ellipse([cx-mw*0.6,my+mh*0.35,cx+mw*0.6,my+mh*0.95],fill=(220,90,100))
        sx=cx+r*1.05; sy=cy-r*0.6
        d.polygon([(sx,sy-r*0.3),(sx-r*0.14,sy),(sx+r*0.14,sy)],fill=(120,200,255)); d.ellipse([sx-r*0.14,sy-r*0.12,sx+r*0.14,sy+r*0.16],fill=(120,200,255))
    else:
        o=0.14+0.14*abs(math.sin(t*9)); mw=r*0.34
        d.ellipse([cx-mw,my-r*o,cx+mw,my+r*o],fill=(120,30,40),outline=(60,10,20),width=lw)
    return im

def game(w,h,t,boom):
    im=Image.new("RGB",(w,h),(18,58,44)); d=ImageDraw.Draw(im); m=min(w,h)
    g=max(40,int(m/8)); off=int((t*60)%g)
    for x in range(-g+off,w,g): d.line([x,0,x,h],fill=(26,78,60))
    for y in range(-g+off,h,g): d.line([0,y,w,y],fill=(26,78,60))
    sz=max(14,int(m*0.07))
    for i in range(5):
        ex=w*0.1+((i*w*0.19+t*(40+i*17))%(w*0.75)); ey=h*(0.18+0.14*i)+math.sin(t*2+i)*h*0.03
        d.rectangle([ex,ey,ex+sz,ey+sz*1.3],fill=(200,60,70)); d.rectangle([ex+sz*0.2,ey-sz*0.35,ex+sz*0.8,ey],fill=(230,190,160))
    px,py=w*0.5,h*0.80; ps=max(18,int(m*0.09)); d.rectangle([px-ps/2,py-ps,px+ps/2,py+ps*0.4],fill=(70,130,230))
    cxh=w*0.5+math.sin(t*2.2)*w*0.18; cyh=h*0.45+math.cos(t*1.7)*h*0.1; cr=max(10,int(m*0.045))
    d.ellipse([cxh-cr,cyh-cr,cxh+cr,cyh+cr],outline=(245,245,245),width=2)
    d.line([cxh-cr*1.6,cyh,cxh+cr*1.6,cyh],fill=(245,245,245),width=2); d.line([cxh,cyh-cr*1.6,cxh,cyh+cr*1.6],fill=(245,245,245),width=2)
    d.rectangle([w*0.04,h*0.03,w*0.34,h*0.03+max(8,h*0.018)],fill=(40,40,40)); d.rectangle([w*0.04,h*0.03,w*0.04+w*0.3*(0.2 if boom>0 else 0.7),h*0.03+max(8,h*0.018)],fill=(230,60,60))
    if 0<boom<1:
        rr=boom*m*0.55
        d.ellipse([cxh-rr,cyh-rr,cxh+rr,cyh+rr],fill=(255,170,40)); d.ellipse([cxh-rr*0.6,cyh-rr*0.6,cxh+rr*0.6,cyh+rr*0.6],fill=(255,240,160))
        f=max(0,0.55-boom*2.2)
        if f>0: im=Image.blend(im,Image.new("RGB",(w,h),(255,255,255)),f)
    return im

def meme(kind,size=420):
    im=Image.new("RGBA",(size,size),(0,0,0,0)); d=ImageDraw.Draw(im); c=size/2; r=size*0.30; lw=max(3,int(size*0.012))
    fy=size*0.40
    if kind=="skull":
        d.ellipse([c-r,fy-r,c+r,fy+r*0.9],fill=(245,245,240),outline=(30,30,30),width=lw)
        d.rectangle([c-r*0.55,fy+r*0.55,c+r*0.55,fy+r*1.25],fill=(245,245,240),outline=(30,30,30),width=lw)
        for i in range(1,4): d.line([c-r*0.55+i*r*0.275,fy+r*0.8,c-r*0.55+i*r*0.275,fy+r*1.25],fill=(30,30,30),width=lw)
        for sx in (-1,1): d.ellipse([c+sx*r*0.4-r*0.22,fy-r*0.2,c+sx*r*0.4+r*0.22,fy+r*0.3],fill=(25,25,25))
        d.polygon([(c,fy+r*0.3),(c-r*0.1,fy+r*0.5),(c+r*0.1,fy+r*0.5)],fill=(25,25,25)); text="RIP"
    else:
        d.ellipse([c-r,fy-r,c+r,fy+r],fill=(255,205,60),outline=(40,30,10),width=lw)
        if kind=="shock":
            for sx in (-1,1): d.ellipse([c+sx*r*0.38-r*0.2,fy-r*0.35-r*0.2,c+sx*r*0.38+r*0.2,fy-r*0.35+r*0.2],fill=(255,255,255),outline=(40,30,10),width=lw); d.ellipse([c+sx*r*0.38-r*0.07,fy-r*0.35-r*0.07,c+sx*r*0.38+r*0.07,fy-r*0.35+r*0.07],fill=(30,20,10))
            d.ellipse([c-r*0.2,fy+r*0.15,c+r*0.2,fy+r*0.7],fill=(110,30,30),outline=(40,30,10),width=lw); text="OH NO!"
        else: # bruh: flat mouth, half-lidded eyes
            for sx in (-1,1):
                d.ellipse([c+sx*r*0.38-r*0.2,fy-r*0.3-r*0.2,c+sx*r*0.38+r*0.2,fy-r*0.3+r*0.2],fill=(255,255,255),outline=(40,30,10),width=lw)
                d.ellipse([c+sx*r*0.38-r*0.07,fy-r*0.25-r*0.07,c+sx*r*0.38+r*0.07,fy-r*0.25+r*0.07],fill=(30,20,10))
                d.rectangle([c+sx*r*0.38-r*0.22,fy-r*0.55,c+sx*r*0.38+r*0.22,fy-r*0.3],fill=(255,205,60))
                d.line([c+sx*r*0.38-r*0.22,fy-r*0.3,c+sx*r*0.38+r*0.22,fy-r*0.3],fill=(40,30,10),width=lw)
            d.line([c-r*0.4,fy+r*0.45,c+r*0.4,fy+r*0.45],fill=(40,30,10),width=lw*2); text="BRUH"
    f=ImageFont.truetype(PACK+"/assets/fonts/Anton-Regular.ttf",int(size*0.2))
    d.text((c,size*0.88),text,font=f,fill=(255,255,255),anchor="mm",stroke_width=int(size*0.025),stroke_fill=(0,0,0))
    a=im.split()[3]; ring=a.filter(ImageFilter.MaxFilter(15)); white=Image.new("RGBA",im.size,(255,255,255,255)); white.putalpha(ring)
    return Image.alpha_composite(white,im)
MEME={k:meme(k) for k in ("shock","bruh","skull")}

# ---------------- layout compositor ----------------
def R(r): return [int(v*S) for v in r]
def rmask(size,rad,circle=False):
    m=Image.new("L",size,0); dd=ImageDraw.Draw(m)
    if circle: dd.ellipse([0,0,size[0]-1,size[1]-1],fill=255)
    else: dd.rounded_rectangle([0,0,size[0]-1,size[1]-1],radius=rad,fill=255)
    return m
def compose(l,t,tb):
    base=Image.new("RGB",(W,H),(20,20,24)); shock=0<=tb<1.4; boom=(tb/0.9) if 0<=tb<0.9 else 0
    def put(img,rect,shape=None,radius=0):
        x,y,w,h=rect
        if shape=="circle": base.paste(img.convert("RGB"),(x,y),rmask((w,h),0,True))
        elif radius: base.paste(img.convert("RGB"),(x,y),rmask((w,h),radius))
        elif img.mode=="RGBA" and l.get("cutout"): base.paste(img.convert("RGB"),(x,y),img.split()[3])
        else: base.paste(img.convert("RGB"),(x,y))
    CAMBG=(58,46,92,255)
    if l.get("bg")=="game_blurred":
        b=game(W,H,t,boom).filter(ImageFilter.GaussianBlur(16)); base.paste(ImageEnhance.Brightness(b).enhance(0.5),(0,0))
    rad=int(l.get("radius",0)*S)
    if l["id"]=="cam_full":
        x,y,w,h=R(l["cam"]); put(face(w,h,t,shock,CAMBG),(x,y,w,h))
        x,y,w,h=R(l["game"]); put(game(w,h,t,boom),(x,y,w,h),radius=rad)
    else:
        if "game" in l:
            x,y,w,h=R(l["game"]); put(game(w,h,t,boom),(x,y,w,h),radius=0)
        if "cam" in l:
            x,y,w,h=R(l["cam"]); cut=l.get("cutout")
            put(face(w,h,t,shock,None if cut else CAMBG),(x,y,w,h),shape=l.get("shape"),radius=rad)
        if "sub_zone" in l:
            x,y,w,h=R(l["sub_zone"]); ImageDraw.Draw(base).rectangle([x,y,x+w,y+h],fill=(14,14,18))
    return base
def zoom(img,z):
    if z<=1.001: return img
    w,h=img.size; cw,ch=int(w/z),int(h/z); x=(w-cw)//2; y=(h-ch)//2
    return img.crop((x,y,x+cw,y+ch)).resize((w,h),Image.BICUBIC)
def zoom_factor(tb):
    if tb<0: return 1.0
    if tb<0.12: return 1+0.12*(1-(1-tb/0.12)**2)
    if tb<0.52: return 1.12
    if tb<0.82: return 1.12-0.12*((tb-0.52)/0.3)
    return 1.0

# ---------------- captions (style from config/subtitle_styles.json) ----------------
PAD=40
class Cap:
    def __init__(s,sid,lines):
        d=STY[sid]; s.d=d; s.lines=lines
        path=PACK+"/"+d["font_file"]; size=int(d["size_max"]*S)
        while True:
            f=ImageFont.truetype(path,size)
            if sid.startswith("montserrat"): f.set_variation_by_axes([900])
            sp=f.getlength(" "); s.widths=[[f.getlength(w) for w in ln] for ln in lines]
            lw=[sum(r)+sp*(len(r)-1) for r in s.widths]
            if max(lw)<=W*0.88 or size<30: break
            size-=2
        s.font=f; s.lh=int(size*1.2); s.cache={}; s.pos=[]
        cy=int(H*0.62); n=len(lines)
        for li,r in enumerate(s.widths):
            x=(W-(sum(r)+sp*(len(r)-1)))/2; y=cy+(li-(n-1)/2)*s.lh; row=[]
            for w in r: row.append((x,y)); x+=w+sp
            s.pos.append(row)
    def layer(s,text,w,color):
        k=(text,color)
        if k in s.cache: return s.cache[k]
        d=s.d; sw=int(d["stroke"][1]*S); sh=d.get("shadow")
        LW=int(w+2*PAD+(sh[0]*S*2 if sh else 0)+20); LH=int(s.lh+2*PAD); mid=(PAD,LH//2)
        def txt(fill,sw_=0,sc=None,off=(0,0)):
            im=Image.new("RGBA",(LW,LH),(0,0,0,0)); ImageDraw.Draw(im).text((mid[0]+off[0],mid[1]+off[1]),text,font=s.font,fill=fill,anchor="lm",stroke_width=sw_,stroke_fill=sc or fill); return im
        out=Image.new("RGBA",(LW,LH),(0,0,0,0))
        if sh: out=Image.alpha_composite(out,txt((0,0,0,255),sw,(0,0,0,255),(int(sh[0]*S),int(sh[1]*S))))
        if d.get("glow"):
            gc=hexrgb(d["glow"][0])+(255,); g=txt(gc,sw+8,gc).filter(ImageFilter.GaussianBlur(d["glow"][1]*S*0.8)); g.putalpha(g.split()[3].point(lambda v:int(v*0.9))); out=Image.alpha_composite(out,g)
        out=Image.alpha_composite(out,txt(hexrgb(color)+(255,),sw,(0,0,0,255)))
        s.cache[k]=(out,PAD); return s.cache[k]

def anim_state(a,x):
    if x<0: return None
    if a=="word_pop":
        u=clamp(x/0.2); sc=0.5+0.6*(u/0.6) if u<0.6 else 1.1-0.1*((u-0.6)/0.4); return sc,0,0,clamp(x/0.04)
    if a=="bounce_in":
        u=clamp(x/0.25); return 1,0,90*S*1.5*(1-eo_back(u,2.2)),clamp(x/0.05)
    if a=="pop_wobble":
        u=clamp(x/0.3); return 0.5+0.5*eo_back(u,1.9),7*math.sin(2*math.pi*2*u)*(1-u),0,clamp(x/0.05)
    u=clamp(x/0.2); return 0.95+0.05*u,0,0,u

def draw_caps(fr,caps,phs,anim,t):
    d=caps[0].d
    for cap,(t0,t1,lines,key) in zip(caps,phs):
        if not (t0<=t<t1): continue
        gi=0
        for li,ln in enumerate(lines):
            for ci,w in enumerate(ln):
                st=t0+0.28*gi; s=anim_state(anim,t-st); idx=gi; gi+=1
                if s is None: continue
                sc,rot,dy,al=s; dd=cap.d; color=dd.get("fill","#FFFFFF")
                if dd.get("key_color") and idx==key: color=dd["key_color"]
                if dd.get("active_color") and st<=t<st+0.28: color=dd["active_color"]
                lay,P=cap.layer(w,cap.widths[li][ci],color); lw,lh=lay.size; l=lay
                if al<1: l=l.copy(); l.putalpha(l.split()[3].point(lambda v:int(v*al)))
                if abs(sc-1)>1e-3: l=l.resize((max(1,int(lw*sc)),max(1,int(lh*sc))),Image.BICUBIC)
                if abs(rot)>1e-3: l=l.rotate(rot,resample=Image.BICUBIC,expand=True)
                x,y=cap.pos[li][ci]; cx=x+cap.widths[li][ci]/2; shift=(lw/2-(P+cap.widths[li][ci]/2))*sc
                fr.paste(l,(int(cx-l.size[0]/2-shift),int(y+dy-l.size[1]/2)),l)

def draw_meme(fr,kind,t):
    t0=P0+0.1; x=t-t0
    if x<0 or x>1.5: return
    if x<0.2: sc=0.2+1.0*eo_back(x/0.2,2.0); rot=8*math.sin(x/0.2*math.pi*2)*(1-x/0.2)
    elif x>1.3: sc=max(0.01,1-(x-1.3)/0.2); rot=0
    else: sc=1.0; rot=2*math.sin(x*6)
    im=MEME[kind]; s0=0.62; im=im.resize((int(im.size[0]*s0*sc),int(im.size[1]*s0*sc)),Image.BICUBIC)
    if abs(rot)>0.05: im=im.rotate(rot,resample=Image.BICUBIC,expand=True)
    fr.paste(im,(int(W*0.5-im.size[0]/2),int(H*0.27-im.size[1]/2)),im)

# ---------------- audio ----------------
def loadw(n):
    sr,a=wavfile.read(SFXDIR+n+".wav"); return a.astype(np.float32)/32767
HP_EXEMPT=("hit","boom","bass_drop","heartbeat","ambient_hum","sad_trombone")
def hp(x,f=150): return sosfilt(butter(2,f,btype='high',fs=SR,output='sos'),x)
NR=np.random.default_rng(5)
def beat(dur,rng):
    n=int(SR*dur); out=np.zeros(n); b=60/140
    def add(sig,t0):
        i=int(t0*SR); 
        if i<n: out[i:i+len(sig)]+=sig[:n-i]
    for i in range(int(dur/b)+1):
        t0=i*b
        if i%4 in (0,2):
            tt=np.arange(int(SR*0.25))/SR; add(np.sin(2*np.pi*np.cumsum(np.linspace(130,45,len(tt)))/SR)*np.exp(-tt*14),t0)
        if i%4 in (1,3):
            tt=np.arange(int(SR*0.12))/SR; add(hp(NR.standard_normal(len(tt)),1200)*np.exp(-tt*28)*0.5,t0)
        for h in (0,0.5):
            tt=np.arange(int(SR*0.04))/SR; add(hp(NR.standard_normal(len(tt)),6000)*np.exp(-tt*80)*0.25,t0+h*b)
        if i%4==0:
            tt=np.arange(int(SR*0.4))/SR; add(np.sin(2*np.pi*55*tt)*np.exp(-tt*5)*0.7,t0)
    return out/ (np.max(np.abs(out))+1e-9)
def clip_audio(ci,rec,rng):
    n=int(SR*CLIP); mix=np.zeros(n); BASE=0.9
    def place(name,t0,db,pitch=True):
        x=loadw(name); 
        if pitch:
            f=rng.uniform(0.95,1.05); idx=np.arange(0,len(x)-1,f); x=np.interp(idx,np.arange(len(x)),x)
        if not name.startswith(HP_EXEMPT): x=hp(x)
        x=x/(np.max(np.abs(x))+1e-9)*BASE*10**(db/20); i=max(0,int(t0*SR)); mix[i:i+len(x)]+=x[:n-i]
    lead=2/FPS; ev=[]
    place("whoosh_1",0.0,-10); place("hit_1",0.05,-10); ev+= [(0.0,"WHOOSH + HIT (hook)")]
    for k,(t0,t1,lines,key) in enumerate(CLIPS[ci]["ph"][:2]):
        place("pop_%d"%(k+1),t0+0.28*key-lead,-18); ev.append((t0+0.28*key-lead,"POP on key word"))
    place("riser",P0-1.5,-16,pitch=False); ev.append((P0-1.5,"RISER"))
    place("hit_2",P0-lead,-8); place("bass_drop",P0-lead,-8); place("air",P0-lead,-14); ev.append((P0-lead,"HIT + BASS DROP + AIR"))
    place("swipe",P0+0.1,-14); ev.append((P0+0.1,"SWIPE (meme in)"))
    rn=CLIPS[ci]["react"]; place(rn,P0+0.35 if rn!="sad_trombone" else P0+0.2,-15); ev.append((P0+0.35,rn.upper().replace("_"," ")))
    if rec["music"]:
        m=beat(CLIP,rng)*BASE*10**(-20/20); tt=np.arange(n)/SR
        env=np.clip((tt-0.8)/0.2,0,1)*np.clip((6.5-tt)/0.1,0,1)
        env*=1-np.clip((tt-(P0-0.45))/0.03,0,1)*np.clip(((P0+0.0)-tt)/0.03+1,0,1)   # mute 0.45 s before punchline
        env*=1-0.6*((tt>=0.0)&(tt<0.3)); mix+=m*env
    tail=np.clip((6.5-np.arange(n)/SR)/0.05,0,1); mix*=tail
    return mix,ev

def font(sz,b=False): return ImageFont.truetype(LABELB if b else LABEL,sz)

# ---------------- render ----------------
os.makedirs("/home/claude/render/out",exist_ok=True)
SIL="/home/claude/render/out/demo_silent.mp4"
cmd=["ffmpeg","-y","-loglevel","error","-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}","-r",str(FPS),"-i","-","-c:v","libx264","-pix_fmt","yuv420p","-crf","19",SIL]
pipe=subprocess.Popen(cmd,stdin=subprocess.PIPE)
rng=random.Random(3); audio=[]
for ci,rec in enumerate(REC):
    l=LAY[rec["layout"]]; sid=rec["style"]; anim=rec["animation"]
    caps=[Cap(sid,ph[2]) for ph in CLIPS[ci]["ph"]]; phs=CLIPS[ci]["ph"]
    a,ev=clip_audio(ci,rec,rng); audio.append(a)
    lab1=f"CLIP {ci+1}/3   layout: {rec['layout']}   style: {sid}"
    lab2=f"animation: {anim}   moment: {rec['moment']}   music: {'on' if rec['music'] else 'off'}   zoom punch + meme + {'B&W fail' if CLIPS[ci]['bw'] else 'normal'}"
    for k in range(int(CLIP*FPS)):
        t=k/FPS; tb=t-P0
        fr=compose(l,t,tb); fr=zoom(fr,zoom_factor(tb))
        if CLIPS[ci]["bw"] and 0.1<=tb<1.5: fr=ImageEnhance.Color(fr).enhance(0.0); fr=ImageEnhance.Brightness(fr).enhance(0.85)
        fr=fr.convert("RGBA"); draw_meme(fr,CLIPS[ci]["meme"],t); draw_caps(fr,caps,phs,anim,t)
        dr=ImageDraw.Draw(fr,"RGBA"); dr.rectangle([0,0,W,62],fill=(0,0,0,150)); dr.text((W/2,20),lab1,font=font(19,True),fill=(255,255,255),anchor="mm"); dr.text((W/2,45),lab2,font=font(14),fill=(255,205,120),anchor="mm")
        cur=[n for (te,n) in ev if te<=t<te+0.75]
        if cur:
            dr.rectangle([0,H-58,W,H],fill=(0,0,0,150)); dr.text((W/2,H-29),"SFX: "+"  /  ".join(cur),font=font(20,True),fill=(130,255,190),anchor="mm")
        pipe.stdin.write(np.asarray(fr.convert("RGB")).tobytes())
pipe.stdin.close(); pipe.wait()
full=np.concatenate(audio); full=full/ max(1e-9,np.max(np.abs(full)))*0.95
wavfile.write("/home/claude/render/out/demo_audio.wav",SR,(full*32767).astype(np.int16))
OUT="/mnt/user-data/outputs/clipping_demo_with_sound.mp4"
subprocess.run(["ffmpeg","-y","-loglevel","error","-i",SIL,"-i","/home/claude/render/out/demo_audio.wav","-c:v","copy","-c:a","aac","-b:a","160k","-af","loudnorm=I=-14:TP=-1.5:LRA=11","-shortest","-movflags","+faststart",OUT],check=True)
print("done",OUT)
