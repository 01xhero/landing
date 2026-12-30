"""Etapa 3. Dónde estaba la cámara en cada toma elegida y a qué escala está su profundidad.

Modelo de «fotografía de arquitectura»: cámara casi a nivel, con el encuadre vertical
corregido desplazando el objetivo. De cada toma se buscan la posición, los giros, la focal,
el horizonte y la escala, el desplazamiento y una corrección suave (rejilla de 5x9) de su
profundidad, para que cada punto caiga donde de verdad está en las tomas vecinas.

    python 3_camaras.py            las tomas de secuencia.json
    python 3_camaras.py --solo 7 8      busca solo esas y deja las demás como están en camaras.npz (al añadir tomas)

Guarda `camaras.npz`: tomas, v (x, y, z, psi, cab, ala, log f, y0), a, b, G. z = a·(mono + b)·e^G
"""
import json
import sys
import time

import numpy as np
import torch
import torch.nn.functional as F

from comun import ALTO, ANCHO, TRABAJO, lugar

torch.manual_seed(2)
dev, RAZ = "cuda", ALTO / ANCHO
GW, GH = 836, 470
SEC = json.loads((TRABAJO / "secuencia.json").read_text())
N = len(SEC)
SOLO = [int(k) for k in sys.argv[sys.argv.index("--solo") + 1:]] if "--solo" in sys.argv else []
PASOS = int(sys.argv[1]) if len(sys.argv) > 1 and not SOLO else 1500
PX = torch.tensor([ANCHO / 2, ALTO / 2], device=dev)
RX = torch.stack(torch.meshgrid((torch.arange(GW, device=dev) + 0.5) / GW * 2 - 1, (torch.arange(GH, device=dev) + 0.5) / GH * 2 - 1, indexing="xy"), -1)
t0 = time.time()

mono = torch.stack([torch.tensor(np.load(TRABAJO / "mono" / f"{k:02d}.npy")) for k in SEC])
MED = mono.flatten(1).median(1).values
mono = (mono / MED[:, None, None])[:, None].to(dev)

