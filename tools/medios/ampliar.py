"""Amplía las tomas del recorrido con Real-ESRGAN x2 (BSD-3) y escribe sus dos tamaños.

    python ampliar.py [tomas]

  color/NN.webp     2560 de ancho, para pantallas grandes
  color_m/NN.webp   el tamaño original, para teléfonos y equipos modestos
"""
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruccion"))
from comun import MODELOS, TRABAJO, WEB, ruta_toma, tomas  # noqa: E402

GRANDE = 2560
# Parte de la imagen ampliada con el modelo; el resto es una ampliación normal. Con todo, la madera parece plástico.
FUERZA = 0.8


class Denso(nn.Module):
    def __init__(s, f=64, g=32):
        super().__init__()
        for i in range(5):
            setattr(s, f"conv{i+1}", nn.Conv2d(f + i * g, g if i < 4 else f, 3, 1, 1))

    def forward(s, x):
        v = [x]
        for i in range(4):
            v.append(F.leaky_relu(getattr(s, f"conv{i+1}")(torch.cat(v, 1)), 0.2, True))
        return s.conv5(torch.cat(v, 1)) * 0.2 + x


class Bloque(nn.Module):
    def __init__(s):
        super().__init__()
        s.rdb1, s.rdb2, s.rdb3 = Denso(), Denso(), Denso()

    def forward(s, x):
        return s.rdb3(s.rdb2(s.rdb1(x))) * 0.2 + x


class Ampliador(nn.Module):
    """La red de Real-ESRGAN x2plus: trabaja a la mitad de resolución y sube dos veces."""

    def __init__(s, n=23):
        super().__init__()
        s.conv_first = nn.Conv2d(12, 64, 3, 1, 1)
        s.body = nn.Sequential(*[Bloque() for _ in range(n)])
        s.conv_body, s.conv_up1, s.conv_up2, s.conv_hr = (nn.Conv2d(64, 64, 3, 1, 1) for _ in range(4))
        s.conv_last = nn.Conv2d(64, 3, 3, 1, 1)

    def forward(s, x):
        a = lambda t: F.leaky_relu(t, 0.2, True)
        f = s.conv_first(F.pixel_unshuffle(x, 2))
        f = f + s.conv_body(s.body(f))
        for c in (s.conv_up1, s.conv_up2):
            f = a(c(F.interpolate(f, scale_factor=2, mode="nearest")))
        return s.conv_last(a(s.conv_hr(f)))


if __name__ == "__main__":
    t0 = time.time()
    ks = [int(v) for v in sys.argv[1].split(",")] if len(sys.argv) > 1 else [f["index"] for f in tomas()]
    red = Ampliador()
    e = torch.load(MODELOS / "sr" / "RealESRGAN_x2plus.pth", map_location="cpu", weights_only=True)
    red.load_state_dict(e.get("params_ema", e.get("params", e)))
    red = red.eval().half().cuda()
    base = WEB / "public" / "media" / "recorrido"
    for d in ("color", "color_m"):
        (base / d).mkdir(parents=True, exist_ok=True)
    for k in ks:
        reparada = TRABAJO / "reparadas" / f"{k:02d}.png"
        im = Image.open(reparada if reparada.exists() else ruta_toma(k)).convert("RGB")
        x = np.asarray(im)
        h, w = x.shape[:2]
        t = torch.tensor(cv2.copyMakeBorder(x, 0, -h % 4, 0, -w % 4, cv2.BORDER_REFLECT), device="cuda").permute(2, 0, 1)[None].half() / 255
        with torch.no_grad():
            g = red(t)[0].float().clamp(0, 1).permute(1, 2, 0).cpu().numpy()[: h * 2, : w * 2]
        alto = round(GRANDE * h / w)
        sr = cv2.resize(g, (GRANDE, alto), interpolation=cv2.INTER_AREA)
        normal = cv2.resize(x.astype(np.float32) / 255, (GRANDE, alto), interpolation=cv2.INTER_LANCZOS4)
        s = ((sr * FUERZA + normal * (1 - FUERZA)).clip(0, 1) * 255).round().astype(np.uint8)
        Image.fromarray(s).save(base / "color" / f"{k:02d}.webp", quality=84, method=6)
        im.save(base / "color_m" / f"{k:02d}.webp", quality=84, method=6)
        print(f"{k:02d}  {(base / 'color' / f'{k:02d}.webp').stat().st_size // 1024} KB y {(base / 'color_m' / f'{k:02d}.webp').stat().st_size // 1024} KB  {time.time()-t0:.0f} s", flush=True)
