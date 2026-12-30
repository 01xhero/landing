"""Etapa 5. Cómo se une cada pieza con la toma anterior y con la siguiente.

Una pieza se describe con una matriz G de 4x3 que lleva un punto de la imagen
(x, y, 1) a un punto del espacio en coordenadas homogéneas:

    G = [ Rt * K^-1 + C * Pt ]      siendo  1/z = P · (x, y, 1)
        [        Pt          ]

Para unir la pieza a de la toma A con la pieza b de la toma B se busca la
transformación H de imagen a imagen que mejor lleva una sobre otra (homografía si
es una superficie; escala y desplazamiento si es un objeto) y se calcula G_b * H.
Durante la transición la web interpola entre G_a y G_b * H: cualquier mezcla de las
dos sigue siendo una proyección, así que las rectas no se curvan. H se calcula una
sola vez por pareja y se invierte para el camino contrario; de ese modo las dos
copias de un mismo mueble van juntas en todo momento.

Lo que no tiene pareja se mueve con la escena como un sólido y acompaña a lo que
tiene alrededor. Si además tapa algo que la toma vecina ve despejado (la IA lo
cambió de sitio), sale por el borde más cercano de la pantalla o se retira. Lo anotado
en guias.json («salir» [x, y, hacia, lado]) sale siempre por ese lado, todo a la vez.

    python 05_uniones.py [parejas, p. ej. 2,3]
"""
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn.functional as F

from comun import ALTO, ANCHO, TRABAJO, ruta_toma, tomas

torch.set_num_threads(2)
torch.manual_seed(2)
N, RAZ = len(tomas()), ALTO / ANCHO
GW, GH = 418, 235
d = np.load(TRABAJO / "planos.npz")
T_ = lambda n: torch.tensor(d[n])
R, C, f, y0, Kinv, P = (T_(n) for n in ("R", "C", "f", "y0", "Kinv", "P"))
dueno, ET, clase, tipo, de = (T_(n).long() for n in ("dueno", "ET", "clase", "tipo", "de"))
Kmat = torch.linalg.inv(Kinv)
arriba = torch.tensor([0.0, -1.0, 0.0])
K = len(P)
DH, DW = ET.shape[1:]
PX = torch.tensor([ANCHO / 2, ALTO / 2])
malla = lambda w, h: torch.stack(torch.meshgrid((torch.arange(w) + 0.5) / w * 2 - 1, (torch.arange(h) + 0.5) / h * 2 - 1, indexing="xy") + (torch.ones(h, w),), -1)
XY, RX = malla(DW, DH), malla(GW, GH)[..., :2]
un = lambda t: torch.cat([t, torch.ones_like(t[:, :1])], -1)
AREA = torch.stack([(ET[dueno[l]] == l).sum() for l in range(K)]).float() / (DW * DH)
A0 = R.transpose(1, 2) @ Kinv                                                        # imagen -> dirección en el mundo
G0 = torch.stack([torch.cat([A0[k] + C[k][:, None] @ P[j][None], P[j][None]]) for j, k in enumerate(dueno.tolist())])  # K,4,3
GUIAS = json.loads((Path(__file__).parent / "guias.json").read_text(encoding="utf-8"))
etiqueta = lambda k, p: ET[k, ((p[:, 1] + 1) / 2 * DH).long().clamp(0, DH - 1), ((p[:, 0] + 1) / 2 * DW).long().clamp(0, DW - 1)]


def detalle(k):
    """Esquinas, rótulos y cuadros pesan; las tablas, que se repiten, casi no."""
    g = cv2.GaussianBlur(cv2.cvtColor(cv2.imread(str(ruta_toma(k + 1))), cv2.COLOR_BGR2GRAY).astype(np.float32) / 255, (0, 0), 1.5)
    m = cv2.resize(cv2.dilate(cv2.cornerMinEigenVal(g, 13, 3), np.ones((9, 9))), (GW, GH), interpolation=cv2.INTER_AREA) ** 0.5
    return torch.tensor(np.clip(m / np.quantile(m, 0.97), 0.02, 1.5).astype(np.float32))


def correspondencias(i):
    """Puntos p de la toma i y q de la i+1, de ida y de vuelta, con su peso."""
    j = i + 1
    ref = TRABAJO / "pares_ref" / f"{i+1:02d}_{j+1:02d}.npz"
    s = np.load(ref if ref.exists() else TRABAJO / "pares" / f"{i+1:02d}_{j+1:02d}.npz")
    ab, ba = torch.tensor(s["ab"]), torch.tensor(s["ba"])
    da, db = detalle(i), detalle(j)
    P_, Q_, W_ = [], [], []
    for m, n, d1, d2, ida in ((ab, ba, da, db, True), (ba, ab, db, da, False)):
        q = m.permute(1, 2, 0)
        v = F.grid_sample(n[None], q[None], align_corners=False)[0].permute(1, 2, 0)
        ok = (((v - RX) * PX).norm(dim=-1) < 5) & (m.abs().amax(0) < 0.99)
        w = torch.minimum(d1, F.grid_sample(d2[None, None], q[None], align_corners=False)[0, 0]) + 0.01
        a, b = RX[ok], q[ok]
        P_.append(a if ida else b); Q_.append(b if ida else a); W_.append(w[ok])
    nombre = f"{i+1:02d}-{j+1:02d}"
    g = torch.tensor(GUIAS["parejas"].get(nombre, []), dtype=torch.float32).reshape(-1, 4) * 2 - 1
    o = torch.tensor([[dx, dy] for dx in (-1, 0, 1) for dy in (-1, 0, 1)], dtype=torch.float32) * 0.006
    P_.append((g[:, None, :2] + o).reshape(-1, 2)); Q_.append((g[:, None, 2:] + o).reshape(-1, 2)); W_.append(torch.full((len(g) * 9,), 6.0))
    return torch.cat(P_), torch.cat(Q_), torch.cat(W_)


