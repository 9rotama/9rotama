"""マスコットの三角形(JSON, 間引きなし) -> CSS 3D transform の回転SVG

Chrome は <img> 内の SVG で preserve-3d / backface-visibility を無視し、歪めた要素の
clip-path も崩す。そのため面ごとに変換を持たせ、裏面と重なり順は前計算して切り替える。
重なり順を重心の距離で決めると、顔に付いた目や耳の前後が破綻するので、
凸な塊(cell)に分けて分離平面で決める。
"""
import itertools, json, math, os, sys
from rings import sub, cross, dot, norm, mean, weld, components, rings

D, TILT, DUR, SAMPLES, SIZE, FIT = 900, -18, 4, 360, 360, float(os.environ.get("FIT", 0.78))
LIGHT = norm([-0.3, 0.75, 0.6])
SIDES = 6                                   # 筒の断面の角数
SEGMENTS = {"left_eye": 6, "right_eye": 6, "tail": 8}
GROW = 0.35                                 # 面の境目を埋める広げ幅(px)
EPS = 1e-6
ANGLES = [360 * i / SAMPLES for i in range(SAMPLES)]

def add(a, b): return [x + y for x, y in zip(a, b)]
def mul(a, k): return [x * k for x in a]
def normal(p):
    n = [0, 0, 0]
    for a, b in zip(p, p[1:] + p[:1]): n = add(n, cross(a, b))
    return norm(n)

# ---- 筒の張り直し ----
def resample(C, n):
    """直線部分の余分な点を落とし、角は残し、曲線は弧長で n 等分する"""
    turns = [math.degrees(math.acos(max(-1, min(1, dot(norm(sub(b, a)), norm(sub(c, b)))))))
             for a, b, c in zip(C, C[1:], C[2:])]
    if max(turns) > 60:                     # 矢じり: 直線2本と角
        return [C[0], C[1 + turns.index(max(turns))], C[-1]]
    s = [0]
    for a, b in zip(C, C[1:]): s.append(s[-1] + math.dist(a, b))
    out = []
    for k in range(n + 1):
        t = s[-1] * k / n
        i = min(max(j for j in range(len(s)) if s[j] <= t + EPS), len(C) - 2)
        u = (t - s[i]) / (s[i + 1] - s[i])
        out.append(add(C[i], mul(sub(C[i + 1], C[i]), u)))
    return out

def sweep(C, r):
    """平面曲線 C に正多角形の断面を通す。曲がり角は二等分面で切るので太さが変わらない"""
    N = [0, 0, 0]
    for a, b, c in zip(C, C[1:], C[2:]):
        x = cross(sub(b, a), sub(c, b))
        N = add(N, x if dot(x, N) >= 0 else mul(x, -1))
    N = norm(N)
    T = [norm(sub(b, a)) for a, b in zip(C, C[1:])]
    R = r / math.sqrt(math.cos(math.pi / SIDES))
    ringsout = []
    for i, c in enumerate(C):
        t0, t1 = T[max(i - 1, 0)], T[min(i, len(T) - 1)]
        s0, s1 = cross(N, t0), cross(N, t1)
        m = norm(add(s0, s1)); m = mul(m, 1 / dot(m, s0))
        ringsout.append([add(c, add(mul(N, R * math.cos(q)), mul(m, R * math.sin(q))))
                         for q in (2 * math.pi * (k + 0.5) / SIDES for k in range(SIDES))])
    cells = []
    for i, (a, b) in enumerate(zip(ringsout, ringsout[1:])):
        f = [[a[k], a[(k + 1) % SIDES], b[(k + 1) % SIDES], b[k]] for k in range(SIDES)]
        if i == 0: f.append(a)
        if i == len(T) - 1: f.append(b)
        cells.append(f)
    return cells

# ---- 多角形 ----
def merge(tris):
    """同一平面・同色で隣り合う三角形の組を四角形にする"""
    tris, out = list(tris), []
    while tris:
        p, c = tris.pop(0)
        for j, (q, d) in enumerate(tris):
            sh = [v for v in p if any(math.dist(v, w) < 1e-4 for w in q)]
            if d != c or len(sh) != 2 or dot(normal(p), normal(q)) < 0.99999: continue
            o = next(v for v in q if all(math.dist(v, w) > 1e-4 for w in p))
            i = next(i for i in range(3) if p[i] not in sh)
            quad = [p[i], p[(i + 1) % 3], o, p[(i + 2) % 3]]
            nn = normal(quad)
            if all(dot(cross(sub(quad[k], quad[k - 1]), sub(quad[(k + 1) % 4], quad[k])), nn) > 0 for k in range(4)):
                tris.pop(j); p = quad; break
        out.append((p, c))
    return out

