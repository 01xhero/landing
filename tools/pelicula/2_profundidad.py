"""Etapa 2. Profundidad de cada toma por separado, nítida en los bordes (DA3MONO-LARGE, Apache 2.0)."""
import sys
import time
import types

import numpy as np
import torch
from PIL import Image

from comun import MODELOS, REPOS, TRABAJO, TOMAS, ruta


def falso(nombre: str, **attrs):
    m = types.ModuleType(nombre)
    for k, v in attrs.items():
        setattr(m, k, v)
    sys.modules[nombre] = m


falso("depth_anything_3.utils.export", export=lambda *a, **k: None)
falso("evo")
falso("evo.core")
falso("evo.core.trajectory", PosePath3D=object)
sys.path.insert(0, str(REPOS / "da3" / "src"))
from depth_anything_3.api import DepthAnything3  # noqa: E402

SAL = TRABAJO / "mono"
SAL.mkdir(parents=True, exist_ok=True)
cuales = [int(x) for x in sys.argv[1:]] or [i for i in range(1, len(TOMAS) + 1) if not (SAL / f"{i:02d}.npy").exists()]
t0 = time.time()
m = DepthAnything3.from_pretrained(str(MODELOS / "da3mono")).cuda().eval()
for i in cuales:
    p = m.inference([Image.open(ruta(i)).convert("RGB")], process_res=1008)
    np.save(SAL / f"{i:02d}.npy", p.depth[0].astype(np.float32))
print(len(cuales), "tomas", p.depth[0].shape, f"{time.time()-t0:.0f} s")
