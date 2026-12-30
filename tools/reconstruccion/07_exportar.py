"""Etapa 7. Geometría para la web.

Por cada toma escribe `geo/NN.bin` (gzip) con:
  * cabecera Uint32: ancho y alto del mapa de piezas, nº de celdas, nº de piezas,
    ancho y alto del mapa de la segunda capa, nº de prolongaciones, nº de valores del afinado
  * Float32 (40 por pieza): tres matrices G de 4x3 por columnas (propia, unión con
    la toma anterior, unión con la siguiente), en qué momento se retira camino de cada
    vecina (0 = nunca), señas (adherida, con pareja, siempre delante, tapa) y lo que dura la retirada
  * Float32 (28 por prolongación): cómo siguen paredes, suelo y techo más allá de la foto.
    Dos puntos del borde (x·z, y·z, z), dirección de avance, metros que avanza, metros
    de superficie disponible para continuarla en espejo y pieza; el afinado de los dos
    puntos hacia la toma anterior y hacia la siguiente; y la dirección de la veta, por la
    que se sigue cada tabla, con los metros disponibles a lo largo de ella (0 si no la hay
    y -1 si es follaje o reflejos: entonces sigue desenfocada)
  * Int16 (6 por celda): x0, y0, x1, y1 en 1/8192 de la imagen, pieza y capa
  * Uint8: mapa de piezas a resolución de imagen y mapa de la segunda capa (255 = nada; los dos
    bits altos, de 0 a 3, dicen lo lejos que está de lo que se ve de esa superficie)
  * afinado (etapa 6b): Float32 con el valor de una unidad; Uint16 (4 por pieza) con el rectángulo
    de la rejilla que ocupa, x, y, ancho y alto; Int16 con sus valores, primero hacia la toma
    anterior y luego hacia la siguiente, x, y, z, como diferencia con lo que predicen los vecinos
`fondo/NN.webp` con el color de la segunda capa
y `camaras.json` con la posición en metros, la guiñada, la focal y el horizonte de cada cámara.
"""
import gzip
import json
import os
import struct
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch
from PIL import Image

from comun import ALTO, ALTURA_CAMARA, ANCHO, FONDO, TRABAJO, WEB, delanteras, ruta_toma, tomas

SAL = WEB / "public" / "media" / "recorrido" / os.environ.get("GEO", "geo")
SAL.mkdir(parents=True, exist_ok=True)
(SAL.parent / "fondo").mkdir(exist_ok=True)
dev = "cuda"
N = len(tomas())
HONDURAS = (12, 25, 50)                                  # en puntos del lienzo de la segunda capa (1256 de ancho)
REVUELTO = 15                                            # detalle medio, en niveles de gris, a partir del cual una superficie sin veta es follaje
t0 = time.time()
u = np.load(TRABAJO / "uniones.npz")
guias = json.loads((Path(__file__).parent / "guias.json").read_text(encoding="utf-8"))
G, dueno = (torch.tensor(u[n], device=dev) for n in ("G", "dueno"))
C, psi_R = torch.tensor(u["C"], device=dev), u["R"]
# ── Mundo de la web: y hacia arriba, suelo en y = 0, metros, la toma 01 mira a -Z ──
esc = ALTURA_CAMARA / float(u["altura"])
MU = torch.diag(torch.tensor([1.0, -1.0, -1.0], device=dev))
origen = C[0] * torch.tensor([1.0, 0.0, 1.0], device=dev) + torch.tensor([0.0, float(C[:, 1].mean()) + float(u["altura"]), 0.0], device=dev)
TW = torch.eye(4, device=dev)
TW[:3, :3], TW[:3, 3] = MU * esc, -esc * (MU @ origen)
GW = TW @ G                                            # K,3,4,3