def clip(poly, n, d):
    """dot(n,p) >= d の側を残す"""
    out = []
    for a, b in zip(poly, poly[1:] + poly[:1]):
        da, db = dot(n, a) - d, dot(n, b) - d
        if da >= -EPS: out.append(a)
        if (da > EPS and db < -EPS) or (da < -EPS and db > EPS):
            out.append(add(a, mul(sub(b, a), da / (da - db))))
    return out if len(out) >= 3 else None

def clip_cell(cell, plane):
    n, d = plane
    cell["faces"] = [(q, c) for q, c in ((clip(p, n, d), c) for p, c in cell["faces"]) if q]
    return cell

def face_plane(cell, direction):
    p = max((f for f, _ in cell["faces"]), key=lambda f: dot(normal(f), direction))
    n = normal(p)
    return n, dot(n, mean(p))

def verts(cell): return [v for p, _ in cell["faces"] for v in p]

def orient(cell):
    g = mean(cell["hull"])
    cell["faces"] = [(p if dot(normal(p), sub(mean(p), g)) > 0 else p[::-1], c) for p, c in cell["faces"]]

def load_cells(path):
    css = lambda v: [v[0], -v[2], -v[1]]    # Blender(Z上,-Y正面) -> CSS(y下,+z手前)
    cells = []
    for o in json.load(open(path)):
        tris = [{"v": [css(v) for v in (t["v"][0], t["v"][2], t["v"][1])], "c": tuple(t["c"])} for t in o["tris"]]
        pos, F = weld(tris)
        for ci, comp in enumerate(components(pos, F)):
            name = f'{o["name"]}{ci}'
            if o["name"] in SEGMENTS:
                R = rings(pos, [F[i] for i in comp])
                C = [mean(r) for r in R]
                col = tris[comp[0]]["c"]
                for si, fs in enumerate(sweep(resample(C, SEGMENTS[o["name"]]), math.dist(C[0], R[0][0]))):
                    cells.append({"name": f"{name}.{si}", "part": o["name"], "tube": name, "faces": [(p, col) for p in fs]})
            else:
                cells.append({"name": name, "part": o["name"], "tube": None,
                              "faces": merge([(tris[i]["v"], tris[i]["c"]) for i in comp])})
    for c in cells: c["hull"] = verts(c); orient(c)
    by = {c["name"]: c for c in cells}
    head, body = by["head0"], by["body0"]
    top, front, bottom = (face_plane(head, d) for d in ([0, -1, 0], [0, 0, 1], [0, 1, 0]))
    planes = [(normal(p), dot(normal(p), mean(p))) for p, _ in body["faces"]]
    for c in cells:
        if c["part"].endswith("eye"): clip_cell(c, front)
        elif c["part"].startswith("Cone"): clip_cell(c, top)
    # 尻尾の付け根は胴の面にわずかに食い込んでいるので、外へ出ていく面で切る
    for tube in sorted({c["tube"] for c in cells if c["part"] == "tail"}):
        root = next(c for c in cells if c["tube"] == tube)
        pl = max(planes, key=lambda q: dot(q[0], mean(root["hull"])) - q[1])
        for c in cells:
            if c["tube"] == tube and min(dot(pl[0], v) for v in c["hull"]) < pl[1]: clip_cell(c, pl)
    clip_cell(body, bottom)
    only = os.environ.get("PARTS")          # 例: PARTS=head,left_eye,right_eye,Cone.002
    cells = [c for c in cells if c["faces"] and (not only or c["part"] in only.split(","))]
    P = [v for c in cells for v in verts(c)]
    lo, hi = ([f(p[k] for p in P) for k in range(3)] for f in (min, max))
    ctr = mul(add(lo, hi), 0.5)
    r = max(max(math.hypot(p[0]-ctr[0], p[2]-ctr[2]) for p in P), max(abs(p[1]-ctr[1]) for p in P))
    k = SIZE / 2 * FIT / r
    for c in cells:
        c["faces"] = [([mul(sub(v, ctr), k) for v in p], col) for p, col in c["faces"]]
        c["V"] = verts(c)
        g = mean(c["V"])
        c["concave"] = max(dot(normal(p), sub(v, p[0])) for p, _ in c["faces"] for v in c["V"])
    return cells

