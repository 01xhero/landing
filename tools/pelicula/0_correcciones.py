"""Etapa 0. Pone de acuerdo las tomas que se contradicen entre sí: un objeto que está en una y falta en la siguiente
aparecería o desaparecería de golpe durante el recorrido.

    python 0_correcciones.py            todas
    python 0_correcciones.py 25 63      solo esas

Lo que falta se copia de la toma que lo enseña bien (manda la foto real), colocado en su plano con las parejas de la
etapa 1. Lo que sobra se borra (LaMa). El resultado va a corregidas/NN.png y sustituye a la original en las demás etapas.
La etapa 1 tiene que haberse pasado antes para las parejas que se piden aquí; si falta alguna, se dice cuál.
"""
import json
import sys

import cv2
import numpy as np
from PIL import Image

from a_mano import CRISTALES, PARED_P, caja
from comun import ALTO, ANCHO, FUENTES, MODELOS, TOMAS, TRABAJO

# Pared de la cama con su tubo y su foco doble (así es en las fotos reales), tal como se ve en la 35.
PARED = [(23.1, 17.6), (44.7, 17.6), (44.7, 43.5), (25.4, 43.5), (25.4, 46.7), (23.1, 46.7)]
APOYO = [(22, 17), (45, 17), (45, 44), (22, 44)]
TUBO = [(0, 22.6), (30.2, 22.6), (30.2, 24.9), (0, 24.9)]
# Letrero sobre la encimera y cartel de la piña, tal como se ven en la 67.
LETRERO, PINA = [(62.9, 38.5), (68.6, 38.5), (68.6, 50.0), (62.9, 50.0)], [(39.3, 15.2), (42.9, 15.2), (42.9, 27.4), (39.3, 27.4)]
MURO, PILAR = [(44, 15), (78, 15), (78, 50), (44, 50)], [(38.6, 8), (43.4, 8), (43.4, 45), (38.6, 45)]
# Esquinas de los carteles de la cocina en cada toma: en todas se ponen los de la 17, cada uno en su sitio exacto.
CARTELES = {
    1: [[(45.33, 34.22), (46.71, 34), (46.73, 37.77), (45.32, 37.93)], [(49.69, 33.87), (51.18, 33.56), (51.16, 37.61), (49.63, 37.75)], [(52.4, 38.12), (54.92, 38.02), (54.89, 40.57), (52.43, 40.83)], [(42.18, 39.51), (43.64, 39.47), (43.62, 43.13), (42.22, 43.17)], [(47.35, 41.07), (48.83, 41.06), (48.79, 44.81), (47.4, 44.92)]],
    2: [[(48.59, 32.82), (50.24, 32.63), (50.26, 36.98), (48.61, 37.16)], [(53.71, 32.16), (55.63, 31.92), (55.68, 36.79), (53.71, 37)], [(56.96, 37.48), (60.04, 37.33), (60.08, 40.56), (56.96, 40.62)], [(44.83, 39.09), (46.61, 39.09), (46.61, 43.35), (44.88, 43.33)], [(51.02, 41.04), (52.76, 40.97), (52.74, 45.47), (51.06, 45.47)]],
    3: [[(49.87, 33.65), (51.71, 33.39), (51.76, 38.22), (49.84, 38.4)], [(55.5, 33), (57.62, 32.67), (57.66, 37.87), (55.5, 38.11)], [(59.21, 38.59), (62.66, 38.33), (62.62, 42.03), (59.18, 42.21)], [(45.7, 40.6), (47.58, 40.6), (47.64, 45.32), (45.79, 45.32)], [(52.51, 42.58), (54.47, 42.53), (54.44, 47.61), (52.54, 47.55)]],
    4: [[(49.85, 33.19), (51.75, 32.96), (51.75, 37.94), (49.8, 38.13)], [(55.59, 32.7), (57.76, 32.42), (57.77, 37.69), (55.59, 37.93)], [(59.42, 38.31), (62.84, 37.99), (62.81, 41.82), (59.46, 41.98)], [(45.69, 40.3), (47.63, 40.23), (47.67, 44.99), (45.8, 44.99)], [(52.62, 42.49), (54.55, 42.35), (54.55, 47.43), (52.64, 47.43)]],
    7: [[(55.46, 29.98), (57.51, 29.62), (57.53, 35.24), (55.37, 35.49)], [(62.09, 28.86), (64.66, 28.31), (64.66, 34.7), (62.06, 35.02)], [(66.65, 35.47), (70.87, 35.03), (70.87, 39.69), (66.69, 39.92)], [(50.95, 38.01), (52.99, 38), (52.97, 43.28), (50.98, 43.35)], [(58.5, 40.19), (60.72, 40.11), (60.69, 46.07), (58.53, 46.01)]],
    8: [[(60.7, 27.3), (62.85, 26.75), (62.93, 33.12), (60.7, 33.45)], [(67.88, 25.58), (70.77, 24.85), (70.81, 32.19), (67.9, 32.62)], [(72.99, 32.99), (77.74, 32.2), (77.5, 37.79), (73.04, 38.02)], [(56.38, 36.46), (58.39, 36.23), (58.4, 42.36), (56.44, 42.39)], [(64.07, 38.76), (66.56, 38.55), (66.56, 45.38), (64.09, 45.38)]],
    17: [[(59.28, 25.9), (61.34, 25.19), (61.32, 32.19), (59.22, 32.55)], [(67.14, 23.63), (70.07, 22.78), (70.11, 31.27), (67.15, 31.8)], [(72.65, 32.03), (77.83, 31.53), (77.83, 37.65), (72.65, 38.1)], [(55.25, 35.97), (57.12, 35.68), (57.15, 42.38), (55.28, 42.38)], [(63.18, 38.25), (65.71, 38.11), (65.75, 45.68), (63.24, 45.62)]],
}
# Lo que se ve por la ventana de la cocina, y la cara de la nevera con su etiqueta y su número, también como en la 17.
VENTANA = caja(20, 15, 49.5, 48.5)
NEVERA = {7: [(20.8, 44.3), (28.35, 44.1), (28.35, 80.7), (21, 87.9)], 8: [(18.1, 43.4), (27.4, 43.2), (27.4, 80.3), (18.3, 85.9)], 17: [(6.7, 43.8), (18.9, 43.8), (19.25, 81.3), (7.87, 85.8)]}
NUMERO, ETIQUETA = caja(8.3, 44.3, 10.1, 47.2), caja(15.9, 44.1, 18.85, 50)


