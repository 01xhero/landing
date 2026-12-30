"""Etapa 4. Un poco más de habitación alrededor de cada toma y a qué distancia está.

Lo que enseñan las tomas vecinas se coloca en su sitio; lo que no enseña ninguna se pinta (LaMa).

Solo se usa donde ninguna de las dos fotos de un paso llega: una esquina de suelo, el borde
de un giro. Guarda `margen/NN.png` y `margen/NN.npy` a media resolución.

    python 4_margen.py [tomas]
"""
import json
import sys
import time
import types

import cv2
import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image

from a_mano import CORTES
from comun import MODELOS, REPOS, TRABAJO, ruta
from paso import Mitad, Toma, malla, muestra, voltea

SAL = TRABAJO / "margen"
SAL.mkdir(exist_ok=True)
W, H, PX, PY = 836, 470, 230, 185           # foto a media resolución y lo que se añade por cada lado
dev = "cuda"
CAM = np.load(TRABAJO / "camaras.npz")
SEC = json.loads((TRABAJO / "secuencia.json").read_text())
cuales = [int(x) for x in sys.argv[1:]] or [k for k in SEC if not (SAL / f"{k:02d}.npy").exists()]
t0 = time.time()

red = torch.jit.load(str(MODELOS / "lama" / "big-lama.pt"), map_location=dev).eval()
lienzos = {}


def vecinas(k: int):
    """Lo que las tomas de alrededor enseñan fuera del encuadre de k, ya colocado: imagen a media resolución y dónde hay dato."""
    n = SEC.index(k)
    cw, ch = W + 2 * PX, H + 2 * PY
    c, hay = np.zeros((ch, cw, 3), np.uint8), np.zeros((ch, cw), bool)
    t = Toma(k, CAM)
    for j in [SEC[i] for i in (n + 1, n - 1, n + 2, n - 2) if 0 <= i < len(SEC)]:
        if any((k <= a) != (j <= a) for a, _ in CORTES) or not (TRABAJO / "pares" / f"{min(j, k):02d}_{max(j, k):02d}.npz").exists():
            continue
        m = Mitad(Toma(j, CAM), t)
        m.remata()
        vale = ~m.t.cristal
        for z, d in m.salen:
            vale &= ~z
        g, zg, h = voltea(m.q1 * torch.tensor([W / cw, H / ch], device=dev), m.z1, cw, ch, vale=vale)
        # Si en el borde de la foto hay algo cercano (una puerta), lo que sigue es más de eso y no lo que tiene detrás.
        orilla = muestra(t.z[None], (malla(cw, ch) * torch.tensor([cw / W, ch / H], device=dev)).clamp(-0.99, 0.99))[0]
        h = h & ((1 - g.abs()).amin(-1) > 0.02) & (zg < 1.4 * orilla) & (zg > 0.03)
        v = (muestra(m.t.im, g, "bicubic").clamp(0, 1) * 255).byte().permute(1, 2, 0).cpu().numpy()
        h = h.cpu().numpy() & ~hay
        h = cv2.morphologyEx(h.astype(np.uint8), cv2.MORPH_OPEN, np.ones((9, 9), np.uint8)) > 0
        c[h], hay = v[h], hay | h
    return c, hay


with torch.inference_mode():
    for k in cuales:
        f = SAL / f"{k:02d}.png"
        if f.exists() and len(sys.argv) < 2:                # se quedó a medias: la imagen ya estaba
            lienzos[k] = np.asarray(Image.open(f))
            continue
        im = np.asarray(Image.open(ruta(k)).convert("RGB").resize((W, H), Image.LANCZOS))
        # Lo que se sale del encuadre es más de lo mismo, más cerca: la propia foto ampliada desde el horizonte conserva la
        # dirección de las tablas. Sirve de apoyo por fuera, y LaMa une las dos partes.
        yh = (float(CAM["v"][list(CAM["tomas"]).index(k)][7]) + 1) / 2 * H
        T = lambda e, ox, oy: np.float32([[e, 0, ox + W / 2 * (1 - e)], [0, e, oy + yh * (1 - e)]])
        cw, ch = W + 2 * PX, H + 2 * PY
        c = np.zeros((ch, cw, 3), np.uint8)
        for e in (3.4, 2.4, 1.75, 1.32):                     # de fuera adentro, cada copia tapa a la anterior
            v = cv2.warpAffine(im, T(e, PX, PY), (cw, ch), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT)
            q = cv2.warpAffine(np.ones((H, W), np.uint8), T(e, PX, PY), (cw, ch), flags=cv2.INTER_NEAREST)
            c = np.where(q[..., None] > 0, v, c)
        real, hay = vecinas(k)
        c = np.where(hay[..., None], real, c)
        c[PY:PY + H, PX:PX + W] = im
        m = np.zeros((ch, cw), np.float32)
        bx, by = 90, 50                                 # franja que se pinta alrededor de la foto
        m[PY - by:PY + H + by, PX - bx:PX + W + bx] = 1
        m[hay] = 0
        costura = cv2.morphologyEx(hay.astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((9, 9), np.uint8)) > 0
        m[costura] = 1                                  # las uniones también se pintan
        m[PY - 4:PY + H + 4, PX - 4:PX + W + 4] = 1
        m[PY:PY + H, PX:PX + W] = 0
        ah, aw = -ch % 8, -cw % 8
        t = torch.tensor(np.pad(c, ((0, ah), (0, aw), (0, 0)), mode="edge"), device=dev).permute(2, 0, 1)[None].float() / 255
        mt = torch.tensor(np.pad(m, ((0, ah), (0, aw))), device=dev)[None, None]
        r = red(t * (1 - mt), mt)[0, :, :ch, :cw].clamp(0, 1).permute(1, 2, 0).cpu().numpy()
        im = np.where(m[..., None] > 0, (r * 255).astype(np.uint8), c)
        lienzos[k] = im
        Image.fromarray(im).save(SAL / f"{k:02d}.png")
del red
torch.cuda.empty_cache()


def falso(nombre: str, **attrs):
    m = types.ModuleType(nombre)
    for a, v in attrs.items():
        setattr(m, a, v)
    sys.modules[nombre] = m


falso("depth_anything_3.utils.export", export=lambda *a, **k: None)
falso("evo")
falso("evo.core")
falso("evo.core.trajectory", PosePath3D=object)
sys.path.insert(0, str(REPOS / "da3" / "src"))
from depth_anything_3.api import DepthAnything3  # noqa: E402

da = DepthAnything3.from_pretrained(str(MODELOS / "da3mono")).cuda().eval()
for k, im in lienzos.items():
    d = da.inference([Image.fromarray(im)], process_res=1008).depth[0].astype(np.float32)
    d = cv2.resize(d, (im.shape[1], im.shape[0]), interpolation=cv2.INTER_LINEAR)
    # A la misma escala que la distancia de la foto sola.
    s = cv2.resize(np.load(TRABAJO / "mono" / f"{k:02d}.npy"), (W, H), interpolation=cv2.INTER_LINEAR).ravel()
    x = d[PY:PY + H, PX:PX + W].ravel()
    A, w = np.stack([x, np.ones_like(x)], 1), np.ones_like(x)
    for _ in range(8):
        c = np.linalg.lstsq(A * w[:, None], s * w, rcond=None)[0]
        w = 1 / np.sqrt(1 + ((A @ c - s) / (0.03 * np.median(s))) ** 2)
    np.save(SAL / f"{k:02d}.npy", (d * c[0] + c[1]).astype(np.float32))
print(len(lienzos), "tomas", f"{time.time()-t0:.0f} s")