# ---- 視点と重なり順 ----
def view(p, deg):
    t = math.radians(deg); c, s = math.cos(t), math.sin(t)
    x, y, z = p[0]*c + p[2]*s, p[1], -p[0]*s + p[2]*c
    t = math.radians(TILT); c, s = math.cos(t), math.sin(t)
    return [x, y*c - z*s, y*s + z*c]

def camera(deg):
    """モデル座標でのカメラ位置"""
    t = math.radians(-TILT); y, z = -D*math.sin(t), D*math.cos(t)
    t = math.radians(-deg); return [z*math.sin(t), y, z*math.cos(t)]

def project(p, deg):
    x, y, z = view(p, deg); w = D / (D - z); return [x*w, y*w]

def separators(a, b, tol=0.05):
    """a が負側、b が正側になる平面の一覧(凸同士なので面法線と辺の外積で足りる)"""
    ea, eb = ([norm(sub(q, p)) for f, _ in c["faces"] for p, q in zip(f, f[1:] + f[:1]) if math.dist(p, q) > 0.01] for c in (a, b))
    cand = [normal(f) for c in (a, b) for f, _ in c["faces"]]
    cand += [norm(x) for x in (cross(p, q) for p in ea for q in eb) if dot(x, x) > 1e-4]
    seen, out = set(), []
    for n in cand:
        key = tuple(round(x, 3) for x in (n if n > [0, 0, 0] else mul(n, -1)))
        if key in seen: continue
        seen.add(key)
        for m in (n, mul(n, -1)):
            hi, lo = max(dot(m, v) for v in a["V"]), min(dot(m, v) for v in b["V"])
            if hi <= lo + tol: out.append((m, (hi + lo) / 2))
    return out

def constraints(cells):
    """角度ごとの (奥, 手前) の組"""
    pairs, bad = [], []
    for i, j in itertools.combinations(range(len(cells)), 2):
        s = separators(cells[i], cells[j])
        if s: pairs.append((i, j, s))
        else: bad.append((cells[i]["name"], cells[j]["name"]))
    if bad: print("分離平面なし:", bad, file=sys.stderr)
    res = []
    for a in ANGLES:
        cam, box, E = camera(a), [], set()
        for c in cells:
            q = [project(v, a) for v in c["V"]]
            box.append([f(p[k] for p in q) for f in (min, max) for k in (0, 1)])
        for i, j, s in pairs:
            A, B = box[i], box[j]
            if A[0] > B[2] + 1 or B[0] > A[2] + 1 or A[1] > B[3] + 1 or B[1] > A[3] + 1: continue
            side = {dot(n, cam) > d for n, d in s}
            if len(side) == 1: E.add((i, j) if side.pop() else (j, i))
        res.append(E)
    return res

def toposort(prev, E):
    """制約を守りつつ、直前の順序 prev をなるべく保つ"""
    out, left = [], list(prev)
    while left:
        k = next((k for k in left if not any(f == k and b in left for b, f in E)), None)
        if k is None: return None
        out.append(k); left.remove(k)
    return out

def epochs(cells):
    """同じ重なり順で通せる角度の範囲を、できるだけ長く取る"""
    out, acc, start, order = [], set(), 0, list(range(len(cells)))
    for i, E in enumerate(constraints(cells)):
        t = toposort(order, acc | E)
        if t is None:
            out.append((start, order)); acc, start = set(), i
            t = toposort(order, E)
            if t is None: raise SystemExit(f"{ANGLES[i]}° で重なりが循環")
        acc |= E; order = t
    return out + [(start, order)]

def visible(p, deg): return dot(normal(p), norm(sub(camera(deg), mean(p)))) > 0.003

# ---- 出力 ----
def fmt(x, d=3):
    s = f"{x:.{d}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s.replace("0.", ".", 1) if s.startswith(("0.", "-0.")) else s

def quad_weights(p):
    A, B, C, Dd = p
    u, v, r = sub(B, C), sub(Dd, C), sub(A, C)
    uu, vv, uv, ur, vr = dot(u, u), dot(v, v), dot(u, v), dot(u, r), dot(v, r)
    det = uu*vv - uv*uv
    if det < 1e-9: return 0, 0
    return (ur*vv - vr*uv) / det, (vr*uu - ur*uv) / det

def matrix(p):
    """100px 四方の要素を面に写す行列。四角形は w 成分で台形の歪みも合わせる"""
    A, B, Dd = p[0], p[1], p[-1]
    w1, w3 = quad_weights(p) if len(p) == 4 else (1, 1)
    cols = [mul(sub(mul(B, w1), A), .01) + [(w1-1)/100], mul(sub(mul(Dd, w3), A), .01) + [(w3-1)/100], normal(p) + [0], A + [1]]
    return ",".join(fmt(x, 7 if i % 4 == 3 else 4) for i, x in enumerate(sum(cols, [])))

