"""DigiRG Cloud's native layout geometry + ZONGI Master Pack 3-layout integration."""
import json
import math
from pathlib import Path

_PACK_ROOT = Path(__file__).resolve().parent / 'clipping_master_pack'
_LAYOUTS_JSON = _PACK_ROOT / 'config' / 'layouts.json'

def load_master_pack_layouts():
    """Loads the active 3-layout configuration from clipping_master_pack/config/layouts.json."""
    if not _LAYOUTS_JSON.exists():
        return {'canvas': {'w': 1080, 'h': 1920}, 'active_layouts_only': ['split_50', 'game_big', 'cam_bottom'], 'layouts': [], 'moment_pools': {}}
    return json.loads(_LAYOUTS_JSON.read_text(encoding='utf-8'))

MASTER_PACK_CONFIG = load_master_pack_layouts()
MASTER_PACK_LAYOUTS = {item['id']: item for item in MASTER_PACK_CONFIG.get('layouts', [])}
MASTER_ACTIVE_IDS = tuple(MASTER_PACK_CONFIG.get('active_layouts_only', ('split_50', 'game_big', 'cam_bottom')))

_MASTER_LABELS = {
    'split_50': ('Split 50/50', 'Top facecam & bottom gameplay (50/50)', '1_split_50.png'),
    'game_big': ('Game Big', 'Compact top facecam & large gameplay', '2_game_big.png'),
    'cam_bottom': ('Cam Bottom', 'Top gameplay & bottom facecam', '3_cam_bottom.png'),
}

CATALOG = [
    ('stack', 'Face + gameplay', 'Camera above the action'),
    ('bottom', 'Gameplay + face', 'Camera below the action'),
    ('blur', 'Blurred fill', 'Keep the complete source'),
    ('fill', 'Fill screen', 'Full-frame centre crop'),
    ('game', 'Gameplay only', 'Use your selected game area'),
    ('pip_tl', 'Camera top-left', 'Floating selected facecam'),
    ('pip_tr', 'Camera top-right', 'Floating selected facecam'),
    ('pip_bl', 'Camera bottom-left', 'Floating selected facecam'),
    ('pip_br', 'Camera bottom-right', 'Floating selected facecam'),
    ('circle', 'Circle camera', 'Round facecam above gameplay'),
    ('side', 'Side by side', 'Camera and gameplay columns'),
]

VALID_LAYOUT_IDS = {x[0] for x in CATALOG} | set(MASTER_PACK_LAYOUTS.keys())

ASPECTS={'vertical':(1080,1920),'square':(1080,1080),'portrait':(1080,1350),'landscape':(1920,1080),'threefour':(1080,1440)}

def master_pack_layouts(width=1080, height=1920):
    """Returns metadata + scaled geometry for the 3 active Master Pack layouts."""
    out = []
    for lid in MASTER_ACTIVE_IDS:
        if lid not in MASTER_PACK_LAYOUTS:
            continue
        title, desc, preview_file = _MASTER_LABELS.get(lid, (lid, lid, f'{lid}.png'))
        out.append({
            'id': lid,
            'name': title,
            'description': desc,
            'preview': f'/master-pack/previews/{preview_file}',
            **geometry(lid, width=width, height=height),
            **text_positions(lid, width=width, height=height),
        })
    return out

def output_settings(body):
    aspect=str(body.get('aspect','vertical'))
    if aspect not in ASPECTS:raise ValueError('Choose a supported aspect ratio.')
    resolution=int(body.get('resolution',1080));fps=int(body.get('fps') or 0)
    if resolution not in (720,1080,2160) or fps not in (0,24,30,60):raise ValueError('Choose 720, 1080 or 2160 and a supported frame rate.')
    width,height=ASPECTS[aspect];scale=resolution/1080
    return int(width*scale)//2*2,int(height*scale)//2*2,fps

def text_positions(name, top=.32, caption_y=1450, width=1080, height=1920):
    spec=geometry(name,top,width,height)
    cam=next((layer for layer in spec['layers'] if layer['source']=='cam'),None)
    hook_y=260*height/1920;position=caption_y*height/1920
    if cam and cam['y']<100*height/1920:hook_y=cam['y']+cam['h']+30*height/1920
    if name=='side':hook_y=260*height/1920
    if caption_y==1450 and cam and cam['y']>900*height/1920:position=min(position,cam['y']-120*height/1920)
    return {'hook_y':round(hook_y),'caption_y':round(position)}