def une(j, k, donde, zona=None, ancho=1.0):
    """De la toma j a la k, lo que hay entre las esquinas de `donde` (o solo `zona`), esquina a esquina."""
    a, b = donde[j], donde[k]
    cx, cy = (sum(p[i] for p in a) / 4 for i in (0, 1))
    return (j, zona or [(cx + (x - cx) * ancho, cy + (y - cy) * ancho) for x, y in a], [(*p, *q) for p, q in zip(a, b)], caja(-1, -1, 101, 101), 0)


# toma: [(toma de la que se copia, contorno en ella, zona que da el plano, límites en destino, luz)]
#   límites: (x0, y0, x1, y1) o contorno. luz: 0 objeto suelto, 1 pared entera, 2 lo que se ve tras un cristal; con decimales, la que se dice
COPIAS = {
    k: [(17, [tuple(p) for p in CRISTALES[17][n][0]], VENTANA, CRISTALES[k][n][0], 2) for n in (0, 1)] for k in (1, 2, 3, 4, 7, 8)
}
COPIAS |= {
    19: [(35, PARED, APOYO, (88.4, 28, 97.9, 43.8), 1)],
    20: [(35, PARED, APOYO, (71.95, 28.2, 82.6, 43.6), 1)],
    22: [(35, PARED, APOYO, (65.2, 30, 75.6, 45.4), 1)],
    23: [(35, PARED, APOYO, (62.5, 30.2, 70.6, 46), 1)],
    25: [(35, PARED, APOYO, (54.9, 29.2, 66.2, 47.2), 1)],
    27: [(35, PARED, APOYO, (52, 27, 65.6, 47.2), 1)],
    39: [(37, TUBO, [(16, 17), (41, 17), (41, 43), (16, 43)], (0, 0, 8.2, 60), 0)],
    55: [(67, LETRERO, MURO, (47, 0, 57.05, 100), 0)],
    58: [(67, LETRERO, MURO, (47, 0, 57.7, 100), 0)],
    59: [(67, LETRERO, MURO, (47, 0, 56.75, 100), 0)],
    60: [(67, LETRERO, MURO, (47, 0, 58.6, 100), 0)],
    63: [(67, LETRERO, MURO, (47, 0, 61, 100), 0), (67, PINA, PILAR, (40, 0, 47, 100), 0)],
    64: [(67, LETRERO, MURO, (47, 0, 65, 100), 0), (67, PINA, PILAR, (38, 0, 47, 100), 0)],
    66: [(67, LETRERO, MURO, (47, 0, 76, 100), 0), (67, PINA, PILAR, (36, 0, 46, 100), 0)],
}
# Lo mismo con el sitio señalado a mano: toma: [(toma de la que se copia, contorno en ella, [(x, y, x en destino, y en destino), …], límites, luz)]
# En la 55 el interruptor estaba en el poste y la pared de la derecha era lisa; en la 54 y la 58, no.
FIJAS = {k: [une(17, k, {j: v[n] for j, v in CARTELES.items()}, ancho=1.09) for n in range(5)] for k in (1, 2, 3, 4, 7, 8)}
FIJAS[7] += [une(17, 7, NEVERA, NUMERO), une(17, 7, NEVERA, ETIQUETA)]
# Al quitar la cama de la 7, el rodapié y el suelo que tapaba continúan los de al lado.
FIJAS[7] += [(7, [(75, 69.4), (79.2, 70.5), (79.2, 84), (75, 83)], [(75, 70, 79.1, 71.1), (79, 71, 83.1, 72.15), (79, 80, 83.1, 81.15)], [(79.2, 71.2), (82.32, 72), (82.32, 84), (79.2, 82)], 0.97)]
FIJAS |= {
    55: [(58, caja(93.4, 29.4, 98, 46.2), [(98, 27.8, 88, 32.5), (98, 42, 88, 43.3), (90, 42, 81.92, 43.3)], (84, 30, 88, 50), 0.97),
         (54, caja(88.35, -1, 94, 101), PARED_P, (95.1, -1, 101, 101), 1)],
}
# Perfil vertical que se ensancha hasta el borde: (desde, hasta, altura a la que acaba). En la 17 queda el canto de la puerta, ya cruzada.
ENSANCHAR = {17: (2.15, 3.0, 85.6)}
# Lo que se borra. En la 7 y la 8, la esquina de una cama que nadie más enseña dentro de la cocina; en la 17 queda el canto de la
# puerta, que la cámara ya ha cruzado; la butaca amarilla solo está en dos tomas seguidas.
BORRAR = {
    7: [[(77.2, 60.8), (82.4, 60.8), (82.4, 78.6), (79, 75.6), (77.2, 74)], caja(22.1, 44.8, 23.6, 47.8)],
    8: [[(84.6, 64.2), (88.95, 64.2), (88.95, 82), (86.5, 80), (84.6, 78.4)]],
    17: [(-1, -1), (2.15, -1), (2.15, 84.5), (3, 85.4), (2.5, 92), (2, 101), (-1, 101)],
    22: [(92.7, 100), (94.2, 96.5), (96, 91.2), (97.2, 88), (98.4, 86.2), (100, 84.9), (100, 100)],
    23: [(93, 100), (94.6, 94), (95.8, 89.6), (96.8, 87.2), (98.2, 85.2), (100, 84), (100, 100)],
    55: caja(88.8, 32.4, 93, 46.8),
}