def tapan(k, ids):
    """Piezas que están claramente por delante de lo que las rodea: un mueble, una hoja de puerta. Un trozo de pared, no."""
    d = np.load(TRABAJO / "piezas" / f"{k+1:02d}.npz")
    e, Pk = d["e"], u["P"][ids]
    sal = np.zeros(len(ids), bool)
    for j in range(len(ids)):
        q = (e == j).astype(np.uint8)
        ys, xs = np.nonzero((cv2.dilate(q, np.ones((15, 15), np.uint8)) > 0) & (cv2.dilate(q, np.ones((5, 5), np.uint8)) == 0))
        if len(ys):
            p = np.stack([(xs + 0.5) / ANCHO * 2 - 1, (ys + 0.5) / ALTO * 2 - 1, np.ones(len(ys))], -1)
            sal[j] = ((p @ Pk[j]) > 1.075 * (p * Pk[e[ys, xs]]).sum(-1)).mean() > 0.3
    sal[delanteras(k)] = True
    padre = d["padre"]
    return np.where(padre >= 0, sal[np.maximum(padre, 0)], sal)


def hondura(e, e2, ids):
    """De 0 a 3, lo lejos que está lo pintado de donde de verdad se ve su superficie: cuanto más, menos se fía la web de ello."""
    (cw, ch), (mx, my) = FONDO["tam"], FONDO["margen"]
    ix, iy = (np.floor(((np.arange(n) + 0.5) / n * (1 + 2 * m) - m) * t).astype(int) for n, m, t in ((cw, mx, ANCHO), (ch, my, ALTO)))
    fx, fy = (ix >= 0) & (ix < ANCHO), (iy >= 0) & (iy < ALTO)
    e1, dentro = np.full((ch, cw), 255, np.uint8), fy[:, None] & fx[None]
    e1[dentro] = e[np.ix_(iy[fy], ix[fx])].ravel()
    sal = np.zeros((ch, cw), np.uint8)
    for j in np.unique(e2[e2 < 255]):
        suyo = np.isin(e1, [j, *np.nonzero((u["tipo"][ids] == 2) & (u["de"][ids] - ids[0] == j))[0]])
        s = dentro & (e2 == j)
        sal[s] = np.digitize(cv2.distanceTransform((~suyo).astype(np.uint8), cv2.DIST_L2, 5)[s], HONDURAS)
    return sal


# ── Celdas ──
NX, NY = 72, 40


