"""Etapa 4. Afina a la vez las piezas de todas las tomas (y muy poco las cámaras)
para que lo que se ve en dos tomas coincida en el espacio.

Clases de plano: vertical (1/z = a·x + c), horizontal (1/z = b·(y - y0)) o libre,
solo para superficies grandes claramente inclinadas, como la cubierta de la terraza.
"""
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn.functional as F

from comun import ALTO, ALTURA_CAMARA, ANCHO, TRABAJO, ruta_toma, tomas

torch.manual_seed(5)
dev = "cuda"
N, RAZ = len(tomas()), ALTO / ANCHO
DW, DH, GW, GH = 560, 315, 418, 235
PASOS = 520
t0 = time.time()
cam = np.load(TRABAJO / "camaras.npz")
psi0, C0, y00, f0 = (torch.tensor(cam[n], device=dev).float() for n in ("psi", "C", "y0", "f"))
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

# ── Piezas de cada toma ──
zb = F.interpolate(torch.tensor(np.load(TRABAJO / "escala.npz")["z"], device=dev).float()[:, None], size=(DH, DW), mode="nearest-exact")[:, 0]
ET, prm, clase, dueno, tipo, de = [], [], [], [], [], []
iy, ix = ((np.arange(DH) + 0.5) * ALTO / DH).astype(int), ((np.arange(DW) + 0.5) * ANCHO / DW).astype(int)
for k in range(N):
    d = np.load(TRABAJO / "piezas" / f"{k+1:02d}.npz")
    base = len(prm)
    ET.append(torch.tensor(d["e"][np.ix_(iy, ix)].astype(np.int64) + base, device=dev))
    for p, c, t, a in zip(d["P"], d["clase"], d["tipo"], d["padre"]):
        prm.append(torch.tensor([0, p[1], 0] if c == 1 else p, device=dev).float())
        de.append(len(prm) - 1 if a < 0 else base + int(a))                       # las adheridas usan el plano de su pared
        clase.append(int(c)); dueno.append(k); tipo.append(int(t))
ET, prm0, clase, dueno, tipo, de = torch.stack(ET), torch.stack(prm), *(torch.tensor(v, device=dev) for v in (clase, dueno, tipo, de))
K = len(prm0)
clase_ini, prm_ini = clase.clone(), prm0.clone()
# Lo que debe moverse como un solo cuerpo (grupos con «pegar» en guias.json) comparte plano con su primera pieza.
for par_, grupos_ in cfg.get("grupos", {}).items():
    for g_ in grupos_:
        for k, lado in zip([int(v) - 1 for v in par_.split("-")], "ab") if g_.get("pegar") else ():
            e_ = np.load(TRABAJO / "piezas" / f"{k+1:02d}.npz")["e"]
            js = [int((dueno == k).nonzero()[0]) + int(e_[min(int(y * ALTO), ALTO - 1), min(int(x * ANCHO), ANCHO - 1)]) for x, y in g_[lado]]
            for j in js[1:]:
                de[de == j] = js[0]
            clase[de == js[0]] = int(clase[js[0]])
AREA = torch.stack([(ET[dueno[j]] == j).sum() for j in range(K)]).float() / (DW * DH)
print(f"{K} piezas, {int((tipo == 1).sum())} objetos, {int((tipo == 2).sum())} adheridas ({time.time()-t0:.0f}s)")

# ── Ajuste conjunto ──
etiqueta = lambda k, p: ET[k, ((p[:, 1] + 1) / 2 * DH).long().clamp(0, DH - 1), ((p[:, 0] + 1) / 2 * DW).long().clamp(0, DW - 1)]
li, lj = etiqueta(I, Pt), etiqueta(J, Q)
SA, SB, SX, SW = [], [], [], []
for k in range(N):
    for dy, dx in ((0, 1), (1, 0)):
        a, c = ET[k, :DH - dy, :DW - dx], ET[k, dy:, dx:]
        s = ((a != c) & ((zb[k, :DH - dy, :DW - dx] / zb[k, dy:, dx:]).log().abs() < 0.025)).nonzero()
        s = s[torch.randperm(len(s), device=dev)[:900]]
        SA.append(a[s[:, 0], s[:, 1]]); SB.append(c[s[:, 0], s[:, 1]]); SX.append(XY[s[:, 0], s[:, 1]])
