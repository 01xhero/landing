"""Detección de superficies planas en un mapa de profundidad.

En un plano, 1/z es una función afín de la posición en la imagen. Se buscan, de
mayor a menor, los planos que explican más píxeles y se sustituye su profundidad
por la del plano exacto: así las paredes, marcos y suelos no se doblan cuando la
cámara se mueve.
"""
import torch
import torch.nn.functional as F


def _caja(x, r):
    k = 2 * r + 1
    return F.avg_pool2d(F.pad(x, (r, r, r, r), mode="replicate"), k, 1)


# (tolerancia relativa, coseno mínimo entre normales, área mínima): primero las
# superficies grandes, con manga ancha; después los objetos pequeños, con rigor.
PASADAS = ((0.055, 0.90, 0.035), (0.035, 0.92, 0.012), (0.022, 0.94, 0.0035))


def detectar(z, tx, ty, borde, pasadas=PASADAS, max_planos=30, semilla=7):
    """z: H,W · tx,ty: semiancho y semialto del plano imagen a distancia 1.
    Devuelve (z aplanada, etiqueta por píxel; -1 = sin plano)."""
    H, W = z.shape
    dev = z.device
    gen = torch.Generator(device=dev).manual_seed(semilla)
    x = ((torch.arange(W, device=dev) + 0.5) / W * 2 - 1) * tx
    y = ((torch.arange(H, device=dev) + 0.5) / H * 2 - 1) * ty
    X, Y = torch.meshgrid(x, y, indexing="xy")
    d = 1 / z
    B = torch.stack([X, Y, torch.ones_like(X)], 0)  # 3,H,W
    w = (borde < 0.5).float() + 1e-4

    # Plano local de cada píxel (ventana 13x13), ponderado para ignorar los bordes.
    r = 6
    M = torch.stack([torch.stack([_caja((w * B[i] * B[j] * z * z)[None, None], r)[0, 0] for j in range(3)], -1) for i in range(3)], -2)
    v = torch.stack([_caja((w * B[i] * d * z * z)[None, None], r)[0, 0] for i in range(3)], -1)
    M = M + torch.eye(3, device=dev) * 1e-7 * M.diagonal(dim1=-2, dim2=-1).mean()
    loc = torch.linalg.solve(M, v[..., None])[..., 0]                     # H,W,3
    nl = F.normalize(loc, dim=-1)

    base = B.permute(1, 2, 0).reshape(-1, 3)
    dd, nlf, wf = d.reshape(-1), nl.reshape(-1, 3), (borde < 0.5).reshape(-1)
    libre = wf.clone()
    et = torch.full((H * W,), -1, dtype=torch.long, device=dev)
    planos = []
    for tol, cosm, minimo in pasadas:
        fallos = 0
        while len(planos) < max_planos and fallos < 4:
            idx = libre.nonzero()[:, 0]
            if len(idx) < minimo * H * W:
                break
            cand = loc.reshape(-1, 3)[idx[torch.randint(len(idx), (512,), generator=gen, device=dev)]]
            sub = idx[torch.randint(len(idx), (min(12000, len(idx)),), generator=gen, device=dev)]
            err = (base[sub] @ cand.T / dd[sub][:, None] - 1).abs()
            ang = (nlf[sub] @ F.normalize(cand, dim=-1).T).abs()
            votos = ((err < tol) & (ang > cosm)).float().sum(0)
            p = cand[votos.argmax()]
            for _ in range(8):
                e = (base @ p / dd - 1).abs()
                s = libre & (e < tol * 1.4) & ((nlf @ F.normalize(p, dim=0)).abs() > cosm - 0.03)
                if s.sum() < 50:
                    break
                A, b = base[s] / dd[s][:, None], torch.ones(int(s.sum()), device=dev)
                pe = 1 / (1 + ((A @ p - 1) / (0.6 * tol)) ** 2)
                p = torch.linalg.lstsq(A * pe[:, None].sqrt(), (b * pe.sqrt())[:, None]).solution[:, 0]
            e = (base @ p / dd - 1).abs()
            dentro = libre & (e < tol * 1.5) & ((nlf @ F.normalize(p, dim=0)).abs() > cosm - 0.06)
            if dentro.sum() < minimo * H * W:
                fallos += 1
                continue
            et[dentro] = len(planos)
            libre &= ~dentro
            planos.append(p)
    if not planos:
        return z, et.reshape(H, W)
    P = torch.stack(planos)                                               # K,3

    # Los píxeles sueltos se unen al plano vecino que los explique.
    for _ in range(6):
        uno = F.one_hot(et.reshape(H, W) + 1, len(planos) + 1).permute(2, 0, 1)[None, 1:].float()
        cerca = F.max_pool2d(uno, 5, 1, 2)[0].reshape(len(planos), -1).T > 0
        e = (base @ P.T / dd[:, None] - 1).abs()
        e = torch.where(cerca, e, torch.full_like(e, 9.0))
        m, k = e.min(1)
        nuevo = (et < 0) & (m < 0.05)
        if not nuevo.any():
            break
        et[nuevo] = k[nuevo]
    dp = (base * P[et.clamp(min=0)]).sum(-1)
    salida = torch.where((et >= 0) & (dp > 1e-4), dp, dd)
    return (1 / salida).reshape(H, W), et.reshape(H, W)
