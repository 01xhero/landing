"""Utilidades compartidas por las etapas que convierten las tomas en una película continua.

Cámara estilo OpenCV: x a la derecha, y hacia abajo, z hacia delante. Las imágenes se
tratan en coordenadas de píxel de la toma original (ANCHO x ALTO), con el centro del
primer píxel en (0.5, 0.5).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np

WEB = Path(__file__).resolve().parents[2]
FUENTES = WEB / "fuentes" / "recorrido_78"
TRABAJO = Path(os.environ.get("RECORRIDO_TRABAJO", WEB / "tools" / ".trabajo")) / "pelicula"
MODELOS = Path(os.environ.get("RECORRIDO_MODELOS", WEB / "tools" / ".trabajo" / "modelos"))
REPOS = Path(os.environ.get("RECORRIDO_REPOS", WEB / "tools" / ".trabajo" / "repos"))
ANCHO, ALTO = 1672, 941


def tomas() -> list[dict]:
    """Las 78 tomas, en el orden de recorrido.json. El orden no se altera nunca."""
    datos = json.loads((FUENTES / "recorrido.json").read_text(encoding="utf-8"))
    return sorted(datos["frames"], key=lambda f: f["index"])


TOMAS = tomas()


def lugar(i: int) -> float:
    """Punto del recorrido de la toma i (1..78): 0 es la primera toma original y 17 la última."""
    f = TOMAS[i - 1]
    if f["type"] == "ancla_anterior":
        return f["original_index"] - 1.0
    return f["between"][0] - 1 + f["step"] / (f["steps_in_gap"] + 1)


def ruta(i: int) -> Path:
    """Imagen de la toma i. Usa la versión corregida (etapa 3) si existe."""
    corregida = TRABAJO / "corregidas" / f"{i:02d}.png"
    if corregida.exists() and os.environ.get("RECORRIDO_ORIGINALES") != "1":
        return corregida
    return FUENTES / TOMAS[i - 1]["path"]
