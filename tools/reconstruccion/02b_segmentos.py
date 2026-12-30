"""Etapa 2b. Siluetas limpias de todo lo que hay en cada toma (SAM 2.1, Apache 2.0).

Guarda en `segmentos/NN.npz` las máscaras de cada objeto o superficie, de mayor a
menor, para que los bordes de sillas, camas y marcos se recorten por donde toca.

    python 02b_segmentos.py [tomas separadas por comas]
"""
import sys
import time

import cv2
import numpy as np
import torch
import torch.nn.functional as F

from comun import ALTO, ANCHO, MODELOS, REPOS, TRABAJO, ruta_toma, tomas

sys.path.insert(0, str(REPOS / "sam2"))
from sam2.build_sam import build_sam2  # noqa: E402
from sam2.sam2_image_predictor import SAM2ImagePredictor  # noqa: E402

dev = "cuda"


def cargar():
    red = build_sam2("configs/sam2.1/sam2.1_hiera_b+.yaml", None, device=dev)
    red.load_state_dict(torch.load(MODELOS / "sam2" / "sam2.1_hiera_base_plus.pt", map_location="cpu", weights_only=True)["model"])
    return SAM2ImagePredictor(red)


@torch.inference_mode()
def todo(p, im, nx=44, ny=25, iou_min=0.70, est_min=0.84, repe=0.72):
    """Una consulta por punto de una rejilla y descarte de máscaras repetidas, todo a baja resolución."""
    with torch.autocast(dev, dtype=torch.bfloat16):
        p.set_image(im)
        g = torch.stack(torch.meshgrid((torch.arange(nx, device=dev) + 0.5) / nx * ANCHO, (torch.arange(ny, device=dev) + 0.5) / ny * ALTO, indexing="xy"), -1).reshape(-1, 1, 2)
        L, S = [], []
        for a in range(0, len(g), 110):
            pt = p._transforms.transform_coords(g[a:a + 110], normalize=True, orig_hw=p._orig_hw[0])
            _, iou, bajo = p._predict(pt, torch.ones(len(pt), 1, dtype=torch.int, device=dev), multimask_output=True)
            bajo, iou = bajo.flatten(0, 1).float(), iou.flatten().float()
            est = (bajo > 1).flatten(1).sum(1) / (bajo > -1).flatten(1).sum(1).clamp(min=1)
            s = (iou > iou_min) & (est > est_min) & ((bajo > 0).flatten(1).sum(1) > 14)
            L.append(bajo[s]); S.append((iou * est)[s])
    L, S = torch.cat(L), torch.cat(S)
    o = S.argsort(descending=True)[:1800]
    L = L[o]
    B = (L > 0).flatten(1).float()
    area = B.sum(1)
    cruce = B @ B.T
    J = cruce / (area[:, None] + area[None] - cruce)
    queda = torch.ones(len(L), dtype=torch.bool, device=dev)
    for i in range(len(L)):
        if queda[i]:
            queda[i + 1:] &= J[i, i + 1:] < repe
    L, area = L[queda], area[queda]
    o = area.argsort(descending=True)
    return torch.cat([F.interpolate(L[o[a:a + 32], None], size=(ALTO, ANCHO), mode="bicubic", align_corners=False)[:, 0] > 0 for a in range(0, len(o), 32)])


if __name__ == "__main__":
    t0 = time.time()
    p = cargar()
    (TRABAJO / "segmentos").mkdir(exist_ok=True)
    for k in [int(v) for v in sys.argv[1].split(",")] if len(sys.argv) > 1 else range(1, len(tomas()) + 1):
        im = cv2.cvtColor(cv2.imread(str(ruta_toma(k))), cv2.COLOR_BGR2RGB)
        m = todo(p, im)
        np.savez(TRABAJO / "segmentos" / f"{k:02d}.npz", m=np.packbits(m.cpu().numpy(), axis=-1))
        print(f"{k:02d}: {len(m)} ({time.time()-t0:.0f}s)", end="  ", flush=True)
