"""Etapa 3b. Pone la profundidad de cada toma a la escala de las cámaras.

Triangula los puntos que se ven desde dos tomas y busca, para cada una, la escala y
el desplazamiento que mejor llevan la profundidad monocular a esas distancias.
Guarda `escala.npz` (z por toma, 1008x574).
"""
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn.functional as F

from comun import ALTO, ANCHO, TRABAJO, ruta_toma, tomas

torch.manual_seed(5)
dev = "cuda"
N, RAZ = len(tomas()), ALTO / ANCHO
DW, DH, GW, GH = 560, 315, 418, 235
t0 = time.time()
cam = np.load(TRABAJO / "camaras.npz")
psi0, C0, y00, f0 = (torch.tensor(cam[n], device=dev).float() for n in ("psi", "C", "y0", "f"))
mono = torch.tensor(np.load(TRABAJO / "mono.npz")["depth"], device=dev)[:, None].float()
mono = mono / mono.flatten(1).median(1).values[:, None, None, None]
PX = torch.tensor([ANCHO / 2, ALTO / 2], device=dev)
malla = lambda w, h: torch.stack(torch.meshgrid((torch.arange(w, device=dev) + 0.5) / w * 2 - 1, (torch.arange(h, device=dev) + 0.5) / h * 2 - 1, indexing="xy") + (torch.ones(h, w, device=dev),), -1)
XY, RX = malla(DW, DH), malla(GW, GH)[..., :2]
un = lambda t: torch.cat([t, torch.ones_like(t[:, :1])], -1)
cfg = json.loads((Path(__file__).parent / "guias.json").read_text(encoding="utf-8"))


def ejes(psi):
    """Cámara -> mundo, con la cámara a nivel."""
    c, s, o, u = psi.cos(), psi.sin(), torch.zeros_like(psi), torch.ones_like(psi)
    return torch.stack([torch.stack([c, o, s], -1), torch.stack([o, u, o], -1), torch.stack([-s, o, c], -1)], -2)


def lente(f, y0):
    """Imagen -> rayo con z = 1."""
    o, u = torch.zeros_like(f), torch.ones_like(f)
    return torch.stack([torch.stack([0.5 / f, o, o], -1), torch.stack([o, 0.5 * RAZ / f, -y0 * 0.5 * RAZ / f], -1), torch.stack([o, o, u], -1)], -2)


# ── Correspondencias: pesan los detalles (esquinas, rótulos); lo que se ve en un cristal, nada ──
def detalle(k):
    g = cv2.GaussianBlur(cv2.cvtColor(cv2.imread(str(ruta_toma(k + 1))), cv2.COLOR_BGR2GRAY).astype(np.float32) / 255, (0, 0), 1.5)
    m = cv2.resize(cv2.dilate(cv2.cornerMinEigenVal(g, 13, 3), np.ones((9, 9))), (GW, GH), interpolation=cv2.INTER_AREA) ** 0.5
    m = np.clip(m / np.quantile(m, 0.97), 0.02, 1.5).astype(np.float32)
    for x0, y0, x1, y1 in cfg["ignorar"].get(f"{k+1:02d}", []):
        m[int(y0 * GH):int(np.ceil(y1 * GH)), int(x0 * GW):int(np.ceil(x1 * GW))] = 0
    return torch.tensor(m, device=dev)


