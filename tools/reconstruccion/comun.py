"""Utilidades compartidas por las etapas de reconstrucción.

Convenciones
------------
* Cámara estilo OpenCV: x a la derecha, y hacia abajo, z hacia delante.
* `R`, `t` transforman de mundo a cámara:  X_cam = R @ X_mundo + t
* Las coordenadas de píxel se miden sobre la imagen original (ANCHO x ALTO),
  con el centro del primer píxel en (0.5, 0.5).
"""
from __future__ import annotations

import json
import os
import sys
import types
from pathlib import Path

import numpy as np

WEB = Path(__file__).resolve().parents[2]
RAIZ = WEB.parent
# Carpeta de trabajo: resultados intermedios pesados. No forma parte de la web.
TRABAJO = Path(os.environ.get("RECORRIDO_TRABAJO", WEB / "tools" / ".trabajo"))
MODELOS = Path(os.environ.get("RECORRIDO_MODELOS", TRABAJO / "modelos"))
REPOS = Path(os.environ.get("RECORRIDO_REPOS", TRABAJO / "repos"))

ANCHO, ALTO = 1672, 941
# Segunda capa: lienzo que sobresale de la imagen (fracción por lado) y su tamaño en píxeles.
ALTURA_CAMARA = 1.15  # metros sobre el suelo: con ella las puertas miden unos 2,4 m
FONDO = {"margen": (0.25, 0.20), "tam": (1256, 664)}


def tomas() -> list[dict]:
    """Lista ordenada de tomas de recorrido.json. El orden no se altera nunca."""
    datos = json.loads((RAIZ / "recorrido.json").read_text(encoding="utf-8"))
    return sorted(datos["frames"], key=lambda f: f["index"])


def ruta_toma(i: int) -> Path:
    """Imagen de la toma i (1..18). Usa la versión reparada si existe."""
    reparada = TRABAJO / "reparadas" / f"{i:02d}.png"
    if reparada.exists() and os.environ.get("RECORRIDO_ORIGINALES") != "1":
        return reparada
    return RAIZ / tomas()[i - 1]["path"]


def delanteras(k: int) -> list[int]:
    """Piezas de la toma k (desde 0) que van siempre por delante de lo demás: los grupos con «delante» en guias.json y lo que cuelga de ellos."""
    guias = json.loads((Path(__file__).parent / "guias.json").read_text(encoding="utf-8"))
    d, sal = np.load(TRABAJO / "piezas" / f"{k+1:02d}.npz"), set()
    e = d["e"]
    for pareja, grupos in guias["grupos"].items():
        for lado, toma in zip("ab", pareja.split("-")):
            for g in grupos if int(toma) == k + 1 else ():
                if g.get("delante"):
                    sal |= {int(e[min(int(y * ALTO), ALTO - 1), min(int(x * ANCHO), ANCHO - 1)]) for x, y in g[lado]}
    return sorted(sal | {j for j, p in enumerate(d["padre"].tolist()) if p in sal})


def preparar_da3() -> None:
    """Permite importar Depth Anything 3 sin sus dependencias de exportación."""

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


def matriz_k(f: float, w: float = ANCHO, h: float = ALTO) -> np.ndarray:
    return np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]], dtype=np.float64)
