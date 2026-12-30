"""Etapa 4a. Cada toma dividida en piezas: paredes, suelo, puertas, muebles y objetos.

Parte de las siluetas de SAM (02b) y de la profundidad (01), puesta a la escala de
las cámaras (03):
  * lo que sobresale por delante del fondo y no es plano (sillas, plantas, taburetes)
    es un «objeto» y viaja entero;
  * las siluetas coplanares se juntan en una sola superficie;
  * los cuadros, rótulos y enchufes quedan como piezas «adheridas» a su pared.

Guarda `piezas/NN.npz`: e (pieza de cada píxel), P (1/z = P·(x, y, 1)), clase
(0 vertical, 1 horizontal, 2 libre), tipo (0 superficie, 1 objeto, 2 adherida), padre.

    python 04a_piezas.py [tomas separadas por comas]
"""
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn.functional as F

from comun import ALTO, ANCHO, TRABAJO, ruta_toma, tomas

dev = "cuda"
N, RAZ, MAXP = len(tomas()), ALTO / ANCHO, 60
HM, WM = 574, 1008
cam = np.load(TRABAJO / "camaras.npz")
esc = np.load(TRABAJO / "escala.npz") if (TRABAJO / "escala.npz").exists() else None
cfg = json.loads((Path(__file__).parent / "guias.json").read_text(encoding="utf-8"))
malla = lambda w, h: torch.stack(torch.meshgrid((torch.arange(w, device=dev) + 0.5) / w * 2 - 1, (torch.arange(h, device=dev) + 0.5) / h * 2 - 1, indexing="xy") + (torch.ones(h, w, device=dev),), -1)
XYM = malla(WM, HM).reshape(-1, 3)


def caja(x, r):
    k = 2 * r + 1
    return F.avg_pool2d(F.pad(x, (r, r, r, r), mode="replicate"), k, 1)


def guiado(g, c, r, eps):
    mg, mc = caja(g, r), caja(c, r)
    a = (caja(g * c, r) - mg * mc) / (caja(g * g, r) - mg * mg + eps)
    return caja(a, r) * g + caja(mc - a * mg, r)


def ajustes(lab, n, q, y0, peso, XY=XYM):
    """Plano vertical, horizontal y libre de cada etiqueta a la vez. lab, q: planos (M). Devuelve P (n,3,3) y error (n,3)."""
    s = (lab >= 0) & (peso > 0)
    l, x, d, p0 = lab[s], XY[s], q[s], peso[s]
    cols = (torch.tensor([1, 0, 1.0], device=dev), None, torch.ones(3, device=dev))
    P, E = torch.zeros(n, 3, 3, device=dev), torch.full((n, 3), 9.0, device=dev)
    num = torch.zeros(n, device=dev).index_add_(0, l, p0).clamp(min=1e-6)
    for c in range(3):
        A = torch.stack([x[:, 1] - y0, x[:, 1] * 0, x[:, 1] * 0], -1) if c == 1 else x * cols[c]
        w = p0.clone()
        for _ in range(12):
            Aw = A * (w / d ** 2)[:, None]
            M = torch.zeros(n, 9, device=dev).index_add_(0, l, (A[:, :, None] * Aw[:, None]).reshape(-1, 9)).reshape(n, 3, 3)
            v = torch.zeros(n, 3, device=dev).index_add_(0, l, Aw * d[:, None])
            dg = M.diagonal(dim1=1, dim2=2)
            # Las siluetas estrechas no determinan la inclinación: se frena hacia «de frente».
            M = M + torch.diag_embed(torch.stack([dg[:, 2] * 2e-4, dg[:, 2] * 2e-4, dg[:, 2] * 0], -1)) + torch.eye(3, device=dev) * 1e-7 * dg.sum(1)[:, None, None].clamp(min=1e-9)
            p = torch.linalg.solve(M, v[..., None])[..., 0]
            r = (A * p[l]).sum(-1) / d - 1
            w = p0 / (1 + (r / 0.03) ** 2)
        E[:, c] = torch.zeros(n, device=dev).index_add_(0, l, p0 * r.abs().clamp(max=0.25)) / num
        P[:, c] = torch.stack([p[:, 0] * 0, p[:, 0], -p[:, 0] * y0], -1) if c == 1 else p
        if c == 1:
            E[p[:, 0].abs() < 1e-5, c] = 9
    return P, E, num


