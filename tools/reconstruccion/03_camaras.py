"""Etapa 3. Dónde estaba la cámara en cada toma.

Usa solo las correspondencias entre tomas (geometría epipolar), sin profundidades
ni planos: así un error en la forma de un mueble no puede mover la cámara.

Modelo: «fotografía de arquitectura». La cámara está a nivel, siempre a la misma
altura, y el encuadre vertical se corrige desplazando el objetivo. Cada toma tiene
posición en planta, guiñada, focal y altura del horizonte.

Guarda `camaras.npz`: psi (guiñada), C (posición, y hacia abajo), y0 (horizonte en
[-1, 1]) y f (focal / ancho). La unidad es arbitraria; la escala se fija en 07.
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

dev = "cuda"
torch.manual_seed(1)
N, RAZ = len(tomas()), ALTO / ANCHO
GW, GH = 418, 235
PASOS = 1100
PX = torch.tensor([ANCHO / 2, ALTO / 2], device=dev)
RX = torch.stack(torch.meshgrid((torch.arange(GW, device=dev) + 0.5) / GW * 2 - 1, (torch.arange(GH, device=dev) + 0.5) / GH * 2 - 1, indexing="xy"), -1)
cfg = json.loads((Path(__file__).parent / "guias.json").read_text(encoding="utf-8"))
t0 = time.time()


def lineas(k):
    im = cv2.imread(str(ruta_toma(k + 1)), cv2.IMREAD_GRAYSCALE)
    l = cv2.createLineSegmentDetector().detect(im)[0].reshape(-1, 4)
    l = torch.tensor(l[np.hypot(l[:, 2] - l[:, 0], l[:, 3] - l[:, 1]) > 45], device=dev)
    c = torch.tensor([ANCHO / 2, ALTO / 2], device=dev)
    m, d = (l[:, :2] + l[:, 2:]) / 2 - c, l[:, 2:] - l[:, :2]
    n = d.norm(dim=1)
    s = (d[:, 0] / n).abs() > 0.05
    return m[s], (d / n[:, None])[s], n[s].clamp(max=400)


def horizonte(k):
    """Las aristas horizontales de la casa se cortan en la línea del horizonte: se busca la altura
    en la que esos cortes se concentran en pocos puntos de fuga."""
    m, d, n = lineas(k)
    ys = torch.linspace(-0.45, 0.10, 111, device=dev) * ALTO / 2
    th = torch.linspace(-np.pi / 2, np.pi / 2, 361, device=dev)[:-1]
    puntos = []
    for y in ys:
        ax, ay = 0.6 * ANCHO * th.sin()[:, None] - m[None, :, 0] * th.cos()[:, None], (y - m[None, :, 1]) * th.cos()[:, None]
        e = (d[None, :, 0] * ay - d[None, :, 1] * ax).abs() / (ax ** 2 + ay ** 2).sqrt().clamp(min=1e-3)
        v = torch.exp(-(e / 0.010) ** 2) * n
        libre, tot = torch.ones_like(n), 0
        for _ in range(3):                       # tres familias de rectas como mucho
            a = (v * libre).sum(1)
            j = a.argmax(); tot = tot + a[j]
            libre = libre * (1 - (v[j] / n))
        puntos.append(tot / n.sum())
    p = torch.stack(puntos)
    i = int(p.argmax())
    return float(ys[i] / (ALTO / 2)), float(p[i])


def detalle(k):
    """Esquinas, rótulos y cuadros pesan; las tablas, que se repiten, casi no; lo que se ve en un cristal, nada."""
    g = cv2.GaussianBlur(cv2.cvtColor(cv2.imread(str(ruta_toma(k + 1))), cv2.COLOR_BGR2GRAY).astype(np.float32) / 255, (0, 0), 1.5)
    m = cv2.resize(cv2.dilate(cv2.cornerMinEigenVal(g, 13, 3), np.ones((9, 9))), (GW, GH), interpolation=cv2.INTER_AREA) ** 0.5
    m = np.clip(m / np.quantile(m, 0.97), 0.02, 1.5).astype(np.float32)
    for x0, y0, x1, y1 in cfg["ignorar"].get(f"{k+1:02d}", []):
        m[int(y0 * GH):int(np.ceil(y1 * GH)), int(x0 * GW):int(np.ceil(x1 * GW))] = 0
    return torch.tensor(m, device=dev)


DET = [detalle(k) for k in range(N)]
hz = [horizonte(k) for k in range(N)]
y00, wy = (torch.tensor([h[i] for h in hz], device=dev) for i in (0, 1))
print("horizonte por lineas (0 arriba, 1 abajo) y apoyo:", [(round((h[0] + 1) / 2, 3), round(h[1], 2)) for h in hz], f"{time.time()-t0:.0f}s")

I, J, Pt, Q, W, guia = [], [], [], [], [], []
for i, j, n, w in [(i, i + 1, 2200, 1.0) for i in range(N - 1)] + [(i, i + 2, 700, 1.0) for i in range(N - 2)]:
    r = TRABAJO / "pares_ref" / f"{i+1:02d}_{j+1:02d}.npz"
    s = np.load(r if r.exists() else TRABAJO / "pares" / f"{i+1:02d}_{j+1:02d}.npz")
    ab, ba = torch.tensor(s["ab"], device=dev), torch.tensor(s["ba"], device=dev)
    q = ab.permute(1, 2, 0)
    v = F.grid_sample(ba[None], q[None], align_corners=False)[0].permute(1, 2, 0)
    fz = torch.minimum(DET[i], F.grid_sample(DET[j][None, None], q[None], align_corners=False)[0, 0])
    ok = ((((v - RX) * PX).norm(dim=-1) < 4) & (ab.abs().amax(0) < 0.99) & (fz > 0.01)).nonzero()
    if len(ok) < 200:
        continue
    peso = fz[ok[:, 0], ok[:, 1]]
    zona = (ok[:, 0] * 12 // GH) * 20 + ok[:, 1] * 20 // GW
    s = ok[torch.multinomial(peso / torch.bincount(zona, weights=peso, minlength=240)[zona].float().sqrt(), min(n, len(ok)))]
    I.append(torch.full((len(s),), i, device=dev)); J.append(torch.full((len(s),), j, device=dev))
    Pt.append(RX[s[:, 0], s[:, 1]]); Q.append(q[s[:, 0], s[:, 1]]); W.append(torch.full((len(s),), w, device=dev)); guia.append(torch.zeros(len(s), device=dev))
for nombre, g in cfg["parejas"].items():
    i, j = (int(t) - 1 for t in nombre.split("-"))
    g = torch.tensor(g, device=dev).float() * 2 - 1
    I.append(torch.full((len(g),), i, device=dev)); J.append(torch.full((len(g),), j, device=dev))
    Pt.append(g[:, :2]); Q.append(g[:, 2:]); W.append(torch.full((len(g),), 40.0, device=dev)); guia.append(torch.ones(len(g), device=dev))
I, J, Pt, Q, W, guia = map(torch.cat, (I, J, Pt, Q, W, guia))
guia = guia > 0
un = lambda t: torch.cat([t, torch.ones_like(t[:, :1])], -1)
P1, Q1 = un(Pt), un(Q)

# Punto de partida: las poses de Depth Anything 3, enderezadas.
u = np.load(TRABAJO / "ajuste.npz")
R0, C0 = u["R"], u["C"]
arr = -R0[:, 1].mean(0); arr /= np.linalg.norm(arr)
ez = R0[0, 2] - (R0[0, 2] @ arr) * arr; ez /= np.linalg.norm(ez)
M = np.stack([np.cross(-arr, ez), -arr, ez])
C1, fw = C0 @ M.T, R0[:, 2] @ M.T
T_ = lambda a: torch.tensor(np.asarray(a), device=dev).float()
psi, F0 = T_(np.arctan2(fw[:, 0], fw[:, 2])).requires_grad_(True), 0.60
C = T_(C1 * [1, 0, 1]).requires_grad_(True)
paso0 = T_(np.linalg.norm(np.diff(C1[:, [0, 2]], axis=0), axis=1))
y0, lf = y00.clone().requires_grad_(True), torch.full((N,), float(np.log(F0)), device=dev, requires_grad=True)


def epipolar():
    f, c, s = lf.exp(), psi.cos(), psi.sin()
    z, o = torch.zeros(N, device=dev), torch.ones(N, device=dev)
    Ki = torch.stack([torch.stack([0.5 / f, z, z], -1), torch.stack([z, 0.5 * RAZ / f, -y0 * 0.5 * RAZ / f], -1), torch.stack([z, z, o], -1)], -2)
    A = torch.stack([torch.stack([c, z, s], -1), torch.stack([z, o, z], -1), torch.stack([-s, z, c], -1)], -2) @ Ki
    t = C[J] - C[I]
    t = t / t.norm(dim=-1, keepdim=True).clamp(min=1e-4)
    d1, d2 = torch.einsum("nij,nj->ni", A[I], P1), torch.einsum("nij,nj->ni", A[J], Q1)
    r = (torch.linalg.cross(d1, d2) * t).sum(-1)
    l2 = torch.einsum("nji,nj->ni", A[J], torch.linalg.cross(t, d1)); l1 = torch.einsum("nji,nj->ni", A[I], torch.linalg.cross(d2, t))
    g = (l2[:, 0] / PX[0]) ** 2 + (l2[:, 1] / PX[1]) ** 2 + (l1[:, 0] / PX[0]) ** 2 + (l1[:, 1] / PX[1]) ** 2
    return r.abs() / g.clamp(min=1e-14).sqrt() * 1.414


opt = torch.optim.Adam([{"params": [p]} for p in (psi, C, y0, lf)])
for p in range(PASOS):
    a = p / PASOS
    esc = 30 * (2.0 / 30) ** min(1, a / 0.6)
    frena = 1 if a < 0.5 else 0.02 ** ((a - 0.5) / 0.5)
    for g, lr in zip(opt.param_groups, (6e-3, 6e-3, 4e-3, 5e-3)):
        g["lr"] = lr * frena
    e = epipolar()
    s2 = torch.where(guia, max(esc, 6.0), esc)
    alt = C[:, 1] - C[:, 1].mean()
    L = (W * s2 ** 2 * torch.log1p((e / s2) ** 2)).sum() / W.sum() + 60 * (wy * (y0 - y00) ** 2).mean() + 40 * ((lf - lf.mean()) ** 2).mean() \
        + 20 * (lf.mean() - np.log(F0)) ** 2 + 4000 * (alt ** 2).mean() + 50 * ((C[1:] - C[:-1])[:, [0, 2]].norm(dim=-1) - paso0).square().mean()
    opt.zero_grad(); L.backward(); opt.step()
with torch.no_grad():
    e = epipolar()
    print(f"error epipolar: mediana {e[~guia].median():.2f} px, p80 {e[~guia].quantile(0.8):.1f} | guias mediana {e[guia].median():.1f}, p80 {e[guia].quantile(0.8):.1f}   {time.time()-t0:.0f}s")
    print("pareja (i,i+1) auto mediana/p80 · guias mediana/max:")
    for i in range(N - 1):
        s = (I == i) & (J == i + 1)
        g = e[s & guia]
        print(f"  {i+1:02d}-{i+2:02d}: {e[s & ~guia].median():4.1f}/{e[s & ~guia].quantile(0.8):4.1f}" + (f" · {g.median():4.1f}/{g.max():4.1f}" if len(g) else " " * 12), end="\n" if i % 4 == 3 else "")
    print("\nfocal    ", [round(float(t), 2) for t in lf.exp()])
    print("horizonte", [round(float(t + 1) / 2, 3) for t in y0])
    print("guinada  ", [round(float(t)) for t in torch.rad2deg(psi)])
    print("camaras  ", [tuple(round(float(v), 2) for v in c) for c in C - C[0]])
    np.savez(TRABAJO / "camaras.npz", psi=psi.cpu().numpy(), C=C.cpu().numpy(), y0=y0.cpu().numpy(), f=lf.exp().cpu().numpy())