def proyecta(n, Xh):
    """Punto homogéneo del mundo -> imagen de la toma n y distancia."""
    Y = (Xh[..., :3] - Xh[..., 3:] * C[n]) @ R[n].T @ Kmat[n].T
    return Y[..., :2] / Y[..., 2:].clamp(min=1e-6), Y[..., 2] / Xh[..., 3].clamp(min=1e-6)


def expo(v):
    """(giro, traslación, log escala) -> matriz 4x4 de semejanza."""
    o = torch.zeros(())
    W = torch.stack([torch.stack([o, -v[2], v[1]]), torch.stack([v[2], o, -v[0]]), torch.stack([-v[1], v[0], o])])
    A = torch.linalg.matrix_exp(W) * v[6].exp()
    return torch.cat([torch.cat([A, v[3:6, None]], 1), torch.tensor([[0.0, 0.0, 0.0, 1.0]])])


def semejanza(n, Xa, q, zb):
    """Movimiento rígido + escala que lleva los puntos de A a donde los ve la toma n (Levenberg-Marquardt robusto)."""
    c0 = C[n]
    v, mu = torch.zeros(7), 1e-2
    X1 = un(Xa - c0)
    freno = torch.tensor([400.0, 40.0, 400.0, 4.0, 40.0, 4.0, 10.0])                  # la casa no se inclina ni sube

    def res(v):
        uv, z = proyecta(n, (X1 @ expo(v).T) + torch.cat([c0, c0.new_zeros(1)]))
        return torch.cat([(uv - q) * PX, (z.clamp(min=1e-3) / zb).log()[:, None] * 120], -1)

    for it in range(36):
        esc = max(6.0, 60 * 0.85 ** it)
        r = res(v)
        w = 1 / (1 + (r.norm(dim=-1) / esc) ** 2)
        Jm = torch.func.jacfwd(res)(v)                                                # M,3,7
        JtJ, Jtr = torch.einsum("mij,mik,m->jk", Jm, Jm, w), torch.einsum("mij,mi,m->j", Jm, r, w)
        reg = freno * len(q)
        v2 = v - torch.linalg.solve(JtJ + torch.diag(JtJ.diagonal() * mu + reg), Jtr + reg * v)
        cos = lambda v: (esc ** 2 * torch.log1p((res(v).norm(dim=-1) / esc) ** 2)).sum() + (reg * v * v).sum()
        if cos(v2) < cos(v):
            v, mu = v2, mu * 0.4
        else:
            mu *= 5
    Tr = torch.eye(4); Tr[:3, 3] = c0
    Ti = torch.eye(4); Ti[:3, 3] = -c0
    return Tr @ expo(v) @ Ti, res(v)[:, :2].norm(dim=-1)


BASE = [int((dueno == k).nonzero()[0]) for k in range(N)]
_mapas = {}


def mapa(k):
    """Pieza (numeración global) de cada píxel a resolución completa."""
    if k not in _mapas:
        _mapas[k] = np.load(TRABAJO / "piezas" / f"{k+1:02d}.npz")["e"].astype(np.int64) + BASE[k]
    return _mapas[k]