def elegir(P, E, num, estrecho):
    """Prefiere vertical u horizontal; un plano libre tiene que ganar con claridad y ser grande."""
    e = E.clone()
    e[:, 1] = e[:, 1] * torch.where(num > 0.01 * WM * HM, 1.05, 1.3) + 0.002
    e[:, 2] = torch.where((num > 0.012 * WM * HM) & (E[:, :2].amin(1) > 0.035), e[:, 2] * 1.6 + 0.004, torch.full_like(e[:, 2], 9.0))
    c = e.argmin(1)
    c = torch.where(estrecho & (c != 1), 0, c)
    i = torch.arange(len(P), device=dev)
    return P[i, c], E[i, c], c


def retoques(k, en, PP, clases, tipo, padre, qf, y0, peso):
    """Correcciones anotadas en guias.json, siempre sobre la pieza que hay bajo el punto (x, y):
    «cortar» [x, y, "x"|"y", valor] o [x, y, "caja", [x0, y0, x1, y1]], «unir» [[x, y], …],
    «adherir» [x, y, [x0, y0, x1, y1]], «objeto» [x, y] y «tarjeta» [x, y, [[x, y], …]]: todo lo
    que hay dentro del contorno, sea de la pieza que sea, pasa a ser una lámina de frente a la
    distancia de la que hay bajo el punto (la pata de una mesa con lo que se ve a través)."""
    g = cfg.get("piezas", {}).get(f"{k+1:02d}", {})
    PP, clases, tipo, padre = list(PP), list(clases), list(tipo), list(padre)
    en_ = lambda p: int(en[min(int(p[1] * ALTO), ALTO - 1), min(int(p[0] * ANCHO), ANCHO - 1)])
    iy, ix = (torch.arange(HM) * ALTO / HM + 0.5).long().numpy(), (torch.arange(WM) * ANCHO / WM + 0.5).long().numpy()

    def rehacer(j, tarjeta=False):
        lf = torch.tensor(en[np.ix_(iy, ix)].astype(np.int64), device=dev).flatten()
        P3, E3, num = ajustes(torch.where(lf == j, 0, -1), 1, qf, y0, peso)
        p, _, c = elegir(P3, E3, num, num < (1 if tarjeta else 0.0016) * WM * HM)
        if tarjeta:
            p, c = P3[:, 0], c * 0
        PP[j], clases[j] = p[0], int(c[0])

    for x, y, contorno in g.get("tarjeta", []):
        j, n, lado = en_((x, y)), len(PP), np.zeros(en.shape, np.uint8)
        cv2.fillPoly(lado, [np.round(np.array(contorno) * [ANCHO, ALTO]).astype(np.int32)], 1)
        en[(en == j) & (lado > 0)] = n
        PP.append(PP[j]); clases.append(0); tipo.append(1); padre.append(-1)
        rehacer(n, True)
        en[lado > 0] = n
    for x, y, eje, v in g.get("cortar", []):
        j, n = en_((x, y)), len(PP)
        lado = np.zeros(en.shape, bool)
        if eje == "x":
            lado[:, int(v * ANCHO):] = True
        elif eje == "caja":
            lado[int(v[1] * ALTO):int(v[3] * ALTO), int(v[0] * ANCHO):int(v[2] * ANCHO)] = True
        else:
            lado[int(v * ALTO):] = True
        en[(en == j) & lado] = n
        for h in range(n):                                                       # los cuadros siguen a su trozo de pared
            if padre[h] == j and lado[en == h].mean() > 0.5:
                padre[h] = n
        PP.append(PP[j]); clases.append(clases[j]); tipo.append(tipo[j]); padre.append(padre[j])
        rehacer(j); rehacer(n)
    for grupo in g.get("unir", []):
        js = [en_(p) for p in grupo]
        for j in js[1:]:
            en[en == j] = js[0]
            padre = [js[0] if a == j else a for a in padre]
        if tipo[js[0]] == 2:
            tipo[js[0]], padre[js[0]] = 0, -1
        rehacer(js[0])
    for x, y, (x0, y0_, x1, y1) in g.get("adherir", []):                         # mismo plano que su pieza, pero encaja por su cuenta
        j, lado = en_((x, y)), np.zeros(en.shape, bool)
        lado[round(y0_ * ALTO):round(y1 * ALTO), round(x0 * ANCHO):round(x1 * ANCHO)] = True
        en[(en == j) & lado] = len(PP)
        PP.append(PP[j]); clases.append(clases[j]); tipo.append(2); padre.append(j)
    for p in g.get("objeto", []):
        j = en_(p); tipo[j], padre[j] = 1, -1
        rehacer(j, True)
    for h in range(len(PP)):
        if padre[h] >= 0:
            PP[h], clases[h] = PP[padre[h]], clases[padre[h]]
    return torch.stack(PP), clases, tipo, padre


