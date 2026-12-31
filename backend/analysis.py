import struct
import subprocess

import numpy as np
from speech import base


def detect(p, n, th=0.5, gap=9, minimum=4):
    a = None
    end = None
    out = []
    for i, prob in enumerate(p):
        if prob >= th:
            if a is None:
                a = i
            end = None
        elif a is not None and prob < th - 0.15:
            if end is None:
                end = i
            if i - end >= gap:
                if end - a > minimum:
                    out.append((max(0, a * 0.032 - 0.08), min(n, end * 0.032 + 0.08)))
                a = end = None
    if a is not None and n - a * 0.032 > minimum * 0.032:
        out.append((max(0, a * 0.032 - 0.08), n))
    return out


def vad(x, progress, device="cpu"):
    from device import session

    model = session(device)
    h = np.zeros((1, 1, 128), "f")
    c = h.copy()
    p = []
    for i in range(0, len(x), 512 * 3000):
        y = x[i : i + 512 * 3000]
        frames = np.pad(y, (0, -len(y) % 512)).reshape(-1, 512)
        ctx = np.zeros((len(frames), 64), "f")
        if i:
            ctx[0] = x[i - 64 : i]
        ctx[1:] = frames[:-1, -64:]
        values, h, c = model.run(
            None, {"input": np.hstack([ctx, frames]), "h": h, "c": c}
        )
        p.extend(values.ravel().tolist())
        progress((i + len(y)) / len(x))
    return np.array(p)


def init_filter():
    grid = np.linspace(0, 8000, 257)
    edge = 700 * (
        np.exp(np.linspace(np.log(1 + 80 / 700), np.log(1 + 7700 / 700), 34)) - 1
    )
    filters = np.array(
        [
            np.maximum(0, np.minimum((grid - l) / (m - l), (r - grid) / (r - m)))
            for l, m, r in zip(edge, edge[1:], edge[2:])
        ]
    ).T
    basis = (
        np.cos(np.pi * (np.arange(32)[:, None] + 0.5) * np.arange(1, 20)[None, :] / 32)
        / 4
    )
    return filters.astype("f"), basis.astype("f"), np.hanning(440).astype("f")


def describe(q, filters, basis, window):
    y = np.pad(q, (180, 440))
    z = np.lib.stride_tricks.sliding_window_view(y, 440)[::320]
    spec = np.abs(np.fft.rfft(z * window, n=512, axis=-1)).astype("f")
    energies = 10 * np.log10(1e-12 + np.mean(z * z, axis=1))
    peak = np.max(energies)
    active = np.flatnonzero(energies > peak - 22)
    s = max(0, active[0] - 1)
    e = active[-1] + 2
    zcr = (z[:, 1:] * z[:, :-1] < 0).mean(axis=1)
    mel = np.log(1e-4 + spec @ filters) @ basis
    cep = np.column_stack([mel[s:e], energies[s:e] * 0.20]).astype("f")
    last = energies[s:e][-12:]
    high = np.sum(spec[:, 125:] ** 2) / (np.sum(spec**2) + 1e-8)
    shape = [np.percentile(energies, [10, 50, 85]), np.percentile(zcr, [20, 50, 85])]
    st = [
        len(q) / 16000,
        peak,
        10 * np.log10(np.mean(q * q) + 1e-12),
        high,
        *(shape[0] - peak),
        *shape[1],
        np.mean(last) - peak,
        np.max(last) - peak,
        np.std(last),
        np.std(energies[s:e]),
        float((energies > peak - 18).mean()),
        len(cep) / 50,
    ]
    return cep, st