def celdas(e, Gk, x0, x1, y0, y1, capa):
    """Rectángulos de la imagen que hay que dibujar para cada plano presente en ellos."""
    alto, ancho = e.shape
    xs, ys, salida = np.linspace(x0, x1, NX + 1), np.linspace(y0, y1, NY + 1), []
    Gp = Gk[:, :, 3].cpu().numpy()                     # planos, 3 estados, 3 coeficientes de 1/z
    for b in range(NY):
        for a in range(NX):
            trozo = e[max(0, b * alto // NY - 1):(b + 1) * alto // NY + 2, max(0, a * ancho // NX - 1):(a + 1) * ancho // NX + 2]
            esq = np.array([[2 * x - 1, 2 * y - 1, 1] for x in xs[a:a + 2] for y in ys[b:b + 2]])
            for l in np.unique(trozo):
                if l == 255 or (capa == 1 and (Gp[l] @ esq.T <= 0.012).any()):
                    continue
                salida.append([round(v * 8192) for v in (xs[a], ys[b], xs[a + 1], ys[b + 1])] + [int(l), capa])
    return np.array(salida, np.int16)


def vetas(k, g, cam_, ids):
    """Dirección en la casa de las tablas de cada superficie: horizontal o vertical en una pared, cualquiera en suelo y techo."""
    e = np.load(TRABAJO / "piezas" / f"{k+1:02d}.npz")["e"]
    im = cv2.GaussianBlur(cv2.cvtColor(cv2.imread(str(ruta_toma(k + 1))), cv2.COLOR_BGR2GRAY).astype(np.float32), (0, 0), 1.2)
    gx, gy = cv2.Sobel(im, cv2.CV_32F, 1, 0) * ANCHO / 2, cv2.Sobel(im, cv2.CV_32F, 0, 1) * ALTO / 2   # por unidad de imagen, de -1 a 1
    sal = {}
    for j in range(len(ids)):
        m = cv2.erode((e == j).astype(np.uint8), np.ones((9, 9), np.uint8))
        ys, xs = np.nonzero(m)
        if len(ys) < 6000 or u["tipo"][ids[j]] == 1:
            continue
        s = np.random.default_rng(1).choice(len(ys), min(40000, len(ys)), replace=False)
        ys, xs = ys[s], xs[s]
        q = np.stack([(xs + .5) / ANCHO * 2 - 1, (ys + .5) / ALTO * 2 - 1, np.ones(len(xs))], -1)
        A = g[j, 0, :3] - cam_[:3, None] @ g[j, 0, 3:]
        n = np.linalg.solve(A.T, g[j, 0, 3]); n /= np.linalg.norm(n)
        a = np.cross(n, [0, 1.0, 0]) if abs(n[1]) < 0.7 else np.array([1.0, 0, 0]) - n[0] * n
        a /= np.linalg.norm(a); b = np.cross(n, a)
        z = 1 / (q @ g[j, 0, 3])
        ai = np.linalg.inv(A)
        # Cuánto cambia la imagen al andar un metro por la superficie en cada dirección.
        def cambio(d):
            v = ai @ d
            return (gx[ys, xs] * (v[0] - q[:, 0] * v[2]) + gy[ys, xs] * (v[1] - q[:, 1] * v[2])) / z
        ca, cb = cambio(a), cambio(b)
        fuerte = np.hypot(ca, cb); fuerte = 1 / (np.quantile(fuerte, .8) + 1e-6) ** 2 / (1 + (fuerte / (np.quantile(fuerte, .97) + 1e-6)) ** 4)
        T = np.array([[(ca * ca * fuerte).sum(), (ca * cb * fuerte).sum()], [(ca * cb * fuerte).sum(), (cb * cb * fuerte).sum()]])
        val, vec = np.linalg.eigh(T)
        claro = 1 - val[0] / val[1]
        d = vec[0, 0] * a + vec[1, 0] * b                                          # a lo largo de la tabla la imagen casi no cambia
        if abs(n[1]) < 0.7:                                                        # en una pared las tablas van a nivel o a plomo
            h = abs(d[1]) < 0.5
            claro = 1 - T[0, 0] / T[1, 1] if h else 1 - T[1, 1] / T[0, 0]
            d = a if h else np.array([0, 1.0, 0])
        if claro > 0.35:
            sal[j] = (d / np.linalg.norm(d), claro, n)
    return sal


def prolongaciones(k, Gk, ids):
    """Continúa en el espacio lo que corta el borde de la foto: paredes, suelo y techo siguen su propio plano."""
    e = np.load(TRABAJO / "piezas" / f"{k+1:02d}.npz")["e"]
    tipo_, de_ = u["tipo"][ids], u["de"][ids] - ids[0]
    g = Gk.cpu().numpy().astype(np.float64)                                      # piezas, 3 estados, 4, 3
    cam_, ry = TW.cpu().numpy() @ np.append(u["C"][k], 1.0), float(-np.arctan2(psi_R[k][2, 0], psi_R[k][2, 2]))
    der, fre, sube = np.array([np.cos(ry), 0, -np.sin(ry)]), np.array([-np.sin(ry), 0, -np.cos(ry)]), np.array([0, 1.0, 0])
    veta = vetas(k, g, cam_, ids)
    gris = cv2.cvtColor(cv2.imread(str(ruta_toma(k + 1))), cv2.COLOR_BGR2GRAY).astype(np.float32)
    detalle = np.abs(gris - cv2.GaussianBlur(gris, (0, 0), 9))
    sal = []

    def dentro(q, j):
        """¿Cae el punto en la foto y en la misma superficie?"""
        x, y = q[:2] / max(q[2], 1e-6) * 0.5 + 0.5
        if q[2] < 1e-3 or not (0 <= x < 1 and 0 <= y < 1):
            return False
        jj = int(e[int(y * ALTO), int(x * ANCHO)])
        return jj == j or tipo_[jj] == 2 and de_[jj] == j
    for lado in ("izq", "der", "arr", "aba"):
        linea = {"izq": e[:, 3], "der": e[:, -4], "arr": e[3], "aba": e[-4]}[lado]
        cortes = np.r_[0, np.nonzero(np.diff(linea.astype(int)))[0] + 1, len(linea)]
        for a, b in zip(cortes[:-1], cortes[1:]):
            j = int(linea[a])
            j = int(de_[j]) if tipo_[j] == 2 and de_[j] >= 0 else j
            if (b - a) / len(linea) < 0.012 or tipo_[j] == 1:
                continue
            A = g[j, 0, :3] - cam_[:3, None] @ g[j, 0, 3:]                          # imagen -> dirección en el mundo
            n = np.linalg.solve(A.T, g[j, 0, 3]); n /= np.linalg.norm(n)
            if lado in ("izq", "der"):
                D = der if abs(n[1]) > 0.86 else np.cross(n, sube) if abs(n[1]) < 0.35 else der - (der @ n) * n
            else:
                D = sube if abs(n[1]) < 0.35 else fre - (fre @ n) * n
            D = D / np.linalg.norm(D)
            c0, c1 = a / len(linea) * 2 - 1, b / len(linea) * 2 - 1
            if a == 0:
                c0 = -2.2                                                        # las esquinas también se cubren
            if b == len(linea):
                c1 = 2.2
            q = {"izq": -1.0, "der": 1.0, "arr": -1.0, "aba": 1.0}[lado]
            pt = lambda c: np.array([q, c, 1.0]) if lado in ("izq", "der") else np.array([c, q, 1.0])
            B = [pt(c) / max(float(g[j, 0, 3] @ pt(c)), 0.02) for c in (c0, c1)]
            V = np.linalg.solve(A, D)
            m = pt((max(c0, -1) + min(c1, 1)) / 2); m = m / (g[j, 0, 3] @ m)
            eje = 0 if lado in ("izq", "der") else 1
            if (V[eje] / m[2] - m[eje] * V[2] / m[2] ** 2) * q < 0:              # hacia fuera de la foto
                V = -V
            # Cuánta superficie propia hay hacia dentro para seguirla en espejo.
            largo = []
            for c in np.linspace(max(c0, -0.97), min(c1, 0.97), 5):
                b0, t = pt(c) / (g[j, 0, 3] @ pt(c)), 0.03
                while t < 1.6:
                    r = b0 - V * (t + 0.02)
                    x, y = r[:2] / max(r[2], 1e-6) * 0.5 + 0.5
                    if r[2] < 1e-3 or not (0 <= x < 1 and 0 <= y < 1):
                        break
                    jj = int(e[int(y * ALTO), int(x * ANCHO)])
                    if jj != j and not (tipo_[jj] == 2 and de_[jj] == j):
                        break
                    t += 0.02
                largo.append(t)
            L = float(np.quantile(largo, 0.25))
            avance = 4.0 if lado in ("izq", "der") or abs(n[1]) > 0.35 else 1.6
            for s in (1, 2):                                                     # sin darse la vuelta en las tomas vecinas
                for b_ in B:
                    w0, w1 = float(g[j, s, 3] @ b_), float(g[j, s, 3] @ V)
                    if w0 <= 0:
                        avance = 0
                    elif w1 < 0:
                        avance = min(avance, 0.7 * w0 / -w1)
            # La tabla sigue recta: el punto se busca a lo largo de la veta, hacia dentro de la foto.
            v_, l_ = np.zeros(3), 0.0
            if j in veta:
                v = np.linalg.solve(A, veta[j][0])
                fuera_ = (v[eje] / m[2] - m[eje] * v[2] / m[2] ** 2) * q
                entra = abs(fuera_) / max(np.linalg.norm(v[:2] / m[2] - m[:2] * v[2] / m[2] ** 2), 1e-9)   # si va casi paralela al borde no sirve
                if entra > 0.12:
                    v = v if fuera_ > 0 else -v
                    largo = []
                    for c in np.linspace(max(c0, -0.97), min(c1, 0.97), 5):
                        b0, t = pt(c) / (g[j, 0, 3] @ pt(c)), 0.03
                        while t < 2.4 and dentro(b0 - v * (t + 0.02), j):
                            t += 0.02
                        largo.append(t)
                    if np.quantile(largo, 0.4) > 0.1:
                        v_, l_ = v, float(np.quantile(largo, 0.4))
            if not l_:                                                       # mucho detalle sin dirección: hojas, reflejos
                f = {"izq": np.s_[a:b, :ANCHO * 8 // 100], "der": np.s_[a:b, -ANCHO * 8 // 100:], "arr": np.s_[:ALTO * 12 // 100, a:b], "aba": np.s_[-ALTO * 12 // 100:, a:b]}[lado]
                l_ = -1.0 if detalle[f][e[f] == j].mean() > REVUELTO else 0.0
            if avance > 0.05:
                sal.append([*B[0], *B[1], *V, avance, L, j, *v_, l_])
    return np.array(sal, "<f4").reshape(-1, 16)


# ── Afinado: lo que se mueve cada punto, además de su pieza, para caer en su sitio exacto de la toma vecina ──
RX, RY, BX, BY = 109, 57, 18, 8                         # rejilla de 06b_afinar.py: 72 x 40 celdas y margen


def afinado(k, n):
    """Desplazamientos (piezas, 2 sentidos, RY, RX, 3) en metros de la web por 1/z."""
    d = np.zeros((n, 2, RY, RX, 3), np.float32)
    for s, (a, b, lado) in enumerate(((k, k + 1, "vuelta"), (k + 1, k + 2, "ida"))):
        ruta = TRABAJO / "ajustes" / f"{a:02d}_{b:02d}.npz"
        if 1 <= a and b <= N and ruta.exists():
            d[:, s] = np.load(ruta)[lado] @ TW[:3, :3].cpu().numpy().T
    return d


def en_rejilla(d, l, x, y):
    """Valor de la rejilla de la pieza l en un punto de la foto, de -1 a 1."""
    gx, gy = np.clip((x + 1) / 2 * 72 + BX, 0, RX - 1.001), np.clip((y + 1) / 2 * 40 + BY, 0, RY - 1.001)
    i, j = int(gx), int(gy)
    a, b = gx - i, gy - j
    t = d[l, :, j:j + 2, i:i + 2]
    return (t[:, 0, 0] * (1 - a) + t[:, 0, 1] * a) * (1 - b) + (t[:, 1, 0] * (1 - a) + t[:, 1, 1] * a) * b


def empaquetar(d, cel):
    """Rectángulo que usa cada pieza y sus valores, codificados para que ocupen poco."""
    paso = 1.3e-4 * esc / float(u["f"].max())                                    # un cuarto de píxel a 1920
    cab, val = np.zeros((len(d), 4), np.uint16), []
    for l in range(len(d)):
        c = cel[cel[:, 4] == l][:, :4] / 8192
        if not len(c):
            continue
        x0, x1 = int(np.floor(c[:, 0].min() * 72 + BX + 1e-3)), int(np.ceil(c[:, 2].max() * 72 + BX - 1e-3))
        y0, y1 = int(np.floor(c[:, 1].min() * 40 + BY + 1e-3)), int(np.ceil(c[:, 3].max() * 40 + BY - 1e-3))
        x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, RX - 1), min(y1, RY - 1)
        cab[l] = x0, y0, x1 - x0 + 1, y1 - y0 + 1
        t = np.clip(np.rint(d[l, :, y0:y1 + 1, x0:x1 + 1] / paso), -8000, 8000).astype(np.int32).transpose(0, 3, 1, 2)
        q = np.pad(t, ((0, 0), (0, 0), (1, 0), (1, 0)))
        val.append((q[..., 1:, 1:] - q[..., 1:, :-1] - q[..., :-1, 1:] + q[..., :-1, :-1]).astype("<i2").ravel())
    val = np.concatenate(val)
    return len(val), struct.pack("<f", paso) + cab.astype("<u2").tobytes() + val.tobytes()


def retiradas(k, ids):
    """Cuándo desaparece cada pieza: las que estorban a la toma vecina y las anotadas en guias.json («retirar»)."""
    v = np.where(u["contra"][ids] > 0.45, 0.42, 0.0)
    ancho = np.full(len(ids), 0.30)
    e = np.load(TRABAJO / "piezas" / f"{k+1:02d}.npz")["e"]
    for x, y, hacia, fin in guias.get("retirar", {}).get(f"{k+1:02d}", []):
        j = int(e[min(int(y * ALTO), ALTO - 1), min(int(x * ANCHO), ANCHO - 1)])
        v[j, 0 if hacia == "anterior" else 1], ancho[j] = fin, 0.10
    for j, d in enumerate(u["de"][ids] - ids[0]):                                 # lo adherido se va con su superficie
        if u["tipo"][ids[j]] == 2 and d >= 0 and (v[d] > 0).any():
            v[j], ancho[j] = v[d], ancho[d]
    return v, ancho


solo = [int(v) - 1 for v in sys.argv[1].split(",")] if len(sys.argv) > 1 else range(N)
meta, total, peso_f = {"mapa": [ANCHO, ALTO], "margen": list(FONDO["margen"]), "tomas": []}, 0, 0
for k in range(N):
    r = psi_R[k]                                       # mundo -> cámara, solo guiñada
    meta["tomas"].append({"id": f"{k+1:02d}", "focal": round(float(u["f"][k]), 5), "horizonte": round(float(u["y0"][k]), 5),
                          "pos": (MU @ (C[k] - origen) * esc).cpu().numpy().round(4).tolist(), "guinada": round(float(-np.arctan2(r[2, 0], r[2, 2])), 5)})
    if k not in solo:
        continue
    ids = (dueno == k).nonzero()[:, 0]
    capas = np.load(TRABAJO / "capas" / f"{k+1:02d}.npz")
    Gk, (MX, MY) = GW[ids], FONDO["margen"]
    cel = np.concatenate([celdas(capas["e"], Gk, 0, 1, 0, 1, 0), celdas(capas["e2"], Gk, -MX, 1 + MX, -MY, 1 + MY, 1)])
    mat = np.zeros((len(ids), 40), "<f4")
    mat[:, :36] = Gk.permute(0, 1, 3, 2).reshape(len(ids), 36).cpu().numpy()
    mat[:, 36:38], mat[:, 39] = retiradas(k, ids.cpu().numpy())
    # Señas en binario: 1 = adherida a otra superficie, 2 = tiene pareja en la toma anterior, 4 = la tiene en la siguiente,
    # 8 = siempre delante, 16 = tapa lo que tiene alrededor.
    con = lambda i, lado: np.isin(ids.cpu().numpy(), u["pares"][u["pares"][:, 0] == i][:, lado])
    mat[:, 38] = (u["tipo"][ids.cpu().numpy()] == 2) + 2 * con(k - 1, 2) + 4 * con(k, 1) + 8 * np.isin(np.arange(len(ids)), delanteras(k)) + 16 * tapan(k, ids.cpu().numpy())
    pro = prolongaciones(k, Gk, ids.cpu().numpy())
    dz = afinado(k, len(ids))
    af_ = np.array([np.concatenate([(en_rejilla(dz, int(p[11]), *(b[:2] / b[2])) * b[2]).ravel() for b in (p[:3], p[3:6])]) for p in pro]).reshape(-1, 12)
    pro = np.concatenate([pro[:, :12], af_, pro[:, 12:]], 1).astype("<f4")
    n_af, af = empaquetar(dz, cel)
    crudo = struct.pack("<8I", ANCHO, ALTO, len(cel), len(ids), *FONDO["tam"], len(pro), n_af) + mat.tobytes() + pro.tobytes() + cel.astype("<i2").tobytes() + capas["e"].tobytes() + (capas["e2"] | (hondura(capas["e"], capas["e2"], ids.cpu().numpy()) << 6)).tobytes() + af
    dato = gzip.compress(crudo, 9, mtime=0)
    (SAL / f"{k+1:02d}.bin").write_bytes(dato)
    total += len(dato)
    Image.open(TRABAJO / "capas" / f"{k+1:02d}.png").save(SAL.parent / "fondo" / f"{k+1:02d}.webp", quality=80, method=5)
    peso_f += (SAL.parent / "fondo" / f"{k+1:02d}.webp").stat().st_size
    print(f"{k+1:02d}: {len(ids):2d} planos, {len(cel):5d} celdas, {len(pro):2d} prol, {len(dato)/1e3:4.0f} KB ({len(gzip.compress(af, 9))/1e3:.0f} de afinado)", end="   ", flush=True)
# Paradas intermedias de la cámara (guias.json, «camino»): en metros de la web.
meta["pasos"] = guias.get("camino", [])
(SAL / "camaras.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
print(f"\ngeometria {total/1e6:.2f} MB, segunda capa {peso_f/1e6:.2f} MB, {time.time()-t0:.0f}s")
