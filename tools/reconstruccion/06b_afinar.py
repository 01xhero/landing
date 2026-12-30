"""Etapa 6b. Afina la unión: cada punto de una toma acaba en su punto exacto de la siguiente.

La etapa 5 mueve cada pieza como una lámina rígida. Como las tomas no coinciden del todo,
al pasar de una a otra los cantos quedan a unos píxeles de distancia y se ve el relevo.
Aquí se miran las dos tomas desde los mismos puntos del camino, se mide lo que falta para
que coincidan y se reparte por la superficie de cada pieza como un desplazamiento suave:

    posición(s) = pieza rígida(s) + s * desplazamiento

En s = 0 se ve la foto tal cual y en s = 1 cae sobre la siguiente. Las piezas que en la
foto se tocan se mantienen cosidas; las que solo se tapan pueden separarse.

    python 06b_afinar.py [pasos, p. ej. 9,10]      resultado: ajustes/NN_MM.npz (ida y vuelta)
    python 06b_afinar.py repartir [pasos]          repite el reparto con las medidas ya hechas
"""
import sys
import time

import cv2
import numpy as np
import torch
import torch.nn.functional as F
import scipy.sparse as sp
from PIL import Image
from scipy.sparse.linalg import splu

from comun import ALTO, ANCHO, FONDO, MODELOS, REPOS, TRABAJO, ruta_toma, tomas

dev = "cuda"
W, H = 1136, 640
RAZ, N = ALTO / ANCHO, len(tomas())
# Rejilla de cada pieza: la de las celdas de la web (72 x 40) más un margen alrededor de la foto.
NX, NY, BX, BY = 72, 40, 18, 8
MX, MY = NX + 2 * BX + 1, NY + 2 * BY + 1
PASOS = (0.0, 0.25, 0.5, 0.75, 1.0)
un = np.load(TRABAJO / "uniones.npz")
G, R, C, f, y0, P = (torch.tensor(un[n], device=dev) for n in ("G", "R", "C", "f", "y0", "P"))
dueno, tipo = un["dueno"], un["tipo"]
psi = np.unwrap([float(np.arctan2(r[2, 0], r[2, 2])) for r in un["R"]])
PX = torch.tensor([W / 2, H / 2], device=dev)


# ── Ver una toma sola desde cualquier punto del camino ──
_foto, _mapa = {}, {}


def foto(k):
    if k not in _foto:
        _foto[k] = torch.tensor(np.asarray(Image.open(ruta_toma(k + 1)).convert("RGB").resize((ANCHO, ALTO), Image.LANCZOS)), device=dev).permute(2, 0, 1)[None].float() / 255
    return _foto[k]


def mapa(k):
    if k not in _mapa:
        _mapa[k] = torch.tensor(np.load(TRABAJO / "piezas" / f"{k+1:02d}.npz")["e"].astype(np.int64), device=dev)
    return _mapa[k]


def camara(i, s):
    """Cámara a una parte s del camino entre la toma i y la i+1: giro, lugar y objetivo."""
    j = i + 1
    a = psi[i] + (psi[j] - psi[i]) * s
    c, z = np.cos(a), np.sin(a)
    ft, yt = float(f[i] + (f[j] - f[i]) * s), float(y0[i] + (y0[j] - y0[i]) * s)
    return (torch.tensor([[c, 0, -z], [0, 1, 0], [z, 0, c]], dtype=torch.float32, device=dev), C[i] + (C[j] - C[i]) * s,
            torch.tensor([[2 * ft, 0, 0], [0, 2 * ft / RAZ, yt], [0, 0, 1]], dtype=torch.float32, device=dev))


malla = lambda w, h: torch.stack(torch.meshgrid((torch.arange(w, device=dev) + .5) / w * 2 - 1, (torch.arange(h, device=dev) + .5) / h * 2 - 1, indexing="xy"), -1)
X0 = malla(W, H)
uno = lambda q: torch.cat([q, torch.ones_like(q[..., :1])], -1)
ids_de = lambda k: torch.tensor(np.nonzero(dueno == k)[0], device=dev)


def matrices(k, i, s):
    g = G[ids_de(k)]
    return g[:, 0] + (g[:, 2] - g[:, 0]) * s if k == i else g[:, 0] + (g[:, 1] - g[:, 0]) * (1 - s)