SA, SB, SX = map(torch.cat, (SA, SB, SX))
MX = []
for j in range(K):
    s = (ET[dueno[j]] == j).nonzero()
    MX.append(XY[s[(r := torch.randint(len(s), (20,), device=dev)), 0], s[r, 1]] if len(s) else XY[:1, :1].reshape(1, 3).expand(20, 3))
MX = torch.cat(MX)
MP = torch.arange(K, device=dev).repeat_interleave(20)
suelo = []
for k in range(N):
    s = (dueno == k) & (clase == 1) & (prm0[:, 1] > 0) & (AREA > 0.02)
    if s.any():
        suelo.append(int(torch.where(s, prm0[:, 1], torch.full_like(prm0[:, 1], 1e9)).argmin()))       # el horizontal más bajo
suelo = torch.tensor(suelo, device=dev)
h0 = 0.5 * RAZ / (f0[dueno[suelo]] * prm0[suelo, 1])
h_ = h0.median()
print("altura de camara sobre el suelo de cada toma (mediana = 1):", {int(dueno[j]) + 1: round(float(h / h_), 2) for j, h in zip(suelo, h0)})
suelo = suelo[(h0 / h_).log().abs() < 0.35]

psi, C, y0, lf = (v.clone().requires_grad_(True) for v in (psi0, C0, y00, f0.log()))
lh = h_.log().clone().requires_grad_(True)
esc_p = prm0.abs().amax(1, keepdim=True).clamp(min=1e-4)
dp = torch.zeros_like(prm0, requires_grad=True)


def planos_():
    """Parámetros -> 1/z = P·(x, y, 1) respetando la clase de cada plano."""
    q, o = (prm0 + dp * esc_p)[de], torch.zeros(K, device=dev)
    return torch.where((clase == 0)[:, None], torch.stack([q[:, 0], o, q[:, 2]], -1),
                       torch.where((clase == 1)[:, None], torch.stack([o, q[:, 1], -q[:, 1] * y0[dueno]], -1), q))


ref = torch.where((clase_ini[MP] == 1), prm_ini[MP, 1] * (MX[:, 1] - y00[dueno[MP]]), (prm_ini[MP] * MX).sum(-1)).clamp(min=1e-3)


def residuos():
    Pl, Rm, L = planos_(), ejes(psi), lente(lf.exp(), y0)
    A, inv = Rm @ L, torch.linalg.inv(L)
    zi, zj = 1 / (Pl[li] * P1).sum(-1).clamp(min=2e-2), 1 / (Pl[lj] * Q1).sum(-1).clamp(min=2e-2)
    Xi = torch.einsum("nij,nj->ni", A[I], P1) * zi[:, None] + C[I]
    Y = torch.einsum("nji,nj->ni", Rm[J], Xi - C[J])
    v = torch.einsum("nij,nj->ni", inv[J], Y)
    return ((v[:, :2] / Y[:, 2:].clamp(min=1e-3) - Q) * PX).norm(dim=-1), (Y[:, 2].clamp(min=1e-3) / zj).log().abs(), Pl