def metrics(x, segments, tmp, progress):
    cfg = init_filter()
    stats = []
    data = []
    for i, (a, b) in enumerate(segments):
        f, d = describe(x[round(a * 16000) : round(b * 16000)], *cfg)
        data.append(f)
        stats.append(d)
        if i % 50 == 0:
            progress(0.7 * i / len(segments))
    stats = np.array(stats)
    count = len(stats)
    med = np.percentile(stats[:, 2], 70)
    stats[:, 1:3] -= med
    z = np.concatenate(data)
    mean = z.mean(axis=0)
    std = z.std(axis=0).clip(0.2)
    pairs = []
    # Compare nearby takes by pronunciation even when speech recognition disagrees.
    for i, (a, b) in enumerate(segments):
        for j in range(i + 1, min(count, i + 42)):
            if j - i > 14 and stats[i, 2] < -12:
                break
            if stats[j, 2] < -12 and j - i > 3:
                continue
            if segments[j][0] - b > 660 and j - i > 3:
                break
            pairs.extend([(i, j), (j, i)])
    with open(tmp / "frames.bin", "wb") as fp:
        fp.write(struct.pack("<i", count))
        for f in data:
            g = (f - mean) / (std**0.72)
            g[:, 0:5] *= 1.4
            g[:, -1] *= 1.35
            g = g / np.maximum(0.001, np.linalg.norm(g, axis=1, keepdims=True))
            fp.write(struct.pack("<i", g.size))
            fp.write(g.astype("<f4").tobytes())
        fp.write(np.array(pairs, dtype="<i4").tobytes())
    progress(0.75)
    subprocess.run(
        [str(base / "frames.exe"), str(tmp / "frames.bin"), str(tmp / "dist.bin")],
        check=True,
        creationflags=0x8000000,
    )
    dist = np.fromfile(tmp / "dist.bin", "<f4").reshape(-1, 8)
    (tmp / "frames.bin").unlink()
    (tmp / "dist.bin").unlink()
    adj = [{} for _ in segments]
    for (i, j), d in zip(pairs, dist):
        if j > i:
            adj[i][j] = d
    features = []
    match = []
    for i, (a, b) in enumerate(segments):
        gap = segments[i + 1][0] - b if i + 1 < count else 0.6
        before = a - segments[i - 1][1] if i else 0.6
        row = [*stats[i], gap, before]

        def compare(j):
            return adj[i].get(j, np.ones(8)) if i < j else adj[j].get(i, np.ones(8))

        for side in [1, -1]:
            neighbors = [
                i + side * k
                for k in range(1, 42)
                if 0 <= i + side * k < count
                and (k < 4 or abs(segments[i + side * k][0] - a) < 670)
            ]
            vs = np.array([compare(j)[:5] for j in neighbors] + [[1] * 5] * 2)
            scores = (
                vs[:, 1] * 0.25 + vs[:, 2] * 0.35 + vs[:, 3] * 0.15 + vs[:, 4] * 0.25
            )
            best = int(np.argmin(scores))
            j = neighbors[best] if best < len(neighbors) else i
            row.extend(
                [
                    *vs[0],
                    *vs.min(axis=0),
                    *vs[:3].min(axis=0),
                    *vs[best],
                    float(scores[best]),
                    abs(i - j),
                    stats[j, 0] - stats[i, 0],
                    float((scores < 0.34).sum()),
                ]
            )
            if side == 1:
                match.append([int(j), round(float(scores[best]), 4)])
        features.append(row)
    progress(1)
    return np.array(features), match


def context(z, matches):
    # Detect interrupted passages whose later takes restart one or more phrases earlier.
    n = len(z)
    events = np.zeros((n, 4))
    forward = np.array([s for j, s in matches])
    for k, (j, d) in enumerate(matches):
        if j <= k + 1 or d > 0.39:
            continue
        events[k + 1 : j, 0] = np.maximum(events[k + 1 : j, 0], 0.4 - d)
        events[k + 1 : j, 1] += 1
        events[k + 1 : j, 2] = np.maximum(events[k + 1 : j, 2], j - k)
    for k in range(n):
        events[k, 3] = np.sum(forward[max(0, k - 4) : k] < 0.34)
    extra = np.column_stack(
        (z[:, 0], z[:, 2], z[:, 16], forward, z[:, 17], z[:, 23], z[:, 46], z[:, 39])
    )
    padded = np.pad(extra, ((2, 2), (0, 0)), mode="edge")
    return np.column_stack([z, events, *[padded[k : k + n] for k in [0, 1, 3, 4]]])
