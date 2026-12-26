"""Pictogramele aplicațiilor eSurvey, în același stil: negru lucios, ramă roșie luminoasă, metal periat, accente roșii.

Cele patru dosare de alături conțin fișierele gata de folosit; scriptul le redesenează (pip install playwright pillow):
python design/pictograme/genereaza.py <dosar de lucru>
"""
import math, sys
from pathlib import Path
from playwright.sync_api import sync_playwright
from PIL import Image
import os
OUT=Path(sys.argv[1])
OUT.mkdir(parents=True,exist_ok=True)
def gear(cx,cy,ro,ri,n=8,tw=.5):
    p=[]
    for i in range(n):
        a=2*math.pi*i/n; s=math.pi/n
        for ang,r in ((a-s*1.0,ri),(a-s*tw-.03,ri),(a-s*tw*.72,ro),(a+s*tw*.72,ro),(a+s*tw+.03,ri)):
            p.append((cx+r*math.cos(ang),cy+r*math.sin(ang)))
    return "M"+" L".join(f"{x:.1f} {y:.1f}" for x,y in p)+"Z"
DEFS='''<defs>
<linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1c1c1f"/><stop offset=".45" stop-color="#0d0d0f"/><stop offset="1" stop-color="#060606"/></linearGradient>
<linearGradient id="rim" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ff4a3a"/><stop offset=".25" stop-color="#d80f0f"/><stop offset=".75" stop-color="#c00a0a"/><stop offset="1" stop-color="#ff4a3a"/></linearGradient>
<radialGradient id="hot"><stop offset="0" stop-color="#fff" stop-opacity=".95"/><stop offset=".35" stop-color="#ffb3a6" stop-opacity=".7"/><stop offset="1" stop-color="#ff3020" stop-opacity="0"/></radialGradient>
<radialGradient id="in" cx=".5" cy=".5" r=".6"><stop offset="0" stop-color="#ff2010" stop-opacity=".0"/><stop offset="1" stop-color="#ff2010" stop-opacity=".07"/></radialGradient>
<linearGradient id="gl" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".12"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
<linearGradient id="ag" gradientUnits="userSpaceOnUse" x1="150" y1="110" x2="300" y2="410"><stop offset="0" stop-color="#fbfbfc"/><stop offset=".35" stop-color="#c9c9cd"/><stop offset=".6" stop-color="#eeeef0"/><stop offset="1" stop-color="#8f8f96"/></linearGradient>
<linearGradient id="ag2" gradientUnits="userSpaceOnUse" x1="150" y1="110" x2="300" y2="410"><stop offset="0" stop-color="#d2d2d6"/><stop offset="1" stop-color="#77777e"/></linearGradient>
<radialGradient id="red" cx=".38" cy=".3" r=".8"><stop offset="0" stop-color="#ff8a78"/><stop offset=".35" stop-color="#f02a1c"/><stop offset="1" stop-color="#8d0505"/></radialGradient>
<filter id="glow" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="9"/></filter>
<filter id="soft" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="7"/></filter>
<filter id="metal" filterUnits="userSpaceOnUse" x="0" y="0" width="512" height="512">
 <feTurbulence type="fractalNoise" baseFrequency="0.006 0.55" numOctaves="2" seed="4" result="n"/>
 <feColorMatrix in="n" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 -1.5 .82" result="nn"/>
 <feComposite in="nn" in2="SourceAlpha" operator="in" result="streak"/>
 <feGaussianBlur in="SourceAlpha" stdDeviation="2.2" result="b"/>
 <feSpecularLighting in="b" surfaceScale="5" specularConstant=".75" specularExponent="22" lighting-color="#fff" result="sp"><feDistantLight azimuth="235" elevation="48"/></feSpecularLighting>
 <feComposite in="sp" in2="SourceAlpha" operator="in" result="sp2"/>
 <feMorphology in="SourceAlpha" operator="dilate" radius="2.4" result="d"/><feOffset in="d" dy="2.5" result="d1"/><feFlood flood-color="#e01208"/><feComposite in2="d1" operator="in" result="edge"/>
 <feGaussianBlur in="d1" stdDeviation="8" result="sh"/><feFlood flood-color="#ff1a0a" flood-opacity=".38"/><feComposite in2="sh" operator="in" result="halo"/>
 <feMerge><feMergeNode in="halo"/><feMergeNode in="edge"/><feMergeNode in="SourceGraphic"/><feMergeNode in="streak"/><feMergeNode in="sp2"/></feMerge></filter>
<clipPath id="cl"><rect x="34" y="34" width="444" height="444" rx="100"/></clipPath></defs>'''
FRAME='''<rect x="30" y="30" width="452" height="452" rx="104" fill="none" stroke="#ff1408" stroke-width="16" opacity=".75" filter="url(#glow)"/>
<rect x="30" y="30" width="452" height="452" rx="104" fill="url(#bg)"/><rect x="30" y="30" width="452" height="452" rx="104" fill="url(#in)"/>
<g clip-path="url(#cl)"><path d="M34 34H478V190Q256 260 34 190Z" fill="url(#gl)"/></g>
<rect x="30" y="30" width="452" height="452" rx="104" fill="none" stroke="url(#rim)" stroke-width="15"/>
<rect x="39" y="39" width="434" height="434" rx="96" fill="none" stroke="#000" stroke-opacity=".55" stroke-width="3"/>
<ellipse cx="256" cy="30" rx="130" ry="9" fill="url(#hot)"/><ellipse cx="256" cy="482" rx="130" ry="9" fill="url(#hot)"/>'''
def led(x,y,r=11): return f'<circle cx="{x}" cy="{y}" r="{r*1.7}" fill="#ff2010" opacity=".55" filter="url(#soft)"/><circle cx="{x}" cy="{y}" r="{r}" fill="url(#red)"/>'
def unit(y): return f'<rect x="108" y="{y}" width="280" height="78" rx="18"/>'
def slots(y): return "".join(f'<rect x="{x}" y="{y+27}" width="14" height="24" rx="5" fill="#1a1a1c"/>' for x in (218,242,266,290,314))+led(148,y+39,12)+led(182,y+39,8)
S={}
G=(350,346)
S["server-manager"]=f'''<g filter="url(#metal)" fill="url(#ag)">{unit(112)}{unit(204)}{unit(296)}</g>{slots(112)}{slots(204)}{slots(296)}
<path d="{gear(*G,96,76)}" fill="#0b0b0c" stroke="#0b0b0c" stroke-width="22" stroke-linejoin="round"/>
<path d="{gear(*G,86,66)}" fill="url(#ag)" stroke="url(#ag)" stroke-width="6" stroke-linejoin="round" filter="url(#metal)"/>
<circle cx="{G[0]}" cy="{G[1]}" r="36" fill="#0d0d0e"/>{led(*G,25)}'''
def lobes(sx):
    """O emisferă: reuniunea unor lobi rotunzi; sx = -1 stânga, 1 dreapta."""
    c = ((40,138,44),(84,170,46),(112,222,44),(116,280,44),(88,332,46),(42,366,42))
    x = lambda d: 256 + sx*d
    return "".join(f'<circle cx="{x(a)}" cy="{b}" r="{r}"/>' for a,b,r in c) + f'<ellipse cx="{x(56)}" cy="252" rx="62" ry="112"/><rect x="{min(x(0),x(62))}" y="138" width="62" height="230"/>'
