"""Recorta una hoja de palma de la foto de la terraza para usarla en primer plano, desenfocada.

    python rama.py          escribe public/media/detalles/palma.webp
"""
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

WEB = Path(__file__).resolve().parents[2]
FOTO = WEB.parent / "02_fotos_reales" / "foto-10.jpg"
CAJA = (1900, 1100, 2800, 2100)                                                      # dónde está la hoja en la foto
CONTORNO = [(410, 60), (250, 130), (60, 215), (50, 330), (200, 400), (270, 510), (320, 600), (360, 710), (420, 810), (560, 870), (700, 890), (860, 950), (835, 800), (775, 640), (712, 500), (655, 380), (612, 280), (560, 150), (490, 80)]

if __name__ == "__main__":
    im = np.asarray(ImageOps.exif_transpose(Image.open(FOTO)).convert("RGB").crop(CAJA)).astype(np.float32) / 255
    luz = im @ np.float32([0.25, 0.6, 0.15])
    alfa = 1 - np.clip((luz - 0.42) / 0.30, 0, 1)                                    # a contraluz: la hoja es oscura, el cielo claro
    m = np.zeros(luz.shape, np.uint8)
    cv2.fillPoly(m, [np.int32(CONTORNO)], 255)
    alfa = np.clip(alfa * 1.15, 0, 1) * cv2.GaussianBlur(m.astype(np.float32) / 255, (0, 0), 16)
    borroso = lambda x: cv2.GaussianBlur(x, (0, 0), 4.5)
    a = borroso(alfa)
    c = borroso(im * alfa[..., None]) / np.maximum(a, 1e-3)[..., None]               # solo el color de la hoja, sin el del cielo
    c = c * np.float32([0.62, 0.72, 0.60])
    salida = np.dstack([c, np.clip(a * 1.25, 0, 1)])
    h, w = a.shape
    salida = cv2.resize(salida, (w * 2 // 3, h * 2 // 3), interpolation=cv2.INTER_AREA)
    d = WEB / "public" / "media" / "detalles"
    d.mkdir(parents=True, exist_ok=True)
    Image.fromarray((salida.clip(0, 1) * 255).astype(np.uint8), "RGBA").save(d / "palma.webp", quality=80, method=6)
    print(d / "palma.webp", (d / "palma.webp").stat().st_size)
