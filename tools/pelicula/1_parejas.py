"""Etapa 1. A qué punto de una toma corresponde cada punto de otra (RoMa, MIT + DINOv2 Apache 2.0).

    python 1_parejas.py             las vecinas (i, i+1) y (i, i+2)
    python 1_parejas.py 28-30 5-7   solo esas

Guarda, en los dos sentidos, el campo en una rejilla de 836x470 (un nodo cada 2 px).
Reanudable: no repite las parejas que ya están, salvo que se pidan por su nombre.
"""
import sys
import time

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image

from comun import MODELOS, REPOS, TRABAJO, TOMAS, ruta

sys.path.insert(0, str(REPOS / "roma"))
from romatch import roma_outdoor  # noqa: E402

N, SAL = len(TOMAS), TRABAJO / "pares"
SAL.mkdir(parents=True, exist_ok=True)
GW, GH = 836, 470
if len(sys.argv) > 1:
    parejas = [tuple(int(x) for x in p.split("-")) for p in sys.argv[1:]]
else:
    parejas = [(i, i + 1) for i in range(1, N)] + [(i, i + 2) for i in range(1, N - 1)]
    parejas = [p for p in parejas if not (SAL / f"{p[0]:02d}_{p[1]:02d}.npz").exists()]

torch.set_float32_matmul_precision("highest")
dev = torch.device("cuda")
pesos = torch.load(MODELOS / "roma" / "roma_outdoor.pth", map_location="cpu", weights_only=True)
dino = torch.load(MODELOS / "roma" / "dinov2_vitl14_pretrain.pth", map_location="cpu", weights_only=True)
modelo = roma_outdoor(device=dev, weights=pesos, dinov2_weights=dino, coarse_res=(420, 742), upsample_res=(640, 1136), use_custom_corr=False)
del pesos, dino

t0 = time.time()
for n, (i, j) in enumerate(parejas):
    A, B = (Image.open(ruta(k)).convert("RGB") for k in (i, j))
    with torch.inference_mode():
        warp, cert = modelo.match(A, B, device=dev)
        w, c = warp[0], cert[0]
        W2 = w.shape[1] // 2
        red = lambda x: F.interpolate(x, size=(GH, GW), mode="area")[0].float().cpu().numpy()
        ab, cab = red(w[:, :W2, 2:].permute(2, 0, 1)[None].float()), red(c[None, None, :, :W2].float())
        ba, cba = red(w[:, W2:, :2].permute(2, 0, 1)[None].float()), red(c[None, None, :, W2:].float())
    np.savez(SAL / f"{i:02d}_{j:02d}.npz", ab=ab, cab=cab.astype(np.float16), ba=ba, cba=cba.astype(np.float16))
    if n % 10 == 0 or n == len(parejas) - 1:
        print(f"{i:02d}-{j:02d}  certeza media {cab.mean():.2f} / {cba.mean():.2f}  ({n+1}/{len(parejas)}, {time.time()-t0:.0f} s)", flush=True)