def contorno(k, ids):
    """Puntos del borde de un conjunto de piezas y su dirección hacia fuera. Solo el borde propio:
    ni el que corta la fotografía ni el que tapa algo situado delante."""
    e, ids = mapa(k), list(ids)
    hijos = [int(h) for h in (dueno == k).nonzero()[:, 0] if tipo[h] == 2 and int(de[h]) in ids]
    M = np.isin(e, ids + hijos).astype(np.uint8)
    cs, _ = cv2.findContours(M, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    cs = [c[::6, 0] for c in cs if len(c) > 50]
    if not cs:
        return torch.zeros(0, 2), torch.zeros(0, 2)
    t = np.concatenate(cs)
    bl = cv2.GaussianBlur(M.astype(np.float32), (0, 0), 3)
    g = -np.stack([cv2.Sobel(bl, cv2.CV_32F, 1, 0), cv2.Sobel(bl, cv2.CV_32F, 0, 1)], -1)[t[:, 1], t[:, 0]]
    g /= np.linalg.norm(g, axis=1, keepdims=True) + 1e-9
    fu, de_ = np.rint(t + 6 * g).astype(int), np.rint(t - 5 * g).astype(int)
    lim = np.array([ANCHO, ALTO])
    ok = ((fu > 3) & (fu < lim - 4)).all(1) & ((de_ > 0) & (de_ < lim - 1)).all(1)
    t, g, fu, de_ = t[ok], g[ok], fu[ok], de_[ok]
    u = torch.tensor((t + 0.5) / lim * 2 - 1, dtype=torch.float32)
    zi = 1 / (P[torch.tensor(e[de_[:, 1], de_[:, 0]])] * un(u)).sum(-1).clamp(min=1e-3)
    zo = 1 / (P[torch.tensor(e[fu[:, 1], fu[:, 0]])] * un(u)).sum(-1).clamp(min=1e-3)
    s = zi < zo * 1.05
    return u[s], torch.tensor(g, dtype=torch.float32)[s]


def familia(modelo, i, j, xc=0.0):
    """Transformaciones de imagen que puede producir una cámara a nivel, escritas como H = H0 + suma(t * B).

    vertical  una pared o una puerta: las líneas verticales siguen verticales (a, b, c, k, d)
    objeto    una tarjeta de frente: ancho, alto y posición (a, b, k, d)
    suelo     suelo, techo o mesa: giro, avance y escala sobre el plano; el horizonte cae en el horizonte
    libre     homografía completa
    xc: centro de la pieza; la escala se fija ahí para que el ajuste no se vuelva inestable.
    Los últimos valores son la penalización de cada parámetro (solo d, que descuadra la altura)."""
    E = lambda *c: sum(v * torch.eye(3)[r][:, None] * torch.eye(3)[q][None] for r, q, v in c)
    ya, yb = float(y0[i]), float(y0[j])
    H0 = E((2, 2, 1.0), (1, 2, yb))
    k_, d_ = E((1, 1, 1.0), (1, 2, -ya)), E((1, 2, 1.0))
    Tc = torch.tensor([[1.0, 0, -xc], [0, 1.0, 0], [0, 0, 1.0]])
    if modelo == "vertical":
        return H0, torch.stack([E((0, 0, 1.0)), E((0, 2, 1.0)), E((2, 0, 1.0), (1, 0, yb)) @ Tc, k_, d_]), torch.tensor([0, 0, 0, 0, 1.0])
    if modelo == "objeto":
        return H0, torch.stack([E((0, 0, 1.0)), E((0, 2, 1.0)), k_, d_]), torch.tensor([0, 0, 0, 0.15])
    if modelo == "suelo":
        M = lambda n: torch.tensor([[0.5 / float(f[n]), 0, 0], [0, 0, 1.0], [0, 0.5 * RAZ / float(f[n]), -float(y0[n]) * 0.5 * RAZ / float(f[n])]])
        Ma, Mb = M(i), torch.linalg.inv(M(j))
        f_ = lambda e: Mb @ e @ Ma
        return f_(E((2, 2, 1.0))), torch.stack([f_(E((0, 0, 1.0), (1, 1, 1.0))), f_(E((0, 1, -1.0), (1, 0, 1.0))), f_(E((0, 2, 1.0))), f_(E((1, 2, 1.0)))]), torch.zeros(4)
    B = torch.stack([E((r, q, 1.0)) for r in range(3) for q in range(3) if (r, q) != (2, 2)])
    return E((2, 2, 1.0)), B @ Tc, torch.zeros(8)


def modelo_de(l, m):
    """Familia que corresponde a dos superficies."""
    v = [abs(float(normal(t) @ arriba)) for t in (l, m)]
    w = v[0] if AREA[l] > AREA[m] else v[1]
    return "suelo" if w > 0.86 else "vertical" if w < 0.4 else "libre"


def resolver(modelo, ij, H, mat, guia, cantos, ca, cb, prior, vueltas=22, r0=70.0, w_mat=1.0, w_bor=1.2, w_pri=0.05, iso=0.05, firme=False):
    """Transformación A -> B que concilia correspondencias (mat), puntos guía, cantos verticales y contornos.
    Devuelve H, error de las correspondencias y, para los contornos, error y parte del borde que encuentra pareja."""
    xs_ = [t[:, 0] for t in (prior[0] if prior is not None else None, ca[0], mat[0] if mat is not None else None) if t is not None and len(t)]
    H0, B, pen = familia(modelo, *ij, float(xs_[0].median()) if xs_ else 0.0)
    ex, ey = torch.tensor([1.0, 0.0]), torch.tensor([0.0, 1.0])
    ap = lambda H, p: (lambda q: q[:, :2] / q[:, 2:].clamp(min=1e-6))(un(p) @ H.T)
    e_mat, e_bor, cubre = torch.tensor([99.0]), 99.0, 0.0
    for v in range(vueltas):
        r = max(11.0, r0 * 0.84 ** v)
        Ps, Ys, Ns, Ws = [], [], [], []

        def pon(p, y, n, w):
            Ps.append(p); Ys.append(y); Ns.append(n.expand(len(p), 2) if n.dim() == 1 else n); Ws.append(w)

        if mat is not None and len(mat[0]):
            p, y, w = mat
            e_mat = ((ap(H, p) - y) * PX).norm(dim=-1)
            w = w_mat * w / w.sum() / (1 + (e_mat / max(3.0, 60 * 0.72 ** v)) ** 2)
            pon(p, y, ex, w); pon(p, y, ey, w)
        if guia is not None and len(guia):
            w = torch.full((len(guia),), 3.0 / len(guia))
            pon(guia[:, :2], guia[:, 2:], ex, w); pon(guia[:, :2], guia[:, 2:], ey, w)
        for p, x in cantos:
            pon(p, torch.stack([torch.full((len(p),), x), p[:, 1] * 0], -1), ex, torch.full((len(p),), 2.0 / len(p)))
        if prior is not None and len(prior[0]):
            w = w_pri / len(prior[0]) / (1 + (((ap(H, prior[0]) - prior[1]) * PX).norm(dim=-1) / (400 if firme else 90)) ** 2 * (v > 0))
            pon(prior[0], prior[1], ex, w); pon(prior[0], prior[1], ey, w)
        if v >= (0 if modelo == "objeto" else 3) and len(ca[0]) > 12 and len(cb[0]) > 12 and w_bor > 0:
            qa = ap(H, ca[0]) * PX
            dentro = (qa.abs() < PX * 1.01).all(-1)
            D = torch.cdist(qa, cb[0] * PX) + 1e4 * ((ca[1] @ cb[1].T) < 0.72)
            for eje in (1, 0):
                dm, j_ = D.min(eje)
                ii, jj = (torch.arange(len(qa)), j_) if eje else (j_, torch.arange(len(cb[0])))
                ok = dm < r
                if eje:
                    e_ = ((qa - cb[0][jj] * PX) * cb[1][jj]).sum(-1).abs()
                    cubre = float((ok & dentro).sum() / dentro.sum().clamp(min=1))
                    e_bor = float(e_[ok & dentro].median()) if (ok & dentro).any() else 99.0
                if ok.sum() > 8:
                    e2 = ((qa[ii[ok]] - cb[0][jj[ok]] * PX) * cb[1][jj[ok]]).sum(-1).abs()
                    pon(ca[0][ii[ok]], cb[0][jj[ok]], cb[1][jj[ok]], w_bor * 0.5 / len(dm) / (1 + (e2 / (0.45 * r)) ** 2))
        if not Ps:
            break
        p, y, n, w = torch.cat(Ps), torch.cat(Ys), torch.cat(Ns) * PX, torch.cat(Ws)
        h = un(p)
        den = (h @ H[2]).abs().clamp(min=0.05)
        den = den / den.median()
        # n · (numerador - y * denominador) = 0, lineal en los parámetros
        fila = lambda M: ((h @ M[:2].T) * n).sum(-1) - (n * y).sum(-1) * (h @ M[2])
        A, c = torch.stack([fila(b_) for b_ in B], -1), -fila(H0)
        w = w / den ** 2
        AtA = (A.T * w) @ A + torch.diag(pen) * PX[1] ** 2 * w.sum() * 0.3 + torch.eye(len(B)) * 1e-6
        if modelo == "objeto":
            t = torch.tensor([1.0, 0, -1, 0]); AtA = AtA + iso * w.sum() * 200.0 ** 2 * t[:, None] * t[None]
        x = torch.linalg.solve(AtA.double(), ((A.T * w) @ c).double()).float()
        H = H0 + (x[:, None, None] * B).sum(0)
        s_ = (h @ H[2]).median()
        if float(s_) <= 0:
            return None, torch.tensor([999.0]), 99.0, 0.0
    return H / (un(p) @ H[2]).median() if Ps else H, e_mat, e_bor, cubre


def caja(l):
    """Rectángulo de una pieza o de varias y qué lados están de verdad dentro de la imagen."""
    ls = [l] if isinstance(l, int) else list(l)
    k = int(dueno[ls[0]])
    s = torch.isin(ET[k], torch.tensor(ls)).nonzero()
    x0, x1, y0_, y1 = s[:, 1].min(), s[:, 1].max() + 1, s[:, 0].min(), s[:, 0].max() + 1
    v = torch.tensor([x0 / DW, y0_ / DH, x1 / DW, y1 / DH]) * 2 - 1
    return v, torch.tensor([x0 > 3, y0_ > 3, x1 < DW - 3, y1 < DH - 3])


def arranque(la, lb, mat):
    """Primera estimación para un objeto: los lados visibles de su rectángulo y, si faltan, las correspondencias."""
    (ca, va), (cb, vb) = caja(la), caja(lb)
    esc_ = []
    for e in (0, 1):
        if va[e] and va[e + 2] and vb[e] and vb[e + 2]:
            esc_.append(float((cb[e + 2] - cb[e]) / (ca[e + 2] - ca[e])))
        else:
            esc_.append(None)
    otro = next((v for v in esc_ if v), 1.0)
    H = torch.eye(3)
    for e in (0, 1):
        s = esc_[e] or otro
        lados = [t for t in (e, e + 2) if va[t] and vb[t]]
        if lados:
            H[e, e], H[e, 2] = s, sum(cb[t] - s * ca[t] for t in lados) / len(lados)
        elif mat is not None and len(mat[0]) >= 40:
            H[e, e], H[e, 2] = s, (mat[1][:, e] - s * mat[0][:, e]).median()
        else:
            return None
    return H


def solape(l, m, H):
    """Cuánto coinciden las dos siluetas al llevar una sobre la otra."""
    i, j = int(dueno[l]), int(dueno[m])
    q = XY.reshape(-1, 3) @ torch.linalg.inv(H).T
    uv = q[:, :2] / q[:, 2:]
    dentro = (uv.abs() < 1).all(-1)
    a = dentro & (etiqueta(i, uv.clamp(-1, 1)) == l)
    b = (ET[j].reshape(-1) == m) & dentro
    return float((a & b).sum() / (a | b).sum().clamp(min=1))


def normal(l):
    return F.normalize(R[dueno[l]].T @ Kmat[dueno[l]].T @ P[l], dim=0)


def derecha(l, Gn, S):
    """¿La unión mantiene la pieza derecha y a su tamaño? (un marco vertical debe seguir vertical)"""
    k = int(dueno[l])
    pt = (ET[k] == l).nonzero()
    x0 = XY[pt[:, 0], pt[:, 1]].median(0).values
    aM = lambda G_, x: (lambda h: h[:3] / h[3])(G_ @ x)
    X0, z0 = aM(G0[l], x0), 1 / (P[l] @ x0)
    nw = normal(l)
    vertical = abs(float(nw @ arriba)) < 0.35
    t = arriba if vertical else F.normalize(torch.linalg.cross(nw, R[k][0]), dim=0)
    t = F.normalize(t - (t @ nw) * nw, dim=0)
    X1 = X0 + t * z0 * 0.15
    y = Kmat[k] @ (R[k] @ (X1 - C[k]))
    Y0, Y1 = aM(Gn, x0), aM(Gn, y / y[2])
    A = S[:3, :3]
    esc = torch.linalg.det(A) ** (1 / 3)
    ref = arriba if vertical else F.normalize(A @ t, dim=0)
    largo = (Y1 - Y0).norm() / ((X1 - X0).norm() * esc)
    return float(F.normalize(Y1 - Y0, dim=0) @ ref) > (0.985 if vertical else 0.95) and 0.6 < float(largo) < 1.65


def pareja(i):
    j = i + 1
    p, q, fuerza = correspondencias(i)
    la, lb = etiqueta(i, p), etiqueta(j, q)
    za, zb = 1 / (P[la] * un(p)).sum(-1).clamp(min=1e-3), 1 / (P[lb] * un(q)).sum(-1).clamp(min=1e-3)
    zona = ((p[:, 1] + 1) * 8).long().clamp(0, 15) * 16 + ((p[:, 0] + 1) * 8).long().clamp(0, 15)
    reparto = fuerza / torch.bincount(zona, weights=fuerza, minlength=256)[zona].float().sqrt()
    sub = torch.multinomial(reparto, min(3500, len(p)))
    S, rig = semejanza(j, (un(p) @ A0[i].T * za[:, None] + C[i])[sub], q[sub], zb[sub])
    Si = torch.linalg.inv(S)
    mov = {i: S, j: Si}
    otra = {i: j, j: i}
    mias = {k: (dueno == k).nonzero()[:, 0].tolist() for k in (i, j)}

    G, ok = {}, {i: {}, j: {}}                                                      # ok[toma][pieza] = (peso, error, pareja)
    notas = []
    muestra = lambda k, l, n: (lambda s: XY[s[:, 0], s[:, 1]][torch.randint(len(s), (n,))])((ET[k] == l).nonzero())
    global_ = lambda k, pt: int(mapa(k)[min(int(pt[1] * ALTO), ALTO - 1), min(int(pt[0] * ANCHO), ANCHO - 1)])

    def fija(H, As, Bs, peso, err, pegar=False):
        """Guarda el movimiento de unas piezas y el inverso de las otras. Cada una adopta el plano de aquella con la que más coincide;
        si van pegadas, todas llevan exactamente la misma matriz y no se separan en ningún momento."""
        Hi = torch.linalg.inv(H)
        for k, n, mios, suyos, h, lado in ((i, j, As, Bs, H, 1), (j, i, Bs, As, Hi, -1)):
            if pegar:
                x = torch.cat([muestra(k, l, 200) for l in mios if (ET[k] == l).any()])
                Pn = P[suyos[0]] @ h
                if not (x @ Pn > 0).all():
                    Pn = P[mios[0]] * ((x @ Pn).clamp(min=1e-3) / (x @ P[mios[0]])).median()
                g = torch.cat([R[n].T @ Kinv[n] @ h + C[n][:, None] @ Pn[None], Pn[None]]) * ((x @ P[mios[0]]) / (x @ Pn).clamp(min=1e-6)).median()
                for l in mios:
                    G[(l, lado)] = g
                    ok[k][l] = (peso, err, suyos[0])
                continue
            pri = torch.tensor(suyos)
            for v, l in enumerate(mios):
                if not (ET[k] == l).any():
                    continue
                x = muestra(k, l, 300)
                y = x @ h.T
                y = y[:, :2] / y[:, 2:].clamp(min=1e-6)
                cae = (y.abs() < 1).all(-1)
                et = etiqueta(n, y.clamp(-1, 1))
                cu = torch.stack([((et == m) & cae).sum() for m in suyos])
                m = int(pri[cu.argmax()]) if cu.max() > 25 else None
                w0_ = x @ P[l]
                if m is None:                                                       # sin pareja clara: conserva su forma, a la escala del conjunto
                    x0 = muestra(k, mios[0], 300)
                    q0 = x0 @ h.T
                    r_ = ((q0 @ P[suyos[0]]) / (x0 @ P[mios[0]])).median()
                    Pn = P[l] * r_
                else:
                    Pn = P[m] @ h
                    if not (x @ Pn > 0).all() or tipo[l] == 1 and tipo[m] == 0 and len(suyos) > 1:
                        Pn = P[l] * ((x @ Pn).clamp(min=1e-3) / w0_).median()
                lam = (w0_ / (x @ Pn).clamp(min=1e-6)).median()
                g = torch.cat([R[n].T @ Kinv[n] @ h + C[n][:, None] @ Pn[None], Pn[None]]) * lam
                G[(l, lado)] = g
                ok[k][l] = (peso, err, m if m is not None else suyos[0])

    usados = set()
    for gr in GUIAS.get("grupos", {}).get(f"{i+1:02d}-{j+1:02d}", []):
        As, Bs = [list(dict.fromkeys(global_(k, t) for t in gr[c])) for k, c in ((i, "a"), (j, "b"))]
        s = torch.isin(la, torch.tensor(As)) & torch.isin(lb, torch.tensor(Bs))
        mat = (p[s], q[s], fuerza[s]) if s.sum() >= 40 else None
        guia = torch.tensor(gr["p"], dtype=torch.float32) * 2 - 1 if "p" in gr else None
        ca, cb = contorno(i, As), contorno(j, Bs)
        pt = muestra(i, As[0], 300)
        rig_, zg = proyecta(j, pt @ (S @ G0[As[0]]).T)
        v = (rig_.abs() < 3).all(-1) & (zg > 0.02)
        cantos = []
        for xa, xb in gr.get("c", []):
            ys = XY[..., 1][torch.isin(ET[i], torch.tensor(As))]
            y_ = torch.linspace(float(ys.quantile(0.03)), float(ys.quantile(0.97)), 12)
            cantos.append((torch.stack([torch.full_like(y_, xa * 2 - 1), y_], -1), xb * 2 - 1))
        if gr["m"] == "objeto":
            H0 = None if guia is not None and len(guia) > 1 else arranque(As, Bs, mat)
            if H0 is None and guia is None:
                notas.append(f"grupo sin arranque {gr['a'][0]}"); continue
            solo = guia is not None
            an = torch.cat([muestra(i, l, 40) for l in As])
            H, em, eb, cu = resolver("objeto", (i, j), H0 if H0 is not None else torch.eye(3), mat if not solo else None, guia, cantos, ca, cb,
                                     (an[:, :2], (an @ H0.T)[:, :2]) if H0 is not None else None, w_pri=0.08,
                                     r0=60 if solo else 80, w_bor=0.0 if gr.get("solo") else 0.25 if solo else 1.2, w_mat=0.8, iso=0.0 if gr.get("solo") else 0.004 if solo else 0.03)
        else:
            solo = gr.get("solo", False)
            H, em, eb, cu = resolver(modelo_de(As[0], Bs[0]), (i, j), torch.eye(3), None if solo else mat, guia, cantos, ca, cb, (pt[v][:, :2], rig_[v]) if v.sum() > 30 and not solo else None,
                                     w_pri=0.4 if mat is None else 0.12, w_bor=0.0 if solo else 1.2, firme=len(cantos) + (0 if guia is None else len(guia)) < 3)
        if H is None:
            notas.append(f"grupo imposible {gr['a'][0]}"); continue
        fija(H, As, Bs, 1e9, eb, gr.get("pegar", False))
        usados |= set(As) | set(Bs)
        notas.append(f"[{'+'.join(str(l - BASE[i]) for l in As)}>{'+'.join(str(m - BASE[j]) for m in Bs)} mat {float(em.median()):.0f} borde {eb:.0f}/{100*cu:.0f}%]")

    # ── Parejas automáticas ──
    clave = la * K + lb
    votos = torch.zeros(K * K).index_add_(0, clave, fuerza)
    cuenta = torch.bincount(clave, minlength=K * K)
    votos, cuenta = votos.reshape(K, K), cuenta.reshape(K, K)
    mejor_b, mejor_a = votos.argmax(1), votos.argmax(0)
    cand = {(l, int(mejor_b[l])) for l in mias[i] if votos[l].max() > 0} | {(int(mejor_a[m]), m) for m in mias[j] if votos[:, m].max() > 0}
    hechas = {}
    for l, m in cand:
        if l in usados or m in usados:
            continue
        s = (la == l) & (lb == m)
        n = int(s.sum())
        ta, tb = int(tipo[l]), int(tipo[m])
        if ta == 2 and tb != 2 or tb == 2 and ta != 2:                               # un cuadro solo casa con otro cuadro
            continue
        mat = (p[s], q[s], fuerza[s])
        parte = n / max(1, min(int((la == l).sum()), int((lb == m).sum())))
        chica = max(float(AREA[l]), float(AREA[m])) < 0.03
        ca, cb = contorno(i, [l]), contorno(j, [m])
        if ta != 0 or tb != 0 or chica and n < 700:
            H0 = arranque(l, m, mat) if n >= 12 else None
            if H0 is None:
                continue
            an = muestra(i, l, 60)
            H, em, eb, cu = resolver("objeto", (i, j), H0, mat if n >= 40 else None, None, [], ca, cb, (an[:, :2], (an @ H0.T)[:, :2]), r0=30, w_pri=0.08, w_mat=1.0, w_bor=1.0, iso=0.02)
            if H is None or not (0.4 < float(H[0, 0]) < 2.6 and 0.4 < float(H[1, 1]) < 2.6) or solape(l, m, H) < (0.45 if ta != 2 else 0.6) or float(em.median()) > 16:
                continue
        else:
            if n < 90 or parte < 0.15:
                continue
            pt = muestra(i, l, 260)
            rig_, zg = proyecta(j, pt @ (S @ G0[l]).T)
            v = (rig_.abs() < 3).all(-1) & (zg > 0.02)
            if v.sum() < 30:
                continue
            # Un suelo o un techo sin detalles se fía de la geometría y del contorno; una pared con cuadros, de los cuadros.
            fe = float((mat[2] ** 2).sum() / mat[2].sum())
            H, em, eb, cu = resolver(modelo_de(l, m), (i, j), torch.eye(3), mat, None, [], ca, cb, (pt[v][:, :2], rig_[v]), r0=45, w_mat=0.3 + min(1.0, fe / 0.3), w_pri=0.04 + 0.4 * max(0.0, 1 - fe / 0.3))
            if H is None or not (float(em.median()) < 14 or eb < 6 and cu > 0.6 and float(em.median()) < 40):
                continue
        pt = muestra(i, l, 260)
        u_, w_ = pt @ P[l], pt @ H.T @ P[m]
        if not (w_ > 0).all():
            continue
        lam = (u_ / w_).median()
        razon = w_ * lam / u_
        if ta != 2 and not (0.3 < float(razon.min()) and float(razon.max()) < 3.3 and derecha(l, G0[m] @ H * lam, S) and derecha(m, G0[l] @ torch.linalg.inv(H) / lam, Si)):
            continue
        hechas[(l, m)] = (float(votos[l, m]), H, float(em.median()))
    for (l, m), (v, H, e) in sorted(hechas.items(), key=lambda t: t[1][0]):          # gana la que más votos tiene
        antes = {t: (ok[t[0]].get(t[1]), G.get((t[1], t[2]))) for t in ((i, l, 1), (j, m, -1))}
        fija(H, [l], [m], v, e)
    G = {c: g for c, g in G.items()}

    # ── Las que no tienen pareja ──
    CON, SALE, texto = {}, [], []
    for k in (i, j):
        n, lado, S_ = otra[k], 1 if k == i else -1, mov[k]
        fx, fz, fd, fw = [], [], [], []
        for l in ok[k]:
            if tipo[l] == 2:
                continue
            pt = (ET[k] == l).nonzero(); pt = XY[pt[:, 0], pt[:, 1]][torch.randint(len(pt), (40,))]
            X1, X0 = pt @ G[(l, lado)].T, pt @ (S_ @ G0[l]).T
            z_ = 1 / (pt @ P[l]).clamp(min=1e-3)
            fx.append(pt[:, :2]); fz.append(z_.log()); fd.append((X1[:, :3] / X1[:, 3:] - X0[:, :3] / X0[:, 3:]) / z_[:, None]); fw.append(torch.full((40,), float(AREA[l]) ** 0.5))
        for l in mias[k]:
            if l in ok[k]:
                continue
            g = (S_ @ G0[l]).clone()
            pt = (ET[k] == l).nonzero()
            if fx and len(pt):
                pt = XY[pt[:, 0], pt[:, 1]]
                c_, zc = pt[:, :2].mean(0), (1 / (pt @ P[l]).clamp(min=1e-3)).log().median()
                X, Z_, D, W_ = torch.cat(fx), torch.cat(fz), torch.cat(fd), torch.cat(fw)
                w = W_ * (D.norm(dim=-1) < 0.25) * torch.exp(-((X - c_).norm(dim=-1) / 0.30) ** 2 - ((Z_ - zc) / 0.25) ** 2)
                g[:3, 2] += (D * w[:, None]).sum(0) / (w.sum() + 0.4)
            G[(l, lado)] = g
        for l in mias[k]:                                                           # un cuadro sin pareja se queda en su pared
            if tipo[l] == 2 and l not in ok[k] and (int(de[l]), lado) in G:
                G[(l, lado)] = G[(int(de[l]), lado)]
        # Contradicciones: la pieza queda delante de algo que la toma vecina ve despejado.
        ls = mias[k]
        M = torch.stack([Kmat[n] @ R[n] @ (G[(l, lado)][:3] - C[n][:, None] @ G[(l, lado)][3:]) for l in ls])
        fin = torch.einsum("lij,yxj->lyxi", torch.linalg.inv(M), torch.cat([RX, torch.ones(GH, GW, 1)], -1))
        fp = fin[..., :2] / torch.where(fin[..., 2:].abs() < 1e-6, torch.full_like(fin[..., 2:], 1e-6), fin[..., 2:])
        h1 = torch.cat([fp, torch.ones_like(fp[..., :1])], -1)
        g3 = torch.stack([G[(l, lado)][3] for l in ls])
        zv = torch.einsum("lj,lyxj->lyx", M[:, 2], h1) / torch.einsum("lj,lyxj->lyx", g3, h1).clamp(min=1e-4)
        dentro = (fp.abs() < 1).all(-1) & (zv > 0.02)
        dentro &= ET[k][((fp[..., 1] + 1) / 2 * DH).long().clamp(0, DH - 1), ((fp[..., 0] + 1) / 2 * DW).long().clamp(0, DW - 1)] == torch.tensor(ls)[:, None, None]
        zmin, gana = torch.where(dentro, zv, torch.full_like(zv, 1e6)).min(0)
        en = F.interpolate(ET[n][None, None].float(), size=(GH, GW), mode="nearest")[0, 0].long()
        zn = 1 / (P[en] * torch.cat([RX, torch.ones(GH, GW, 1)], -1)).sum(-1).clamp(min=1e-3)
        for r, l in enumerate(ls):
            g_ = (zmin < 1e5) & (gana == r)
            CON[(l, lado)] = float((g_ & (zmin < 0.88 * zn)).sum() / g_.sum()) if g_.sum() > 25 and l not in ok[k] and tipo[l] != 2 else 0.0
        fuera = {global_(k, t[:2]): t[3] for t in GUIAS.get("salir", {}).get(f"{k+1:02d}", []) if t[2] == ("siguiente" if k == i else "anterior")}
        malas = [l for l in ls if CON[(l, lado)] > 0.45 or l in fuera]
        juntas = {}
        tx, ty = 0.5 / f[n], 0.5 * RAZ / f[n]
        for l in malas:
            pt = (ET[k] == l).nonzero(); pt = XY[pt[:, 0], pt[:, 1]][torch.randint(len(pt), (240,))] @ G[(l, lado)].T
            Y = (pt[:, :3] / pt[:, 3:] - C[n]) @ R[n].T
            Y = Y[Y[:, 2] > 0.02]
            if len(Y) < 20:
                continue
            x_, y_, z_ = Y.T
            op = {"der": (1.1 * z_ * tx - x_).quantile(0.97), "izq": (-1.1 * z_ * tx - x_).quantile(0.03), "aba": ((1.1 - y0[n]) * z_ * ty - y_).quantile(0.97)}
            c0 = z_.median() * tx
            coste = {"der": op["der"] / c0, "izq": -op["izq"] / c0, "aba": 1.3 * op["aba"] / c0}
            sal = fuera.get(l) or min(coste, key=lambda c_: float(coste[c_]))
            if l in fuera:
                juntas.setdefault(sal, []).append((l, float(op[sal])))
                continue
            if coste[sal] > 0.85:
                continue
            v = torch.zeros(3); v[1 if sal == "aba" else 0] = op[sal]
            g_ = G[(l, lado)].clone(); g_[:3] += (R[n].T @ v)[:, None] @ g_[3][None]
            G[(l, lado)] = g_; CON[(l, lado)] = 0.0
            SALE.append(f"{l - mias[k][0]}({k+1:02d}->{n+1:02d} {sal})")
        for sal, grupo in juntas.items():
            v = torch.zeros(3); v[1 if sal == "aba" else 0] = max((o for _, o in grupo), key=abs)
            for l, _ in grupo:
                g_ = G[(l, lado)].clone(); g_[:3] += (R[n].T @ v)[:, None] @ g_[3][None]
                G[(l, lado)] = g_; CON[(l, lado)] = 0.0
                SALE.append(f"{l - mias[k][0]}({k+1:02d}->{n+1:02d} {sal}, guia)")
        cub = sum(float(AREA[l]) for l in ok[k])
        err = torch.tensor([ok[k][l][1] for l in ok[k]] or [99.0])
        texto.append(f"{len(ok[k]):2d}/{len(ls):2d} {100*cub:3.0f}% {err.median():4.1f} (max {err.max():4.1f})")
    quedan = [f"{l - mias[k][0]}({k+1:02d})" for k in (i, j) for l in mias[k] if CON[(l, 1 if k == i else -1)] > 0.45]
    lista = " ".join(f"{l - BASE[i]}>{v[2] - BASE[j]}" for l, v in sorted(ok[i].items()) if v[0] < 1e8)
    casadas = [(i, l, v[2]) for l, v in ok[i].items()] + [(i, v[2], m) for m, v in ok[j].items()]
    return G, CON, casadas, f" {i+1:02d}-{j+1:02d} | {'  |  '.join(texto)}  | rigido {rig.median():4.1f}/{rig.quantile(0.8):4.1f}\n        {lista}\n        {' '.join(notas)}\n        salen: {' '.join(SALE)}   se retiran: {' '.join(quedan)}"


if __name__ == "__main__":
    t0 = time.time()
    print("pareja | ida: piezas casadas, imagen que cubren, error mediano en px | vuelta | error del movimiento rigido")
    G, CON, PAR = {}, {}, []
    pedidas = [int(v) - 1 for v in sys.argv[1].split(",")] if len(sys.argv) > 1 else list(range(N - 1))
    if len(sys.argv) > 1:                                                             # el resto se conserva
        v_ = np.load(TRABAJO / "uniones.npz")
        G = {(l, d_): torch.tensor(v_["G"][l, 1 if d_ < 0 else 2]) for l in range(K) for d_ in (-1, 1)}
        CON = {(l, d_): float(v_["contra"][l, 0 if d_ < 0 else 1]) for l in range(K) for d_ in (-1, 1)}
        PAR = [tuple(t) for t in v_["pares"].tolist() if t[0] not in pedidas]
    with ProcessPoolExecutor(5) as ej:
        for g_, c_, p_, texto in ej.map(pareja, pedidas):
            G.update(g_); CON.update(c_); PAR += p_
            print(texto, flush=True)
    ant = torch.stack([G.get((l, -1), G0[l]) for l in range(K)])
    sig = torch.stack([G.get((l, 1), G0[l]) for l in range(K)])
    np.savez_compressed(TRABAJO / "uniones.npz", G=torch.stack([G0, ant, sig], 1).numpy(), P=P.numpy(), dueno=dueno.numpy(), tipo=tipo.numpy(), de=de.numpy(),
                        R=R.numpy(), C=C.numpy(), f=f.numpy(), y0=y0.numpy(), Kinv=Kinv.numpy(), altura=d["altura"], pares=np.array(PAR, np.int32).reshape(-1, 3),
                        contra=np.array([[CON.get((l, d_), 0.0) for d_ in (-1, 1)] for l in range(K)], np.float32))
    print(f"{time.time()-t0:.0f}s")