ESC = np.array([ANCHO, ALTO]) / 100
SEC = json.loads((TRABAJO / "secuencia.json").read_text())
SAL = TRABAJO / "corregidas"
SAL.mkdir(parents=True, exist_ok=True)


def original(k: int) -> np.ndarray:
    return np.asarray(Image.open(FUENTES / TOMAS[k - 1]["path"]).convert("RGB")).astype(np.float32)


def mancha(poly, borde: float) -> np.ndarray:
    m = np.zeros((ALTO, ANCHO), np.uint8)
    cv2.fillPoly(m, [np.round(np.array(poly) * ESC * 16).astype(np.int32)], 1, shift=4)
    return cv2.GaussianBlur(cv2.erode(m, np.ones((3, 3), np.uint8), iterations=max(1, int(borde))).astype(np.float32), (0, 0), borde)


def plano(j: int, k: int, zona) -> tuple[np.ndarray, int, float]:
    """Homografía de la toma j a la k para lo que hay dentro de `zona` (en j). Va de toma en toma: entre vecinas se acierta más."""
    a, b = SEC.index(j), SEC.index(k)
    d = 1 if b > a else -1
    H, n, e = np.eye(3), 10 ** 9, 0.0
    for i in range(a, b, d):
        z = cv2.perspectiveTransform(np.array(zona, np.float64)[None] * ESC, H)[0] / ESC
        h, ni, ei = salto(SEC[i], SEC[i + d], z)
        H, n, e = h @ H, min(n, ni), max(e, ei)
    return H / H[2, 2], n, e


