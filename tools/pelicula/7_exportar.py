"""Etapa 7. Lo que usa la página: los fotogramas en dos tamaños, los mapas de movimiento y pelicula.json.

    python 7_exportar.py              solo lo que haya cambiado
    python 7_exportar.py --todo       todo de nuevo
    python 7_exportar.py --calidad 72

Escribe public/media/pelicula: grande/NNNN.webp, movil/NNNN.webp, mapas/NN.webp y pelicula.json, que lee
src/motor/EscenaPelicula.ts. Los números empiezan en 1.
"""
import argparse
import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from PIL import Image

from comun import TRABAJO, WEB

ENTRA = TRABAJO / "fotogramas"
SAL = WEB / "public" / "media" / "pelicula"
GRANDE, MOVIL = (1920, 1080), (1280, 720)
MAPA = (208, 117)
PLIEGO = 16


def comprime(args) -> int:
    k, calidad = args
    im = Image.open(ENTRA / f"{k:04d}.png").convert("RGB")
    n = 0
    for nombre, t, q in (("grande", GRANDE, calidad), ("movil", MOVIL, calidad - 2)):
        f = SAL / nombre / f"{k + 1:04d}.webp"
        (im if im.size == t else im.resize(t, Image.LANCZOS)).save(f, "WEBP", quality=q, method=6)
        n += f.stat().st_size
    return n


def tendencia(c: np.ndarray) -> np.ndarray:
    """El movimiento general (un plano por componente), sin contar lo que se sale de él. Lo que queda son números pequeños: caben en 8 bits con más detalle."""
    H, W = c.shape[1:]
    x, y = np.meshgrid((np.arange(W) + 0.5) / W, (np.arange(H) + 0.5) / H)
    A = np.stack([x.ravel(), y.ravel(), np.ones(W * H)], 1)
    r = []
    for v in c:
        v = v.ravel()
        w = np.ones(len(v))
        for _ in range(8):
            m = np.linalg.lstsq(A * w[:, None], v * w, rcond=None)[0]
            e = np.abs(A @ m - v)
            w = 1 / np.sqrt(1 + (e / (np.median(e) * 2 + 1e-6)) ** 2)
        r.append(m)
    return np.array(r)


def teselas(k: int):
    """Los cinco mapas de un fotograma, en grises, y lo que hace falta para deshacer la escala."""
    d = np.load(ENTRA / f"{k:04d}.npz")
    x, y = np.meshgrid((np.arange(MAPA[0]) + 0.5) / MAPA[0], (np.arange(MAPA[1]) + 0.5) / MAPA[1])
    P = np.stack([x, y, np.ones_like(x)])
    gris, ficha = [], {}
    for clave in ("sig", "ant"):
        c = d[clave] / 2                                  # de -1..1 a fracción de la imagen
        c = np.nan_to_num(c).clip(-1.5, 1.5)
        m = tendencia(c)
        r = c - np.tensordot(m, P, 1)
        lo, hi = np.percentile(r, [0.3, 99.7], axis=(1, 2))
        a = np.maximum(hi - lo, 1e-5)
        gris += [np.clip((r[i] - lo[i]) / a[i], 0, 1) for i in (0, 1)]
        ficha[clave] = [*m.ravel(), *lo, *a]
    i = d["inv"][0]
    lo, hi = np.percentile(i, [0.3, 99.7])
    gris.append(np.clip((i - lo) / max(hi - lo, 1e-4), 0, 1))
    ficha["inv"] = [lo, max(hi - lo, 1e-4)]
    v = d["cam"]
    # Giro positivo hacia la izquierda, focal sobre el ancho y horizonte desde el centro, en fracción del alto.
    ficha["cam"] = [-v[3], np.exp(v[6]), v[7] / 2]
    ficha["toma"] = float(d["toma"])
    if "hueco" in d:
        ficha["hueco"] = d["hueco"].round(5).tolist()
    return np.concatenate(gris, 0), ficha


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--todo", action="store_true")
    ap.add_argument("--calidad", type=int, default=68)
    o = ap.parse_args()
    n = len(list(ENTRA.glob("*.npz")))
    assert all((ENTRA / f"{k:04d}.npz").exists() for k in range(n)), "Faltan fotogramas: repite la etapa 6."
    for c in ("grande", "movil", "mapas"):
        (SAL / c).mkdir(parents=True, exist_ok=True)
        for f in (SAL / c).glob("*.webp"):
            if int(f.stem) > (n if c != "mapas" else -(-n // PLIEGO)):
                f.unlink()

    def viejo(k: int) -> bool:
        s = SAL / "movil" / f"{k + 1:04d}.webp"
        return o.todo or not s.exists() or s.stat().st_mtime < (ENTRA / f"{k:04d}.png").stat().st_mtime

    pide = [(k, o.calidad) for k in range(n) if viejo(k)]
    with ProcessPoolExecutor(8) as ex:
        list(ex.map(comprime, pide))
        partes = list(ex.map(teselas, range(n), chunksize=8))

    fichas = [p[1] for p in partes]
    for i in range(0, n, PLIEGO):
        g = np.concatenate([p[0] for p in partes[i:i + PLIEGO]], 1)
        Image.fromarray((g * 255).round().astype(np.uint8)).convert("RGB").save(SAL / "mapas" / f"{i // PLIEGO + 1:02d}.webp", "WEBP", quality=95, method=6)
    r = lambda v: [float(f"{x:.5g}") for x in v]
    datos = dict(
        fotogramas=n, grande=GRANDE, movil=MOVIL, toma=[round(f["toma"], 4) for f in fichas], camara=[r(f["cam"]) for f in fichas],
        mapas=dict(tamano=MAPA, pliego=PLIEGO, sigue=[r(f["sig"]) for f in fichas], viene=[r(f["ant"]) for f in fichas], cerca=[r(f["inv"]) for f in fichas]),
    )
    huecos = [k for k in range(n) if "hueco" in fichas[k]]
    if huecos:
        datos["hueco"] = dict(desde=huecos[0], esquinas=[fichas[k]["hueco"] for k in huecos])
    (SAL / "pelicula.json").write_text(json.dumps(datos, separators=(",", ":")), encoding="utf-8")
    for c in ("grande", "movil", "mapas"):
        fs = list((SAL / c).glob("*.webp"))
        print(f"{c}: {len(fs)} archivos, {sum(f.stat().st_size for f in fs) / 1e6:.1f} MB")
    print(f"pelicula.json: {(SAL / 'pelicula.json').stat().st_size / 1024:.0f} KB, {n} fotogramas, {len(pide)} comprimidos ahora")
