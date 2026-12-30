"""Etapa 6. Qué se ve y qué hay detrás.

La primera capa es el mapa de piezas de cada toma (04a). La segunda contiene lo que
la toma no enseña: la superficie que continúa detrás de cada mueble y más allá de
los bordes de la fotografía. Su color lo pinta LaMa (Apache 2.0), superficie a
superficie: se quita lo que hay delante y se completa con lo que se ve alrededor.

    python 06_mapas.py [tomas separadas por comas]
"""
import sys
import time

import cv2
import numpy as np
import torch
import torch.nn.functional as F

from comun import ALTO, ANCHO, FONDO, MODELOS, TRABAJO, delanteras, ruta_toma, tomas

dev = "cuda"
N = len(tomas())
u = np.load(TRABAJO / "uniones.npz")
dueno, tipo, de = u["dueno"], u["tipo"], u["de"]
# Qué tapa a qué lo dice la profundidad de la propia foto (04a). La de las uniones acerca o aleja
# cada pieza para que case con la foto vecina, y con ella una silla puede quedar pegada a la cortina.
P = np.concatenate([np.load(TRABAJO / "piezas" / f"{k+1:02d}.npz")["P"] for k in range(N)]).astype(u["P"].dtype)
CW, CH, (MX, MY) = *FONDO["tam"], FONDO["margen"]
xs, ys = ((np.arange(CW) + 0.5) / CW * 2 - 1) * (1 + 2 * MX), ((np.arange(CH) + 0.5) / CH * 2 - 1) * (1 + 2 * MY)
XC = np.stack([*np.meshgrid(xs, ys), np.ones((CH, CW))], -1).astype(np.float32)
IX, IY = np.floor((xs + 1) / 2 * ANCHO).astype(int), np.floor((ys + 1) / 2 * ALTO).astype(int)
fx, fy = (IX >= 0) & (IX < ANCHO), (IY >= 0) & (IY < ALTO)
DENTRO = fy[:, None] & fx[None]


def primera(k, ids):
    """Lo que está delante gana un píxel: así no deja un cerco de su color sobre el fondo."""
    e = torch.tensor(np.load(TRABAJO / "piezas" / f"{k+1:02d}.npz")["e"].astype(np.int64), device=dev)
    XY = torch.stack(torch.meshgrid((torch.arange(ANCHO, device=dev) + 0.5) / ANCHO * 2 - 1, (torch.arange(ALTO, device=dev) + 0.5) / ALTO * 2 - 1, indexing="xy") + (torch.ones(ALTO, ANCHO, device=dev),), -1)
    zf = 1 / (torch.tensor(P[ids], device=dev)[e] * XY).sum(-1).clamp(min=1e-3)
    for _ in range(2):
        vec = F.unfold(F.pad(torch.stack([e.float(), zf])[None], (1, 1, 1, 1), mode="replicate"), 3)[0].reshape(2, 9, ALTO, ANCHO)
        zm, q = vec[1].min(0)
        s = zm < zf * 0.92
        e, zf = torch.where(s, vec[0].gather(0, q[None])[0].long(), e), torch.where(s, zm, zf)
    return e.cpu().numpy().astype(np.uint8)


def cantos(mio, invj, inv1):
    """Rectángulo (x0, x1, y0, y1) del que no pasa una superficie. Un canto junto al que se ve algo más
    lejano es su final de verdad; donde lo tapa algo más cercano, o lo corta la foto, la superficie sigue."""
    limite = []
    for m, a, b, d in ((mio, invj, inv1, DENTRO), (mio.T, invj.T, inv1.T, DENTRO.T)):
        largo = m.shape[1]
        filas = np.nonzero(m.any(1))[0]
        for sentido, borde in ((-1, m[filas].argmax(1)), (1, largo - 1 - m[filas][:, ::-1].argmax(1))):
            fuera = borde + sentido
            v = (fuera >= 0) & (fuera < largo)
            v[v] = d[filas[v], fuera[v]]
            v[v] = b[filas[v], fuera[v]] <= a[filas[v], fuera[v]] * 1.1
            final = v.sum() > max(8, 0.2 * len(filas))
            limite.append(np.percentile(borde[v], 50 + 45 * sentido) + 8 * sentido if final else sentido * 1e6)
    return limite