def _scale_rect(rect, base_w, base_h, width, height):
    rx, ry, rw, rh = rect
    x = int(round(rx * width / base_w)) // 2 * 2
    y = int(round(ry * height / base_h)) // 2 * 2
    w = max(2, int(round(rw * width / base_w)) // 2 * 2)
    h = max(2, int(round(rh * height / base_h)) // 2 * 2)
    w = min(w, width - x)
    h = min(h, height - y)
    return x, y, w, h

def geometry(name, top=.32, width=1080, height=1920):
    if name not in VALID_LAYOUT_IDS:raise ValueError('Choose a valid layout.')
    top=float(top)
    if not math.isfinite(top) or not .2<=top<=.5:raise ValueError('Face size must be between 20% and 50%.')
    if name in MASTER_PACK_LAYOUTS:
        cfg_l = MASTER_PACK_LAYOUTS[name]
        base_w = MASTER_PACK_CONFIG.get('canvas', {}).get('w', 1080)
        base_h = MASTER_PACK_CONFIG.get('canvas', {}).get('h', 1920)
        gx, gy, gw, gh = _scale_rect(cfg_l['game'], base_w, base_h, width, height)
        cx, cy, cw, ch = _scale_rect(cfg_l['cam'], base_w, base_h, width, height)
        layers = [
            {'source': 'game', 'x': gx, 'y': gy, 'w': gw, 'h': gh},
            {'source': 'cam', 'x': cx, 'y': cy, 'w': cw, 'h': ch},
        ]
        return {'mode': 'layers', 'layers': layers, 'width': width, 'height': height}
    h=int(top*height)//2*2
    full={'source':'full','x':0,'y':0,'w':width,'h':height};game={**full,'source':'game'}
    if name=='blur':return {'mode':'blur','layers':[],'width':width,'height':height}
    if name in ('fill','game'):layers=[full if name=='fill' else game]
    elif name in ('stack','bottom'):
        cam={'source':'cam','x':0,'y':0 if name=='stack' else height-h,'w':width,'h':h}
        layers=[{**game,'y':h if name=='stack' else 0,'h':height-h},cam]
    elif name=='side':
        w=int(top*width)//2*2;layers=[{**game,'x':w,'w':width-w},{'source':'cam','x':0,'y':0,'w':w,'h':height}]
    else:
        w=min(int(top*width)//2*2,int(height*.45)//2*2)
        size=w if name=='circle' else int(w*.9)//2*2
        margin=int(width*36/1080)//2*2
        layers=[game,{'source':'cam','x':width-w-margin if name in ('pip_tr','pip_br') else margin,
            'y':height-size-round(180*height/1920) if name in ('pip_bl','pip_br') else round(72*height/1920),
            'w':w,'h':size,'circle':name=='circle'}]
    return {'mode':'layers','layers':layers,'width':width,'height':height}

def render_graph(name, rects, top=.32, width=1080, height=1920):
    spec = geometry(name, top, width, height)
    if spec['mode'] == 'blur':
        bw,bh=max(2,width//8*2),max(2,height//8*2)
        return f'[0:v]split=2[b][f];[b]scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},boxblur=8:2,scale={width}:{height}[bg];[f]scale={width}:{height}:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1[base]'
    layers = spec['layers']; parts=[]
    if len(layers)>1: parts.append('[0:v]split='+str(len(layers))+''.join(f'[s{i}]' for i in range(len(layers))))
    for i, layer in enumerate(layers):
        source = f'[s{i}]' if len(layers)>1 else '[0:v]'
        crop = ''
        if layer['source'] != 'full':
            x,y,w,h = rects[0 if layer['source']=='cam' else 1]
            crop = f'crop={w}:{h}:{x}:{y},'
        w,h = layer['w'],layer['h']
        mask = ''
        if layer.get('circle'):
            mask = ",format=rgba,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='if(lte(pow(X-W/2,2)+pow(Y-H/2,2),pow(min(W,H)/2,2)),255,0)'"
        parts.append(source+crop+f'scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1'+mask+f'[p{i}]')
    first = layers[0]
    parts.append(f"[p0]pad={width}:{height}:{first['x']}:{first['y']}:black[b0]")
    for i, layer in enumerate(layers[1:],1):
        parts.append(f"[b{i-1}][p{i}]overlay={layer['x']}:{layer['y']}:shortest=1[b{i}]")
    parts.append(f'[b{len(layers)-1}]null[base]')
    return ';'.join(parts)


def resolve_layout_for_clip(requested_layout: str | None = None, has_facecam: bool = True) -> str:
    """Return 'full_screen' automatically whenever a clip has no streamer facecam."""
    if not has_facecam:
        return "full_screen"
    valid = {"split_50", "splite50", "game_big", "Game big", "cam_bottom", "Cam bottom", "full_screen", "Full Screen"}
    if requested_layout and requested_layout in valid:
        return requested_layout
    return "split_50"
