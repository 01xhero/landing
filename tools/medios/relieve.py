"""Convierte una fotografía en una escena con relieve por la que la cámara puede moverse.

Calcula la distancia de cada píxel (DA3MONO-LARGE, Apache 2.0), corrige su escala con
una superficie plana conocida (el suelo) y pinta lo que hay detrás de los objetos
cercanos (LaMa, Apache 2.0), para que al desplazar la cámara no aparezcan huecos.

Escribe en public/media/relieve/NOMBRE/:
  color.webp    la fotografía, para pantallas grandes (color_m.webp, para las pequeñas)
  fondo.webp    lo que hay detrás de los objetos cercanos
  relieve.bin   gzip: 1/z de la foto y 1/z del fondo (12 bits, diferencias por fila), a tamaño reducido
  relieve.json  tamaños, focal y escala

    python relieve.py FOTO NOMBRE [--suelo x0,y0,x1,y1] [--focal 0.5] [--altura 1.5]

--suelo   zona de suelo despejado, en fracciones de la foto; sirve de regla
--focal   distancia focal dividida por el ancho; si falta se lee de la propia foto
--altura  altura de la cámara sobre el suelo, en metros
"""
import argparse
import gzip
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruccion"))
from comun import MODELOS, WEB, preparar_da3  # noqa: E402

dev = "cuda" if torch.cuda.is_available() else "cpu"


def focal_exif(im):
    """35 mm equivalentes -> focal dividida por el ancho de la foto."""
    try:
        mm = im.getexif().get_ifd(0x8769).get(0xA405)
    except Exception:
        mm = None
    if not mm:
        return None
    w, h = im.size
    return float(mm) / 43.27 * (w * w + h * h) ** 0.5 / w


def distancia(im, lado=1288):
    preparar_da3()
    from depth_anything_3.api import DepthAnything3
    m = DepthAnything3.from_pretrained(str(MODELOS / "da3mono")).to(dev).eval()
    p = m.inference([im], process_res=lado)
    z = p.depth[0].astype(np.float32)
    cielo = p.sky[0] if p.sky is not None else np.zeros_like(z, bool)
    del m
    torch.cuda.empty_cache()
    return z, cielo


def plano(q, xy, w):
    """Ajuste robusto de 1/z = a·x + b·y + c."""
    A = np.c_[xy, np.ones(len(xy))]
    for _ in range(12):
        p = np.linalg.solve((A.T * w) @ A + np.eye(3) * 1e-9, (A.T * w) @ q)
        r = A @ p - q
        s = np.median(np.abs(r)) * 1.5 + 1e-6
        w = 1 / (1 + (r / s) ** 2)
    return p, float(np.sqrt(np.mean((r / q) ** 2 * w) / w.mean()))


def guiado(g, c, r, eps):
    caja = lambda x: cv2.boxFilter(x, -1, (2 * r + 1, 2 * r + 1), borderType=cv2.BORDER_REPLICATE)
    mg, mc = caja(g), caja(c)
    a = (caja(g * c) - mg * mc) / (caja(g * g) - mg * mg + eps)
    return caja(a) * g + caja(mc - a * mg)


def difundir(q, sabe, escalas, minimo):
    """Rellena lo que no se sabe con lo que hay alrededor, de cerca a lejos."""
    num, den = np.where(sabe, q, 0).astype(np.float32), sabe.astype(np.float32)
    s, falta = np.zeros_like(num), np.ones(q.shape, bool)
    for e in escalas:
        c = cv2.GaussianBlur(den, (0, 0), e)
        ya = falta & (c > 0.02)
        s = np.where(ya, cv2.GaussianBlur(num, (0, 0), e) / np.maximum(c, 1e-6), s)
        falta &= ~ya
    return np.where(falta, minimo, np.maximum(s, minimo)).astype(np.float32)