def asoman(k, ids, e1, marcos):
    """Por pieza y punto, si pasaría por delante de lo que ahí se ve: en la propia toma, y al andar hacia una vecina."""
    p, delante = XC[2::4, 2::4], np.maximum(e1, 0)[None, 2::4, 2::4]
    frente = np.where(np.isin(delante, marcos), 1.4, 1.0)                         # los marcos los dibuja la web como si estuvieran 1,4 veces más cerca

    def relacion(sentido, vecina, s):
        M = u["G"][ids, 0] * (1 - s) + u["G"][ids, sentido] * s
        q = np.einsum("lab,yxb->lyxa", M, p)
        d = np.linalg.norm(q[..., :3] / q[..., 3:] - (u["C"][k] * (1 - s) + u["C"][vecina] * s), axis=-1)
        return d / np.take_along_axis(d, delante, 0) * frente

    # La web dibuja esta capa un 3,5 % más lejos: en la propia toma, con eso basta para que nada la tape.
    quieta = relacion(0, k, 0) < 0.975
    andando = quieta.copy()
    for sentido, vecina in ((1, k - 1), (2, k + 1)):
        for s in (0.5, 1.0) if 0 <= vecina < N else ():
            andando |= relacion(sentido, vecina, s) < 0.985
    entera = lambda m: np.stack([cv2.resize(x.astype(np.uint8), (CW, CH), interpolation=cv2.INTER_NEAREST) > 0 for x in m])
    return entera(quieta), entera(andando)


def segunda(k, ids, e, marcos):
    """Superficie que hay detrás de cada píxel (255 = no hace falta) en un lienzo mayor que la imagen."""
    e1 = np.full((CH, CW), -1, int)
    e1[DENTRO] = e[np.ix_(IY[fy], IX[fx])].ravel()
    tk, pk = tipo[ids], de[ids] - ids[0]
    inv = np.einsum("lj,yxj->lyx", P[ids], XC)
    inv1 = np.where(DENTRO, np.take_along_axis(inv, np.maximum(e1, 0)[None], 0)[0], 0)
    quieta, andando = asoman(k, ids, e1, marcos)
    datos = []
    padre1 = np.where(DENTRO, pk[np.maximum(e1, 0)], -1)
    # Detrás del suelo y del techo no hay nada que enseñar: son la superficie horizontal más baja y la más alta.
    Q = P[ids]
    llanas = [j for j in range(len(ids)) if (e1 == j).mean() > 0.01 and abs(Q[j, 0]) < 0.35 * abs(Q[j, 1]) and abs(Q[j, 2]) < abs(Q[j, 1])]
    limite = {s: min((abs(Q[j, 1]) for j in llanas if Q[j, 1] * s > 0), default=0) for s in (1, -1)}
    ultimas = np.isin(e1, [j for j in llanas if abs(Q[j, 1]) < 1.15 * limite[1 if Q[j, 1] > 0 else -1]])
    for j in range(len(ids)):
        if tk[j] == 2:
            continue
        mio = (e1 == j) | (padre1 == j)
        area = mio.sum() / DENTRO.sum()
        if mio.sum() < 15:
            continue
        D = 5 if tk[j] == 1 else 330 if area > 0.02 else 40 if area > 0.004 else 7
        dist = cv2.distanceTransform((~mio).astype(np.uint8), cv2.DIST_L2, 5)
        ref = np.median(inv[j][mio])
        detras = np.where(dist <= 7, (inv[j] < inv1 * 1.03) & ~quieta[j], (inv[j] < inv1 * 0.985) & ~andando[j])
        isla = (padre1 == j) & (e1 != j)
        ok = (dist <= D) & (~mio | isla) & (inv[j] > 0.06 * ref) & (~DENTRO | (detras & ~ultimas) | isla)
        if j in marcos:                                                          # una jamba sigue hacia arriba y hacia abajo, no hacia el hueco
            ok &= DENTRO | ~fx[None] | mio.any(0)[None]
        x0, x1, y0, y1 = cantos(mio, inv[j], inv1)
        col, fil = np.arange(CW)[None], np.arange(CH)[:, None]
        datos.append((j, ok & ((D == 330) | (dist <= 7)), ok & (col >= x0) & (col <= x1) & (fil >= y0) & (fil <= y1), dist))
    # Cada superficie, sin pasar de sus cantos: si hay varias, la que esté más cerca de la cámara.
    e2 = np.full((CH, CW), 255, np.uint8)
    dmin, mejor = np.full((CH, CW), 1e9, np.float32), np.zeros((CH, CW), np.float32)
    for _, _, dentro, dist in datos:
        dmin = np.where(dentro, np.minimum(dmin, dist), dmin)
    for j, _, dentro, dist in datos:
        s = dentro & (dist <= dmin * 1.6 + 7) & (inv[j] > mejor)
        e2[s], mejor[s] = j, inv[j][s]
    # Lo que quede sin nada detrás, con la gran superficie vecina: dos paredes se encuentran tras una columna.
    falta, dmin = e2 == 255, np.full((CH, CW), 1e9, np.float32)
    for j, ok, _, dist in datos:
        s = falta & ok & (dist < dmin)
        e2[s], dmin[s] = j, dist[s]
    return e1, e2, inv, inv1, padre1


