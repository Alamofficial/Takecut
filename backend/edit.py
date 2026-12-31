import numpy as np
from matching import sound
from rapidfuzz import fuzz
from speech import base


def runs(mask):
    change = np.diff(np.r_[0, mask.astype(np.int8), 0])
    return zip(np.flatnonzero(change == 1), np.flatnonzero(change == -1))


def overlap(rows, i, j):
    a = rows[i]
    b = rows[j]
    if not a or not b:
        return
    for k in range(min(len(a) - 1, len(b) - 1, 8), 1, -1):
        left = "".join(sound(w["word"]) for w in a[-k:])
        right = "".join(sound(w["word"]) for w in b[:k])
        if len(left) >= 6 and fuzz.ratio(left, right) >= 91 and a[-k]["start"] > 0.48:
            return (a[-k]["start"] + a[-k - 1]["end"]) / 2


def tail_matches(x, segments, idx, tmp):
    import struct
    import subprocess

    from analysis import describe, init_filter

    if len(idx) < 2:
        return {}
    cfg = init_filter()
    feat = {
        i: describe(
            x[round(segments[i][0] * 16000) : round(segments[i][1] * 16000)], *cfg
        )[0]
        for i in idx
    }
    z = np.concatenate(list(feat.values()))
    mean = z.mean(axis=0)
    std = z.std(axis=0).clip(0.2)
    raw = []
    tests = []
    lookup = []
    for i, j in zip(idx, idx[1:]):
        f = feat[i]
        g = feat[j]
        if len(f) < 55 or len(g) < 37:
            continue
        master = len(raw)
        raw.append(g)
        for v in range(23, len(f) - 28, 3):
            if len(f) - v > min(len(g) + 5, 110):
                continue
            lookup.append((i, v))
            tests.append((len(raw), master))
            raw.append(f[v:])
    if not tests:
        return {}
    with open(tmp / "ends.in", "wb") as file:
        file.write(struct.pack("<i", len(raw)))
        for f in raw:
            g = (f - mean) / (std**0.72)
            g[:, 0:5] *= 1.4
            g[:, -1] *= 1.35
            g = g / np.maximum(0.001, np.linalg.norm(g, axis=1, keepdims=True))
            file.write(struct.pack("<i", g.size))
            file.write(g.astype("<f4").tobytes())
        file.write(np.array(tests, "<i4").tobytes())
    subprocess.run(
        [str(base / "frames.exe"), str(tmp / "ends.in"), str(tmp / "ends.out")],
        check=True,
        creationflags=0x8000000,
    )
    dist = np.fromfile(tmp / "ends.out", "<f4").reshape(-1, 8)
    best = {}
    for (i, v), r in zip(lookup, dist):
        score = 0.12 * r[0] + 0.24 * r[1] + 0.64 * r[4]
        if score < best.get(i, (0.315, 0))[0]:
            best[i] = (score, v / 50)
    return best