def lama(rgb, mascara):
    red = torch.jit.load(str(MODELOS / "lama" / "big-lama.pt"), map_location=dev).eval()
    h, w = mascara.shape
    H, W = (h + 7) // 8 * 8, (w + 7) // 8 * 8
    t = torch.tensor(cv2.copyMakeBorder(rgb, 0, H - h, 0, W - w, cv2.BORDER_REFLECT) / 255, device=dev).permute(2, 0, 1)[None].float()
    m = torch.tensor(cv2.copyMakeBorder(mascara.astype(np.uint8), 0, H - h, 0, W - w, cv2.BORDER_REFLECT), device=dev)[None, None].float()
    with torch.no_grad():
        o = red(t * (1 - m), m)[0].permute(1, 2, 0).clamp(0, 1).float().cpu().numpy() * 255
    return o[:h, :w]


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("foto"); a.add_argument("nombre")
    a.add_argument("--suelo"); a.add_argument("--focal", type=float); a.add_argument("--altura", type=float, default=1.5)
    a.add_argument("--ancho", type=int, default=1920, help="ancho al que se trabaja; el relieve se guarda a 3/4")
    a.add_argument("--grande", type=int, default=2560, help="ancho de la versión para pantallas grandes"); a.add_argument("--vistas", help="carpeta para imágenes de comprobación")
    a = a.parse_args()
    orig = Image.open(a.foto)
    f = a.focal or focal_exif(ImageOps.exif_transpose(orig)) or 0.75
    im = ImageOps.exif_transpose(orig).convert("RGB")
    AN, AL = a.ancho, round(im.height * a.ancho / im.width)
    im = im.resize((AN, AL), Image.LANCZOS)
    rgb = np.asarray(im).copy()
    z, cielo = distancia(im)
    RW, RH = AN * 3 // 4, AL * 3 // 4                                                # el relieve se calcula a 3/4
    z = cv2.resize(z, (RW, RH), interpolation=cv2.INTER_LINEAR)
    cielo = cv2.resize(cielo.astype(np.float32), (RW, RH)) > 0.5
    xs, ys = (np.arange(RW) + 0.5) / RW * 2 - 1, (np.arange(RH) + 0.5) / RH * 2 - 1
    X, Y = np.meshgrid(xs, ys)
    pasa = AL / AN
    # ── Escala: con la corrección correcta, el suelo es plano en 1/z ──
    escala, plomada = 1.0, [0, 1, 0]
    if a.suelo:
        x0, y0, x1, y1 = (float(v) for v in a.suelo.split(","))
        s = np.zeros((RH, RW), bool); s[int(y0 * RH):int(y1 * RH):4, int(x0 * RW):int(x1 * RW):4] = True
        xy, zs = np.c_[X[s], Y[s]], z[s]
        mejor = min(((plano(1 / (zs + d), xy, np.ones(len(zs))), d) for d in np.linspace(-0.6, 1.5, 85) * np.median(zs) if (zs + d).min() > 0.02 * np.median(zs)), key=lambda t: t[0][1])
        (p, e), d = mejor
        z = z + d
        n = np.array([p[0] * 2 * f, p[1] * 2 * f / pasa, p[2]])                      # normal del suelo en ejes de cámara
        alt = 1 / np.linalg.norm(n)
        plomada = (n / np.linalg.norm(n) * np.sign(n[1])).round(4).tolist()
        escala = a.altura / alt
        print(f"suelo: corrección {d/np.median(zs):+.2f}, error {100*e:.1f}%, normal {np.round(n/np.linalg.norm(n), 2)}, escala {escala:.3f}")
    z = np.where(cielo, 1e4, np.maximum(z * escala, 0.05))
    q = np.clip(1 / z, 0, 20).astype(np.float32)
    # El cielo no tiene detalle que delate su distancia: se le da la de los árboles que lo
    # tocan, y así las hojas no se recortan contra él.
    lejano = ~cielo & (q < 0.28)
    q = np.where(cielo, difundir(q, lejano, (6, 20, 60, 160), 0.08), q).astype(np.float32)
    # ── Bordes nítidos: el relieve sigue los de la foto ──
    gris = cv2.cvtColor(cv2.resize(rgb, (RW, RH), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
    med = cv2.medianBlur((q / q.max() * 65535).astype(np.uint16), 5).astype(np.float32) / 65535 * q.max()
    k = np.ones((9, 9), np.uint8)
    lo, hi = cv2.erode(med, k), cv2.dilate(med, k)
    salto = hi > lo * 1.16 + 0.02
    fino = guiado(gris, med, 7, 4e-4)
    # En un salto no hay valores intermedios: cada píxel pertenece a lo de delante o a lo de
    # detrás, con el contorno suavizado y dos píxeles de margen para lo de delante.
    delante = cv2.GaussianBlur((fino > (lo + hi) / 2).astype(np.float32), (0, 0), 2.2) > 0.36
    q = np.where(salto, np.where(delante, hi, lo), med).astype(np.float32)
    # ── Lo que hay detrás ──
    k = np.ones((5, 5), np.uint8)
    lo, hi = cv2.erode(q, k), cv2.dilate(q, k)
    borde = hi > lo * 1.12 + 0.015
    canto = borde & (q < (lo + hi) / 2)                                              # lado lejano del salto
    _, et = cv2.distanceTransformWithLabels((~canto).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    dist = cv2.distanceTransform((~canto).astype(np.uint8), cv2.DIST_L2, 5)
    tabla = np.zeros(et.max() + 1, np.float32); tabla[et[canto]] = lo[canto]
    lejos = tabla[et]
    tapa = (q > lejos * 1.10 + 0.012) & (dist < 0.22 * RW)                           # puede ocultar algo
    q2 = np.where(tapa, np.minimum(difundir(q, ~tapa, (6, 18, 54, 130), 0.05), lejos * 1.05 + 0.004), q).astype(np.float32)
    q2 = np.where(tapa, cv2.GaussianBlur(q2, (0, 0), 9), q2).astype(np.float32)
    # Se borra lo cercano con un margen, para que no deje su cerco en lo que se pinta detrás.
    LW, LH = AN // 2, AL // 2
    m = cv2.resize(cv2.dilate((tapa | borde).astype(np.uint8), np.ones((11, 11), np.uint8)), (LW, LH), interpolation=cv2.INTER_NEAREST)
    chica = cv2.resize(rgb, (LW, LH), interpolation=cv2.INTER_AREA).astype(np.float32)
    b1 = lama(cv2.resize(chica, (LW // 2, LH // 2), interpolation=cv2.INTER_AREA), cv2.resize(m, (LW // 2, LH // 2), interpolation=cv2.INTER_NEAREST) > 0)
    fondo = np.where(m[..., None] > 0, cv2.resize(b1, (LW, LH), interpolation=cv2.INTER_CUBIC), chica)
    util = cv2.resize(cv2.dilate((tapa & (dist < 0.13 * RW) | borde).astype(np.uint8), np.ones((13, 13), np.uint8)), (LW, LH), interpolation=cv2.INTER_NEAREST)
    fondo = np.where(util[..., None] > 0, fondo, cv2.GaussianBlur(fondo.astype(np.float32), (0, 0), 16)).clip(0, 255).astype(np.uint8)
    # ── Salida ──
    sal = WEB / "public" / "media" / "relieve" / a.nombre
    sal.mkdir(parents=True, exist_ok=True)
    qm = float(q.max())
    # 12 bits, en diferencias por fila y con los bytes altos y bajos separados; el fondo, solo donde cambia
    dato = b""
    BW, BH = RW, RH
    for t in (q, np.where(tapa | (np.abs(q2 - q) > 1e-6), q2, 0)):
        n_ = (t / qm * 4095).round().astype(np.int32)
        d = np.diff(n_, axis=1, prepend=0).astype(np.int16).view(np.uint16)
        dato += (d & 255).astype(np.uint8).tobytes() + (d >> 8).astype(np.uint8).tobytes()
    (sal / "relieve.bin").write_bytes(gzip.compress(dato, 9, mtime=0))
    ImageOps.exif_transpose(orig).convert("RGB").resize((a.grande, round(a.grande * AL / AN)), Image.LANCZOS).save(sal / "color.webp", quality=80, method=6)
    im.resize((AN * 5 // 6, AL * 5 // 6), Image.LANCZOS).save(sal / "color_m.webp", quality=80, method=6)
    Image.fromarray(fondo).save(sal / "fondo.webp", quality=76, method=6)
    (sal / "relieve.json").write_text(json.dumps({"ancho": AN, "alto": AL, "relieve": [BW, BH], "focal": round(f, 4), "cercania": round(qm, 5), "plomada": plomada}, indent=1), encoding="utf-8")
    print(f"focal {f:.3f} · distancias {1/qm:.2f} m a {1/np.quantile(q[q > 0], 0.02):.1f} m · " + ", ".join(f"{p.name} {p.stat().st_size/1e3:.0f} KB" for p in sorted(sal.iterdir())))
    if a.vistas:
        v = lambda t: cv2.applyColorMap((np.clip(t / np.quantile(q, 0.985), 0, 1) ** 0.6 * 255).astype(np.uint8), cv2.COLORMAP_TURBO)[..., ::-1]
        t = np.hstack([cv2.resize(rgb, (RW, RH)), v(q), v(q2), cv2.resize(fondo, (RW, RH))])
        Image.fromarray(t).resize((t.shape[1] * 700 // RH, 700)).save(Path(a.vistas) / f"relieve_{a.nombre}.jpg", quality=88)