def salto(j: int, k: int, zona) -> tuple[np.ndarray, int, float]:
    f = TRABAJO / "pares" / f"{min(j, k):02d}_{max(j, k):02d}.npz"
    if not f.exists():
        raise SystemExit(f"Falta la pareja {min(j, k)}-{max(j, k)}: python 1_parejas.py {min(j, k)}-{max(j, k)}")
    d = np.load(f)
    w, c = (d["ab"], d["cab"]) if j < k else (d["ba"], d["cba"])
    gh, gw = c.shape[-2:]
    yy, xx = np.mgrid[0:gh, 0:gw]
    p = np.stack([(xx + 0.5) / gw * ANCHO, (yy + 0.5) / gh * ALTO], -1)
    q = np.stack([(w[0] + 1) / 2 * ANCHO, (w[1] + 1) / 2 * ALTO], -1)
    m = np.zeros((ALTO, ANCHO), np.uint8)
    cv2.fillPoly(m, [np.round((np.array(zona) * ESC).clip(-9e3, 9e3)).astype(np.int32)], 1)
    ok = (m[p[..., 1].astype(int), p[..., 0].astype(int)] > 0) & (c.reshape(gh, gw) > 0.4)
    if ok.sum() < 1500:
        ok = (m[p[..., 1].astype(int), p[..., 0].astype(int)] > 0) & (c.reshape(gh, gw) > 0.03)
    H, bien = cv2.findHomography(p[ok], q[ok], cv2.USAC_MAGSAC, 2.0, maxIters=5000, confidence=0.999)
    e = np.linalg.norm(cv2.perspectiveTransform(p[ok][None], H)[0] - q[ok], axis=1)
    return H, int(ok.sum()), float(np.median(e))


def lama(im: np.ndarray, m: np.ndarray) -> np.ndarray:
    import torch
    red = torch.jit.load(str(MODELOS / "lama" / "big-lama.pt"), map_location="cuda").eval()
    ys, xs = np.nonzero(m)
    x0, x1 = max(0, xs.min() - 400), min(ANCHO, xs.max() + 400)
    y0, y1 = max(0, ys.min() - 260), min(ALTO, ys.max() + 260)
    t = torch.tensor(im[y0:y1, x0:x1], device="cuda").permute(2, 0, 1)[None] / 255
    mt = torch.tensor(m[y0:y1, x0:x1].astype(np.float32), device="cuda")[None, None]
    ph, pw = -t.shape[2] % 8, -t.shape[3] % 8
    t, mt = (torch.nn.functional.pad(v, (0, pw, 0, ph), mode="replicate") for v in (t, mt))
    with torch.inference_mode():
        r = red(t * (1 - mt), mt)[0, :, :y1 - y0, :x1 - x0].clamp(0, 1).permute(1, 2, 0).cpu().numpy() * 255
    s = im.copy()
    a = cv2.GaussianBlur(m.astype(np.float32), (0, 0), 1.2)[y0:y1, x0:x1, None]
    s[y0:y1, x0:x1] = im[y0:y1, x0:x1] * (1 - a) + r * a
    return s