def aplomar(en, clases, tipo, npz, r=14):
    """Con la cámara a nivel, los cantos verticales de paredes y marcos son verticales: se enderezan los que casi lo están."""
    ys, xs = np.nonzero(en[:, :-1] != en[:, 1:])
    izq, der = en[ys, xs].astype(int), en[ys, xs + 1].astype(int)
    for l in np.unique(izq * 256 + der):
        j, q = divmod(int(l), 256)
        if j >= npz or q >= npz or tipo[j] or tipo[q] or clases[j] or clases[q]:
            continue
        m = (izq == j) & (der == q)
        y, x = ys[m], xs[m]
        c = int(np.median(x))
        cerca = np.abs(x - c) < r
        if cerca.sum() < 0.22 * en.shape[0] or abs(np.polyfit(y[cerca], x[cerca], 1)[0]) * np.ptp(y[cerca]) > 9:
            continue
        # Tramos de filas donde el canto existe; los huecos cortos (un tirador, una bisagra) también se enderezan.
        filas = np.zeros(en.shape[0], np.uint8); filas[y[cerca]] = 1
        filas = cv2.morphologyEx(filas[:, None], cv2.MORPH_CLOSE, np.ones((41, 1), np.uint8))[:, 0] > 0
        a, b = max(c - r, 0), min(c + r + 1, en.shape[1])
        banda = en[:, a:b].copy()
        col = np.arange(a, b)[None] <= c
        banda[filas[:, None] & col & (banda == q)] = j
        banda[filas[:, None] & ~col & (banda == j)] = q
        en[:, a:b] = banda
    return en


