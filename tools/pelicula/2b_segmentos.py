"""Etapa 2b. Siluetas de los objetos de cada toma (SAM 2.1, Apache 2.0). Se usan para separar a mano lo que hay detrás de un cristal o lo que sale de cuadro."""
import json
import sys
import time

import numpy as np
from PIL import Image

from comun import TRABAJO, ruta

sys.path.insert(0, str((TRABAJO.parents[1] / "reconstruccion")))
sys.modules.pop("comun")  # la etapa hermana trae el suyo
import importlib.util  # noqa: E402

RAIZ = TRABAJO.parents[1] / "reconstruccion"
for nombre, archivo in (("comun", "comun.py"), ("segmentos_base", "02b_segmentos.py")):
    e = importlib.util.spec_from_file_location(nombre, RAIZ / archivo)
    m = importlib.util.module_from_spec(e)
    sys.modules[nombre] = m
    e.loader.exec_module(m)
from segmentos_base import cargar, todo  # noqa: E402

SAL = TRABAJO / "segmentos"
SAL.mkdir(exist_ok=True)
SEC = json.loads((TRABAJO / "secuencia.json").read_text())
cuales = [int(x) for x in sys.argv[1:]] or [k for k in SEC if not (SAL / f"{k:02d}.npz").exists()]
t0, p = time.time(), cargar()
for k in cuales:
    m = todo(p, np.asarray(Image.open(ruta(k)).convert("RGB")))
    np.savez(SAL / f"{k:02d}.npz", m=np.packbits(m.cpu().numpy(), axis=-1))
    print(f"{k:02d}: {len(m)} ({time.time()-t0:.0f}s)", end="  ", flush=True)
