"""El paso entre dos tomas: cada píxel viaja de su sitio en una a su sitio en la otra.

No hay piezas ni mallas recortadas. Cada píxel tiene su distancia a la cámara y el lugar
exacto al que llega en la otra toma, así que se mueve como en un vídeo filmado andando:
lo cercano pasa deprisa y sale por los lados, lo lejano apenas cambia y lo que queda
tapado se descubre por detrás de lo que lo tapaba.
"""
from __future__ import annotations

import cv2
import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image

from a_mano import CRISTALES, MEZCLA, PIEZAS, SALE
from comun import ALTO, ANCHO, MODELOS, TRABAJO, ruta

DEV = "cuda"
RAZ = ALTO / ANCHO
PX = torch.tensor([ANCHO / 2, ALTO / 2], device=DEV)


def malla(w: int, h: int) -> torch.Tensor:
    x, y = (torch.arange(w, device=DEV) + 0.5) / w * 2 - 1, (torch.arange(h, device=DEV) + 0.5) / h * 2 - 1
    return torch.stack(torch.meshgrid(x, y, indexing="xy"), -1)


RX = malla(ANCHO, ALTO)


def muestra(t: torch.Tensor, g: torch.Tensor, modo: str = "bilinear") -> torch.Tensor:
    return F.grid_sample(t[None], g[None].to(t.dtype), mode=modo, align_corners=False, padding_mode="border")[0]




def lee(k: int) -> torch.Tensor:
    return torch.tensor(np.asarray(Image.open(ruta(k)).convert("RGB")), device=DEV).permute(2, 0, 1).float() / 255


# ── Profundidad con los bordes donde los tiene la foto ─────────────────────────

def afila(d: torch.Tensor, im: torch.Tensor, radio: int = 5, salto: float = 0.05) -> torch.Tensor:
    """`d`: log de la distancia inversa (ALTO x ANCHO). En los bordes, cada píxel se queda con el lado cuyo color comparte."""
    k = 2 * radio + 1
    alto = F.max_pool2d(d[None, None], k, 1, radio)[0, 0]
    bajo = -F.max_pool2d(-d[None, None], k, 1, radio)[0, 0]
    zona = (alto - bajo) > salto
    firme = ~(F.max_pool2d((zona & ((d - bajo) > 0.15 * (alto - bajo)) & ((alto - d) > 0.15 * (alto - bajo)))[None, None].float(), 3, 1, 1)[0, 0] > 0)
    y, x = zona.nonzero(as_tuple=True)
    r = torch.arange(-12, 13, 2, device=DEV)
    oy, ox = torch.meshgrid(r, r, indexing="ij")
    oy, ox = oy.flatten(), ox.flatten()
    sal = d.clone()
    g = torch.exp(-(oy ** 2 + ox ** 2) / (2 * 6.0 ** 2))
    for s in range(0, len(y), 60000):
        yy, xx = y[s:s + 60000], x[s:s + 60000]
        ny, nx = (yy[:, None] + oy).clamp(0, ALTO - 1), (xx[:, None] + ox).clamp(0, ANCHO - 1)
        dn, cn, w = d[ny, nx], im[:, ny, nx], g * (0.02 + firme[ny, nx].float())
        umbral = ((alto + bajo) / 2)[yy, xx][:, None]
        c = im[:, yy, xx]
        res = []
        for lado in (dn > umbral, dn <= umbral):
            p = w * lado
            tot = p.sum(1).clamp(min=1e-6)
            media = (cn * p).sum(2) / tot
            var = ((cn - media[:, :, None]).square().sum(0) * p).sum(1) / tot
            res.append(((c - media).square().sum(0) / (var + 0.0015), (dn * p).sum(1) / tot, tot))
        cerca = (res[0][0] < res[1][0]) & (res[0][2] > 1e-3) | (res[1][2] < 1e-3)
        sal[yy, xx] = torch.where(cerca, res[0][1], res[1][1])
    # Sin motas: mediana de 3x3.
    v = F.unfold(F.pad(sal[None, None], (1, 1, 1, 1), mode="replicate"), 3)
    return v.median(1).values.view(ALTO, ANCHO)


def siluetas(k: int) -> torch.Tensor | None:
    f = TRABAJO / "segmentos" / f"{k:02d}.npz"
    return torch.tensor(np.unpackbits(np.load(f)["m"], axis=-1)[:, :, :ANCHO], device=DEV).bool() if f.exists() else None