def node(x,y,r=12): return f'<circle cx="{x}" cy="{y}" r="{r+5}" fill="#101012"/>' + led(x,y,r)
FOLDS = "M242 176C214 168 196 184 200 206M138 214C160 200 184 210 186 232C188 252 212 254 242 244M120 282C144 272 164 284 162 304M242 306C214 298 192 306 194 330C195 344 184 352 170 350"
WIRES = "M270 168H300L322 188M270 238H352M302 238V274L322 294H340M270 340H302"
S["ai-hub"]=f'''<clipPath id="st"><rect x="0" y="0" width="247" height="512"/></clipPath><clipPath id="dr"><rect x="265" y="0" width="247" height="512"/></clipPath>
<g filter="url(#metal)" fill="url(#ag)"><g clip-path="url(#st)">{lobes(-1)}</g><g clip-path="url(#dr)">{lobes(1)}</g></g>
<path d="{FOLDS}" fill="none" stroke="#161618" stroke-width="12" stroke-linecap="round"/><path d="{WIRES}" fill="none" stroke="#161618" stroke-width="10" stroke-linejoin="round" stroke-linecap="round"/>
{node(328,194)}{node(362,238)}{node(350,294)}{node(310,340)}'''
S["ark-manager"]='''<g filter="url(#metal)" fill="url(#ag)"><ellipse cx="206" cy="152" rx="37" ry="55" transform="rotate(-9 206 152)"/><ellipse cx="306" cy="152" rx="37" ry="55" transform="rotate(9 306 152)"/>
<ellipse cx="129" cy="236" rx="33" ry="48" transform="rotate(-26 129 236)"/><ellipse cx="383" cy="236" rx="33" ry="48" transform="rotate(26 383 236)"/>
<path d="M256 236C312 236 324 288 354 318C384 350 366 402 318 402C292 402 280 390 256 390C232 390 220 402 194 402C146 402 128 350 158 318C188 288 200 236 256 236Z"/></g>'''
S["dosare"]='''<g filter="url(#metal)"><path d="M122 186Q122 170 138 170H190L212 192H372Q388 192 388 208V330H122Z" fill="url(#ag2)"/></g>
<g><rect x="166" y="136" width="196" height="150" rx="10" fill="#f6f6f7"/><rect x="190" y="162" width="146" height="10" rx="5" fill="#8d8d95"/><rect x="190" y="186" width="112" height="10" rx="5" fill="#a9a9b0"/><rect x="190" y="210" width="132" height="10" rx="5" fill="#a9a9b0"/></g>
<path d="M98 250Q96 234 112 234H400Q416 234 414 250L398 372Q396 388 380 388H132Q116 388 114 372Z" fill="url(#ag)" filter="url(#metal)"/>
<circle cx="372" cy="366" r="70" fill="#0b0b0c"/><circle cx="372" cy="366" r="66" fill="#ff2010" opacity=".5" filter="url(#soft)"/><circle cx="372" cy="366" r="57" fill="url(#red)"/><path d="M344 368L365 389L402 346" fill="none" stroke="#fff" stroke-width="15" stroke-linecap="round" stroke-linejoin="round"/>'''
S["comenzi"]=f'''<g filter="url(#metal)"><path d="M118 122H394Q414 122 414 142V370Q414 390 394 390H118Q98 390 98 370V142Q98 122 118 122ZM124 172V356Q124 364 132 364H380Q388 364 388 356V172Z" fill="url(#ag)" fill-rule="evenodd"/>
<path d="M160 216L218 266L160 316" fill="none" stroke="url(#ag)" stroke-width="26" stroke-linecap="round" stroke-linejoin="round"/></g>
{led(132,147,8)}{led(158,147,8)}<rect x="240" y="304" width="96" height="24" rx="8" fill="#ff2010" opacity=".5" filter="url(#soft)"/><rect x="240" y="304" width="96" height="24" rx="8" fill="url(#red)"/>'''
with sync_playwright() as p:
    b=p.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE") or None); pg=b.new_page(viewport={"width":512,"height":512},device_scale_factor=2)
    for n,g in S.items():
        svg=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512">{DEFS}{FRAME}{g}</svg>'; (OUT/f"{n}.svg").write_text(svg)
        pg.set_content(f'<body style="margin:0;background:transparent">{svg}</body>'); pg.screenshot(path=OUT/f"{n}-1024.png",omit_background=True)
    b.close()
o=Image.new("RGB",(4*270,430),(20,24,34)); 
from PIL import ImageDraw
ImageDraw.Draw(o).rectangle((0,270,1080,430),fill=(225,228,234))
for i,n in enumerate(("server-manager","dosare","ai-hub","ark-manager")):
    im=Image.open(OUT/f"{n}-1024.png")
    for s,x,y in ((256,7,7),(64,10,290),(48,90,298),(32,150,306),(16,195,314)): 
        t=im.resize((s,s),Image.LANCZOS); o.paste(t,(i*270+x,y),t)
o.save(OUT/"cmp.png")
