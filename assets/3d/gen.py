"""三角形リスト -> foreignObject + CSS 3D transform の回転SVG（img 埋め込み対応版）

Chrome は SVG を <img> で描くとき preserve-3d と backface-visibility を無視し、
歪めた要素の clip-path も崩れるため、三角形は linear-gradient で塗り分ける。また
各面が perspective * tilt * spin * matrix3d を自前で持ち、裏向きの間は opacity:0 にする。
"""
import math, sys

D = 800      # perspective(px)
TILT = -20   # rotateX(deg)
DUR = 8      # 1周の秒数
SAMPLES = 720
EDGE_EPS = 0.05

def sub(a, b): return [a[i] - b[i] for i in range(3)]
def add(a, b): return [a[i] + b[i] for i in range(3)]
def mul(a, k): return [x * k for x in a]
def cross(a, b): return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]
def dot(a, b): return sum(a[i]*b[i] for i in range(3))
def norm(a):
    l = math.sqrt(dot(a, a)); return [x / l for x in a]

# CSS の rotateX / rotateY と同じ向き
def rot_y(p, deg):
    t = math.radians(deg); c, s = math.cos(t), math.sin(t)
    return [p[0]*c + p[2]*s, p[1], -p[0]*s + p[2]*c]
def rot_x(p, deg):
    t = math.radians(deg); c, s = math.cos(t), math.sin(t)
    return [p[0], p[1]*c - p[2]*s, p[1]*s + p[2]*c]

def shapes():
    v = [(1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1)]
    octa = [(v[i], v[j], v[k]) for i in (0,1) for j in (2,3) for k in (4,5)]
    quads = [
        [(-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1)], [(-1,-1,-1),(-1,1,-1),(1,1,-1),(1,-1,-1)],
        [(1,-1,-1),(1,1,-1),(1,1,1),(1,-1,1)], [(-1,-1,-1),(-1,-1,1),(-1,1,1),(-1,1,-1)],
        [(-1,1,-1),(-1,1,1),(1,1,1),(1,1,-1)], [(-1,-1,-1),(1,-1,-1),(1,-1,1),(-1,-1,1)],
    ]
    cube = [t for q in quads for t in ((q[0], q[1], q[2]), (q[0], q[2], q[3]))]
    return {"octa": octa, "cube": cube}

def visibility_keyframes(A, n):
    """回転角ごとに表向きかを調べ、切り替わる位置だけ opacity のキーフレームにする"""
    cam = [0, 0, D]
    vis = []
    for i in range(SAMPLES + 1):
        a = 360 * i / SAMPLES
        p = rot_x(rot_y(A, a), TILT)
        nn = rot_x(rot_y(n, a), TILT)
        # 真横に近い面は Chrome が clip-path を外して枠外まで描くことがあるので、早めに消す
        vis.append(dot(nn, norm(sub(cam, p))) > EDGE_EPS)
    frames = [(0.0, vis[0])]
    for i in range(1, SAMPLES + 1):
        if vis[i] != vis[i - 1]:
            frames.append((100 * i / SAMPLES, vis[i]))
    if frames[-1][0] != 100:
        frames.append((100.0, vis[-1]))
    return frames

def fmt(x):
    s = f"{x:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s

def build(tris, base, size=320, scale=90, light=(-0.4, 0.7, 0.6), grow=0.6):
    L = norm(list(light))
    faces, css = [], []
    for idx, tri in enumerate(tris):
        A, B, C = [[p[0]*scale, -p[1]*scale, p[2]*scale] for p in tri]  # y 上向き -> CSS の y 下向き
        if dot(cross(sub(B, A), sub(C, A)), mul(add(add(A, B), C), 1/3)) < 0:
            B, C = C, B  # 凸形状前提で外向きに揃える
        n = norm(cross(sub(B, A), sub(C, A)))
        # 面の境目の隙間を埋めるため、重心から少しだけ広げる
        g = mul(add(add(A, B), C), 1/3)
        A, B, C = [add(P, mul(norm(sub(P, g)), grow)) for P in (A, B, C)]
        shade = 0.35 + 0.65 * max(0.0, dot([n[0], -n[1], n[2]], L))
        col = "#%02x%02x%02x" % tuple(min(255, int(ch * shade)) for ch in base)
        m = mul(sub(B, A), 0.01) + [0] + mul(sub(C, A), 0.01) + [0] + n + [0] + A + [1]
        frames = visibility_keyframes(A, n)
        kf = "".join(f"{fmt(p)}%{{opacity:{1 if v else 0}}}" for p, v in frames)
        css.append(f"@keyframes v{idx}{{{kf}}}")
        faces.append(
            f'<div class="f" style="background:linear-gradient(to bottom right,{col} 50%,transparent 50%);--m:matrix3d({",".join(fmt(x) for x in m)});'
            f'animation-name:spin,v{idx}"></div>')
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}">
<style><![CDATA[
@property --a{{syntax:'<angle>';inherits:false;initial-value:0deg}}
.stage{{position:relative;width:{size}px;height:{size}px}}
.f{{position:absolute;left:50%;top:50%;width:100px;height:100px;transform-origin:0 0;
transform:perspective({D}px) rotateX({TILT}deg) rotateY(var(--a)) var(--m);
animation-duration:{DUR}s;animation-iteration-count:infinite;animation-timing-function:linear,step-end}}
@keyframes spin{{to{{--a:360deg}}}}
{chr(10).join(css)}
]]></style>
<foreignObject x="0" y="0" width="{size}" height="{size}">
<div xmlns="http://www.w3.org/1999/xhtml" class="stage">
{chr(10).join(faces)}
</div>
</foreignObject>
</svg>
'''

if __name__ == "__main__":
    s = shapes()
    for name, base in (("octa", (90, 160, 255)), ("cube", (255, 150, 90))):
        open(f"{name}.svg", "w").write(build(s[name], base))