I, J, P, Q, W = [], [], [], [], []
for i in range(N):
    for j in range(i + 1, min(N, i + 4)):
        f = TRABAJO / "pares" / f"{SEC[i]:02d}_{SEC[j]:02d}.npz"
        if not f.exists():
            continue
        s = np.load(f)
        ab, ba = torch.tensor(s["ab"], device=dev).float(), torch.tensor(s["ba"], device=dev).float()
        for x, y, m, n in ((i, j, ab, ba), (j, i, ba, ab)):
            q = m.permute(1, 2, 0)
            v = F.grid_sample(n[None], q[None], align_corners=False)[0].permute(1, 2, 0)
            ok = ((((v - RX) * PX).norm(dim=-1) < 2.5) & (m.abs().amax(0) < 0.985)).nonzero()
            if len(ok) < 400:
                continue
            zona = (ok[:, 0] * 12 // GH) * 20 + ok[:, 1] * 20 // GW
            s_ = ok[torch.multinomial(1 / torch.bincount(zona, minlength=240)[zona].float(), min(3000 if j - i == 1 else 900, len(ok)))]
            I.append(torch.full((len(s_),), x, device=dev)); J.append(torch.full((len(s_),), y, device=dev))
            P.append(RX[s_[:, 0], s_[:, 1]]); Q.append(q[s_[:, 0], s_[:, 1]]); W.append(torch.full((len(s_),), 1.0 if j - i == 1 else 0.35, device=dev))
I, J, P, Q, W = map(torch.cat, (I, J, P, Q, W))


def muestrea(k, p):
    out = torch.zeros(len(p), device=dev)
    for n in range(N):
        s = k == n
        if s.any():
            out[s] = F.grid_sample(mono[n:n + 1], p[s][None, None], mode="nearest", align_corners=False)[0, 0, 0]
    return out


mi, mj = muestrea(I, P), muestrea(J, Q)
print(N, "tomas,", len(I), "correspondencias", f"{time.time()-t0:.0f} s")

viejas = np.load(TRABAJO.parent / "camaras.npz")
us, en = np.array([lugar(k) for k in SEC]), np.arange(len(viejas["f"]))
inter = lambda v: torch.tensor(np.interp(us, en, v), device=dev).float()
cero = torch.zeros(N, device=dev)
V0 = torch.stack([inter(viejas["C"][:, 0]), cero, inter(viejas["C"][:, 2]), inter(np.unwrap(viejas["psi"])), cero, cero, inter(np.log(viejas["f"])), inter(viejas["y0"])], 1)
C = V0[:, :3].clone().requires_grad_(True)
G3 = V0[:, 3:6].clone().requires_grad_(True)
L2 = V0[:, 6:].clone().requires_grad_(True)
la = torch.full((N,), float(np.log(0.8)), device=dev, requires_grad=True)
b = torch.full((N,), 0.35, device=dev, requires_grad=True)
G = torch.zeros(N, 1, 5, 9, device=dev, requires_grad=True)
libre = torch.ones(N, device=dev)
if SOLO:                                                  # las demás conservan su sitio; las nuevas parten de entre sus vecinas
    hechas = np.load(TRABAJO / "camaras.npz")
    de = list(hechas["tomas"])
    libre = torch.tensor([float(k in SOLO) for k in SEC], device=dev)
    with torch.no_grad():
        v = torch.tensor(np.stack([hechas["v"][de.index(k)] if k not in SOLO else [np.interp(k, [d for d in de if d not in SOLO], [hechas["v"][n][c] for n, d in enumerate(de) if d not in SOLO]) for c in range(8)] for k in SEC]), device=dev).float()
        V0 = v
        C.copy_(v[:, :3]); G3.copy_(v[:, 3:6]); L2.copy_(v[:, 6:])
        for i, k in enumerate(SEC):
            if k not in SOLO:
                n = de.index(k)
                la[i], b[i], G[i] = float(np.log(hechas["a"][n])), float(hechas["b"][n]), torch.tensor(hechas["G"][n], device=dev).float()


def rejilla(k, p):
    z = (k.float() + 0.5) / N * 2 - 1
    return F.grid_sample(G.permute(1, 0, 2, 3)[None], torch.cat([p, z[:, None]], -1)[None, None, None], align_corners=False, padding_mode="border")[0, 0, 0, 0]


def giros():
    psi, cab, ala = G3.unbind(1)
    c, s, cp, sp, cr, sr = psi.cos(), psi.sin(), cab.cos(), cab.sin(), ala.cos(), ala.sin()
    o, u = torch.zeros_like(c), torch.ones_like(c)
    f3 = lambda *f: torch.stack([torch.stack(x, -1) for x in f], -2)
    return f3((c, o, s), (o, u, o), (-s, o, c)) @ f3((u, o, o), (o, cp, -sp), (o, sp, cp)) @ f3((cr, -sr, o), (sr, cr, o), (o, o, u))


def residuos():
    R, f, y0 = giros(), L2[:, 0].exp(), L2[:, 1]
    zi = (la[I].exp() * (mi + b[I])).clamp(min=1e-3) * rejilla(I, P).exp()
    zj = (la[J].exp() * (mj + b[J])).clamp(min=1e-3) * rejilla(J, Q).exp()
    X = torch.stack([P[:, 0] * 0.5 / f[I] * zi, (P[:, 1] - y0[I]) * 0.5 * RAZ / f[I] * zi, zi], -1)
    M = (R[I] @ X[..., None])[..., 0] + C[I]
    d = (R[J].transpose(1, 2) @ (M - C[J])[..., None])[..., 0]
    zz = d[:, 2].clamp(min=0.02)
    q = torch.stack([d[:, 0] / zz * 2 * f[J], d[:, 1] / zz * 2 * f[J] / RAZ + y0[J]], -1)
    return ((q - Q) * PX).norm(dim=-1), (zz / zj).log().abs()


grupos = [([C], 5e-3), ([G3], 5e-3), ([L2], 4e-3), ([la, b], 8e-3), ([G], 6e-3)]
opt = torch.optim.Adam([{"params": p} for p, _ in grupos])
rob = lambda e, s: s * s * torch.log1p((e / s) ** 2)
largo0 = (V0[-1, :3] - V0[0, :3]).norm()
for p in range(PASOS):
    t = p / PASOS
    esc = 40 * (2.5 / 40) ** min(1, t / 0.6)
    frena = 1 if t < 0.5 else 0.02 ** ((t - 0.5) / 0.5)
    for g, (_, lr) in zip(opt.param_groups, grupos):
        g["lr"] = lr * frena
    e, ez = residuos()
    ezs = 0.03 + 0.2 * esc / 40
    gx, gy = G[..., 1:] - G[..., :-1], G[..., 1:, :] - G[..., :-1, :]
    Lo = (W * rob(e, esc)).sum() / W.sum() + 40 * (W * rob(ez, ezs) / ezs).sum() / W.sum() \
        + 2000 * C[:, 1].square().mean() + 4000 * G3[:, 1:].square().mean() \
        + 60 * (L2[:, 0] - V0[:, 6]).square().mean() + 400 * (L2[1:, 0] - L2[:-1, 0]).square().mean() + 60 * (L2[1:, 1] - L2[:-1, 1]).square().mean() \
        + 30 * (b - b.mean()).square().mean() + 60 * (gx.square().mean() + gy.square().mean()) + 25 * G.square().mean() + 3 * ((C[-1] - C[0]).norm() - largo0) ** 2
    opt.zero_grad(); Lo.backward()
    for g, _ in grupos:
        for x in g:
            x.grad *= libre.view(-1, *[1] * (x.dim() - 1))
    opt.step()
with torch.no_grad():
    e, ez = residuos()
    print(f"error {e.median():.1f} px, p80 {e.quantile(0.8):.1f}   profundidad {100*ez.median():.1f} %   {time.time()-t0:.0f} s")
    print(" toma    u   adelante   lado    alto   giro°  cab°   ala°  focal  horiz |  px con la siguiente")
    psi = G3[:, 0]
    for k in range(N):
        a_ = max(0, k - 1)
        d, c, s = C[k] - C[a_], psi[a_].cos(), psi[a_].sin()
        m = ((I == k) & (J == k + 1)) | ((I == k + 1) & (J == k))
        gr = torch.rad2deg(G3[k] - G3[a_] * torch.tensor([1, 0, 0], device=dev))
        print(f"{SEC[k]:4d} {us[k]:6.2f}  {s*d[0]+c*d[2]:+7.3f} {c*d[0]-s*d[2]:+7.3f} {d[1]:+7.3f}  {gr[0]:+6.1f} {gr[1]:+5.1f}  {gr[2]:+5.1f}  {L2[k,0].exp():.3f} {L2[k,1]:+.3f} | " + (f"{e[m].median():5.1f} / {e[m].quantile(0.8):5.1f}" if m.any() else ""))
V = torch.cat([C, G3, L2], 1)
np.savez(TRABAJO / "camaras.npz", tomas=np.array(SEC), v=V.detach().cpu().numpy(), a=la.exp().detach().cpu().numpy(), b=b.detach().cpu().numpy(), G=G.detach().cpu().numpy(), med=MED.numpy())
