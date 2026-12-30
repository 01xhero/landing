"""Etapa 2. Correspondencias densas entre tomas vecinas con RoMa (MIT + DINOv2 Apache 2.0).

Para cada pareja (i, j) guarda, en ambos sentidos, a qué punto de la otra toma
corresponde cada píxel y con qué certeza.

  python 02_correspondencias.py            primera pasada, imágenes completas
  python 02_correspondencias.py refinar    segunda pasada: usa el ajuste de la
        etapa 3 para recortar cada toma a la zona que comparte con la otra. Es
        imprescindible en los avances largos, donde la escala cambia mucho.

Reanudable. Con RECORRIDO_REHACER="17,18" se recalculan solo esas tomas.
"""
import os
import sys
import time

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image

from comun import ALTO, ANCHO, MODELOS, REPOS, TRABAJO, ruta_toma, tomas

sys.path.insert(0, str(REPOS / "roma"))
from romatch import roma_outdoor  # noqa: E402

REFINAR = len(sys.argv) > 1 and sys.argv[1] == "refinar"
N = len(tomas())
SAL = TRABAJO / ("pares_ref" if REFINAR else "pares")
SAL.mkdir(parents=True, exist_ok=True)
GW, GH = 418, 235  # rejilla de salida (un nodo cada 4 px)

parejas = [(i, i + 1) for i in range(1, N)] + ([] if REFINAR else [(i, i + 2) for i in range(1, N - 1)])
rehacer = {int(x) for x in os.environ.get("RECORRIDO_REHACER", "").split(",") if x}
parejas = [p for p in parejas if not (SAL / f"{p[0]:02d}_{p[1]:02d}.npz").exists() or rehacer & set(p)]

torch.set_float32_matmul_precision("highest")
dev = torch.device("cuda")
pesos = torch.load(MODELOS / "roma" / "roma_outdoor.pth", map_location="cpu", weights_only=True)
dino = torch.load(MODELOS / "roma" / "dinov2_vitl14_pretrain.pth", map_location="cpu", weights_only=True)
modelo = roma_outdoor(device=dev, weights=pesos, dinov2_weights=dino, coarse_res=(420, 742),
                      upsample_res=(640, 1136), use_custom_corr=False)
del pesos, dino
aj = np.load(TRABAJO / "ajuste.npz") if REFINAR else None

xs, ys = (np.arange(GW) + 0.5) / GW, (np.arange(GH) + 0.5) / GH
UU, VV = np.meshgrid(xs, ys)


def zona_comun(i: int, j: int) -> tuple[float, float, float, float]:
    """Rectángulo (en 0..1) de la toma i que se ve desde la toma j, con margen y proporción 16:9."""
    a, b = i - 1, j - 1
    z, fa, fb = aj["z"][a], aj["f"][a], aj["f"][b]
    X = np.stack([(UU - 0.5) * ANCHO / fa * z, (VV - 0.5) * ALTO / fa * z, z], -1).reshape(-1, 3)
    M = (X @ aj["R"][a]) + aj["C"][a]
    Y = (M - aj["C"][b]) @ aj["R"][b].T
    d = np.clip(Y[:, 2], 1e-3, None)
    u, v = Y[:, 0] / d * fb / ANCHO + 0.5, Y[:, 1] / d * fb / ALTO + 0.5
    dentro = (Y[:, 2] > 0.02) & (u > 0) & (u < 1) & (v > 0) & (v < 1)
    if dentro.mean() < 0.01:
        return 0.0, 0.0, 1.0, 1.0
    p, q = UU.reshape(-1)[dentro], VV.reshape(-1)[dentro]
    x0, x1, y0, y1 = np.quantile(p, 0.01), np.quantile(p, 0.99), np.quantile(q, 0.01), np.quantile(q, 0.99)
    lado = min(1.0, max(x1 - x0, y1 - y0) * 1.18)
    if lado > 0.86:
        return 0.0, 0.0, 1.0, 1.0
    cx, cy = np.clip((x0 + x1) / 2, lado / 2, 1 - lado / 2), np.clip((y0 + y1) / 2, lado / 2, 1 - lado / 2)
    return cx - lado / 2, cy - lado / 2, cx + lado / 2, cy + lado / 2


def recorta(im: Image.Image, r) -> Image.Image:
    return im if r == (0.0, 0.0, 1.0, 1.0) else im.crop((r[0] * ANCHO, r[1] * ALTO, r[2] * ANCHO, r[3] * ALTO)).resize((ANCHO, ALTO), Image.LANCZOS)


def a_completa(campo: torch.Tensor, cert: torch.Tensor, ra, rb):
    """Lleva un campo calculado entre recortes a coordenadas de las imágenes completas."""
    ax, ay = (torch.tensor(UU, device=dev, dtype=torch.float32) - ra[0]) / (ra[2] - ra[0]), (torch.tensor(VV, device=dev, dtype=torch.float32) - ra[1]) / (ra[3] - ra[1])
    g = torch.stack([ax, ay], -1)[None] * 2 - 1
    suave = campo if ra != (0.0, 0.0, 1.0, 1.0) else None
    if suave is None:
        c, k = F.interpolate(campo, size=(GH, GW), mode="area"), F.interpolate(cert, size=(GH, GW), mode="area")
    else:
        c, k = F.grid_sample(campo, g, mode="bilinear", align_corners=False), F.grid_sample(cert, g, mode="bilinear", align_corners=False, padding_mode="zeros")
    u = ((c[:, 0:1] + 1) / 2 * (rb[2] - rb[0]) + rb[0]) * 2 - 1
    v = ((c[:, 1:2] + 1) / 2 * (rb[3] - rb[1]) + rb[1]) * 2 - 1
    fuera = (g.abs() > 1).any(-1)[:, None]
    k = torch.where(fuera, torch.zeros_like(k), k)
    return torch.cat([u, v], 1)[0].float().cpu().numpy().astype(np.float32), k[0].float().cpu().numpy().astype(np.float32)


t0 = time.time()
for i, j in parejas:
    ra, rb = (zona_comun(i, j), zona_comun(j, i)) if REFINAR else ((0.0, 0.0, 1.0, 1.0),) * 2
    A, B = recorta(Image.open(ruta_toma(i)).convert("RGB"), ra), recorta(Image.open(ruta_toma(j)).convert("RGB"), rb)
    with torch.inference_mode():
        warp, cert = modelo.match(A, B, device=dev)
        w, c = warp[0], cert[0]
        W2 = w.shape[1] // 2
        ab, cab = a_completa(w[:, :W2, 2:].permute(2, 0, 1)[None].float(), c[None, None, :, :W2].float(), ra, rb)
        ba, cba = a_completa(w[:, W2:, :2].permute(2, 0, 1)[None].float(), c[None, None, :, W2:].float(), rb, ra)
    np.savez_compressed(SAL / f"{i:02d}_{j:02d}.npz", ab=ab, cab=cab, ba=ba, cba=cba)
    print(f"{i:02d}-{j:02d} zona {ra[2]-ra[0]:.2f}/{rb[2]-rb[0]:.2f}  celdas fiables {100*(cab>0.5).mean():.0f}% / {100*(cba>0.5).mean():.0f}%  ({time.time()-t0:.0f}s)", flush=True)