rob = lambda e, s: s * s * torch.log1p((e / s) ** 2)
opt = torch.optim.Adam([{"params": [dp]}, {"params": [psi, C, y0, lf]}, {"params": [lh]}])
for paso in range(PASOS):
    a = paso / PASOS
    esc = 30.0 * (3.0 / 30.0) ** min(1.0, a / 0.6)
    d = 0.04 ** (max(0, a - 0.45) / 0.55)
    for g, lr in zip(opt.param_groups, (5e-3, 4e-4 if a > 0.25 else 0.0, 3e-3)):
        g["lr"] = lr * d
    e, ez, Pl = residuos()
    ezs = 0.04 + 0.12 * esc / 30
    L = (W * rob(e, esc)).sum() / W.sum() + 40.0 * (W * rob(ez, ezs) / ezs).sum() / W.sum()
    junta = (Pl[SA] * SX).sum(-1) / (Pl[SB] * SX).sum(-1).clamp(min=2e-3) - 1
    quieto = ((Pl[MP] * MX).sum(-1).clamp(min=2e-3) / ref).log()
    hs = 0.5 * RAZ / (lf.exp()[dueno[suelo]] * Pl[suelo, 1].clamp(min=1e-3))
    L = L + 6000.0 * rob(junta, 0.025).mean() + 900.0 * rob(quieto, 0.10).mean() + 6000.0 * (hs.log() - lh).square().mean() \
        + 4000 * (psi - psi0).square().mean() + 4000 * (C - C0).square().mean() + 2000 * (y0 - y00).square().mean() + 2000 * (lf - f0.log()).square().mean()
    opt.zero_grad(); L.backward(); opt.step()

with torch.no_grad():
    e, ez, Pl = residuos()
    for t_, (x_, y_), metros in cfg.get("distancia", []):                          # «distancia» en guias.json
        e_ = np.load(TRABAJO / "piezas" / f"{t_}.npz")["e"]
        j = int((dueno == int(t_) - 1).nonzero()[0]) + int(e_[min(int(y_ * ALTO), ALTO - 1), min(int(x_ * ANCHO), ANCHO - 1)])
        Pl[de == de[j]] = torch.tensor([0.0, 0.0, ALTURA_CAMARA / float(lh.exp()) / metros], device=dev)
    esc = ALTURA_CAMARA / lh.exp()
    print(f"ajuste {time.time()-t0:.0f}s · junta mediana {100*junta.abs().median():.2f}% · altura de camara {float(lh.exp()):.3f} u = {ALTURA_CAMARA} m")
    print("giro cambiado (grados)", [round(float(v), 1) for v in torch.rad2deg(psi - psi0)], "\nmovida (cm)", [round(float(v)) for v in (C - C0).norm(dim=-1) * esc * 100])
    print("camaras (m, derecha/frente/altura), guinada, focal:", [(round(float(c[0] * esc), 2), round(float(c[2] * esc), 2), round(ALTURA_CAMARA - float(c[1] * esc), 2), round(float(torch.rad2deg(p))), round(float(q), 2)) for c, p, q in zip(C - C.mean(0) * torch.tensor([0, 1, 0], device=dev) - C[0] * torch.tensor([1, 0, 1], device=dev), psi, lf.exp())])
    print("pareja: error en pantalla mediana/p80 (px de 1672) · distancia")
    for i in range(N - 1):
        s = ((I == i) & (J == i + 1)) | ((I == i + 1) & (J == i))
        print(f"  {i+1:02d}-{i+2:02d} {e[s].median():5.1f}/{e[s].quantile(0.8):5.1f} · {100*ez[s].median():.0f}%", end="\n" if i % 5 == 4 else "")
    print()
    np.savez_compressed(TRABAJO / "planos.npz", R=ejes(psi).transpose(1, 2).cpu().numpy(), C=C.cpu().numpy(), f=lf.exp().cpu().numpy(), y0=y0.cpu().numpy(), Kinv=lente(lf.exp(), y0).cpu().numpy(),
                        P=Pl.cpu().numpy(), dueno=dueno.cpu().numpy(), clase=clase.cpu().numpy(), tipo=tipo.cpu().numpy(), de=de.cpu().numpy(),
                        ET=ET.cpu().numpy().astype(np.int16), z=zb.cpu().numpy(), altura=float(lh.exp()))
