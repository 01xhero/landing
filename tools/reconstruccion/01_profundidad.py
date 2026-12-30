"""Etapa 1. Profundidad y cámaras iniciales.

* DA3-BASE (Apache 2.0) mira todas las tomas a la vez y devuelve cámaras y
  profundidad coherentes entre sí, con poco detalle.
* DA3MONO-LARGE (Apache 2.0) mira cada toma por separado y devuelve una
  profundidad mucho más nítida en los bordes.
"""
import sys
import time

import numpy as np
import torch
from PIL import Image

from comun import MODELOS, TRABAJO, preparar_da3, ruta_toma, tomas

preparar_da3()
from depth_anything_3.api import DepthAnything3  # noqa: E402

que = sys.argv[1] if len(sys.argv) > 1 else "todo"
N = len(tomas())
imgs = [Image.open(ruta_toma(i + 1)).convert("RGB") for i in range(N)]
TRABAJO.mkdir(parents=True, exist_ok=True)

if que in ("todo", "multi"):
    t0 = time.time()
    m = DepthAnything3.from_pretrained(str(MODELOS / "da3base")).cuda().eval()
    p = m.inference(imgs, process_res=504, ref_view_strategy="middle")
    np.savez_compressed(TRABAJO / "multi.npz", depth=p.depth.astype(np.float32), conf=p.conf.astype(np.float32),
                        ext=p.extrinsics.astype(np.float64), ixt=p.intrinsics.astype(np.float64))
    print("multi", p.depth.shape, "ext", p.extrinsics.shape, f"{time.time()-t0:.1f}s")
    del m
    torch.cuda.empty_cache()

if que in ("todo", "mono"):
    t0 = time.time()
    m = DepthAnything3.from_pretrained(str(MODELOS / "da3mono")).cuda().eval()
    ds, sk = [], []
    for im in imgs:
        p = m.inference([im], process_res=1008)
        ds.append(p.depth[0].astype(np.float32))
        sk.append(p.sky[0] if p.sky is not None else np.zeros_like(p.depth[0], bool))
    np.savez_compressed(TRABAJO / "mono.npz", depth=np.stack(ds), sky=np.stack(sk))
    print("mono", np.stack(ds).shape, f"{time.time()-t0:.1f}s", "rango", [f"{d.min():.2f}-{d.max():.2f}" for d in ds[:4]])
