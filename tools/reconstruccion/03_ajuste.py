"""Etapa 3. Ajuste conjunto de cámaras y profundidades.

Parte de las cámaras de DA3-BASE y de la profundidad nítida de DA3MONO, y las
corrige a la vez para que las correspondencias de RoMa caigan en el mismo punto
del espacio. Cada profundidad admite escala, desplazamiento y una corrección
suave (rejilla 5x9), porque las tomas son imágenes generadas y su geometría no
es del todo exacta.
"""
import os
import sys
import time

import numpy as np
import torch
import torch.nn.functional as F

from comun import ALTO, ANCHO, TRABAJO, tomas

torch.manual_seed(3)
N = len(tomas())
dev = "cuda"
GW, GH = 418, 235
mu, mo = np.load(TRABAJO / "multi.npz"), np.load(TRABAJO / "mono.npz")
mono = F.interpolate(torch.tensor(mo["depth"])[:, None], size=(GH, GW), mode="nearest-exact").to(dev)
multi = F.interpolate(torch.tensor(mu["depth"])[:, None], size=(GH, GW), mode="bilinear").to(dev)
conf = F.interpolate(torch.tensor(mu["conf"])[:, None], size=(GH, GW), mode="bilinear").to(dev)
R0 = torch.tensor(mu["ext"][:, :3, :3], dtype=torch.float32, device=dev)
C0 = -(R0.transpose(1, 2) @ torch.tensor(mu["ext"][:, :3, 3:], dtype=torch.float32, device=dev))[..., 0]
f0 = torch.tensor(mu["ixt"][:, 0, 0] / 504.0, dtype=torch.float32, device=dev)  # focal / ancho

# Escala y desplazamiento iniciales de la profundidad mono contra la multivista.
a0, b0 = [], []
for k in range(N):
    m, d, w = mono[k].flatten(), multi[k].flatten(), conf[k].flatten().clamp(min=0) / multi[k].flatten() ** 2
    for _ in range(12):
        A = torch.stack([m, torch.ones_like(m)], 1)
        s = torch.linalg.lstsq(A * w[:, None].sqrt(), (d * w.sqrt())[:, None]).solution[:, 0]
        r = (A @ s - d).abs() / d
        w = conf[k].flatten() / d ** 2 / (1 + (r / 0.05) ** 2)
    a0.append(s[0].clamp(min=1e-3)); b0.append((s[1] / s[0]).clamp(min=-0.5 * m.min(), max=1.0))
a0, b0 = torch.stack(a0), torch.stack(b0)

xs = (torch.arange(GW, device=dev) + 0.5) / GW * 2 - 1
ys = (torch.arange(GH, device=dev) + 0.5) / GH * 2 - 1
REJ = torch.stack(torch.meshgrid(xs, ys, indexing="xy"), -1)  # GH,GW,2
PX = torch.tensor([ANCHO / 2, ALTO / 2], device=dev)


def cargar_par(i, j):
    ref = TRABAJO / "pares_ref" / f"{i+1:02d}_{j+1:02d}.npz"
    z = np.load(ref if ref.exists() else TRABAJO / "pares" / f"{i+1:02d}_{j+1:02d}.npz")
    ab, ba = torch.tensor(z["ab"], device=dev), torch.tensor(z["ba"], device=dev)
    ca, cb = torch.tensor(z["cab"], device=dev)[0], torch.tensor(z["cba"], device=dev)[0]
    return ab, ca, ba, cb


def buenas(ab, ca, ba, px=6.0):
    """Celdas fiables: las que, al ir a la otra toma y volver, regresan al mismo punto.

    La certeza que declara RoMa no sirve aquí como filtro: es baja en casi todas
    partes porque las texturas generadas no son físicamente exactas.
    """
    q = ab.permute(1, 2, 0)
    vuelta = F.grid_sample(ba[None], q[None], mode="bilinear", align_corners=False)[0].permute(1, 2, 0)
    err = ((vuelta - REJ) * PX).norm(dim=-1)
    return (err < px) & (ab.abs().amax(0) < 0.99), q