def pinta(k, i, s, campo=None):
    """Toma k (i o i+1) vista desde el punto s del paso i. Devuelve color, punto de la foto, pieza y distancia."""
    Rt, Ct, Km = camara(i, s)
    M = matrices(k, i, s)
    A = Rt @ (M[:, :3] - Ct[:, None] @ M[:, 3:])
    Hi = torch.linalg.inv(Km @ A)
    X = uno(X0).reshape(-1, 3)
    zb, quien, uv = torch.full((W * H,), 1e9, device=dev), torch.full((W * H,), -1, device=dev, dtype=torch.long), torch.zeros((W * H, 2), device=dev)
    e = mapa(k)
    for l in range(len(M)):
        q = X @ Hi[l].T
        q = q[:, :2] / torch.where(q[:, 2:].abs() < 1e-9, torch.full_like(q[:, 2:], 1e-9), q[:, 2:])
        qh = uno(q)
        w, z = qh @ M[l, 3], qh @ A[l, 2]
        z = z / w.clamp(min=1e-9)
        ok = (q.abs() < 1).all(-1) & (w > 1e-6) & (z > 1e-6) & (z < zb)
        ok &= e[((q[:, 1] + 1) / 2 * ALTO).long().clamp(0, ALTO - 1), ((q[:, 0] + 1) / 2 * ANCHO).long().clamp(0, ANCHO - 1)] == l
        zb, quien, uv = torch.where(ok, z, zb), torch.where(ok, l, quien), torch.where(ok[:, None], q, uv)
    uv, quien, zb = uv.reshape(H, W, 2), quien.reshape(H, W), zb.reshape(H, W)
    if campo is not None:                                                # con el afinado: se busca hacia atrás de dónde sale cada píxel
        paso = s if k == i else 1 - s
        x = X0
        dS = campo_pantalla(k, i, s, campo * paso, uv, quien)
        for _ in range(8):
            x = X0 - F.grid_sample(dS.permute(2, 0, 1)[None], x[None], align_corners=False, padding_mode="border")[0].permute(1, 2, 0)
        ix, iy = ((x[..., 0] + 1) / 2 * W).long().clamp(0, W - 1), ((x[..., 1] + 1) / 2 * H).long().clamp(0, H - 1)
        fuera = (x.abs() > 1).any(-1)
        q2, uv2 = torch.where(fuera, -1, quien[iy, ix]), uv[iy, ix]
        # Dentro de la misma pieza se interpola el punto de la foto; entre piezas no.
        centro = torch.stack([(ix + .5) / W * 2 - 1, (iy + .5) / H * 2 - 1], -1)
        gx = F.pad(uv[:, 1:] - uv[:, :-1], (0, 0, 0, 1))[iy, ix] * ((x - centro)[..., :1] * W / 2)
        gy = F.pad(uv[1:] - uv[:-1], (0, 0, 0, 0, 0, 1))[iy, ix] * ((x - centro)[..., 1:] * H / 2)
        salto = (gx.norm(dim=-1) + gy.norm(dim=-1)) > 0.02
        uv = torch.where(salto[..., None], uv2, uv2 + gx + gy)
        quien, zb = q2, zb[iy, ix]
    col = F.grid_sample(foto(k), uv[None], mode="bilinear", align_corners=False)[0]
    return col * (quien >= 0), uv, quien, zb


def en_campo(campo, uv, quien):
    """Valor del desplazamiento (piezas, MY, MX, 3) en puntos de la foto."""
    gx, gy = (uv[..., 0] + 1) / 2 * NX + BX, (uv[..., 1] + 1) / 2 * NY + BY
    ix, iy = gx.floor().long().clamp(0, MX - 2), gy.floor().long().clamp(0, MY - 2)
    a, b = (gx - ix)[..., None].clamp(0, 1), (gy - iy)[..., None].clamp(0, 1)
    l = quien.clamp(min=0)
    return (campo[l, iy, ix] * (1 - a) + campo[l, iy, ix + 1] * a) * (1 - b) + (campo[l, iy + 1, ix] * (1 - a) + campo[l, iy + 1, ix + 1] * a) * b