def pieces(p):
    """描ける形に分ける。歪みの強い四角形は行列が不安定でぼやけるので三角形にする"""
    p = [v for i, v in enumerate(p) if math.dist(v, p[i-1]) > 0.6]
    if len(p) < 3: return
    if len(p) == 3: yield grow(p); return
    if len(p) == 4:
        q = grow(p); w1, w3 = quad_weights(q)
        if all(1/3 < w < 3 for w in (w1, w3, w1 + w3 - 1)): yield q; return
    yield grow(p[:3])
    yield from pieces([p[0]] + p[2:])

def grow(p):
    """各辺を面内で外側へ GROW ずらす。鋭い角は伸びすぎないよう制限する"""
    n, out = normal(p), []
    for a, v, b in zip(p[-1:] + p[:-1], p, p[1:] + p[:1]):
        o0, o1 = cross(norm(sub(v, a)), n), cross(norm(sub(b, v)), n)
        k = GROW / max(1 + dot(o0, o1), 0.15)
        out.append(add(v, mul(add(o0, o1), k)))
    return out

def color(p, c):
    n = normal(p); k = 0.62 + 0.6 * (0.5 + 0.5 * dot([n[0], -n[1], n[2]], LIGHT)) ** 1.5
    return "#%02x%02x%02x" % tuple(min(255, round(x * k)) for x in c)

def steps(vals):
    return [(100 * i / SAMPLES, v) for i, v in enumerate(vals) if i == 0 or v != vals[i-1]] + [(100, vals[-1])]

def build(cells):
    eps = epochs(cells)
    css, html, names, count = [], [], {}, 0
    for ci, c in enumerate(cells):
        zs = [(100 * s / SAMPLES, o.index(ci)) for s, o in eps]
        css.append(f"@keyframes g{ci}{{" + "".join(f"{fmt(p)}%{{z-index:{z}}}" for i, (p, z) in enumerate(zs + [(100, zs[-1][1])]) if i in (0, len(zs)) or z != zs[i-1][1]) + "}")
        divs = []
        for face, col in c["faces"]:
            vis = [int(visible(face, a)) for a in ANGLES]
            if not any(vis): continue
            kf = "".join(f"{fmt(p)}%{{opacity:{v}}}" for p, v in steps(vis))
            nm = names.setdefault(kf, f"f{len(names)}")
            for p in pieces(face):
                bg = color(face, col)
                if len(p) == 3: bg = f"linear-gradient(to bottom right,{bg} 50%,transparent 50%)"
                divs.append(f'<i style="background:{bg};--m:matrix3d({matrix(p)});animation-name:spin,{nm}"/>')
                count += 1
        if divs: html.append(f'<div class="g" style="animation-name:g{ci}">' + "".join(divs) + "</div>")
    css += [f"@keyframes {n}{{{k}}}" for k, n in names.items()]
    print("塊", len(cells), "面", count, "重なり順の区間", len(eps), file=sys.stderr)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{SIZE}" height="{SIZE}" viewBox="0 0 {SIZE} {SIZE}">
<style><![CDATA[
@property --a{{syntax:'<angle>';inherits:false;initial-value:0deg}}
.s{{position:relative;width:{SIZE}px;height:{SIZE}px}}
.g{{position:absolute;inset:0;animation-duration:{DUR}s;animation-iteration-count:infinite;animation-timing-function:step-end}}
i{{position:absolute;left:50%;top:50%;width:100px;height:100px;transform-origin:0 0;
transform:perspective({D}px) rotateX({TILT}deg) rotateY(var(--a)) var(--m);
animation-duration:{DUR}s;animation-iteration-count:infinite;animation-timing-function:linear,step-end}}
@keyframes spin{{to{{--a:360deg}}}}
{chr(10).join(css)}
]]></style>
<foreignObject width="{SIZE}" height="{SIZE}">
<div xmlns="http://www.w3.org/1999/xhtml" class="s">
{chr(10).join(html)}
</div>
</foreignObject>
</svg>
'''

if __name__ == "__main__":
    cells = load_cells(sys.argv[1])
    for c in cells:
        if c["concave"] > 0.3: print("凹み", c["name"], round(c["concave"], 2), "px", file=sys.stderr)
    open(sys.argv[2], "w").write(build(cells))