if __name__ == "__main__":
    t0 = time.time()
    I, J, P, Q, W = [], [], [], [], []
    parejas = [(i, i + 1) for i in range(N - 1)] + [(i, i + 2) for i in range(N - 2)]
    cuenta = {}
    for i, j in parejas:
        ab, ca, ba, cb = cargar_par(i, j)
        total = 0
        for (x, y, m, c, n) in ((i, j, ab, ca, ba), (j, i, ba, cb, ab)):
            ok, q = buenas(m, c, n)
            idx = ok.nonzero()
            total += len(idx)
            if len(idx) < 60:
                continue
            # muestreo equilibrado por zonas de la imagen
            zona = (idx[:, 0] * 12 // GH) * 20 + (idx[:, 1] * 20 // GW)
            peso = 1.0 / torch.bincount(zona, minlength=240)[zona].float()
            sel = idx[torch.multinomial(peso, min(2200 if abs(i - j) == 1 else 900, len(idx)), replacement=False)]
            I.append(torch.full((len(sel),), x, device=dev)); J.append(torch.full((len(sel),), y, device=dev))
            P.append(REJ[sel[:, 0], sel[:, 1]]); Q.append(q[sel[:, 0], sel[:, 1]])
            W.append((0.35 + 0.65 * c[sel[:, 0], sel[:, 1]]) * (1.0 if abs(i - j) == 1 else 0.3))
        cuenta[(i + 1, j + 1)] = total
    I, J, P, Q, W = torch.cat(I), torch.cat(J), torch.cat(P), torch.cat(Q), torch.cat(W)

    def muestrea(campo, k, p):  # campo N,1,h,w · p en [-1,1]
        out = torch.zeros(len(p), device=dev)
        for n in range(N):
            s = k == n
            if s.any():
                out[s] = F.grid_sample(campo[n:n + 1], p[s][None, None], mode="nearest", align_corners=False)[0, 0, 0]
        return out

    mi, mj = muestrea(mono, I, P), muestrea(mono, J, Q)
    om = torch.zeros(N, 3, device=dev, requires_grad=True)
    C = C0.clone().requires_grad_(True)
    lf = f0.log().clone().requires_grad_(True)
    la = a0.log().clone().requires_grad_(True)
    b = b0.clone().requires_grad_(True)
    G = torch.zeros(N, 1, 5, 9, device=dev, requires_grad=True)
    onehot = F.one_hot(torch.cat([I, J]), N).bool()

    def rejilla(k, p):
        # muestreo bilineal de G para lotes mezclados de tomas: la toma va como tercera dimensión
        z = (k.float() + 0.5) / N * 2 - 1
        g3 = torch.cat([p, z[:, None]], -1)[None, None, None]
        vol = G.permute(1, 0, 2, 3)[None]
        return F.grid_sample(vol, g3, mode="bilinear", align_corners=False, padding_mode="border")[0, 0, 0, 0]

    def rot(k):
        return torch.linalg.matrix_exp(torch.stack([
            torch.stack([0 * om[:, 0], -om[:, 2], om[:, 1]], -1), torch.stack([om[:, 2], 0 * om[:, 0], -om[:, 0]], -1),
            torch.stack([-om[:, 1], om[:, 0], 0 * om[:, 0]], -1)], -2)) @ R0

    def prof(k, m, p):
        return (la[k].exp() * (m + b[k])).clamp(min=1e-3) * rejilla(k, p).exp()

    def rayo(k, p):
        f = lf[k].exp()
        return torch.stack([p[:, 0] * 0.5 / f, p[:, 1] * 0.5 * ALTO / ANCHO / f, torch.ones_like(f)], -1)

    def proy(k, X):
        f, z = lf[k].exp(), X[:, 2].clamp(min=1e-3)
        return torch.stack([X[:, 0] / z * f * 2, X[:, 1] / z * f * 2 * ANCHO / ALTO], -1)

    def residuos():
        R = rot(None)
        Xi, Xj = rayo(I, P) * prof(I, mi, P)[:, None], rayo(J, Q) * prof(J, mj, Q)[:, None]
        Mi = (R[I].transpose(1, 2) @ Xi[..., None])[..., 0] + C[I]
        Mj = (R[J].transpose(1, 2) @ Xj[..., None])[..., 0] + C[J]
        Xij = (R[J] @ (Mi - C[J])[..., None])[..., 0]
        Xji = (R[I] @ (Mj - C[I])[..., None])[..., 0]
        e1, e2 = ((proy(J, Xij) - Q) * PX).norm(dim=-1), ((proy(I, Xji) - P) * PX).norm(dim=-1)
        ez = (Xij[:, 2].clamp(min=1e-3).log() - Xj[:, 2].clamp(min=1e-3).log()).abs()
        return e1, e2, ez

    opt = torch.optim.Adam([{"params": [om, C], "lr": 4e-3}, {"params": [lf, la, b], "lr": 4e-3}, {"params": [G], "lr": 6e-3}])
    PASOS = int(os.environ.get("PASOS", 900))
    LENTE = float(os.environ.get("LENTE", 6000.0))  # cuánto se penaliza que cada toma tenga su propia focal
    for paso in range(PASOS):
        esc = 40.0 * (3.0 / 40.0) ** min(1.0, paso / (0.7 * PASOS))
        for g, lr in zip(opt.param_groups, (4e-3, 4e-3, 6e-3)):
            g["lr"] = lr * (0.03 ** (max(0, paso - 0.4 * PASOS) / (0.6 * PASOS)))
        e1, e2, ez = residuos()
        rob = lambda e, s: s * s * torch.log1p((e / s) ** 2)
        dato = (W * (rob(e1, esc) + rob(e2, esc))).sum() / W.sum() + 60.0 * (W * rob(ez, 0.05 + 0.2 * esc / 40) / (0.05 + 0.2 * esc / 40)).sum() / W.sum()
        gx, gy = G[..., 1:] - G[..., :-1], G[..., 1:, :] - G[..., :-1, :]
        reg = 90.0 * (gx.square().mean() + gy.square().mean()) + 12.0 * G.square().mean() + 25.0 * (lf - f0.log()).square().mean() \
            + 3.0 * (la - a0.log()).square().mean() + LENTE * (lf - lf.mean()).square().mean()
        opt.zero_grad(); (dato + reg).backward(); opt.step()
    with torch.no_grad():
        e1, e2, ez = residuos()
        print(f"ajuste en {time.time()-t0:.0f}s · {len(I)} correspondencias")
        print("pareja  celdas  error mediano/p80 (px de 1672)  desajuste de profundidad")
        for i in range(N - 1):
            s = ((I == i) & (J == i + 1)) | ((I == i + 1) & (J == i))
            e = torch.cat([e1[s], e2[s]])
            print(f"{i+1:02d}-{i+2:02d}  {cuenta[(i+1, i+2)]:6d}   {e.median():5.1f} / {e.quantile(0.8):5.1f}      {100*ez[s].median():4.1f} %")
        R = rot(None)
        z = (la.exp()[:, None, None, None] * (mono + b[:, None, None, None])).clamp(min=1e-3)
        Gfull = F.interpolate(G, size=(GH, GW), mode="bilinear", align_corners=False)
        np.savez_compressed(TRABAJO / (sys.argv[1] if len(sys.argv) > 1 else "ajuste.npz"), R=R.cpu().numpy(), C=C.detach().cpu().numpy(), f=lf.exp().cpu().numpy() * ANCHO,
                            la=la.detach().cpu().numpy(), b=b.detach().cpu().numpy(), G=G.detach().cpu().numpy(), z=(z * Gfull.exp())[:, 0].cpu().numpy())
        print("hfov", np.degrees(2 * np.arctan(0.5 / lf.exp().cpu().numpy())).round(1))