def campo_pantalla(k, i, s, campo, uv, quien):
    """Cuánto se mueve en pantalla cada píxel dibujado al sumar el desplazamiento."""
    Rt, Ct, Km = camara(i, s)
    M = matrices(k, i, s)[quien.clamp(min=0)]                            # H,W,4,3
    X = (M @ uno(uv)[..., None])[..., 0]
    X[..., :3] += en_campo(campo, uv, quien)
    Y = (X[..., :3] - X[..., 3:] * Ct) @ (Km @ Rt).T
    d = Y[..., :2] / Y[..., 2:].clamp(min=1e-6) - X0
    ok = (quien >= 0) & (Y[..., 2] > 1e-6) & (d.abs().amax(-1) < .4)
    return torch.where(ok[..., None], d, tapar(d.permute(2, 0, 1), ok).permute(1, 2, 0))


def tapar(c, v):
    """Rellena los huecos con lo de alrededor."""
    n = c.shape[0]
    a = [torch.cat([c * v, v[None].float()])[None]]
    while min(a[-1].shape[-2:]) > 2:
        a.append(F.avg_pool2d(a[-1], 2, ceil_mode=True, count_include_pad=False))
    r = a[-1]
    for t in reversed(a[:-1]):
        r = F.interpolate(r[:, :n] / r[:, n:].clamp(min=1e-4), size=t.shape[-2:], mode="bilinear", align_corners=False)
        w = t[:, n:].clamp(max=1)
        r = torch.cat([t[:, :n] + r * (1 - w), torch.ones_like(w)], 1)
    return torch.where(v[None], c, r[0, :n])


# ── Medir lo que falta ──
def roma():
    sys.path.insert(0, str(REPOS / "roma"))
    from romatch import roma_outdoor
    torch.set_float32_matmul_precision("highest")
    pesos, dino = (torch.load(MODELOS / "roma" / n, map_location="cpu", weights_only=True) for n in ("roma_outdoor.pth", "dinov2_vitl14_pretrain.pth"))
    return roma_outdoor(device=torch.device(dev), weights=pesos, dinov2_weights=dino, coarse_res=(420, 742), upsample_res=(640, 1136), use_custom_corr=False)


a_pil = lambda c: Image.fromarray((c.clamp(0, 1).permute(1, 2, 0) * 255).byte().cpu().numpy())
lee = lambda im, x, **k: F.grid_sample(im[None], x[None], align_corners=False, **k)[0]


def realce(c):
    """Dibujo de la imagen sin su luz: resta el tono de alrededor e iguala el contraste."""
    g = cv2.cvtColor((c.clamp(0, 1).permute(1, 2, 0) * 255).byte().cpu().numpy(), cv2.COLOR_RGB2GRAY).astype(np.float32)
    m = cv2.GaussianBlur(g, (0, 0), 10)
    s = np.sqrt(cv2.GaussianBlur((g - m) ** 2, (0, 0), 14))
    return np.clip(128 + 45 * (g - m) / (s + 3), 0, 255).astype(np.uint8)


def parecido(a, b):
    """Correlación local entre dos dibujos."""
    a, b = a.astype(np.float32), b.astype(np.float32)
    m = lambda x: cv2.GaussianBlur(x, (0, 0), 5)
    ma, mb = m(a), m(b)
    return torch.tensor((m(a * b) - ma * mb) / np.sqrt((m(a * a) - ma ** 2) * (m(b * b) - mb ** 2) + 30), device=dev)