def make_cuts(
    x, segments, hold, keep, rows, ev, partial, gap=0.08, tmp=None, retakes=True
):
    idx = np.flatnonzero(keep)
    cuts = []
    repeats = tail_matches(x, segments, idx, tmp) if tmp and retakes else {}
    if not len(idx):
        raise ValueError("Speech was unclear. No audio was changed.")
    for seq, id0 in enumerate(idx):
        i = int(id0)
        start, end = hold[i]
        ref = segments[i][0]
        if i in partial:
            start, end = partial[i]
        elif retakes and seq < len(idx) - 1:
            j = idx[seq + 1]
            duplicate = overlap(rows, i, j)
            if duplicate and not any(
                rows[i][w]["start"] > duplicate + 0.12 for w, _, _ in ev[i]
            ):
                end = ref + duplicate
        if retakes and i not in partial and seq + 1 < len(idx):
            # Find an earlier partial sentence that restarts after an internal pause.
            j = idx[seq + 1]
            lo0, hi0 = round(ref * 100), min(len(x) // 160, round(segments[i][1] * 100))
            q = x[lo0 * 160 : hi0 * 160].reshape(-1, 160)
            levels = 10 * np.log10(1e-12 + np.mean(q * q, axis=1))
            if i in repeats:
                confidence, at = repeats[i]
                target = round(at * 100) + 6
                lo1, hi1 = max(0, target - 15), min(len(levels), target + 15)
                if hi1 > lo1:
                    low = lo1 + np.argmin(levels[lo1:hi1])
                    if levels[low] < np.percentile(levels, 90) - 30 and (
                        confidence < 0.26 or len(rows[i]) >= 3
                    ):
                        end = min(end, ref + low / 100)
            for v0, v1 in runs(levels < np.percentile(levels, 90) - 16):
                if v1 - v0 < 22 or v0 < 40 or len(levels) - v1 < 28:
                    continue
                tail = [w for w in rows[i] if w["start"] >= v0 / 100 - 0.02]
                prefix = rows[j][: len(tail) + 1]
                if len(tail) < 2 or len(prefix) < 2:
                    continue
                suffix = "".join(sound(w["word"]) for w in tail)
                other = "".join(sound(w["word"]) for w in prefix)
                confidence = max(
                    [
                        fuzz.ratio(suffix, other[:k])
                        for k in range(max(4, len(suffix) - 4), len(other) + 1)
                    ]
                    + [0]
                )
                if (
                    len(suffix) >= 6
                    and confidence >= 74
                    and len(levels) - v1 < (segments[j][1] - segments[j][0]) * 106
                ):
                    end = min(end, ref + v0 / 100 + 0.075)
                    break
        lo, hi = round(start * 100), min(len(x) // 160, round(end * 100))
        if hi - lo < 7:
            continue
        z = x[lo * 160 : hi * 160].reshape(-1, 160)
        rms = 10 * np.log10(1.0e-12 + np.mean(z * z, 1))
        top = np.percentile(rms, 90)
        # Suppress isolated mouth clicks when finding clip edges.
        anchor = rms > top - 18
        strong = np.flatnonzero(
            anchor & (np.convolve(anchor.astype(int), [1] * 5, "same") >= 3)
        )
        if len(strong) < 2:
            continue
        a, b = strong[0], strong[-1] + 1
        soft = rms > top - 27
        soft &= np.convolve(soft.astype(int), [1] * 5, "same") >= 3
        for _ in range(3):
            nearby = np.flatnonzero(soft[max(0, a - 8) : b + 8]) + max(0, a - 8)
            if len(nearby):
                a = min(a, nearby[0])
                b = max(b, nearby[-1] + 1)
        c = (lo + a) / 100
        d = (lo + b) / 100
        head = max(0, c - 0.034)
        tail = min(len(x) / 16000, d + 0.044)
        if end < segments[i][1] - 0.05:
            tail = min(tail, end + 0.01)
        for m in range(1, 5):
            if (
                b + m < len(rms)
                and rms[b + m] > top - 17
                and np.min(rms[b : b + m]) < top - 29
            ):
                tail = min(tail, (lo + b + m) / 100 - 0.002)
                break
        gaps = []
        for u, v in runs(rms < top - 16):
            if v - u >= max(21, int(gap * 145)) and u - a > 11 and b - v > 11:
                gaps.append(((lo + u) / 100 + 0.55 * gap, (lo + v) / 100 - 0.45 * gap))
        if cuts and head < cuts[-1][2]:
            head = cuts[-1][2]
        for x1, x2 in gaps:
            cuts.append((i, head, x1, 0.0))
            head = x2
        finish = {
            "hai",
            "tha",
            "thi",
            "the",
            "hain",
            "hoga",
            "gaya",
            "gaye",
            "h",
            "ho",
            "he",
            "hi",
            "hna",
            "hen",
            "haiं",
        }
        last = rows[i][-1]["word"] if rows[i] else ""
        rest = gap
        if (
            last in ("है", "था", "थी", "थे", "हैं", "होगा", "गया", "गए", "हूँ", "होंगे")
            or sound(last) in finish
        ):
            rest += 0.025
        if seq == 0:
            rest += 0.022
        if seq == len(idx) - 1:
            tail = min(len(x) / 16000, d + 0.135)
        cuts.append((i, head, tail, max(0.0, rest - 0.078)))
    return [(i, a, b, pad) for i, a, b, pad in cuts if b - a > 0.04]


def render(raw, rate, scale, cuts, tmp, progress):
    total = sum(
        round(b * rate) - round(a * rate) + round(pad * rate) for i, a, b, pad in cuts
    )
    if total < 0.20 * rate:
        raise ValueError("Too little speech to export.")
    total -= max(0, round(cuts[-1][2] * rate) - len(raw))
    z = np.memmap(tmp / "edit.raw", "<f4", "w+", shape=(total, raw.shape[1]))
    start = 0
    for u, (i, a, b, pad) in enumerate(cuts):
        q = raw[round(a * rate) : round(b * rate)] * scale
        n = min(len(q) // 3, round(0.012 * rate))
        env = np.sin(np.linspace(0, np.pi * 0.5, n))[:, None] ** 2
        q[:n] *= env
        q[-n:] *= env[::-1]
        z[start : start + len(q)] = q
        start += len(q) + round(pad * rate)
        if u % 32 == 0:
            progress(u / len(cuts))
    z.flush()
    return z