def piezas(k):
    y0, dv = float(cam["y0"][k]), dev
    m = np.unpackbits(np.load(TRABAJO / "segmentos" / f"{k+1:02d}.npz")["m"], axis=-1)[:, :, :ANCHO]
    m = torch.tensor(m, device=dev).float()
    m = torch.cat([caja(t[:, None], 3)[:, 0] > 0.5 for t in m.split(24)])
    z = torch.tensor(esc["z"][k], device=dev).float()
    im = cv2.imread(str(ruta_toma(k + 1)))
    gris = torch.tensor(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), device=dev).float()[None, None] / 255
    chico = lambda t: F.interpolate(t.float()[:, None], size=(HM, WM), mode="bilinear", align_corners=False)[:, 0] > 0.5

    # ── Objetos: por delante de lo que los rodea en casi todo su contorno ──
    mc = chico(m)
    area = mc.flatten(1).float().mean(1)
    cand = []
    for i in range(len(mc)):
        if not (0.0012 < area[i] < 0.09):
            continue
        a = mc[i][None, None].float()
        dentro, fuera = caja(a * z, 4) / caja(a, 4).clamp(min=1e-3), caja((1 - a) * z, 5) / caja(1 - a, 5).clamp(min=1e-3)
        anillo = (F.max_pool2d(a, 5, 1, 2) > 0) & (a < 0.5)
        anillo[..., :3, :] = anillo[..., -3:, :] = False; anillo[..., :3] = anillo[..., -3:] = False
        if anillo.sum() < 40:
            continue
        frac = ((fuera / dentro)[anillo] > 1.05).float().mean()
        zs = z[mc[i]]
        fondo_ = zs.quantile(0.9) / zs.quantile(0.1)
        if frac > 0.52 and fondo_ < (1.45 if area[i] < 0.02 else 1.22):
            cand.append((i, float(frac), float(fondo_)))
    lab_sup = torch.full((ALTO, ANCHO), -1, dtype=torch.long, device=dev)
    for i in range(len(m)):
        lab_sup[m[i]] = i
    objeto = torch.zeros((ALTO, ANCHO), dtype=torch.long, device=dev)
    n_obj = 0
    for caja_ in cfg.get("objetos", {}).get(f"{k+1:02d}", []):                     # indicados a mano: [x, y] dentro, o caja [x0, y0, x1, y1]
        mm = torch.tensor(np.unpackbits(np.load(TRABAJO / "segmentos" / f"{k+1:02d}_objetos.npz")["m"], axis=-1)[:, :, :ANCHO], device=dev).bool()
        for t in mm:
            n_obj += 1; objeto[t & (objeto == 0)] = n_obj
        break
    for i, fr, fo in cand:                                                       # de mayor a menor
        libre = m[i] & (objeto == 0)
        if libre.sum() > 0.6 * m[i].sum():
            n_obj += 1; objeto[libre] = n_obj

    # ── Resto de siluetas, sin partes sueltas ──
    lab = np.where(objeto.cpu().numpy() > 0, -2, lab_sup.cpu().numpy()).astype(np.int32)
    sal, n = np.full(lab.shape, -1, np.int32), 0
    for l in [-1] + sorted(set(np.unique(lab)) - {-1, -2}):
        q = (lab == l).astype(np.uint8)
        # Las rendijas de unos píxeles entre siluetas no deben unir cosas distintas.
        q = cv2.morphologyEx(q, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9) if l == -1 else (5, 5)))
        ys, xs = np.nonzero(q.any(1))[0], np.nonzero(q.any(0))[0]
        if not len(ys):
            continue
        rec = (slice(ys[0], ys[-1] + 1), slice(xs[0], xs[-1] + 1))
        nc, com, st, _ = cv2.connectedComponentsWithStats(q[rec], connectivity=4)
        for v in range(1, nc):
            if st[v, 4] > 350:
                sal[rec][com == v] = n; n += 1
    ob = objeto.cpu().numpy()
    n_sup = n
    for v in range(1, n_obj + 1):
        if (ob == v).sum() > 200:
            sal[ob == v] = n; n += 1
    es_obj = np.arange(n) >= n_sup
    _, prox = cv2.distanceTransformWithLabels((sal < 0).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    tabla = np.zeros(prox.max() + 1, np.int32); tabla[prox[sal >= 0]] = sal[sal >= 0]
    L = torch.tensor(np.where(sal < 0, tabla[prox], sal), device=dev).long()

    # ── Plano de cada silueta ──
    Lc = L[(torch.arange(HM, device=dev) * ALTO / HM + 0.5).long()][:, (torch.arange(WM, device=dev) * ANCHO / WM + 0.5).long()]
    borde = F.max_pool2d((Lc[None, None].float() != -F.max_pool2d(-Lc[None, None].float(), 3, 1, 1)).float() + (Lc[None, None].float() != F.max_pool2d(Lc[None, None].float(), 3, 1, 1)).float(), 3, 1, 1)[0, 0] > 0
    lf, qf = Lc.flatten(), (1 / z).flatten()
    peso = torch.where(borde.flatten(), 0.02, 1.0)
    P3, E3, num = ajustes(lf, n, qf, y0, peso)
    cont = torch.bincount(lf, minlength=n).float()
    obj_t = torch.tensor(es_obj, device=dev)
    P, E, C = elegir(P3, E3, num, cont < 0.0016 * WM * HM)

    fo = float(cam["f"][k]) * 2

    def orientacion(l, pr, x, PG, err, G_):
        """Ángulo en planta de cada superficie vertical y cuánto se puede dudar de él."""
        t = torch.zeros(G_, device=dev).index_add_(0, l, pr).clamp(min=1e-6)
        cx = torch.zeros(G_, device=dev).index_add_(0, l, pr * x[:, 0]) / t
        dx = (torch.zeros(G_, device=dev).index_add_(0, l, pr * (x[:, 0] - cx[l]) ** 2) / t).sqrt().clamp(min=1e-3)
        return torch.atan2(PG[:, 0] * fo, PG[:, 2]), torch.atan(1.6 * err.clamp(min=0.007) * fo / dx)
    # ── Crecimiento: siluetas coplanares ──
    vec, largo = torch.zeros(n, n, dtype=torch.bool, device=dev), torch.zeros(n * n, device=dev)
    for dy, dx in ((0, 1), (1, 0), (0, 4), (4, 0)):
        a, b = Lc[:HM - dy, :WM - dx].flatten(), Lc[dy:, dx:].flatten()
        vec[a, b] = True; vec[b, a] = True
        largo.index_add_(0, a * n + b, (a != b).float()); largo.index_add_(0, b * n + a, (a != b).float())
    largo = largo.reshape(n, n)
    grupo = torch.full((n,), -1, device=dev)
    orden = [int(i) for i in cont.argsort(descending=True) if not obj_t[i]]
    planos, clases, tipo, padre = [], [], [], []
    ang0, duda0 = orientacion(lf, peso, XYM, P3[:, 0], E3[:, 0], n)
    errj = lambda p, s: torch.zeros(n, device=dev).index_add_(0, lf, peso * ((XYM @ p) / qf - 1).abs().clamp(max=0.25)) / num
    for i in orden:
        if grupo[i] >= 0 or cont[i] < 0.004 * WM * HM or E[i] > 0.05:
            continue
        g = len(planos)
        p, c = P[i], int(C[i])
        dentro = torch.zeros(n, dtype=torch.bool, device=dev); dentro[i] = True
        for _ in range(7):
            e = errj(p, None)
            toca = vec[dentro].any(0)
            propio = E3[torch.arange(n, device=dev), C]
            ok = (grupo < 0) & ~obj_t & (((e < 0.026) & toca) | (e < 0.012)) & (e < 1.9 * propio + 0.013)
            if c == 0:
                ok &= (ang0 - torch.atan2(p[0] * fo, p[2])).abs() < 0.28 + duda0
            # Una silueta con inclinación propia clara y distinta no se absorbe.
            ok &= ~((cont > 0.006 * WM * HM) & (C != c) & (E < 0.6 * e))
            nuevo = ok | dentro
            if (nuevo == dentro).all():
                break
            dentro = nuevo
            Pg, Eg, ng = ajustes(torch.where(dentro[lf], 0, -1), 1, qf, y0, peso)
            p = Pg[0, c]
        grupo[dentro] = g
        planos.append(p); clases.append(c); tipo.append(0); padre.append(-1)
    # Las que sobran: objetos, tarjetas y motas.
    resto = [int(i) for i in cont.argsort(descending=True) if grupo[i] < 0]
    for i in resto:
        if cont[i] < 90 and not obj_t[i]:
            continue
        grupo[i] = len(planos)
        planos.append(P[i]); clases.append(int(C[i])); tipo.append(1 if obj_t[i] else 0); padre.append(-1)

    # ── Fusión: tablas de una misma pared, trozos de un mismo suelo ──
    vivos, visto = set(range(len(planos))), {}
    ralo = (torch.arange(HM * WM, device=dev).reshape(HM, WM)[1::4, 1::4]).flatten()          # basta una muestra
    lr, qr_, pr_, xr = lf[ralo], qf[ralo], peso[ralo], XYM[ralo]
    for _ in range(60):
        g_px = torch.where(grupo[lr] >= 0, grupo[lr], -1)
        G_ = len(planos)
        tam = torch.zeros(G_, device=dev).index_add_(0, g_px[g_px >= 0], pr_[g_px >= 0]).clamp(min=1e-6)
        PG = torch.stack(planos)
        dd_ = g_px >= 0
        propio = torch.zeros(G_, device=dev).index_add_(0, g_px[dd_], pr_[dd_] * ((xr[dd_] * PG[g_px[dd_]]).sum(-1) / qr_[dd_] - 1).abs().clamp(max=0.25)) / tam
        i_, j_ = vec.nonzero().T
        gi, gj = grupo[i_], grupo[j_]
        v = (gi >= 0) & (gj >= 0) & (gi != gj)
        junto = torch.zeros(G_ * G_, device=dev).index_add_(0, gi[v] * G_ + gj[v], largo[i_[v], j_[v]]).reshape(G_, G_)
        px_ = torch.bincount(g_px[g_px >= 0], minlength=G_).float() * 16
        toca = junto > 0.35 * torch.minimum(px_[:, None], px_[None]).sqrt()
        ang_, duda = orientacion(g_px[dd_], pr_[dd_], xr[dd_], PG, propio, G_)
        pares, tl, pl_ = [], tam.tolist(), propio.tolist()
        for x, y in toca.nonzero().tolist():
            if x >= y or tipo[x] == 1 or tipo[y] == 1 or clases[x] != clases[y]:
                continue
            if clases[x] == 0 and abs(float(ang_[x] - ang_[y])) > 0.30 + float(duda[x] + duda[y]):
                continue
            llave = (x, y, round(tl[x], 1), round(tl[y], 1))
            if llave not in visto:
                m_ = (g_px == x) | (g_px == y)
                es_y = g_px[m_] == y
                Pg = ajustes(torch.zeros(int(m_.sum()), dtype=torch.long, device=dev), 1, qr_[m_], y0, pr_[m_], xr[m_])[0][0, clases[x]]
                r = ((xr[m_] @ Pg) / qr_[m_] - 1).abs().clamp(max=0.25) * pr_[m_]
                ex, ey = float(r[~es_y].sum() / tam[x]), float(r[es_y].sum() / tam[y])
                # se admite si ninguno de los dos empeora de forma apreciable
                visto[llave] = (max(ex - pl_[x], ey - pl_[y]), max(ex, ey), Pg)
            coste, peor, Pg = visto[llave]
            if coste < 0.009 and peor < 0.055:
                pares.append((coste, x, y, Pg))
        if not pares:
            break
        usados_ = set()
        for coste, x, y, p in sorted(pares, key=lambda t: t[0]):
            if x in usados_ or y in usados_:
                continue
            usados_ |= {x, y}
            if tam[y] > tam[x]:
                x, y = y, x
            grupo[grupo == y] = x; planos[x] = p; vivos.discard(y)
    vivos = sorted(vivos)
    if len(vivos) > MAXP - 12:                                                   # demasiadas: caen las menores
        tam_ = {g: float((grupo[lf] == g).sum()) for g in vivos}
        for g in sorted(vivos, key=lambda g: tam_[g])[:len(vivos) - (MAXP - 12)]:
            if tipo[g] != 1:
                grupo[grupo == g] = -1; vivos.remove(g)
    renum = torch.full((len(planos),), -1, device=dev); renum[torch.tensor(vivos, device=dev)] = torch.arange(len(vivos), device=dev)
    grupo = torch.where(grupo >= 0, renum[grupo.clamp(min=0)], grupo)
    planos, clases, tipo, padre = ([v[g] for g in vivos] for v in (planos, clases, tipo, padre))
    PP = torch.stack(planos)
    for i in [int(i) for i in (grupo < 0).nonzero()[:, 0]]:                      # motas: a la vecina más parecida en distancia
        s = lf == i
        cerca = torch.unique(grupo[vec[i]]); cerca = cerca[cerca >= 0]
        if len(cerca) == 0:
            cerca = torch.arange(len(planos), device=dev)
        e = ((XYM[s] @ PP[cerca].T) / qf[s][:, None] - 1).abs().clamp(max=0.5).mean(0)
        grupo[i] = cerca[e.argmin()]
    e = grupo[L]

    # ── Remate a resolución completa: los bordes se pegan a los de la imagen ──
    npz = len(planos)
    mejor, ef = torch.full((ALTO, ANCHO), -1e9, device=dev), torch.zeros((ALTO, ANCHO), dtype=torch.long, device=dev)
    for a in range(0, npz, 16):
        uno = torch.stack([(e == j).float() for j in range(a, min(a + 16, npz))])[:, None]
        v, j = guiado(gris, uno, 4, 6e-4)[:, 0].max(0)
        ef, mejor = torch.where(v > mejor, j + a, ef), torch.maximum(v, mejor)
    en = ef.cpu().numpy().astype(np.uint8)
    suelta = np.zeros_like(en)
    for j in range(npz):
        nc, com, st, _ = cv2.connectedComponentsWithStats((en == j).astype(np.uint8), connectivity=4)
        for v in range(1, nc):
            if st[v, 4] < 140:
                suelta[com == v] = 1
    if suelta.any():
        _, prox = cv2.distanceTransformWithLabels(suelta, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
        tabla = np.zeros(prox.max() + 1, np.uint8); tabla[prox[suelta == 0]] = en[suelta == 0]
        en = np.where(suelta == 1, tabla[prox], en)
    # Las rendijas (trazos finos rodeados casi por completo de una sola pieza) pasan a esa pieza.
    for _ in range(2):
        for j in np.unique(en):
            if j < npz and tipo[j] == 1:
                continue
            q = (en == j).astype(np.uint8)
            nc, com, st, _c = cv2.connectedComponentsWithStats(q, connectivity=4)
            grueso = cv2.distanceTransform(q, cv2.DIST_L2, 3)
            for v in range(1, nc):
                x0, y0_, w, h, ar = st[v]
                r = (slice(max(y0_ - 3, 0), y0_ + h + 3), slice(max(x0 - 3, 0), x0 + w + 3))
                qq = com[r] == v
                if ar > 9000 or grueso[r][qq].max() > 5.0:
                    continue
                al = (cv2.dilate(qq.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0) & ~qq
                cu = np.bincount(en[r][al], minlength=npz)
                g = int(cu.argmax())
                if g != j and cu[g] > 0.62 * cu.sum() and tipo[g] != 1:
                    en[r][qq] = g
    en = aplomar(en, clases, tipo, npz)
    # ── Islas: cuadros, rótulos, rejillas. Comparten plano con su pared pero encajan por su cuenta ──
    lab3 = cv2.cvtColor(im, cv2.COLOR_BGR2LAB).astype(np.float32)
    ocupado = np.zeros(en.shape, bool)
    planos = list(PP)
    ma = m.flatten(1).float().mean(1).cpu().numpy()
    for i in range(len(m)):
        if not (0.00035 < ma[i] < 0.02) or len(planos) >= MAXP:
            continue
        q = m[i].cpu().numpy()
        ys, xs = np.nonzero(q)
        a0, a1, b0, b1 = max(ys.min() - 9, 0), ys.max() + 10, max(xs.min() - 9, 0), xs.max() + 10
        r = (slice(a0, a1), slice(b0, b1))
        qr = q[r].astype(np.uint8)
        h, w = ys.max() - ys.min() + 1, xs.max() - xs.min() + 1
        if max(h, w) / min(h, w) > 5.5 or q.sum() / (h * w) < 0.42 or min(ys.min(), xs.min()) < 3 or ys.max() > ALTO - 4 or xs.max() > ANCHO - 4:
            continue
        g = np.bincount(en[r][qr > 0]).argmax()
        anillo = (cv2.dilate(qr, np.ones((13, 13), np.uint8)) > 0) & (cv2.dilate(qr, np.ones((5, 5), np.uint8)) == 0)
        if g >= npz or tipo[g] == 1 or (en[r][qr > 0] == g).mean() < 0.85 or (en[r][anillo] == g).mean() < 0.80 or ocupado[r][qr > 0].mean() > 0.3:
            continue
        dc = np.abs(lab3[r][qr > 0].mean(0) - lab3[r][anillo].mean(0)).sum() + 0.6 * np.abs(lab3[r][qr > 0].std(0) - lab3[r][anillo].std(0)).sum()
        if dc < 26:
            continue
        en[r][(qr > 0) & (en[r] == g)] = len(planos); ocupado[r] |= qr > 0
        planos.append(PP[g]); clases.append(clases[g]); tipo.append(2); padre.append(int(g))
    PP = torch.stack(planos)
    PP, clases, tipo, padre = retoques(k, en, PP, clases, tipo, padre, qf, y0, peso)
    usados = np.unique(en).astype(np.int64)
    nuevo = np.zeros(256, np.uint8); nuevo[usados] = np.arange(len(usados))
    pa = np.array(padre)[usados]
    return nuevo[en], PP[usados].cpu().numpy(), np.array(clases)[usados], np.array(tipo)[usados], np.where(pa >= 0, nuevo[np.maximum(pa, 0)].astype(int), -1)


if __name__ == "__main__":
    t0 = time.time()
    (TRABAJO / "piezas").mkdir(exist_ok=True)
    for k in [int(v) - 1 for v in sys.argv[1].split(",")] if len(sys.argv) > 1 else range(N):
        e, P, c, t, p = piezas(k)
        np.savez_compressed(TRABAJO / "piezas" / f"{k+1:02d}.npz", e=e, P=P, clase=c, tipo=t, padre=p)
        print(f"{k+1:02d}: {len(P)} ({(t == 1).sum()} objetos, {(t == 2).sum()} islas, {(c == 1).sum()} horiz, {(c == 2).sum()} libres) {time.time()-t0:.0f}s", flush=True)