pedidas = [int(a) for a in sys.argv[1:]] or sorted(set(COPIAS) | set(FIJAS) | set(ENSANCHAR) | set(BORRAR))
for k in pedidas:
    im = original(k)
    if k in BORRAR:
        m = np.zeros((ALTO, ANCHO), np.uint8)
        for p in BORRAR[k] if isinstance(BORRAR[k][0], list) else [BORRAR[k]]:
            cv2.fillPoly(m, [np.round(np.array(p) * ESC).astype(np.int32)], 1)
        im = lama(im, m)
    if k in ENSANCHAR:
        x0, x1, y1 = (np.array(ENSANCHAR[k]) * [ANCHO, ANCHO, ALTO] / 100).tolist()
        yy, xx = np.mgrid[0:int(y1), 0:int(x1)].astype(np.float32)
        im[:int(y1), :int(x1)] = cv2.remap(im, x0 + xx * (x1 - x0) / x1, yy, cv2.INTER_CUBIC)
    for j, zona, apoyo, limite, luz in COPIAS.get(k, []) + FIJAS.get(k, []):
        o = original(j)
        if len(apoyo[0]) == 4:
            p = np.array(apoyo, np.float64).reshape(-1, 2, 2) * ESC
            H = cv2.findHomography(p[:, 0], p[:, 1], 0)[0] if len(p) > 3 else np.vstack([cv2.getAffineTransform(np.float32(p[:, 0]), np.float32(p[:, 1])), [0, 0, 1]])
            n, e = len(p), 0.0
        else:
            H, n, e = plano(j, k, apoyo)
        q = np.array(zona, np.float32) * ESC.astype(np.float32)
        escala = float(np.sqrt(cv2.contourArea(cv2.perspectiveTransform(q[None], H)[0].astype(np.float32)) / cv2.contourArea(q)))
        # Al reducir, la foto se suaviza antes: si no, el tubo sale dentado.
        if escala < 0.9:
            o = cv2.GaussianBlur(o, (0, 0), 0.42 / escala)
        v = cv2.warpPerspective(o, H, (ANCHO, ALTO), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE).clip(0, 255)
        a = np.ones((ALTO, ANCHO), np.float32) if luz == 2 else cv2.warpPerspective(mancha(zona, 5 if luz else 3), H, (ANCHO, ALTO), flags=cv2.INTER_LINEAR)
        lim = np.zeros((ALTO, ANCHO), np.uint8)
        cv2.fillPoly(lim, [np.round(np.array(limite if isinstance(limite, list) else caja(*limite)) * ESC * 16).astype(np.int32)], 1, shift=4)
        lim = lim.astype(np.float32)
        a = a * cv2.GaussianBlur(lim, (0, 0), 0.8)
        if a.max() < 0.05:
            print(f"{k:02d} <- {j:02d}  no se ve", flush=True)
            continue
        # Solo se iguala la claridad, no el color: lo que se copia ya tiene el suyo.
        lum = lambda x, m: float(np.median(x[m] @ np.float32([0.3, 0.59, 0.11])))
        if luz == 2:                                     # lo que hay tras un cristal
            m = a > 0.9
        elif luz:                                        # la pared entera, con su luz
            m = (a > 0.02) & (a < 0.6)
        else:                                            # un objeto suelto: con lo que tiene alrededor
            m = (cv2.dilate((a > 0.02).astype(np.uint8), np.ones((15, 15), np.uint8)) > 0) & (a < 0.02) & (lim > 0)
        g = luz if isinstance(luz, float) else float(np.clip(lum(im, m) / max(1, lum(v, m)), 0.8, 1.1 if luz == 1 else 1.3))
        im = im * (1 - a[..., None]) + (v * g).clip(0, 255) * a[..., None]
        print(f"{k:02d} <- {j:02d}  {n} apoyos, error {e:.1f} px, luz {g:.2f}", flush=True)
    Image.fromarray(im.clip(0, 255).astype(np.uint8)).save(SAL / f"{k:02d}.png")
print("Corregidas:", *pedidas)
