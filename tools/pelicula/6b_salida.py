"""Etapa 6b. El final de la película: desde la última toma, la cámara sube hasta la ventana y sale por ella.

Solo hace falta la última foto. La pared de la ventana es un plano exacto y todo lo demás se mueve con su
distancia. Lo que se ve al otro lado del vidrio no se dibuja aquí: de cada fotograma se guardan las esquinas
del vidrio, y la página enseña por ellas la escena siguiente.

    python 6b_salida.py            después de la etapa 6, y siempre que se repita
    python 6b_salida.py --ver X    además, guarda en X una hoja con todos los fotogramas
"""
import argparse
import importlib
import json

import numpy as np
import torch
from PIL import Image

import paso as P_
from comun import ANCHO, TRABAJO
from paso import DEV, RAZ, RX, Camara, Toma, contorno, gauss, malla, muestra, remienda, tapa, voltea

pel = importlib.import_module("6_pelicula")
A_, H_, MAPA, SAL = pel.A_, pel.H_, pel.MAPA, pel.SAL

# Pared de la ventana y, dentro de ella, dónde hay madera para medirla y el vidrio por el que se sale (en % de la última toma).
PARED = [(19.05, 17.8), (42.2, 23.4), (42.2, 67.2), (19.6, 72.5)]
MADERA = [(20.8, 39.5), (41.8, 40.2), (41.8, 65.5), (20.8, 70.5)]
VIDRIO = [(33.0, 30.85), (41.35, 32.35), (41.35, 38.45), (33.05, 37.55)]
# Otras superficies planas que se cruzan al salir: qué parte de la foto ocupan y dónde medirlas. Lo que cuelga de ellas va pegado.
LISAS = [
    ([(-1, -1), (15.2, -1), (19.0, 17.8), (19.5, 72.5), (14.8, 101), (-1, 101)], [(1, 45), (12.6, 48), (19.2, 53), (19.2, 70), (6, 90), (1, 90)]),
    ([(44.7, 23.6), (58.3, 8.6), (58.3, 58.5), (51.5, 60.5), (45.2, 67)], [(45.5, 41), (57.8, 40), (57.8, 57), (45.5, 63)]),
    ([(58.4, -1), (65.6, -1), (65.6, 40), (64, 58.5), (58.4, 60)], [(58.8, 34), (61.6, 36), (61.6, 57), (58.8, 58)]),
]
FOTOGRAMAS = 22


