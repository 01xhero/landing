"""Etapa 1b. Segunda pasada de correspondencias, solo entre tomas seguidas de la secuencia.

Recorta cada foto a la zona que comparte con la otra y vuelve a comparar: al andar hacia
delante la escala cambia, y así las dos llegan al modelo con el mismo tamaño.

    python 1b_refinar.py [4-7 …]
"""
import json
import sys
import time

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image

from comun import ALTO, ANCHO, MODELOS, REPOS, TRABAJO, ruta

sys.path.insert(0, str(REPOS / "roma"))
from romatch import roma_outdoor  # noqa: E402

SAL = TRABAJO / "pares_ref"
SAL.mkdir(parents=True, exist_ok=True)
GW, GH, dev = 836, 470, torch.device("cuda")
SEC = json.loads((TRABAJO / "secuencia.json").read_text())
parejas = [tuple(int(x) for x in p.split("-")) for p in sys.argv[1:]] or [p for p in zip(SEC, SEC[1:]) if not (SAL / f"{p[0]:02d}_{p[1]:02d}.npz").exists()]
if not parejas:
    sys.exit("nada que hacer")
RX = torch.stack(torch.meshgrid((torch.arange(GW, device=dev) + 0.5) / GW * 2 - 1, (torch.arange(GH, device=dev) + 0.5) / GH * 2 - 1, indexing="xy"), -1)
PX = torch.tensor([ANCHO / 2, ALTO / 2], device=dev)
pesos = torch.load(MODELOS / "roma" / "roma_outdoor.pth", map_location="cpu", weights_only=True)
dino = torch.load(MODELOS / "roma" / "dinov2_vitl14_pretrain.pth", map_location="cpu", weights_only=True)
torch.set_float32_matmul_precision("highest")
modelo = roma_outdoor(device=dev, weights=pesos, dinov2_weights=dino, coarse_res=(420, 742), upsample_res=(864, 1526), use_custom_corr=False)
del pesos, dino


def vuelta(ab, ba):
    q = ab.permute(1, 2, 0)
    v = F.grid_sample(ba[None], q[None], align_corners=False, padding_mode="border")[0].permute(1, 2, 0)
    return ((v - RX) * PX).norm(dim=-1), q


def marco(p):
    """Rectángulo con la proporción de la foto que encierra los puntos, con un margen."""
    a, b = torch.quantile(p, 0.01, 0), torch.quantile(p, 0.99, 0)
    lado = float(((b - a) / 2).max() * 1.16)
    if lado > 0.93:
        return (-1.0, -1.0, 1.0, 1.0)
    c = ((a + b) / 2).clamp(-1 + lado, 1 - lado)
    return (float(c[0] - lado), float(c[1] - lado), float(c[0] + lado), float(c[1] + lado))


def corta(k, r):
    im = Image.open(ruta(k)).convert("RGB")
    c = [(r[0] + 1) / 2 * ANCHO, (r[1] + 1) / 2 * ALTO, (r[2] + 1) / 2 * ANCHO, (r[3] + 1) / 2 * ALTO]
    return im if r[0] <= -1 and r[2] >= 1 else im.crop(c).resize((ANCHO, ALTO), Image.LANCZOS)


def a_completa(w, ra, rb):
    """Campo entre recortes -> coordenadas de las fotos enteras, sobre la rejilla de salida. Fuera del recorte, NaN."""
    ra, rb = torch.tensor(ra, device=dev), torch.tensor(rb, device=dev)
    g = (RX - ra[:2]) / (ra[2:] - ra[:2]) * 2 - 1
    v = F.grid_sample(w.permute(2, 0, 1)[None].float(), g[None], align_corners=False, padding_mode="border")[0]
    v = (v + 1) / 2 * (rb[2:] - rb[:2])[:, None, None] + rb[:2, None, None]
    return torch.where((g.abs() > 1).any(-1)[None], torch.nan, v)


t0 = time.time()
for i, j in parejas:
    s = np.load(TRABAJO / "pares" / f"{i:02d}_{j:02d}.npz")
    ab, ba = torch.tensor(s["ab"], device=dev).float(), torch.tensor(s["ba"], device=dev).float()
    e, q = vuelta(ab, ba)
    ok = (e < 3) & (q.abs().amax(-1) < 0.99)
    antes = float(ok.float().mean())
    ra, rb = marco(RX[ok]), marco(q[ok])
    with torch.inference_mode():
        warp, _ = modelo.match(corta(i, ra), corta(j, rb), device=dev)
        w = warp[0]
        m = w.shape[1] // 2
        nab, nba = a_completa(w[:, :m, 2:], ra, rb), a_completa(w[:, m:, :2], rb, ra)
    # Donde la segunda pasada no llega, se queda la primera.
    nab, nba = torch.where(nab.isnan(), ab, nab), torch.where(nba.isnan(), ba, nba)
    e2, q2 = vuelta(nab, nba)
    np.savez(SAL / f"{i:02d}_{j:02d}.npz", ab=nab.cpu().numpy().astype(np.float32), ba=nba.cpu().numpy().astype(np.float32))
    f = lambda r: f"{(r[2]-r[0])/2:.2f}"
    print(f"{i:02d}-{j:02d}  zona {f(ra)}/{f(rb)}   seguras {100*antes:3.0f} % -> {100*float(((e2 < 3) & (q2.abs().amax(-1) < 0.99)).float().mean()):3.0f} %   ({time.time()-t0:.0f} s)", flush=True)