def medir(modelo, a, b, va, vb):
    """Correspondencia densa a -> b entre dos vistas desde el mismo sitio, con su peso."""
    fa, fb = tapar(a, va), tapar(b, vb)
    with torch.inference_mode():
        w, c = modelo.match(a_pil(fa), a_pil(fb), device=torch.device(dev))
    w, c = w[0].float().clone(), c[0].float().clone()
    n = w.shape[1] // 2
    ab, ca, ba, cb = w[:, :n, 2:], c[:, :n], w[:, n:, :2], c[:, n:]

    def certeza(ida, vuelta, c, v, otra):
        d = (lee(vuelta.permute(2, 0, 1), ida).permute(1, 2, 0) - X0) * PX
        lejos = ((ida - X0) * PX).norm(dim=-1)
        return c * (d.norm(dim=-1) < 3) * v * (lee(otra[None].float(), ida)[0] > .5) * ((lejos < 45) | (c > .6) & (lejos < 130)) * (c > .25)
    wa, wb = certeza(ab, ba, ca, va, vb), certeza(ba, ab, cb, vb, va)
    # Lo seguro se extiende a lo demás y desde ahí se ajusta con el propio dibujo de la madera.
    base = lambda ida, w: F.avg_pool2d(tapar((ida - X0).permute(2, 0, 1), w > 0)[None], 25, 1, 12, count_include_pad=False)[0].permute(1, 2, 0)
    fino = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    fino.setFinestScale(1); fino.setPatchSize(12); fino.setPatchStride(4); fino.setVariationalRefinementAlpha(40.0)
    da, db = base(ab, wa), base(ba, wb)
    ra, rb = realce(fa), realce(fb)
    sal = []
    for d, r1, im2, r2, v1, v2, w, ida in ((da, ra, fb, rb, va, vb, wa, ab), (db, rb, fa, ra, vb, va, wb, ba)):
        lleva = lambda m, x: cv2.remap(m, *(((x[..., e] + 1) / 2 * n_ - .5).cpu().numpy().astype(np.float32) for e, n_ in ((0, W), (1, H))), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        r2b = lleva(r2, X0 + d)
        fl = fino.calc(r1, r2b, None)
        vu = fino.calc(r2b, r1, None)
        gx, gy = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
        cierre = np.linalg.norm(fl + cv2.remap(vu, gx + fl[..., 0], gy + fl[..., 1], cv2.INTER_LINEAR), axis=-1)
        # x + d(x + fl) + fl : primero el ajuste fino y luego lo grueso que había en ese punto
        x1 = X0 + torch.tensor(fl, device=dev) / PX
        y = x1 + lee(d.permute(2, 0, 1), x1, padding_mode="border").permute(1, 2, 0)
        antes, tras = parecido(r1, lleva(r2, X0)), parecido(r1, lleva(r2, y))
        g = cv2.GaussianBlur(np.abs(cv2.Sobel(r1, cv2.CV_32F, 1, 0)) + np.abs(cv2.Sobel(r1, cv2.CV_32F, 0, 1)), (0, 0), 3)
        pf = ((tras - .45) / .4).clamp(0, 1) * (tras > antes - .02) * torch.tensor(cierre < 1.2, device=dev) * v1 * (lee(v2[None].float(), y)[0] > .5) * torch.tensor(np.clip(g / 60, 0, 1), device=dev)
        # Donde RoMa está segura manda ella; donde no, el dibujo.
        usa = (pf > w * .8)
        sal.append((torch.where(usa[..., None], y, ida), torch.maximum(pf * .7, w), antes, tras))
    return sal


# ── Repartirlo por las superficies ──
# Rigidez de cada lámina, en celdas: por debajo de RIGIDEZ ** 0.25 celdas no se dobla. Una pared recta sigue recta.
RIGIDEZ, PENDIENTE, VERTICAL, COSTURA = 200.0, 0.01, 400.0, 0.6


def usados(k, n):
    """Nudos de la rejilla que necesita cada pieza: los de sus celdas en la foto y en la segunda capa."""
    capas = np.load(TRABAJO / "capas" / f"{k+1:02d}.npz")
    m = np.zeros((n, MY, MX), bool)
    for e, x0, x1, y0_, y1 in ((capas["e"], 0, 1, 0, 1), (capas["e2"], -FONDO["margen"][0], 1 + FONDO["margen"][0], -FONDO["margen"][1], 1 + FONDO["margen"][1])):
        h, w = e.shape
        ys, xs = np.nonzero(e != 255)
        gx, gy = ((xs + .5) / w * (x1 - x0) + x0) * NX + BX, ((ys + .5) / h * (y1 - y0_) + y0_) * NY + BY
        m[e[ys, xs], np.clip(gy.astype(int), 0, MY - 1), np.clip(gx.astype(int), 0, MX - 1)] = True
    for l in range(n):                                                      # rectángulo de cada pieza, con aire alrededor
        ys, xs = np.nonzero(m[l])
        if len(ys):
            m[l, max(0, ys.min() - 2):ys.max() + 4, max(0, xs.min() - 2):xs.max() + 4] = True
    return m


def ajustar(k, i, datos, cost, usa):
    """Desplazamiento suave de cada pieza de la toma k hacia su vecina: (piezas, MY, MX, 3) en unidades del mundo por 1/z."""
    ids = ids_de(k)
    n = len(ids)
    otra = i + 1 if k == i else i
    M1 = G[ids, 2 if k == i else 1]
    Rn, Cn, Km = R[otra], C[otra], camara(i, 1.0 if k == i else 0.0)[2]
    gx, gy = torch.meshgrid((torch.arange(MX, device=dev) - BX) / NX * 2 - 1, (torch.arange(MY, device=dev) - BY) / NY * 2 - 1, indexing="xy")
    Q = torch.stack([gx, gy, torch.ones_like(gx)], -1).float()
    X = torch.einsum("lij,yxj->lyxi", M1, Q)
    cam = (X[..., :3] - X[..., 3:] * Cn) @ Rn.T                             # en la cámara vecina, por w
    delante = (cam[..., 2] > 1e-5) & (X[..., 3] > 1e-5)
    q0 = (cam @ Km.T)[..., :2] / cam[..., 2:].clamp(min=1e-5)
    lz = (cam[..., 2] / X[..., 3].clamp(min=1e-5)).clamp(min=1e-4).log()

    p, q, w, l, zq = datos                                                   # punto propio, punto en la vecina, peso, pieza, distancia allí
    Xp = (M1[l] @ uno(p)[..., None])[..., 0]
    cp = (Xp[:, :3] - Xp[:, 3:] * Cn) @ Rn.T
    qp = (cp @ Km.T)[:, :2] / cp[:, 2:].clamp(min=1e-5)
    y = torch.cat([(q - qp) * PX, (zq.log() - (cp[:, 2] / Xp[:, 3].clamp(min=1e-5)).clamp(min=1e-4).log())[:, None] * 100], 1)
    vale = (cp[:, 2] > 1e-5) & (y[:, :2].norm(dim=-1) < 160) & (y[:, 2].abs() < 45)
    p, y, w, l = (t[vale].cpu().numpy().astype(np.float64) for t in (p, y, w, l))
    l = l.astype(int)

    # Solo cuentan los nudos que usa cada pieza.
    num = np.full((n, MY, MX), -1, np.int64)
    num[usa] = np.arange(usa.sum())
    m = int(usa.sum())
    ax, ay = (p[:, 0] + 1) / 2 * NX + BX, (p[:, 1] + 1) / 2 * NY + BY
    ix, iy = np.clip(ax.astype(int), 0, MX - 2), np.clip(ay.astype(int), 0, MY - 2)
    fa, fb = ax - ix, ay - iy
    I = np.stack([num[l, iy, ix], num[l, iy, ix + 1], num[l, iy + 1, ix], num[l, iy + 1, ix + 1]], 1)
    B = np.stack([(1 - fa) * (1 - fb), fa * (1 - fb), (1 - fa) * fb, fa * fb], 1)
    ok = (I >= 0).all(1)
    I, B, y, w, l = I[ok], B[ok], y[ok], w[ok], l[ok]
    w = w / np.maximum(np.bincount(I[:, 0], minlength=m)[I[:, 0]], 4)
    filas = np.repeat(np.arange(len(I)), 4)
    S = sp.csr_matrix((B.ravel(), (filas, I.ravel())), (len(I), m))

    # Rigidez: que no se doble (segundas diferencias), que no se incline sin motivo (primeras)
    # y, si es una pared o un mueble, que lo vertical siga vertical.
    def dif(coef, v=None):
        """Suma de coef * nudo[y + dy, x + dx] en todos los sitios donde existen."""
        dys, dxs = [c[1] for c in coef], [c[2] for c in coef]
        h, a = MY - max(dys), MX - max(dxs)
        idx = np.stack([num[:, dy:dy + h, dx:dx + a] for _, dy, dx in coef], -1)
        si = (idx >= 0).all(-1)
        if v is not None:
            si &= v[:, None, None]
        idx = idx[si]
        return sp.csr_matrix((np.tile([c[0] for c in coef], len(idx)), (np.repeat(np.arange(len(idx)), len(coef)), idx.ravel())), (len(idx), m))
    nor = torch.nn.functional.normalize((P[ids] @ camara(k, 0.0)[2]) if k < N - 1 else (P[ids] @ camara(k - 1, 1.0)[2]), dim=1)
    pared = (nor[:, 1].abs() < .7).cpu().numpy()
    dobla = sp.vstack([dif([(1, 0, 0), (-2, 0, 1), (1, 0, 2)]), dif([(1, 0, 0), (-2, 1, 0), (1, 2, 0)]), dif([(1.414, 0, 0), (-1.414, 0, 1), (-1.414, 1, 0), (1.414, 1, 1)])])
    pend = sp.vstack([dif([(-1, 0, 0), (1, 0, 1)]), dif([(-1, 0, 0), (1, 1, 0)])])
    alza = dif([(-1, 0, 0), (1, 1, 0)], pared)
    K0 = RIGIDEZ * (dobla.T @ dobla) + PENDIENTE * (pend.T @ pend) + 1e-5 * sp.identity(m)
    Kv = K0 + VERTICAL * (alza.T @ alza)

    # Costuras: donde dos piezas se tocan en la foto deben seguir tocándose.
    c1, c2, cw = (t.cpu().numpy() for t in cost)
    s1, s2 = num[c1[:, 0], c1[:, 1], c1[:, 2]], num[c2[:, 0], c2[:, 1], c2[:, 2]]
    qz = torch.cat([q0 * PX, lz[..., None] * 100], -1).cpu().numpy().astype(np.float64)
    dl = delante.cpu().numpy()
    hueco = qz[c2[:, 0], c2[:, 1], c2[:, 2]] - qz[c1[:, 0], c1[:, 1], c1[:, 2]]
    si = (s1 >= 0) & (s2 >= 0) & dl[c1[:, 0], c1[:, 1], c1[:, 2]] & dl[c2[:, 0], c2[:, 1], c2[:, 2]] & (np.linalg.norm(hueco[:, :2], axis=1) < 70) & (np.abs(hueco[:, 2]) < 25)
    s1, s2, hueco, cw = s1[si], s2[si], hueco[si], cw[si].astype(np.float64)
    Z = sp.csr_matrix((np.tile([1.0, -1.0], len(s1)), (np.repeat(np.arange(len(s1)), 2), np.stack([s1, s2], 1).ravel())), (len(s1), m))

    d = np.zeros((m, 3))
    for v in range(8):
        c = max(5.0, 45 * .70 ** v)
        res = S @ d - y
        wr = w / (1 + (np.linalg.norm(res[:, :2], axis=1) / c) ** 2) ** 2
        hr = Z @ d - hueco
        wc = COSTURA * cw / (1 + (np.linalg.norm(hr[:, :2], axis=1) / (2 * c)) ** 2) ** 2
        base = Z.T @ sp.diags(wc) @ Z
        for ejes, w_, Kb in (((0,), wr, Kv), ((1,), wr, K0), ((2,), wr * (np.abs(res[:, 2]) < 25), Kv)):
            A = (S.T @ sp.diags(w_) @ S + base + Kb).tocsc()
            lu = splu(A, permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0, options={"SymmetricMode": True})
            for e in ejes:
                d[:, e] = lu.solve(S.T @ (w_ * y[:, e]) + Z.T @ (wc * hueco[:, e]))
    res = np.linalg.norm((S @ d - y)[:, :2], axis=1)
    bien = wr > w * .2
    antes, tras = np.median(np.linalg.norm(y[bien][:, :2], axis=1)), np.median(res[bien])

    # De píxeles en la vecina a un desplazamiento en el espacio.
    g = np.zeros((n, MY, MX, 3), np.float32)
    g[usa] = d
    g = torch.tensor(g, device=dev)
    qn = q0 + g[..., :2] / PX
    z1 = cam[..., 2] * (g[..., 2] / 100).clamp(-.4, .4).exp()
    rayo = uno(qn) @ torch.linalg.inv(Km).T
    D = (rayo * z1[..., None] - cam) @ Rn
    return torch.where((delante & torch.tensor(usa, device=dev))[..., None], D, torch.zeros_like(D)), float(antes), float(tras), float(bien.mean())


def costuras(k):
    """Nodos de la rejilla donde dos piezas se tocan de verdad en la foto (misma distancia a los dos lados)."""
    e, Pk = mapa(k).cpu().numpy(), un["P"][dueno == k]
    tk = tipo[dueno == k]
    p1, p2, w = [], [], []
    for y in range(NY + 1):
        for x in range(NX + 1):
            cx, cy = x / NX * ANCHO, y / NY * ALTO
            t = np.unique(e[max(0, int(cy) - 11):int(cy) + 12, max(0, int(cx) - 11):int(cx) + 12])
            if len(t) < 2:
                continue
            q = np.array([x / NX * 2 - 1, y / NY * 2 - 1, 1.0])
            z = Pk[t] @ q
            for a in range(len(t)):
                for b in range(a + 1, len(t)):
                    if z[a] <= 0 or z[b] <= 0:
                        continue
                    s = abs(np.log(z[a] / z[b]))
                    if s < .06:
                        p1.append((t[a], y + BY, x + BX)); p2.append((t[b], y + BY, x + BX))
                        w.append((1 - s / .06) * (.25 if 2 in (tk[t[a]], tk[t[b]]) else 1.0))
    a_ = lambda v: torch.tensor(np.array(v, np.int64).reshape(-1, 3), device=dev)
    return a_(p1), a_(p2), torch.tensor(np.array(w, np.float32), device=dev)


if __name__ == "__main__":
    t0 = time.time()
    REPARTIR = "repartir" in sys.argv
    lista = [v for v in sys.argv[1:] if v != "repartir"]
    pedidos = [int(v) - 1 for v in lista[0].split(",")] if lista else list(range(N - 1))
    carpeta = TRABAJO / "ajustes"
    carpeta.mkdir(exist_ok=True)
    modelo = None
    for i in pedidos:
        acum = {i: [], i + 1: []}
        nota = []
        hechas = carpeta / f"medidas_{i+1:02d}_{i+2:02d}.npz"
        if REPARTIR and hechas.exists():                                    # se aprovechan las medidas de la última vez
            m_ = np.load(hechas)
            acum = {k: [[torch.tensor(m_[f"{k}_{j}"], device=dev) for j in range(5)]] for k in (i, i + 1)}
        else:
            modelo = modelo or roma()
        for s in () if acum[i] else PASOS:
            a, uva, qa, za = pinta(i, i, s)
            b, uvb, qb, zb = pinta(i + 1, i, s)
            (y, wa, an, tr), (x, wb, *_) = medir(modelo, a, b, qa >= 0, qb >= 0)
            nota.append(f"{100 * float((wa > .2).float().mean()):.0f}")
            for k, dst, w, uv1, q1, uv2, q2, z1, z2 in ((i, y, wa, uva, qa, uvb, qb, za, zb), (i + 1, x, wb, uvb, qb, uva, qa, zb, za)):
                ok = torch.zeros_like(w, dtype=torch.bool); ok[1::3, 1::3] = True
                ok &= (w > .08) & (dst.abs() < .995).all(-1)
                d = dst[ok]
                jx, jy = ((d[:, 0] + 1) / 2 * W).long().clamp(0, W - 1), ((d[:, 1] + 1) / 2 * H).long().clamp(0, H - 1)
                m, l = q2[jy, jx], q1[ok]
                # el punto exacto de la otra foto: el del píxel más lo que falta hasta el centro
                cen = torch.stack([(jx + .5) / W * 2 - 1, (jy + .5) / H * 2 - 1], -1)
                du = uv2[jy, (jx + 1).clamp(max=W - 1)] - uv2[jy, jx]; dv = uv2[(jy + 1).clamp(max=H - 1), jx] - uv2[jy, jx]
                q = uv2[jy, jx] + torch.where((du.norm(dim=-1) + dv.norm(dim=-1) < .03)[:, None], du * (d - cen)[:, :1] * W / 2 + dv * (d - cen)[:, 1:] * H / 2, torch.zeros_like(du))
                cerca = (z1[ok] / z2[jy, jx]).log().abs() < .22
                ig = (m >= 0) & (l >= 0) & cerca & (q.abs() < 1).all(-1)
                otra = i + 1 if k == i else i
                zq = 1 / (P[ids_de(otra)][m.clamp(min=0)] * uno(q)).sum(-1).clamp(min=1e-4)
                acum[k].append([t[ig] for t in (uv1[ok], q, w[ok], l, zq)])
        if nota:
            np.savez_compressed(hechas, **{f"{k}_{j}": torch.cat([t[j] for t in acum[k]]).cpu().numpy() for k in acum for j in range(5)})
        texto, sal = [], {}
        for k, lado in ((i, "ida"), (i + 1, "vuelta")):
            datos = [torch.cat([t[j] for t in acum[k]]) for j in range(5)]
            D, an, tr, bi = ajustar(k, i, datos, costuras(k), usados(k, len(ids_de(k))))
            sal[lado] = D.cpu().numpy().astype(np.float32)
            texto.append(f"{len(datos[0])//1000:3d}k puntos, {an:4.1f} -> {tr:3.1f} px, {100*bi:.0f}% usados")
        print(f"{i+1:02d}-{i+2:02d} visto {'/'.join(nota)}% | {' | '.join(texto)} ({time.time()-t0:.0f}s)", flush=True)
        np.savez_compressed(carpeta / f"{i+1:02d}_{i+2:02d}.npz", **sal)