def plano(t: Toma, donde) -> torch.Tensor:
    """Distancia inversa de una superficie plana, lineal en la imagen."""
    m = contorno(donde)
    P, v = torch.cat([RX[m], torch.ones(int(m.sum()), 1, device=DEV)], 1), 1 / t.z[m]
    w = torch.ones_like(v)
    for _ in range(12):
        c = torch.linalg.lstsq(P * w[:, None], (v * w)[:, None]).solution[:, 0]
        r = ((P @ c) - v).abs() / v.median()
        w = 1 / (1 + (r / 0.02) ** 2)
    print(f"plano: resto {float(r.median()) * 100:.2f} %")
    return c


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--ver")
    o = ap.parse_args()
    sec = json.loads((TRABAJO / "secuencia.json").read_text())
    cams = np.load(TRABAJO / "camaras.npz")
    n, luz = pel.medir(sec)
    ultimo = int(sum(n))
    with torch.inference_mode():
        t = Toma(sec[-1], cams)
        t.luz = torch.tensor(luz[-1], device=DEV).float()[:, None, None]
        en_plano = lambda c, p: (p[..., 0] * c[0] + p[..., 1] * c[1] + c[2]).clamp(min=1e-3)
        z = t.z
        for zona, donde in LISAS:
            z = torch.where(contorno(zona), 1 / en_plano(plano(t, donde), RX), z)
        c = plano(t, MADERA)
        inv = lambda p: en_plano(c, p)
        pared = contorno(PARED)
        z = torch.where(pared, 1 / inv(RX), z)
        X = t.cam.mundo(RX, z)
        esq = torch.tensor(VIDRIO, device=DEV) / 50 - 1
        V = t.cam.mundo(esq, 1 / inv(esq))
        C = V.mean(0)
        v0 = t.cam.v.clone()
        d0 = C - v0[:3]
        D0 = d0.norm()
        # Hacia fuera de la pared: a la mitad entre mirarla de frente y seguir como venía la cámara.
        nor = torch.linalg.cross(V[1] - V[0], V[3] - V[0])
        nor = nor / nor.norm() * torch.sign((nor * d0).sum())
        fin = d0 / D0 + nor
        fin = fin / fin.norm()
        ancho, alto = (V[1] - V[0]).norm(), (V[3] - V[0]).norm()
        f0, f1 = float(v0[6].exp()), 0.6
        Df = min(float(ancho) * f1, float(alto) * f1 / RAZ) / 1.35
        s0 = t.cam.ve(C[None])[0][0]
        print(f"vidrio a {float(D0) * 4.1:.1f} m; la imagen crece {float(D0) / Df:.1f} veces")

        def camara(w: float) -> Camara:
            """Se acerca siempre en la misma proporción (así el vidrio crece a ritmo constante), arrancando despacio."""
            a = 0.24
            k = (w * w / (2 * a) if w < a else w - a / 2) / (1 - a / 2)
            e = float(P_.suave(0, 0.85, w))
            u = d0 / D0 * (1 - e) + fin * e
            pos = C - u / u.norm() * D0 * (Df / D0) ** k
            v = v0.clone()
            v[:3] = pos
            f = f0 + (f1 - f0) * e
            v[6] = np.log(f)
            d = C - pos
            sx, sy = s0 * (1 - e)
            v[3] = torch.atan2(d[0], d[2]) - torch.atan(sx * 0.5 / f)
            v[4] = v0[4] * (1 - e)
            v[5] = v0[5] * (1 - e)
            # La cámara no cabecea: para que el vidrio quede en su sitio se mueve el horizonte.
            v[7] = 0
            v[7] = sy - Camara(v).ve(C[None])[0][0, 1]
            return Camara(v)

        aqui = malla(A_, H_)

        def pinta(cam: Camara, vecinas):
            p, zz = cam.ve(X)
            amplia = float((D0 / (C - cam.v[:3]).norm()))
            g, zt, hay = voltea(p, zz, A_, H_, dens=min(9, 3 + int(amplia)), vale=~pared)
            # La pared, punto por punto: rayo de cada píxel hasta el plano.
            P0, r = cam.v[:3], cam.mundo(aqui, torch.ones(H_, A_, device=DEV)) - cam.v[:3]
            k = ((V[0] - P0) * nor).sum() / (r * nor).sum(-1)
            q, zq = t.cam.ve(P0 + r * k[..., None])
            en = (k > 0) & (zq > 0.01) & (muestra(pared[None].float(), q)[0] > 0.5) & (q.abs().amax(-1) < 1)
            en &= ~hay | (k < zt * 1.05)
            g, zt, hay = torch.where(en[..., None], q, g), torch.where(en, k, zt), hay | en
            c = muestra(t.fina, g, "bicubic").float().clamp(0, 1) * t.luz
            nada = ~hay
            if nada.any():
                M = t.margen
                zb = muestra(t.z[None], M.borde)[0]
                pm, zm = cam.ve(t.cam.mundo(M.R, M.z * muestra(z[None], M.borde)[0] / zb))
                gm, _, hm = voltea(pm, zm, A_, H_, dens=min(9, 5 + int(amplia)), vale=M.fuera)
                c = torch.where(nada & hm, muestra(M.im, gm, "bicubic").clamp(0, 1) * t.luz, c)
                nada &= ~hm
                if nada.any():
                    c = remienda(tapa(c, nada, torch.where(hay, zt, torch.ones_like(zt))), nada)
            Y = torch.where(en[..., None], P0 + r * k[..., None], muestra(X.permute(2, 0, 1), g, "nearest").permute(1, 2, 0))
            return c, 1 / zt.clamp(min=0.02), [v.ve(Y)[0] - aqui for v in vecinas], hay, float(nada.float().mean())

        def mapa(f, hay):
            h = hay.float()[None]
            red = lambda x: torch.nn.functional.adaptive_avg_pool2d(x[None], (MAPA[1], MAPA[0]))[0]
            num, den = red(f * h), red(h)
            return P_.tapa(num / den.clamp(min=1e-3), den[0] < 0.05, torch.ones(MAPA[1], MAPA[0], device=DEV)).cpu().numpy().astype(np.float32)

        def esquinas(cam):
            return ((cam.ve(V)[0] + 1) / 2).cpu().numpy()

        # La última toma ya está dibujada: solo falta decir a dónde se mueve ahora.
        f = SAL / f"{ultimo:04d}.npz"
        d = dict(np.load(f))
        _, _, fl, hay, _ = pinta(camara(0), [camara(1 / FOTOGRAMAS)])
        np.savez(f, **{**d, "sig": mapa(fl[0].permute(2, 0, 1), hay), "hueco": esquinas(camara(0))})
        ims = []
        for j in range(1, FOTOGRAMAS + 1):
            cam = camara(j / FOTOGRAMAS)
            ve = [camara((j - 1) / FOTOGRAMAS)] + ([camara((j + 1) / FOTOGRAMAS)] if j < FOTOGRAMAS else [])
            c, iv, fl, hay, falta = pinta(cam, ve)
            fl = [mapa(x.permute(2, 0, 1), hay) for x in fl]
            k = ultimo + j
            im = Image.fromarray((c * 255).round().byte().permute(1, 2, 0).cpu().numpy())
            im.save(SAL / f"{k:04d}.png", compress_level=1)
            np.savez(SAL / f"{k:04d}.npz", ant=fl[0], sig=fl[1] if len(fl) > 1 else np.zeros_like(fl[0]), inv=mapa(iv[None], hay), cam=cam.v.cpu().numpy(), toma=sec[-1] + j / FOTOGRAMAS, hueco=esquinas(cam))
            ims.append((im.resize((376, 212)), esquinas(cam)))
        print(f"{FOTOGRAMAS} fotogramas, del {ultimo + 1} al {ultimo + FOTOGRAMAS}")
        if o.ver:
            from PIL import ImageDraw
            h = Image.new("RGB", (5 * 379, -(-len(ims) // 5) * 215))
            for i, (im, e) in enumerate(ims):
                ImageDraw.Draw(im).polygon([tuple(p) for p in e * [376, 212]], outline=(255, 0, 255))
                h.paste(im, (i % 5 * 379, i // 5 * 215))
            h.save(o.ver, quality=90)