def asienta(z: torch.Tensor, segs: torch.Tensor):
    """Cada silueta que sea plana pasa a ser un plano exacto; a las demás se les quita la mezcla del borde.
    Así una puerta o un tablero se mueven enteros, sin ondularse."""
    inv = 1 / z
    sal = inv.clone()
    P = torch.stack([RX[..., 0], RX[..., 1], torch.ones_like(RX[..., 0])], -1)
    enc = lambda m, r: ~(F.max_pool2d((~m)[None, None].float(), 2 * r + 1, 1, r)[0, 0] > 0)
    planas = []
    for n, m in enumerate(segs):                          # de mayor a menor: lo pequeño manda
        area = int(m.sum())
        if area < 300 or area > 0.6 * m.numel():
            continue
        den = enc(m, 4)
        if int(den.sum()) < 0.25 * area:
            den = enc(m, 1)
        if int(den.sum()) < 60:
            continue
        p, v = P[den], inv[den]
        if len(v) > 40000:
            i = torch.randperm(len(v), device=DEV)[:40000]
            p, v = p[i], v[i]
        med = v.median()
        w = torch.ones_like(v)
        for _ in range(6):
            pw = p * w[:, None]
            c = torch.linalg.solve(pw.T @ p + 1e-6 * len(v) * torch.eye(3, device=DEV), pw.T @ v)
            r = (v - p @ c) / med
            w = 1 / (1 + (r / 0.02) ** 2)
        r = r.abs()
        plano = (P[m] @ c)
        if float(r.median()) < 0.016 and float((r < 0.05).float().mean()) > 0.86 and float(plano.min()) > 0.3 * float(med):
            sal[m] = plano
            planas.append(n)
        else:
            banda = m & ~den
            if banda.any():
                _, ind = cv2.distanceTransformWithLabels((~den).byte().cpu().numpy(), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
                ind = torch.tensor(ind, device=DEV).long()
                tabla = torch.zeros(int(ind.max()) + 1, device=DEV)
                tabla[ind[den]] = inv[den]
                sal[banda] = tabla[ind[banda]]
    return 1 / sal, planas


# ── Rejilla bilateral: reparte un valor por la misma superficie sin saltar a la de al lado ──

def reparte(v: torch.Tensor, peso: torch.Tensor, d: torch.Tensor, celdas=((24, 0.06), (56, 0.10), (130, 0.18), (300, 0.35)), apoyo=(0.10, 0.06, 0.03, 0.015)) -> torch.Tensor:
    """`v`: C x ALTO x ANCHO con fiabilidad `peso`. Va de lo grueso a lo fino y parte de cero: donde no
    hay nada fiable cerca, en la misma superficie, no se inventa un valor."""
    lo, hi = d.min(), d.max()
    C = v.shape[0]
    sal = torch.zeros_like(v)
    n = torch.tensor([0.25, 0.5, 0.25], device=DEV)
    nucleo = (n[:, None, None] * n[None, :, None] * n[None, None, :]).expand(C + 2, 1, 3, 3, 3)
    w = peso.flatten()
    for (celda, dz), ap in zip(reversed(celdas), reversed(apoyo)):
        nx, ny, nz = int(np.ceil(ANCHO / celda)) + 1, int(np.ceil(ALTO / celda)) + 1, int(torch.ceil((hi - lo) / dz)) + 2
        gx = (RX[..., 0] + 1) / 2 * (nx - 1)
        gy = (RX[..., 1] + 1) / 2 * (ny - 1)
        gz = (d - lo) / dz + 0.5
        i = ((gz.round().long() * ny + gy.round().long()) * nx + gx.round().long()).flatten()
        acu = torch.zeros(C + 2, nz * ny * nx, device=DEV)
        acu[C].index_add_(0, i, w)
        acu[C + 1].index_add_(0, i, torch.ones_like(w))
        for c in range(C):
            acu[c].index_add_(0, i, (v[c] - sal[c]).flatten() * w)
        acu = F.conv3d(acu.view(1, C + 2, nz, ny, nx), nucleo, padding=1, groups=C + 2)
        g = torch.stack([gx / (nx - 1) * 2 - 1, gy / (ny - 1) * 2 - 1, gz / (nz - 1) * 2 - 1], -1)[None, None]
        r = F.grid_sample(acu, g, align_corners=True, padding_mode="border")[0, :, 0]
        parte = r[C] / r[C + 1].clamp(min=1e-3)          # qué fracción de lo que hay alrededor es fiable
        a = suave(0.0, ap, parte)
        sal = sal + a * r[:C] / r[C].clamp(min=1e-4)
    return sal


# ── Cámaras ───────────────────────────────────────────────────────────────────

class Camara:
    """Posición, giro (guiñada, cabeceo, alabeo), focal y horizonte. Todo admite interpolarse."""

    def __init__(self, v: torch.Tensor):
        self.v = v  # x, y, z, psi, cab, ala, log f, y0

    def R(self) -> torch.Tensor:
        psi, cab, ala = self.v[3], self.v[4], self.v[5]
        c, s = psi.cos(), psi.sin()
        cp, sp, cr, sr = cab.cos(), cab.sin(), ala.cos(), ala.sin()
        o, u = torch.zeros_like(c), torch.ones_like(c)
        Ry = torch.stack([torch.stack([c, o, s]), torch.stack([o, u, o]), torch.stack([-s, o, c])])
        Rx = torch.stack([torch.stack([u, o, o]), torch.stack([o, cp, -sp]), torch.stack([o, sp, cp])])
        Rz = torch.stack([torch.stack([cr, -sr, o]), torch.stack([sr, cr, o]), torch.stack([o, o, u])])
        return Ry @ Rx @ Rz  # cámara -> mundo

    def mundo(self, p: torch.Tensor, z: torch.Tensor) -> torch.Tensor:
        f = self.v[6].exp()
        X = torch.stack([p[..., 0] * 0.5 / f * z, (p[..., 1] - self.v[7]) * 0.5 * RAZ / f * z, z], -1)
        return X @ self.R().T + self.v[:3]

    def ve(self, X: torch.Tensor, cerca: float = 0.004):
        d = (X - self.v[:3]) @ self.R()
        f, z = self.v[6].exp(), d[..., 2]
        zz = z.clamp(min=cerca)
        return torch.stack([d[..., 0] / zz * 2 * f, d[..., 1] / zz * 2 * f / RAZ + self.v[7]], -1), z


# ── Tomas ─────────────────────────────────────────────────────────────────────

def contorno(p) -> torch.Tensor:
    """Polígono en % de la imagen -> máscara, con precisión de fracción de píxel."""
    m = np.zeros((ALTO, ANCHO), np.uint8)
    q = np.round((np.array(p, float) / 100 * [ANCHO, ALTO] - 0.5) * 16).astype(np.int32)
    cv2.fillPoly(m, [q], 1, shift=4)
    return torch.tensor(m, device=DEV).bool()


def distancia_en(t: int, x: float, y: float, cams, cam: "Camara") -> float:
    """Distancia, vista desde `cam`, del punto (x, y) en % de la toma t."""
    n = int(np.where(cams["tomas"] == t)[0][0])
    p = torch.tensor([[x / 50 - 1, y / 50 - 1]], device=DEV).float()
    g = lambda v: float(muestra(torch.tensor(v, device=DEV).float()[None] if v.ndim == 2 else torch.tensor(v, device=DEV).float(), p[None])[0, 0, 0])
    z = float(cams["a"][n]) * (g(np.load(TRABAJO / "mono" / f"{t:02d}.npy")) / float(cams["med"][n]) + float(cams["b"][n])) * np.exp(g(cams["G"][n]))
    return float(cam.ve(Camara(torch.tensor(cams["v"][n], device=DEV).float()).mundo(p, torch.tensor([z], device=DEV).float()))[1])


class Toma:
    """Una foto con su cámara y la distancia de cada píxel."""

    def __init__(self, k: int, cams):
        n = int(np.where(cams["tomas"] == k)[0][0])
        self.k = k
        self.im = lee(k)
        g = TRABAJO / "finas" / f"{k:02d}.png"          # la misma foto al doble de tamaño (tools/medios/ampliar.py), si está
        self.fina = torch.tensor(np.asarray(Image.open(g).convert("RGB")), device=DEV).permute(2, 0, 1).half() / 255 if g.exists() else self.im
        self.luz = torch.ones(3, 1, 1, device=DEV)       # corrección de exposición; la pone 5_pelicula.py
        self.cam = Camara(torch.tensor(cams["v"][n], device=DEV).float())
        f = TRABAJO / "nitida" / f"{k:02d}.npy"
        mono = torch.tensor(np.load(TRABAJO / "mono" / f"{k:02d}.npy"), device=DEV)[None] / float(cams["med"][n])
        a, b = float(cams["a"][n]), float(cams["b"][n])
        if f.exists():
            m = torch.tensor(np.load(f), device=DEV).float()
        else:
            m = muestra(mono, RX, "bicubic")[0].clamp(min=1e-3)
            m = torch.exp(-afila(-m.log(), self.im))
            f.parent.mkdir(exist_ok=True)
            np.save(f, m.cpu().numpy().astype(np.float32))
        G = F.interpolate(torch.tensor(cams["G"][n], device=DEV).float()[None], size=(ALTO, ANCHO), mode="bilinear", align_corners=False)[0, 0]
        self.z = a * (m + b) * G.exp()
        segs = siluetas(k)
        self.segs, self.planas = segs, []
        if segs is not None:
            self.z, self.planas = asienta(self.z, segs)
        self.cristal = torch.zeros_like(self.z, dtype=torch.bool)
        for p, lejos, *delante in CRISTALES.get(k, []):
            m = contorno(p)
            cerco = (F.max_pool2d(m[None, None].float(), 25, 1, 12)[0, 0] > 0) & ~m
            for n in delante[0] if delante else []:
                m &= ~segs[n]
            self.z[m] = distancia_en(*lejos, cams, self.cam) if isinstance(lejos, tuple) else float(self.z[cerco].median()) + lejos
            self.cristal |= m
        self.d = -self.z.log()
        self.X = self.cam.mundo(RX, self.z)
        self.margen = Margen(self, cams) if (TRABAJO / "margen" / f"{k:02d}.npy").exists() else None


class Margen:
    """Lo que se ha pintado alrededor de una foto (etapa 4), con la distancia que continúa la de la propia foto."""

    def __init__(self, t: Toma, cams):
        n = int(np.where(cams["tomas"] == t.k)[0][0])
        self.im = torch.tensor(np.asarray(Image.open(TRABAJO / "margen" / f"{t.k:02d}.png")), device=DEV).permute(2, 0, 1).float() / 255
        H, W = self.im.shape[1:]
        self.R = malla(W, H) * torch.tensor([W / (ANCHO / 2), H / ((ALTO - 1) / 2)], device=DEV)
        self.borde = self.R.clamp(-0.996, 0.996)
        self.fuera = self.R.abs().amax(-1) > 0.99
        m = torch.tensor(np.load(TRABAJO / "margen" / f"{t.k:02d}.npy"), device=DEV) / float(cams["med"][n])
        G = muestra(torch.tensor(cams["G"][n], device=DEV).float(), self.R.clamp(-1, 1))[0]
        z = float(cams["a"][n]) * (m.clamp(min=1e-3) + float(cams["b"][n])) * G.exp()
        ajuste = muestra((t.z.log())[None], self.borde)[0] - muestra(z.log()[None], self.borde / self.R.abs().amax((0, 1)))[0]
        self.z = (z.log() + ajuste.clamp(-0.7, 0.7)).exp()


def campos(i: int, j: int):
    """Correspondencias i -> j y si van y vuelven al mismo sitio (error en píxeles)."""
    a, b = min(i, j), max(i, j)
    r = TRABAJO / "pares_ref" / f"{a:02d}_{b:02d}.npz"
    s = np.load(r if r.exists() else TRABAJO / "pares" / f"{a:02d}_{b:02d}.npz")
    ab, ba = (torch.tensor(s[n], device=DEV).float() for n in ("ab", "ba"))
    if i > j:
        ab, ba = ba, ab
    # Fuera de la rejilla no hay dato: se repite el del borde.
    q = muestra(ab, RX).permute(1, 2, 0)
    v = muestra(ba, q).permute(1, 2, 0)
    return q, ((v - RX) * PX).norm(dim=-1)


def cerca(c: torch.Tensor, p: torch.Tensor) -> torch.Tensor:
    """Distancia inversa de un plano en los puntos p de la foto."""
    v = (torch.cat([p, torch.ones(len(p), 1, device=DEV)], 1).double() @ c).float()
    return v.clamp(min=0.1 * float(v.median()))


def piezas_de(i: int, j: int) -> list[dict]:
    """Las piezas señaladas a mano entre dos tomas; las escritas esquina a esquina, con sus correspondencias puestas."""
    return [dict(a=pz[0], b=pz[1], p=[(*u, *v) for u, v in zip(*pz)]) if isinstance(pz, tuple) else pz for pz in PIEZAS.get((min(i, j), max(i, j)), [])]


def zona(t: Toma, que, entera: bool = False) -> torch.Tensor:
    """Una parte de la foto: número de silueta, lista de ellas, contorno en %, {"en": […]} (lo común a
    varias) o {"menos": […], "mas": […]} (toda la foto quitando partes, o nada, y añadiendo otras).
    `entera`: también lo que queda detrás de las partes que se quitan."""
    if isinstance(que, dict) and "en" in que:
        return torch.stack([zona(t, z, entera) for z in que["en"]]).all(0)
    if isinstance(que, dict):
        m = torch.ones(ALTO, ANCHO, dtype=torch.bool, device=DEV) if "menos" in que else torch.zeros(ALTO, ANCHO, dtype=torch.bool, device=DEV)
        for z in [] if entera else que.get("menos", []):
            m &= ~zona(t, z)
        for z in que.get("mas", []):
            m |= zona(t, z)
        return m
    if isinstance(que, int):
        return t.segs[que]
    if que and isinstance(que[0], int):
        return t.segs[que].any(0)
    return contorno(que)


class Mitad:
    """Una de las dos tomas de un paso: cómo viaja cada uno de sus píxeles hacia la otra."""

    def __init__(self, t: Toma, o: Toma):
        self.t, self.o = t, o
        torch.manual_seed(t.k * 100 + o.k)                # el mismo resultado cada vez que se repite
        cv2.setRNGSeed(t.k * 100 + o.k)
        q, err = campos(t.k, o.k)
        q = q.contiguous()
        dentro = q.abs().amax(-1) < 0.985
        k5 = lambda x: F.max_pool2d(x[None, None], 5, 1, 2)[0, 0]
        borde = k5(t.d) + k5(-t.d) > 0.05
        # Mismo color, a grandes rasgos, en las dos fotos.
        ca, cb = gauss(t.im, 5), muestra(gauss(o.im, 5), q)
        color = torch.exp(-((ca - cb).abs().amax(0) / 0.16) ** 2)
        fia = torch.exp(-(err / 2.0) ** 2) * dentro * color * torch.where(borde, 0.1, 1.0)
        fia = fia * (gauss((fia > 0.4).float()[None], 8)[0] > 0.35)   # motas sueltas: casualidades
        self.piezas, self.nums, self.muros, self.sueltos = [], [], [], []
        self.seco = torch.zeros(ALTO, ANCHO, dtype=torch.bool, device=DEV)
        self.H, self.guia = {}, {}
        self.planchas(q, fia)
        self.salen = [(zona(t, d["zona"]), d) for d in SALE.get((t.k, o.k), [])]
        for m, _ in self.salen:
            fia[m] = 0
        # ── La distancia que mejor explica el salto de cada píxel, sin apartarse mucho de la de partida ──
        zl = t.z.log()
        cor = torch.zeros_like(zl)
        for _ in range(3):
            z = (zl + cor).exp()
            p1, z1 = o.cam.ve(t.cam.mundo(RX, z))
            p2, _ = o.cam.ve(t.cam.mundo(RX, z * 1.01))
            r, J = ((q - p1) * PX), ((p2 - p1) * PX) / 0.01
            pr = (1.5 / 0.12) ** 2
            cor = (cor + ((J * r).sum(-1) - pr * cor) / (J.square().sum(-1) + pr)).clamp(-0.5, 0.5)
        fia = fia * (z1 > 0.03)
        base = reparte(cor[None], fia, t.d)
        for _ in range(3):
            base = reparte(cor[None], fia * torch.exp(-((cor - base[0]).abs() / 0.06) ** 2), t.d)
        self.fia = fia * torch.exp(-((cor - base[0]).abs() / 0.05) ** 2)
        self.q = q
        self.zc = (zl + base[0]).exp()
        self.planos, self.lisos = {}, []
        for m in self.muros:
            for p in self.piezas:
                m &= ~p
            if int(m.sum()) > 6000 and (c := self.plano(m, q)) is not None and c[1] < 14:
                self.zc[m] = 1 / cerca(c[0], RX[m])
                self.lisos.append((int(m.sum()), c[1]))
        for m, c in self.sueltos:
            for p in self.piezas:
                m &= ~p
            if int(m.sum()) > 500:
                v = cerca(c.double(), RX[m])
                self.zc[m] = (self.zc[m] * v).median() / v
        for n, m in zip(self.nums, self.piezas):
            if (c := self.plano(m, q)) is not None:
                self.planos[n] = c
                self.zc[m] = 1 / (cerca(c[0], RX[m]))
        self.X = self.X0 = t.cam.mundo(RX, self.zc)

    def planchas(self, q, fia) -> None:
        """Una superficie plana viaja entera: una sola perspectiva por silueta, ajustada a lo que coincide de ella."""
        t, o = self.t, self.o
        P = (RX * PX)
        segura = fia.clone()
        for n in t.planas:
            m = t.segs[n]
            area = int(m.sum())
            bueno = m & (fia > 0.5)
            nb = int(bueno.sum())
            if area < 1500 or nb < max(600, 0.12 * area):
                continue
            i = bueno.flatten().nonzero()[:, 0]
            i = i[torch.randperm(len(i), device=DEV)[:3000]]
            a, b = P.view(-1, 2)[i].cpu().numpy(), (q.view(-1, 2)[i] * PX).cpu().numpy()
            if np.min(a.std(0)) < 6:                      # demasiado estrecho para fijar una perspectiva
                continue
            H, ok = cv2.findHomography(a, b, cv2.USAC_MAGSAC, 3.0, maxIters=2000, confidence=0.999)
            if H is None or ok.mean() < 0.6:
                continue
            v = torch.cat([P[m], torch.ones(area, 1, device=DEV)], 1) @ torch.tensor(H, device=DEV).float().T
            if float(v[:, 2].min()) < 0.2 * float(v[:, 2].median()):
                continue
            q[m] = v[:, :2] / v[:, 2:] / PX
            fia[m] = torch.maximum(fia[m], torch.tensor(0.6 * float(ok.mean()), device=DEV))
        self.paredes(q, fia, segura)
        for n, pz in enumerate(piezas_de(t.k, o.k)):
            yo, otro, c = ("a", "b", (0, 2)) if t.k < o.k else ("b", "a", (2, 0))
            if pz.get("solo"):
                if pz.get(yo) is not None:
                    self.sola_plana(zona(t, pz[yo]).clone(), n, q, fia)
                continue
            if "p" not in pz:
                pz["p"] = self.apoyos(pz, q, segura, yo)
                if pz["p"] is None:
                    del pz["p"]
                    continue
            p = np.array(pz["p"], np.float64) / 50 - 1
            de, a = p[:, c[0]:c[0] + 2], p[:, c[1]:c[1] + 2]
            if len(p) > 3 and not pz.get("afin"):
                H = cv2.findHomography(de, a, 0)[0]
            else:
                H = np.vstack([np.linalg.lstsq(np.c_[de, np.ones(len(p))], a, rcond=None)[0].T, [0, 0, 1]])
            if pz.get(yo) is None:
                continue
            m = zona(t, pz[yo]).clone()
            if pz.get("seco"):                            # con su filo: si se queda en el fondo, dibuja el contorno del objeto
                m = F.max_pool2d(m[None, None].float(), 7, 1, 3)[0, 0] > 0
            for otra in self.piezas:                      # la última señalada va por delante
                otra &= ~m
            v = torch.cat([RX[m], torch.ones(int(m.sum()), 1, device=DEV)], 1) @ torch.tensor(H, device=DEV).float().T
            q[m], fia[m] = v[:, :2] / v[:, 2:], 1.0
            self.seco = (self.seco & ~m) | (m & bool(pz.get("seco")))
            self.piezas.append(m)
            self.nums.append(n)
            self.H[n] = torch.tensor(H, device=DEV).float()

    def sola_plana(self, m, n, q, fia) -> None:
        """Una pieza que la otra foto no enseña: una lámina a la distancia que tiene en esta."""
        for otra in self.piezas:
            otra &= ~m
        i = m.flatten().nonzero()[:, 0]
        i = i[torch.randperm(len(i), device=DEV)[:4000]]
        p, v = torch.cat([RX.view(-1, 2)[i], torch.ones(len(i), 1, device=DEV)], 1), 1 / self.t.z.view(-1)[i]
        w = torch.ones_like(v)
        for _ in range(8):
            pw = p * w[:, None]
            c = torch.linalg.solve(pw.T @ p + 1e-5 * len(v) * torch.eye(3, device=DEV), pw.T @ v)
            w = 1 / (1 + ((v - p @ c) / v.median() / 0.04) ** 2)
        q[m] = self.o.cam.ve(self.t.cam.mundo(RX[m], 1 / cerca(c.double(), RX[m])))[0]
        fia[m] = 1.0
        self.piezas.append(m)
        self.nums.append(n)

    def apoyos(self, pz, q, segura, yo):
        """Para una pieza sin puntos señalados: cuatro correspondencias de la perspectiva que siguen sus coincidencias."""
        if pz.get(yo) is None:
            return None
        i = (zona(self.t, pz[yo]) & (segura > 0.4)).flatten().nonzero()[:, 0]
        if len(i) < 500:
            return None
        i = i[torch.randperm(len(i), device=DEV)[:4000]]
        a, b = (v.view(-1, 2)[i].cpu().numpy() * 50 + 50 for v in (RX, q))
        H, ok = cv2.findHomography(a, b, cv2.USAC_MAGSAC, 0.25, maxIters=5000, confidence=0.999)
        if H is None or ok.mean() < 0.4:
            return None
        x0, y0, x1, y1 = *a.min(0), *a.max(0)
        c = np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
        d = cv2.perspectiveTransform(c[None], H)[0]
        return [(*u, *v) for u, v in (zip(c, d) if yo == "a" else zip(d, c))]

    def paredes(self, q, fia, segura) -> None:
        """Las tablas de una misma pared son una sola superficie: comparten perspectiva y plano. Así las que solo enseña
        una de las dos fotos (junto a una jamba, detrás de una puerta) siguen a las demás en vez de curvarse."""
        t = self.t
        if t.segs is None or not t.planas:
            return
        lab = torch.full((ALTO, ANCHO), -1, dtype=torch.long, device=DEV)
        for n, m in enumerate(t.segs):                    # lo pequeño queda por delante
            if int(m.sum()) <= 0.6 * m.numel():
                lab[m] = n
        n_seg = len(t.segs)
        P, inv = (RX * PX).view(-1, 2), (1 / t.z).view(-1)
        L, Q, C = lab.view(-1), (q * PX).view(-1, 2), segura.view(-1) > 0.5
        area = torch.bincount(L[L >= 0], minlength=n_seg)
        planas = [n for n in t.planas if int(area[n]) >= 350]
        # Unos cientos de puntos de cada silueta bastan para decidir.
        pts, cas = {}, {}
        for n in planas:
            i = (L == n).nonzero()[:, 0]
            pts[n] = i[torch.randperm(len(i), device=DEV)[:400]]
            j = i[C[i]]
            cas[n] = j[torch.randperm(len(j), device=DEV)[:700]]
        vecino = torch.zeros(n_seg, n_seg, dtype=torch.bool, device=DEV)
        for dy, dx in ((0, 14), (14, 0), (0, 30), (30, 0)):
            a, b = lab[:ALTO - dy, :ANCHO - dx].flatten(), lab[dy:, dx:].flatten()
            k = (a >= 0) & (b >= 0)
            vecino[a[k], b[k]] = vecino[b[k], a[k]] = True
        uno = lambda i: torch.cat([RX.view(-1, 2)[i], torch.ones(len(i), 1, device=DEV)], 1)

        def persp(i):
            H, ok = cv2.findHomography(P[i].cpu().numpy(), Q[i].cpu().numpy(), cv2.USAC_MAGSAC, 3.0, maxIters=2000, confidence=0.999)
            return (None, 0.0) if H is None else (torch.tensor(H, device=DEV).float(), float(ok.mean()))

        def cae(H, i):
            v = torch.cat([P[i], torch.ones(len(i), 1, device=DEV)], 1) @ H.T
            return v[:, :2] / v[:, 2:]

        def plana(g):
            i = torch.cat([pts[n] for n in g])
            p, v = uno(i), inv[i]
            w = torch.ones_like(v)
            for _ in range(5):
                pw = p * w[:, None]
                c = torch.linalg.solve(pw.T @ p + 1e-6 * len(v) * torch.eye(3, device=DEV), pw.T @ v)
                w = 1 / (1 + ((v - p @ c) / v.median() / 0.03) ** 2)
            return c

        libres = set(planas)
        for semilla in sorted(planas, key=lambda n: -len(cas[n]) * float(area[n])):
            if semilla not in libres or len(cas[semilla]) < 250:
                continue
            g = [semilla]
            H, ok = persp(cas[semilla])
            if H is None or ok < 0.6:
                continue
            for _ in range(6):
                c = plana(g)
                nuevas = []
                for n in libres - set(g):
                    if not vecino[n, g].any():
                        continue
                    dz = float(((uno(pts[n]) @ c - inv[pts[n]]) / inv[pts[n]]).abs().median())
                    if len(cas[n]) >= 60:
                        e = (cae(H, cas[n]) - Q[cas[n]]).norm(dim=-1)
                        entra = float((e < 4).float().mean()) > 0.7 and dz < 0.12
                    else:
                        entra = dz < 0.06
                    if entra:
                        nuevas.append(n)
                if not nuevas:
                    break
                g += nuevas
                H2, ok = persp(torch.cat([cas[n] for n in g]))
                if H2 is None or ok < 0.55:
                    g = g[:-len(nuevas)]
                    break
                H = H2
            m = torch.isin(lab, torch.tensor(g, device=DEV))
            if len(g) < 2 or int(m.sum()) < 9000:
                continue
            # También las juntas entre tablas, que no son de ninguna silueta.
            junta = torch.tensor(cv2.morphologyEx(m.byte().cpu().numpy(), cv2.MORPH_CLOSE, np.ones((13, 13), np.uint8)), device=DEV).bool()
            m = m | (junta & (lab < 0))
            m = m | self.pegado(m, plana(g), segura)
            i = m.view(-1).nonzero()[:, 0]
            v = torch.cat([P[i], torch.ones(len(i), 1, device=DEV)], 1) @ H.T
            if float(v[:, 2].min()) < 0.2 * float(v[:, 2].median()):
                continue
            libres -= set(g)
            q.view(-1, 2)[i] = v[:, :2] / v[:, 2:] / PX
            fia.view(-1)[i] = torch.maximum(fia.view(-1)[i], torch.tensor(0.75 * ok, device=DEV))
            self.muros.append(m)

        # Lo que no coincide con nada (sale de cuadro, o está tapado en la otra foto) se agrupa solo por su plano.
        hecho = torch.zeros(ALTO, ANCHO, dtype=torch.bool, device=DEV)
        for m in self.muros:
            hecho |= m
        for semilla in sorted(planas, key=lambda n: -float(area[n])):
            if semilla not in libres:
                continue
            g, c = [semilla], plana([semilla])
            for _ in range(6):
                nuevas = [n for n in libres - set(g) if vecino[n, g].any() and len(cas[n]) < 60
                          and float(((uno(pts[n]) @ c - inv[pts[n]]) / inv[pts[n]]).abs().median()) < 0.04]
                if not nuevas or len(cas[semilla]) >= 250:
                    break
                g += nuevas
                c = plana(g)
            libres -= set(g)
            m = torch.isin(lab, torch.tensor(g, device=DEV)) & ~hecho
            if int(m.sum()) < 1500 or float(fia[m].mean()) > 0.45:
                continue
            junta = torch.tensor(cv2.morphologyEx(m.byte().cpu().numpy(), cv2.MORPH_CLOSE, np.ones((13, 13), np.uint8)), device=DEV).bool()
            m = (m | (junta & (lab < 0)) | self.pegado(m, c, segura)) & ~hecho
            hecho |= m
            self.sueltos.append((m, c))

    def pegado(self, m, c, segura) -> torch.Tensor:
        """Lo que está pegado a una superficie (marco, moldura, canto) y no tiene coincidencias propias."""
        cerco = F.max_pool2d(m[None, None].float(), 53, 1, 26)[0, 0] > 0
        plano = (torch.cat([RX, torch.ones(ALTO, ANCHO, 1, device=DEV)], -1) @ c) * self.t.z
        return cerco & ((plano - 1).abs() < 0.045) & (segura < 0.5) & ~self.t.cristal

    def plano(self, m: torch.Tensor, q: torch.Tensor):
        """La distancia de una pieza señalada a mano: el plano que, visto desde las dos cámaras, cae donde se ha señalado.
        Sin esto, al pasar junto a la cámara se ondula con el ruido de la profundidad. Devuelve (plano, error en píxeles)."""
        t, o = self.t, self.o
        i = (m & q.isfinite().all(-1)).flatten().nonzero()[:, 0]
        if len(i) < 200:
            return None
        i = i[torch.randperm(len(i), device=DEV)[:2500]]
        p, d, v = RX.view(-1, 2)[i], q.view(-1, 2)[i], 1 / t.z.view(-1)[i]
        P = torch.cat([p, torch.ones(len(p), 1, device=DEV)], 1).double()
        med = float(v.median())
        peso = torch.where(d.abs().amax(-1) < 1.1, 1.0, 0.3).double()          # lo que acaba fuera de cuadro cuenta menos
        cae = lambda c, p=p, P=P: o.cam.ve(t.cam.mundo(p, 1 / (P @ c).float().clamp(min=0.02 * med)))
        resto = lambda c: ((d - cae(c)[0]) * PX).double()
        coste = lambda c, c0: float(((resto(c).square().sum(-1) + 144).sqrt() * peso).sum() / peso.sum() + 40 * ((P @ (c - c0)) / med).square().mean())
        eps = 1e-3
        dx, dy = (torch.cat([p + torch.tensor(h, device=DEV), P[:, 2:].float()], 1).double() for h in ([eps, 0.0], [0.0, eps]))

        def vale(c) -> bool:
            """Ni se pliega ni pasa por detrás de la cámara."""
            inv = P @ c
            a, z = cae(c)
            jx, jy = (cae(c, k[:, :2].float(), k)[0] - a for k in (dx, dy))
            return bool(((inv > 0.12 * med) & (z > 0.02) & (jx[:, 0] * jy[:, 1] - jx[:, 1] * jy[:, 0] > 0)).double().mean() > 0.995)

        def afina(c0):
            c, mu, antes = c0.clone(), 1e-2, coste(c0, c0)
            for _ in range(40):
                r0 = resto(c)
                J = torch.stack([(resto(c) - resto(c + h)) / (1e-3 * med) for h in torch.eye(3, device=DEV).double() * 1e-3 * med], -1)
                w = peso / (r0.square().sum(-1) + 144).sqrt()
                A = torch.einsum("nki,nkj,n->ij", J, J, w) + 80 / med ** 2 * P.T @ P
                b = torch.einsum("nki,nk,n->i", J, r0, w) - 80 / med ** 2 * P.T @ (P @ (c - c0))
                D = torch.diag(A)
                n = c + torch.linalg.solve(A + mu * torch.diag(D) + 1e-6 * D.max() * torch.eye(3, device=DEV).double(), b)
                if (k := coste(n, c0)) < antes:
                    fin = antes - k < 1e-3
                    c, antes, mu = n, k, mu * 0.4
                    if fin:
                        break
                else:
                    mu *= 4
                    if mu > 1e6:
                        break
            return c

        plano = lambda x: torch.tensor([0, 0, x], device=DEV).double()
        frente = [plano(x) for x in med * np.geomspace(0.2, 6, 30)]
        frente = min([c for c in frente if vale(c)] or [plano(med)], key=lambda c: coste(c, c))
        opciones = [frente] + [c for c in (afina(torch.linalg.lstsq(P, v[:, None].double()).solution[:, 0]), afina(frente)) if vale(c)]
        c = min(opciones, key=lambda c: coste(c, c))
        return c, round(coste(c, c) - 12, 1)

    def hermana(self, otra: "Mitad") -> None:
        """Una pieza que está en las dos fotos es la misma pared: un solo plano, el de la mitad en la que mejor encaja.
        Con uno por foto se vería doble a mitad de camino."""
        for n, m in zip(self.nums, self.piezas):
            suya, mia = otra.planos.get(n), self.planos.get(n)
            if suya is None or (mia is not None and (mia[1], self.t.k) < (suya[1], otra.t.k)):
                if mia is not None:
                    self.guia[n] = (mia[0], False)
                continue
            a = self.q[m]
            X = otra.t.cam.mundo(a, 1 / cerca(suya[0], a))
            z = self.t.cam.ve(X)[1]
            if float((z > 0.02).float().mean()) > 0.98:
                self.X0[m], self.zc[m] = X, z.clamp(min=0.02)
                self.guia[n] = (suya[0], True)

    def casa(self, otra: "Mitad") -> None:
        """Lo que se ve en las dos fotos es una sola cosa: comparte punto en el espacio, y así por el camino va junto."""
        XB = muestra(otra.X0.permute(2, 0, 1), self.q).permute(1, 2, 0)
        _, za = self.o.cam.ve(self.X0)
        _, zb = self.o.cam.ve(XB)
        junto = torch.exp(-((za.clamp(min=1e-3) / zb.clamp(min=1e-3)).log() / 0.12) ** 2) * (za > 0.03)
        v = gauss((self.fia * junto)[None], 6)[0]
        v = (v / 0.6).clamp(0, 1)
        self.X = self.X0 + 0.5 * v[..., None] * (XB - self.X0)
        self.X = torch.where((v > 0.02)[..., None], self.X, self.X0)
        for m in self.piezas:
            self.X[m] = self.X0[m]
        self.remata()

    def remata(self) -> None:
        """Con el punto del espacio ya fijado, lo que falta para caer justo en su sitio en cada una de las dos fotos."""
        t, o = self.t, self.o
        self.e0 = RX - t.cam.ve(self.X)[0]
        p1, z1 = o.cam.ve(self.X)
        e = ((self.q - p1) * PX).permute(2, 0, 1)
        d = -self.zc.log()
        base = reparte(e, self.fia, d)
        for _ in range(3):
            base = reparte(e, self.fia * torch.exp(-((e - base).norm(dim=0) / 6.0) ** 2), d)
        c = self.fia * torch.exp(-((e - base).norm(dim=0) / 5.0) ** 2)
        num, den = gauss(e * c, 4), gauss(c[None], 4)
        a = (den / 0.5).clamp(0, 1)
        self.e = (a * num / den.clamp(min=1e-4) + (1 - a) * base).permute(1, 2, 0) / PX
        self.fia = c
        for m, _ in self.sueltos:                         # una sola corrección, recta, para toda la superficie
            i = m.flatten().nonzero()[:, 0]
            if len(i) < 500:
                continue
            P = torch.cat([RX.view(-1, 2)[i], torch.ones(len(i), 1, device=DEV)], 1)
            j = torch.randperm(len(i), device=DEV)[:20000]
            v = self.e.view(-1, 2)[i]
            A = P[j].T @ P[j] + 0.02 * len(j) * torch.diag(torch.tensor([1.0, 1.0, 0.0], device=DEV))
            self.e.view(-1, 2)[i] = P @ torch.linalg.solve(A, P[j].T @ v[j])
        for m in self.piezas:
            self.e[m], self.fia[m] = e.permute(1, 2, 0)[m] / PX, 1.0
        self.q1, self.z1 = p1 + self.e, z1

    def encuentra(self, otra: "Mitad") -> None:
        """Qué parte de esta foto no aparece en la otra: por quedar fuera de su encuadre, tapada, o porque ya ha pasado de largo."""
        self.visto = gauss(self.fia[None], 4)[0].clamp(0, 1)
        self.deriva, self.vidrios = None, []
        self.expulsadas = []
        self.clasifica(otra)
        va, frente = self.marcha()
        for m, d in self.salen:
            z = self.t.z[m]
            if d.get("llana"):
                z = torch.full_like(z, float(z.median()))
            self.expulsadas.append((int(m.sum()), "a mano", self.empuja(m, va, frente, 40, z, d.get("fin", 0.7))))
            for v in d.get("vidrios", []):
                n = m.nonzero()[0]
                self.vidrios.append((contorno(v), torch.tensor(v, device=DEV).float() / 50 - 1, float(z.median()), self.deriva[n[0], n[1]].clone()))
            self.sola = gauss(torch.maximum(self.fuera, self.tapada)[None], 1.5)[0]

    def descubre(self) -> None:
        """El fondo que tapan los objetos sueltos (silla, banco, inodoro): cuando ellos se mueven, asoma por detrás.
        Se pinta una vez en la foto, sin ellos, y se mueve con la superficie a la que pertenece."""
        self.tras = None
        t, o = self.t, self.o
        yo = "a" if t.k < o.k else "b"
        lista = piezas_de(t.k, o.k)
        M = torch.zeros(ALTO, ANCHO, dtype=torch.bool, device=DEV)
        for n, m in zip(self.nums, self.piezas):
            if lista[n].get("seco") and not lista[n].get("queda"):
                M |= m
        if int(M.sum()) < 300:
            return
        M = F.max_pool2d(M[None, None].float(), 9, 1, 4)[0, 0] > 0
        im = remienda(tapa(t.im, M, self.zc), M)
        z = 1 / tapa((1 / self.zc)[None], M, self.zc)[0]
        X = t.cam.mundo(RX, z)
        e0, e = torch.zeros_like(RX), tapa(self.e.permute(2, 0, 1), M, self.zc).permute(1, 2, 0)
        for n, pz in enumerate(lista):
            if n not in self.guia or n not in self.H or (pz.get("seco") and not pz.get("queda")):
                continue
            que = pz.get("tras_" + yo, pz.get(yo))
            if que is None or not (m := zona(t, que, entera=True) & M).any():
                continue
            p = RX[m]
            v = torch.cat([p, torch.ones(len(p), 1, device=DEV)], 1) @ self.H[n].T
            q, (c, ajena) = v[:, :2] / v[:, 2:], self.guia[n]
            Y = o.cam.mundo(q, 1 / cerca(c, q)) if ajena else t.cam.mundo(p, 1 / cerca(c, p))
            pp, zz = t.cam.ve(Y)
            if float((zz > 0.02).float().mean()) < 0.98:
                continue
            X[m], z[m], e0[m], e[m] = Y, zz.clamp(min=0.02), p - pp, q - o.cam.ve(Y)[0]
        self.tras = (M, im, X, e0, e)

    def situa_tras(self, cam: Camara, w: float):
        _, _, X, e0, e = self.tras
        p, z = cam.ve(X)
        return p + (1 - w) * e0 + w * e, z

    def marcha(self):
        va = self.o.cam.v[:3] - self.t.cam.v[:3]
        frente = self.t.cam.R()[:, 2] * torch.tensor([1.0, 0, 1.0], device=DEV)
        return va, frente / frente.norm()

    def clasifica(self, otra: "Mitad") -> None:
        fuera = ((self.q1.abs().amax(-1) - 0.985) / 0.015).clamp(0, 1)
        self.fuera = torch.where(self.z1 < 0.03, 1.0, fuera)
        zo = muestra(otra.zc[None], self.q1.clamp(-1, 1), "nearest")[0]
        rel = (self.z1.clamp(min=1e-3) / zo).log()
        dentro = self.fuera < 0.5
        self.tapada = limpia(suave(0.16, 0.30, rel) * dentro * (1 - self.visto), 500)
        self.estorba = suave(0.16, 0.30, -rel) * dentro * (1 - self.visto)
        self.sola = gauss(torch.maximum(self.fuera, self.tapada)[None], 1.5)[0]

    def empuja(self, M, va, frente, tope: float, z=None, fin: float = 1.0) -> float | None:
        """Mueve la parte M como si la cámara la pasara de largo, de frente. Devuelve cuánto hizo falta, en veces lo que avanza la cámara."""
        if z is None:
            z = self.t.z[M]
        X = self.t.cam.mundo(RX[M], z)
        paso, zmax = max(float(va.norm()), 0.02), float(z.max())
        cam = Camara(self.t.cam.v + (self.o.cam.v - self.t.cam.v) * fin)
        for tau in np.geomspace(paso, max(min(zmax * 1.1 / fin, tope * paso), 0.03), 60):
            p, zp = cam.ve(X + fin * (va - frente * float(tau)))
            if float(((p.abs().amax(-1) < 0.99) & (zp > 0.03)).float().mean()) < 0.015:
                break
        else:
            return None
        if self.deriva is None:
            self.deriva = torch.zeros(ALTO, ANCHO, 3, device=DEV)
        self.deriva[M] = va - frente * float(tau)
        self.X[M], self.zc[M], self.e[M], self.e0[M] = X, z, 0, 0
        self.q1[M], self.z1[M] = self.o.cam.ve(X + va - frente * float(tau))
        self.fuera[M], self.tapada[M], self.estorba[M] = 1.0, 0.0, 0.0
        return round(float(tau) / paso, 1)

    def situa(self, cam: Camara, w: float):
        """Lugar y distancia de cada píxel cuando se ha hecho la parte `w` del camino hacia la otra."""
        p, z = cam.ve(self.X if self.deriva is None else self.X + w * self.deriva)
        return p + (1 - w) * self.e0 + w * self.e, z

    def situa_margen(self, cam: Camara, w: float):
        """Lo pintado alrededor de la foto se mueve con el borde del que sale."""
        M = self.t.margen
        en = lambda v: muestra(v.permute(2, 0, 1), M.borde).permute(1, 2, 0)
        zb, zc = muestra(self.t.z[None], M.borde)[0], muestra(self.zc[None], M.borde)[0]
        X = self.t.cam.mundo(M.R, M.z * zc / zb)
        if self.deriva is not None:
            X = X + w * en(self.deriva)
        p, z = cam.ve(X)
        return p + (1 - w) * en(self.e0) + w * en(self.e), z

    def ventanas(self, cam: Camara, w: float, ancho: int, alto: int) -> torch.Tensor | None:
        """Por dónde se ve a través de los vidrios que se van con su marco."""
        if not self.vidrios:
            return None
        m = np.zeros((alto, ancho), np.uint8)
        for _, q, z, der in self.vidrios:
            p, zz = cam.ve(self.t.cam.mundo(q, torch.full((len(q),), z, device=DEV)) + w * der)
            if float(zz.min()) > 0.01:
                pt = ((p.cpu().numpy() + 1) / 2 * [ancho, alto] - 0.5).clip(-9e3, 9e3)
                cv2.fillPoly(m, [np.round(pt * 16).astype(np.int32)], 1, shift=4)
        return torch.tensor(m, device=DEV).bool()


def sin_motas(h: torch.Tensor, ancho: int) -> torch.Tensor:
    """Lo que queda suelto en medio de un hueco (el borde deshilachado de algo que se ha apartado) no se dibuja."""
    r = max(2, round(6 * ancho / ANCHO))
    dens = F.avg_pool2d(h.float()[None, None], 2 * r + 1, 1, r, count_include_pad=False)[0, 0]
    return h & (dens > 0.42)


def iguala(ca: torch.Tensor, cb: torch.Tensor, los_dos: torch.Tensor, firme: torch.Tensor) -> torch.Tensor:
    """Cuánta más luz tiene B que A en cada zona, muy a grandes rasgos y también donde solo se ve una de las dos."""
    H, W = los_dos.shape
    p = (los_dos & firme).float()[None]
    e = max(1, round(W / 120))
    n = F.avg_pool2d(p[None], e, ceil_mode=True)[0]
    x, y = (F.avg_pool2d((c.square() * p)[None], e, ceil_mode=True)[0] for c in (ca, cb))
    x, y, n = gauss(x, 5), gauss(y, 5), gauss(n, 5)
    k = ((y / n.clamp(min=1e-4) + 2e-3) / (x / n.clamp(min=1e-4) + 2e-3)).sqrt().clamp(0.55, 1.8)
    k = tapa(k.log(), n[0] < 0.08, torch.ones_like(n[0])).exp()
    return F.interpolate(gauss(k, 3)[None], size=(H, W), mode="bilinear", align_corners=False)[0]


def limpia(m: torch.Tensor, minimo: int) -> torch.Tensor:
    """Quita las manchas pequeñas de una máscara."""
    b = cv2.morphologyEx((m > 0.5).byte().cpu().numpy(), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, lab, est, _ = cv2.connectedComponentsWithStats(b, connectivity=8)
    ok = est[:, 4] >= minimo
    ok[0] = False
    return m * gauss(torch.tensor(ok[lab], device=DEV).float()[None], 1.5)[0].mul(2).clamp(0, 1)


def gauss(x: torch.Tensor, s: float) -> torch.Tensor:
    r = max(1, int(np.ceil(2.6 * s)))
    k = torch.exp(-torch.arange(-r, r + 1, device=DEV).float() ** 2 / (2 * s * s))
    k = k / k.sum()
    C = x.shape[0]
    x = F.conv2d(F.pad(x[None], (r, r, 0, 0), mode="replicate"), k.view(1, 1, 1, -1).expand(C, 1, 1, -1), groups=C)
    return F.conv2d(F.pad(x, (0, 0, r, r), mode="replicate"), k.view(1, 1, -1, 1).expand(C, 1, -1, 1), groups=C)[0]


def minmod(v: torch.Tensor, eje: int) -> torch.Tensor:
    """Pendiente de un campo sin cruzar los saltos: la menor de las dos diferencias."""
    a = v.diff(dim=eje, prepend=v.narrow(eje, 0, 1))
    b = v.diff(dim=eje, append=v.narrow(eje, -1, 1))
    m = torch.where(a.abs().sum(-1, keepdim=True) < b.abs().sum(-1, keepdim=True), a, b)
    # En los extremos una de las dos no existe.
    if eje == 1:
        m[:, 0], m[:, -1] = b[:, 0], a[:, -1]
    else:
        m[0], m[-1] = b[0], a[-1]
    return m


def voltea(pos: torch.Tensor, z: torch.Tensor, w: int, h: int, dens: int = 3, vale: torch.Tensor | None = None):
    """De «a dónde va cada píxel» a «de qué píxel sale cada punto de la imagen nueva». Gana lo más cercano."""
    H0, W0 = z.shape
    P = (pos + 1) / 2 * torch.tensor([w, h], device=DEV)
    Jx, Jy = minmod(P, 1), minmod(P, 0)
    ok = (z > 0.012) & (Jx.norm(dim=-1) < 14) & (Jy.norm(dim=-1) < 14)
    if vale is not None:
        ok &= vale
    ds = (torch.arange(dens, device=DEV).float() + 0.5) / dens - 0.5
    src = torch.stack(torch.meshgrid(torch.arange(W0, device=DEV) + 0.5, torch.arange(H0, device=DEV) + 0.5, indexing="xy"), -1)
    P, Jx, Jy, zz, src = P[ok], Jx[ok], Jy[ok], z[ok], src[ok]
    zb = torch.full((w * h,), 1e9, device=DEV)
    lote = []
    for dy in ds:
        for dx in ds:
            q = P + Jx * dx + Jy * dy
            i = q.floor().long()
            v = (i[:, 0] >= 0) & (i[:, 0] < w) & (i[:, 1] >= 0) & (i[:, 1] < h)
            n = (i[:, 1] * w + i[:, 0])[v]
            zb.scatter_reduce_(0, n, zz[v], "amin")
            lote.append((n, v, q, dx, dy))
    ac = torch.zeros(7, w * h, device=DEV)
    for n, v, q, dx, dy in lote:
        zv = zz[v]
        gana = zv < zb[n] * 1.03
        m = n[gana]
        s, qq = src[v][gana], q[v][gana]
        cen = torch.stack([(m % w).float(), torch.div(m, w, rounding_mode="floor").float()], -1) + 0.5 - qq
        esc = torch.stack([Jx[v][gana][:, 0], Jy[v][gana][:, 1]], -1).abs().clamp(min=0.15)
        s = s + torch.stack([dx.expand(len(m)), dy.expand(len(m))], -1) + cen / esc
        k = torch.exp(-cen.square().sum(-1) * 2)
        for c, val in enumerate((s[:, 0] * k, s[:, 1] * k, zv[gana] * k, k)):
            ac[c].index_add_(0, m, val)
    den = ac[3]
    hay = (den > 0).view(h, w)
    org = (ac[:2] / den.clamp(min=1e-6)).view(2, h, w)
    zt = (ac[2] / den.clamp(min=1e-6)).view(h, w)
    # Grietas de un píxel: se cierran con lo que las rodea.
    for _ in range(2):
        v = hay.float()[None, None]
        n = F.avg_pool2d(v, 3, 1, 1) * 9
        rell = (~hay) & (n[0, 0] >= 5)
        s = F.avg_pool2d(torch.cat([org, zt[None]])[None] * v, 3, 1, 1)[0] * 9 / n[0].clamp(min=1)
        org = torch.where(rell, s[:2], org)
        zt = torch.where(rell, s[2], zt)
        hay = hay | rell
    g = org.permute(1, 2, 0) / torch.tensor([W0, H0], device=DEV) * 2 - 1
    return g, zt, hay


def suave(a: float, b: float, v):
    t = ((v - a) / (b - a))
    t = t.clamp(0, 1) if torch.is_tensor(t) else min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


class Paso:
    """El movimiento de A a B.

    `mezcla`: entre qué momentos deja de verse la foto A y pasa a verse la B.
    `lleva`: velocidad de la cámara al salir de A y al llegar a B (por paso), para que el camino entero no tenga esquinas.
    """

    def __init__(self, A: Toma, B: Toma, mezcla=None, lleva=None):
        self.mezcla = mezcla or MEZCLA.get((A.k, B.k), (0.12, 0.72))
        self.lleva = lleva
        self.A, self.B = Mitad(A, B), Mitad(B, A)
        self.A.hermana(self.B)
        self.B.hermana(self.A)
        self.A.casa(self.B)
        self.B.casa(self.A)
        self.A.encuentra(self.B)
        self.B.encuentra(self.A)
        self.A.descubre()
        self.B.descubre()

    def camara(self, w: float) -> Camara:
        a, b = self.A.t.cam.v, self.B.t.cam.v
        if self.lleva is None:
            return Camara(a + (b - a) * w)
        va, vb = self.lleva
        w2, w3 = w * w, w * w * w
        return Camara((2 * w3 - 3 * w2 + 1) * a + (w3 - 2 * w2 + w) * va + (3 * w2 - 2 * w3) * b + (w3 - w2) * vb)

    def pinta(self, w: float, ancho: int = ANCHO, alto: int = ALTO, cam: Camara | None = None, partes: bool = False, vecinos=()):
        """Imagen en el momento `w`. Con `vecinos` (otros momentos) devuelve también a dónde se mueve cada punto en ellos y la distancia inversa."""
        cam = cam or self.camara(w)
        s = suave(0, 1, w)
        A, B = self.A, self.B
        ga, za, ha = voltea(*A.situa(cam, s), ancho, alto)
        gb, zb, hb = voltea(*B.situa(cam, 1 - s), ancho, alto)
        if (v := A.ventanas(cam, s, ancho, alto)) is not None:
            tras = muestra(torch.stack([x[0] for x in A.vidrios]).any(0)[None].float(), ga)[0] > 0.5
            ha = ha & ~(tras & ~v)
        ha, hb = sin_motas(ha, ancho), sin_motas(hb, ancho)
        ca, cb = muestra(A.t.fina, ga, "bicubic").float().clamp(0, 1) * A.t.luz, muestra(B.t.fina, gb, "bicubic").float().clamp(0, 1) * B.t.luz
        a, b = self.mezcla
        c1, c2 = (a + b) / 2 - 0.16 * (b - a), (a + b) / 2 + 0.16 * (b - a)
        # Mientras manda una foto no asoman los objetos de la otra (se vería la silla dos veces), sino el fondo que tapan.
        self.fondos = []
        for m, cede, w2, g2, h2, h1 in ((A, B, s, gb, hb, ha), (B, A, 1 - s, ga, ha, hb)):
            if m.tras is None:
                continue
            g, _, h = voltea(*m.situa_tras(cam, w2), ancho, alto, vale=m.tras[0])
            self.fondos.append((m, g, h))
            if (w < (c1 + c2) / 2) == (m is A):
                h2 &= ~(h & ~h1 & (muestra(cede.seco[None].float(), g2)[0] > 0.5))
        sa, sb = muestra(A.sola[None], ga)[0], muestra(B.sola[None], gb)[0]
        # Cada foto se desvanece un poco antes de su propio borde, para que no se note dónde acaba.
        orilla = lambda g, h: ((1 - g.abs()).amin(-1) / 0.10).clamp(0, 1).square() * h
        oa, ob = orilla(ga, ha), orilla(gb, hb)
        rel = (zb.clamp(min=1e-3) / za.clamp(min=1e-3)).log()
        fa, fb = suave(0.03, 0.09, rel), suave(0.03, 0.09, -rel)
        va, vb = (gauss(x[None], 1.6 * ancho / ANCHO)[0] for x in (fa * sa, fb * sb))

        # Donde acaba una foto y sigue la otra no hay escalón: una franja, que se cierra al llegar a la toma, pasa de una a otra.
        def franja(g, h, w):
            return suave(0, 1, (1 - g.abs()).amin(-1) / (0.16 * suave(0, 0.35, w) + 1e-4)) * h
        ba, bb = franja(ga, ha, w), franja(gb, hb, 1 - w)
        # Los objetos sueltos no se reparten entre dos fotos: o es la silla de una, o la de la otra.
        ba = torch.maximum(ba, muestra(A.seco[None].float(), ga)[0] * ha)
        bb = torch.maximum(bb, muestra(B.seco[None].float(), gb)[0] * hb)

        def reparto(t):
            pa, pb = (1 - t) * oa.clamp(min=1e-3), t * ob.clamp(min=1e-3)
            m = pb / (pa + pb).clamp(min=1e-6)
            m = torch.where(ha, m * bb, m)
            m = torch.where(hb, 1 - (1 - m) * ba, m)
            m = m * (1 - va)
            m = m + (1 - m) * vb
            return torch.where(ha & ~hb, 0.0, torch.where(hb & ~ha, 1.0, m))

        # La luz pasa despacio de una foto a la otra; el dibujo (vetas, juntas, bordes), deprisa: así no se ve doble.
        m, mf = reparto(suave(a, b, w)), reparto(suave(c1, c2, w))
        if A.seco.any() or B.seco.any():
            sec = torch.maximum(muestra(A.seco[None].float(), ga)[0] * ha, muestra(B.seco[None].float(), gb)[0] * hb)
            m = m + (mf - m) * gauss(F.max_pool2d(sec[None, None], 9, 1, 4)[0], 3 * ancho / ANCHO)[0].clamp(0, 1)
        k = iguala(ca, cb, ha & hb, gauss((ha & hb).float()[None], 3)[0] > 0.9)
        t = suave(a, b, w)
        ca, cb = (ca * k ** t).clamp(0, 1), (cb * k ** (t - 1)).clamp(0, 1)
        r = 7 * ancho / ANCHO
        llena = lambda c, h, o, ho: torch.where(h, c, torch.where(ho, o, 0.5))
        ca, cb = llena(ca, ha, cb, hb), llena(cb, hb, ca, ha)
        la, lb = gauss(ca, r), gauss(cb, r)
        c = ((la.square() * (1 - m) + lb.square() * m).sqrt() + (ca - la) * (1 - mf) + (cb - lb) * mf).clamp(0, 1)
        nada = ~(ha | hb)
        self.huecos = float(nada.float().mean())
        if nada.any():
            c, nada = self.rellena(c, nada, cam, s, ancho, alto)
            if nada.any():
                c = remienda(tapa(c, nada, torch.where(ha, za, torch.where(hb, zb, za.new_full((), 1.0)))), nada)
        if partes:
            v = lambda x, h: torch.where(h, x, torch.tensor([1.0, 0, 1.0], device=DEV)[:, None, None])
            return c, v(ca, ha), v(cb, hb), mf
        if not vecinos:
            return c
        # ── A dónde va cada punto de esta imagen en los momentos vecinos ──
        manda = (mf > 0.5) | ~ha
        hay = torch.where(manda, hb, ha)
        aqui = malla(ancho, alto)
        inv = torch.where(manda, 1 / zb.clamp(min=0.02), 1 / za.clamp(min=0.02))
        flujos = []
        for w2 in vecinos:
            cam2, s2 = self.camara(w2), suave(0, 1, w2)
            pa = muestra(A.situa(cam2, s2)[0].permute(2, 0, 1), ga, "nearest").permute(1, 2, 0)
            pb = muestra(B.situa(cam2, 1 - s2)[0].permute(2, 0, 1), gb, "nearest").permute(1, 2, 0)
            flujos.append(torch.where(manda[..., None], pb, pa) - aqui)
        return c, inv, flujos, hay

    def rellena(self, c, nada, cam, s, ancho, alto):
        """Donde no llega ninguna de las dos fotos, lo pintado a su alrededor; con preferencia por la más próxima en el camino."""
        for m, g, h in sorted(self.fondos, key=lambda x: (x[0] is self.A) != (s < 0.5)):
            pon = nada & h
            c, nada = torch.where(pon, muestra(m.tras[1], g, "bicubic").clamp(0, 1) * m.t.luz, c), nada & ~h
        num, den = torch.zeros_like(c), torch.zeros(alto, ancho, device=DEV)
        for m, w, peso in ((self.A, s, 1 - s), (self.B, 1 - s, s)):
            if m.t.margen is None:
                continue
            g, _, h = voltea(*m.situa_margen(cam, w), ancho, alto, dens=5, vale=m.t.margen.fuera)
            p = h * (0.02 + peso)
            num += (muestra(m.t.margen.im, g, "bicubic").clamp(0, 1) * m.t.luz).square() * p
            den += p
        hay = den > 0
        r = (num / den.clamp(min=1e-6)).sqrt()
        # Unión sin escalón con lo que hay alrededor.
        return torch.where(nada & hay, r, c), nada & ~hay


_lama = None


def remienda(c: torch.Tensor, nada: torch.Tensor) -> torch.Tensor:
    """Pinta lo que no enseña ninguna foto (LaMa) continuando las vetas de alrededor. Trabaja por recortes, a tamaño real."""
    global _lama
    if _lama is None:
        _lama = torch.jit.load(str(MODELOS / "lama" / "big-lama.pt"), map_location=DEV).eval()
    H, W = nada.shape
    m = F.max_pool2d(nada[None, None].float(), 9, 1, 4)[0, 0] > 0
    grupo = cv2.dilate(m.byte().cpu().numpy(), np.ones((61, 61), np.uint8))
    n, _, est, _ = cv2.connectedComponentsWithStats(grupo, connectivity=8)
    sal = c.clone()
    for x, y, w, h, _ in est[1:]:
        x0, y0, x1, y1 = max(0, x - 80), max(0, y - 80), min(W, x + w + 80), min(H, y + h + 80)
        a, b = c[:, y0:y1, x0:x1], m[y0:y1, x0:x1].float()[None]
        if float(b.sum()) < 12:
            continue
        e = min(1.0, 900 / max(a.shape[1:]))
        t, k = (F.interpolate(v[None], scale_factor=e, mode="bilinear", antialias=True) if e < 1 else v[None] for v in (a, b))
        k = (k > 0.01).float()
        ph, pw = -t.shape[2] % 8, -t.shape[3] % 8
        t, k = (F.pad(v, (0, pw, 0, ph), mode="replicate") for v in (t, k))
        r = _lama(t * (1 - k), k)[:, :, :t.shape[2] - ph or None, :t.shape[3] - pw or None].clamp(0, 1)
        r = F.interpolate(r, size=a.shape[1:], mode="bicubic", align_corners=False)[0].clamp(0, 1)
        p = gauss(b, 1.5)
        sal[:, y0:y1, x0:x1] = a * (1 - p) + r * p
    return sal


def tapa(c: torch.Tensor, nada: torch.Tensor, z: torch.Tensor) -> torch.Tensor:
    """Los huecos que no ve ninguna de las dos: color de alrededor, con preferencia por lo que queda detrás."""
    v = (~nada).float() * (z / z[~nada].median()).clamp(0.2, 5) ** 2
    niveles = [(c * v, v[None])]
    while min(niveles[-1][0].shape[1:]) > 4:
        a, b = niveles[-1]
        niveles.append((F.avg_pool2d(a[None], 2, ceil_mode=True)[0], F.avg_pool2d(b[None], 2, ceil_mode=True)[0]))
    s = niveles[-1][0] / niveles[-1][1].clamp(min=1e-6)
    for a, b in reversed(niveles[:-1]):
        arriba = F.interpolate(s[None], size=a.shape[1:], mode="bilinear", align_corners=False)[0]
        k = (b / 0.2).clamp(0, 1)
        s = a / b.clamp(min=1e-6) * k + arriba * (1 - k)
    return torch.where(nada, s, c)