def prolongar(im, vale):
    """Continúa en espejo lo conocido (vale) hacia lo desconocido: da a LaMa un contexto con la misma textura."""
    h, w = vale.shape
    _, prox = cv2.distanceTransformWithLabels((~vale).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    pos = np.argwhere(vale)
    tabla = np.zeros((prox.max() + 1, 2), int); tabla[prox[vale]] = pos
    q, p = tabla[prox], np.stack(np.mgrid[:h, :w], -1)
    sal, hecho = im[q[..., 0], q[..., 1]].copy(), vale.copy()
    for a in (1.0, 0.6, 0.35, 0.15):
        r = np.rint(q + a * (q - p)).astype(int)
        ok = ~hecho & (r >= 0).all(-1) & (r[..., 0] < h) & (r[..., 1] < w)
        ok[ok] = vale[r[ok][:, 0], r[ok][:, 1]]
        sal[ok] = im[r[ok][:, 0], r[ok][:, 1]]; hecho |= ok
    return sal


def pintar(k, e1, e2, inv, inv1, padre1, red):
    im = cv2.imread(str(ruta_toma(k + 1)))
    lienzo = np.zeros((CH, CW, 3), np.float32)
    y0, y1, x0, x1 = fy.argmax(), CH - fy[::-1].argmax(), fx.argmax(), CW - fx[::-1].argmax()
    lienzo[y0:y1, x0:x1] = cv2.resize(im, (x1 - x0, y1 - y0), interpolation=cv2.INTER_AREA)
    sal = cv2.copyMakeBorder(lienzo[y0:y1, x0:x1], y0, CH - y1, x0, CW - x1, cv2.BORDER_REPLICATE)
    for j in np.unique(e2[e2 < 255]):
        r = (e2 == j).astype(np.uint8)
        if r.sum() < 25:
            continue
        # Se conserva lo que está a la altura de la superficie o detrás; se quita lo que la tapa.
        propio = DENTRO & (e1 == j)
        fino = cv2.erode(propio.astype(np.uint8), np.ones((5, 5), np.uint8), borderValue=0) > 0
        delante = cv2.dilate((DENTRO & (inv1 > inv[j] * 1.04)).astype(np.uint8), np.ones((11, 11), np.uint8)) > 0    # el filo y la sombra de lo que la tapa no son suyos
        fino = fino & ~delante if (fino & ~delante).sum() > 60 else fino
        propio = fino if fino.sum() > 60 else propio
        sirve = propio | (cv2.erode((DENTRO & (inv1 < inv[j] * 0.97)).astype(np.uint8), np.ones((5, 5), np.uint8), borderValue=0) > 0)
        z = np.argwhere(r)
        (a0, b0), (a1, b1) = z.min(0), z.max(0) + 1
        m = max(56, int(0.35 * max(a1 - a0, b1 - b0)))
        a0, b0, a1, b1 = max(a0 - m, 0), max(b0 - m, 0), min(a1 + m, CH), min(b1 + m, CW)
        c = (slice(a0, a1), slice(b0, b1))
        conocido = sirve[c] & (r[c] == 0)
        if conocido.sum() < 40:                                                  # la superficie queda lejos: se amplía el recorte
            c, (a0, b0, a1, b1) = (slice(0, CH), slice(0, CW)), (0, 0, CH, CW)
            conocido = propio & (r == 0)
        cerca = propio[c] & (r[c] == 0)
        base = prolongar(lienzo[c], cerca if cerca.sum() > 400 else conocido)
        base[conocido] = lienzo[c][conocido]
        hueco = cv2.dilate(r[c], np.ones((5, 5), np.uint8)) * (~conocido)
        grosor = cv2.distanceTransform(hueco, cv2.DIST_L2, 3).max()
        esc = max(min(1.0, 34 / max(grosor, 1)), 0.28)
        h, w = max(64, int(round((a1 - a0) * esc / 8) * 8)), max(64, int(round((b1 - b0) * esc / 8) * 8))
        rec = cv2.resize(base, (w, h), interpolation=cv2.INTER_AREA)
        mt = torch.tensor(cv2.resize(hueco.astype(np.float32), (w, h), interpolation=cv2.INTER_AREA) > 0.02, device=dev)[None, None].float()
        t = torch.tensor(rec[..., ::-1].copy() / 255, device=dev).permute(2, 0, 1)[None].float()
        with torch.no_grad():
            o = red(t * (1 - mt), mt)[0].permute(1, 2, 0).clamp(0, 1).float().cpu().numpy()[..., ::-1] * 255
        o = cv2.resize(o.astype(np.float32), (b1 - b0, a1 - a0), interpolation=cv2.INTER_CUBIC)
        # Lejos de lo conocido LaMa pierde la textura; ahí pesa más la prolongación en espejo.
        d = cv2.distanceTransform(hueco, cv2.DIST_L2, 3)[..., None]
        o = o + (base - o) * np.clip((d - 60) / 90, 0, 0.6)
        s = r[c] > 0
        sal[c][s] = o[s]
    # Fuera de lo útil, un relleno suave que apenas ocupa al comprimir.
    util = cv2.dilate((e2 < 255).astype(np.uint8), np.ones((5, 5), np.uint8))
    return np.where(util[..., None] > 0, sal, cv2.GaussianBlur(sal, (0, 0), 24)).clip(0, 255).astype(np.uint8)


if __name__ == "__main__":
    t0 = time.time()
    red = torch.jit.load(str(MODELOS / "lama" / "big-lama.pt"), map_location=dev).eval()
    (TRABAJO / "capas").mkdir(exist_ok=True)
    for k in [int(v) - 1 for v in sys.argv[1].split(",")] if len(sys.argv) > 1 else range(N):
        ids = np.nonzero(dueno == k)[0]
        marcos = delanteras(k)
        P[ids[marcos]] *= 3                                                       # para decidir qué tapa a qué, como si estuvieran mucho más cerca
        e = primera(k, ids)
        c = segunda(k, ids, e, marcos)
        img = pintar(k, *c, red)
        np.savez_compressed(TRABAJO / "capas" / f"{k+1:02d}.npz", e=e, e2=c[1])
        cv2.imwrite(str(TRABAJO / "capas" / f"{k+1:02d}.png"), img)
        print(f"{k+1:02d} ({time.time()-t0:.0f}s)", end=" ", flush=True)
