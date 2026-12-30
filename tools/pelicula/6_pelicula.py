"""Etapa 6. La película: todos los fotogramas del recorrido y, de cada uno, a dónde va cada punto en el anterior y en el siguiente.

    python 6_pelicula.py                 entera
    python 6_pelicula.py --pasos 0-12    solo esos pasos (para repartir el trabajo entre dos procesos)
    python 6_pelicula.py --medir         solo cuenta fotogramas

Escribe en .trabajo/pelicula/fotogramas: NNNN.png (la imagen) y NNNN.npz (movimiento y distancia). La etapa 7 los comprime.
"""
import argparse
import json
import time

import numpy as np
import torch
from PIL import Image

import paso as P_
from a_mano import RITMO
from comun import TRABAJO
from paso import DEV, PX, RX, Paso, Toma, campos, gauss, lee, muestra

A_, H_ = 1920, 1080
MAPA = (208, 117)
# Cuánto se mueve la imagen de un fotograma a otro, en píxeles de la toma. Con menos, más fotogramas y más peso.
PIXELES = 34
SAL = TRABAJO / "fotogramas"


def medir(sec):
    """Fotogramas de cada paso, según lo que se mueve la imagen, y luz que iguala cada toma con las de alrededor."""
    f = TRABAJO / "medidas.json"
    v = json.loads(f.read_text()) if f.exists() else {}
    for a, b in zip(sec, sec[1:]):
        if (c := f"{a}-{b}") in v:
            continue
        q, err = campos(a, b)
        ok = (err < 2) & (q.abs().amax(-1) < 0.98)
        d = ((q - RX) * PX).norm(dim=-1)[ok]
        ia, ib = gauss(lee(a), 6), muestra(gauss(lee(b), 6), q)
        r = ((ib + 0.02) / (ia + 0.02)).log()[:, ok]
        paso_ = max(1, d.numel() // 200000)
        v[c] = dict(px=[round(float(torch.quantile(d[::paso_], x)), 1) for x in (0.5, 0.8, 0.95)], luz=[round(float(x[::paso_].median()), 4) for x in r])
    f.write_text(json.dumps(v))
    n = []
    for a, b in zip(sec, sec[1:]):
        p = v[f"{a}-{b}"]["px"]
        n.append(int(max(3, np.ceil(p[1] / PIXELES)) * RITMO.get((a, b), 1) + 0.5))
    c = np.concatenate([np.zeros((1, 3)), np.cumsum([v[f"{a}-{b}"]["luz"] for a, b in zip(sec, sec[1:])], 0)])
    s = np.stack([np.average(c[max(0, i - 3):i + 4], axis=0, weights=np.exp(-((np.arange(max(0, i - 3), min(len(sec), i + 4)) - i) / 1.6) ** 2)) for i in range(len(sec))])
    return n, np.exp((s - c).clip(-0.14, 0.14))


def marcha(cams, sec, n):
    """Velocidad de la cámara al pasar por cada toma, por fotograma: sin esquinas y sin pasarse de largo."""
    v = np.stack([cams["v"][list(cams["tomas"]).index(k)] for k in sec]).astype(np.float64)
    d = np.diff(v, axis=0) / np.array(n)[:, None]
    w = np.zeros_like(v)
    for i in range(1, len(sec) - 1):
        a, b = d[i - 1], d[i]
        w[i] = np.where(a * b > 0, 2 * a * b / np.where(a + b == 0, 1, a + b), 0)
    w[-1] = d[-1] * 0.4
    return w


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pasos")
    ap.add_argument("--medir", action="store_true")
    o = ap.parse_args()
    SAL.mkdir(parents=True, exist_ok=True)
    sec = json.loads((TRABAJO / "secuencia.json").read_text())
    cams = np.load(TRABAJO / "camaras.npz")
    n, luz = medir(sec)
    ini = np.concatenate([[0], np.cumsum(n)])
    if o.medir:
        print(*[f"{a}-{b}:{x}" for a, b, x in zip(sec, sec[1:], n)], "\ntotal", ini[-1] + 1)
        print("luz", *[f"{k}:{'/'.join(f'{x:.2f}' for x in l)}" for k, l in zip(sec, luz)])
        raise SystemExit
    torch.cuda.set_per_process_memory_fraction(0.45)
    vel = marcha(cams, sec, n)
    a0, a1 = (int(x) for x in o.pasos.split("-")) if o.pasos else (0, len(sec) - 2)
    tomas, t0 = {}, time.time()

    def toma(i):
        if i not in tomas:
            for j in [j for j in tomas if abs(j - i) > 1]:
                del tomas[j]
            tomas[i] = Toma(sec[i], cams)
            tomas[i].luz = torch.tensor(luz[i], device=DEV).float()[:, None, None]
        return tomas[i]

    def hazpaso(i):
        g = lambda x: torch.tensor(x, device=DEV).float()
        return Paso(toma(i), toma(i + 1), lleva=(g(vel[i] * n[i]), g(vel[i + 1] * n[i])))

    def mapa(f, hay):
        """Reduce un campo a la resolución de los mapas sin contar los huecos."""
        h = hay.float()[None]
        num = torch.nn.functional.adaptive_avg_pool2d((f * h)[None], (MAPA[1], MAPA[0]))[0]
        den = torch.nn.functional.adaptive_avg_pool2d(h[None], (MAPA[1], MAPA[0]))[0]
        return P_.tapa(num / den.clamp(min=1e-3), den[0] < 0.05, torch.ones(MAPA[1], MAPA[0], device=DEV)).cpu().numpy().astype(np.float32)

    with torch.inference_mode():
        antes = None
        for i in range(a0, a1 + 1):
            if antes is None and i > 0:
                antes = hazpaso(i - 1)
            P = hazpaso(i)
            for j in range(n[i] + (1 if i == len(sec) - 2 else 0)):
                w, k = j / n[i], ini[i] + j
                ve = [x for x in ((j + 1) / n[i], (j - 1) / n[i]) if 0 <= x <= 1]
                c, inv, fl, hay = P.pinta(w, A_, H_, vecinos=ve)
                fl = [mapa(x.permute(2, 0, 1), hay) for x in fl]
                sig = fl[0] if w < 1 else np.zeros_like(fl[0])
                if j > 0:
                    ant = fl[-1]
                elif antes is not None:
                    _, _, f2, h2 = antes.pinta(1.0, A_, H_, vecinos=[1 - 1 / n[i - 1]])
                    ant = mapa(f2[0].permute(2, 0, 1), h2)
                else:
                    ant = np.zeros_like(sig)
                Image.fromarray((c * 255).round().byte().permute(1, 2, 0).cpu().numpy()).save(SAL / f"{k:04d}.png", compress_level=1)
                np.savez(SAL / f"{k:04d}.npz", sig=sig, ant=ant, inv=mapa(inv[None], hay), cam=P.camara(w).v.cpu().numpy(), toma=sec[i] + (sec[i + 1] - sec[i]) * w)
            print(f"{sec[i]}-{sec[i+1]}  {n[i]} fotogramas, huecos {P.huecos*100:.1f} %  {time.time()-t0:.0f} s", flush=True)
            antes = P
            torch.cuda.empty_cache()