DET = [detalle(k) for k in range(N)]
I, J, Pt, Q, W = [], [], [], [], []
for i, j in [(i, i + 1) for i in range(N - 1)] + [(i, i + 2) for i in range(N - 2)]:
    r = TRABAJO / "pares_ref" / f"{i+1:02d}_{j+1:02d}.npz"
    s = np.load(r if r.exists() else TRABAJO / "pares" / f"{i+1:02d}_{j+1:02d}.npz")
    ab, ba = torch.tensor(s["ab"], device=dev), torch.tensor(s["ba"], device=dev)
    for x, y, m, n in ((i, j, ab, ba), (j, i, ba, ab)):
        q = m.permute(1, 2, 0)
        vu = F.grid_sample(n[None], q[None], align_corners=False)[0].permute(1, 2, 0)
        fz = torch.minimum(DET[x], F.grid_sample(DET[y][None, None], q[None], align_corners=False)[0, 0])
        idx = ((((vu - RX) * PX).norm(dim=-1) < 5) & (m.abs().amax(0) < 0.99) & (fz > 0.01)).nonzero()
        if len(idx) < 100:
            continue
        w = fz[idx[:, 0], idx[:, 1]]
        zona = (idx[:, 0] * 12 // GH) * 20 + idx[:, 1] * 20 // GW
        sel = idx[torch.multinomial(w / torch.bincount(zona, weights=w, minlength=240)[zona].float().sqrt(), min(2600 if j - i == 1 else 1200, len(idx)))]
        I.append(torch.full((len(sel),), x, device=dev)); J.append(torch.full((len(sel),), y, device=dev))
        Pt.append(RX[sel[:, 0], sel[:, 1]]); Q.append(q[sel[:, 0], sel[:, 1]]); W.append(torch.full((len(sel),), 1.0 if j - i == 1 else 0.4, device=dev))
I, J, Pt, Q, W = map(torch.cat, (I, J, Pt, Q, W))
P1, Q1 = un(Pt), un(Q)

# ── Escala de la profundidad: puntos vistos desde dos sitios ──
Rw, Ki = ejes(psi0), lente(f0, y00)
A0 = Rw @ Ki
d1, d2, t = torch.einsum("nij,nj->ni", A0[I], P1), torch.einsum("nij,nj->ni", A0[J], Q1), C0[J] - C0[I]
cr = torch.linalg.cross(d1, d2)
z1 = (torch.linalg.cross(t, d2) * cr).sum(-1) / (cr * cr).sum(-1).clamp(min=1e-9)       # distancia sobre el eje de la toma I
z2 = (torch.linalg.cross(t, d1) * cr).sum(-1) / (cr * cr).sum(-1).clamp(min=1e-9)
paralaje = cr.norm(dim=-1) / (d1.norm(dim=-1) * d2.norm(dim=-1))
sep = ((d1 * z1[:, None] + C0[I]) - (d2 * z2[:, None] + C0[J])).norm(dim=-1) / z1.abs().clamp(min=1e-3)
buena = (z1 > 0.02) & (z2 > 0.02) & (paralaje > 0.03) & (sep < 0.04)
mz = F.interpolate(mono, size=(DH, DW), mode="nearest-exact")[:, 0]
esc_, des_ = torch.zeros(N, device=dev), torch.zeros(N, device=dev)
txt = []
for k in range(N):
    s = buena & (I == k)
    m = F.grid_sample(mono[k][None], Pt[s][None, None], align_corners=False)[0, 0, 0]
    z, w0 = z1[s], paralaje[s].clamp(max=0.4)
    mejor = (1e9, 0, 0)
    for b in torch.linspace(-0.15, 0.95, 45):
        l = (z / (m + b).clamp(min=1e-3)).log()
        o = l.argsort(); c = w0[o].cumsum(0)
        a = l[o][(c >= c[-1] / 2).nonzero()[0, 0]]
        e = (w0 * torch.log1p(((l - a) / 0.06) ** 2)).sum() / w0.sum() + 0.25 * (float(b) - 0.45) ** 2
        if e < mejor[0]:
            mejor = (e, float(b), a.exp(), (l - a).abs().median())
    des_[k], esc_[k] = mejor[1], mejor[2]
    txt.append(f"{k+1:02d}: b={mejor[1]:.2f} err={100*mejor[3]:.0f}% n={int(s.sum())}")
print("profundidad:", " | ".join(txt), f"({time.time()-t0:.0f}s)")
z_base = esc_[:, None, None, None] * (mono + des_[:, None, None, None])


np.savez_compressed(TRABAJO / "escala.npz", z=F.interpolate(z_base, size=(574, 1008), mode="nearest-exact")[:, 0].cpu().numpy())
