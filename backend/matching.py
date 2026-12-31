import re
import xml.etree.ElementTree as ET
import zipfile

import numpy as np
from rapidfuzz import fuzz, process
from speech import base


def read_script(path):
    if path.stat().st_size > 32000000:
        raise ValueError("Use a script smaller than 32 MB.")
    if path.suffix.lower() == ".docx":
        with zipfile.ZipFile(path) as z:
            if z.getinfo("word/document.xml").file_size > 20000000:
                raise ValueError("Please use a smaller script.")
            root = ET.fromstring(z.read("word/document.xml"))
            text = "\n".join(
                "".join(e.text or "" for e in p.iter() if e.tag.endswith("}t"))
                for p in root.iter()
                if p.tag.endswith("}p")
            )
    else:
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeError:
            text = path.read_text(encoding="utf-16")
    if len(text.strip()) < 2:
        raise ValueError("No text found in the script.")
    return text.strip()


letters = "अ आ इ ई उ ऊ ऋ ए ऐ ओ औ ा ि ी ु ू ृ े ै ो ौ क ख ग घ ङ च छ ज झ ञ ट ठ ड ढ ण त थ द ध न प फ ब भ म य र ल व श ष स ह ं ँ ॉ ॐ ड़ ढ़".split()
sounds = "a a i i u u ri e e o o a i i u u ri e e o o k k g g n c c j j n t t d d n t t d d n p f b b m y r l v s s s h n n o om d d".split()
mapping = str.maketrans(dict(zip(letters, sounds)))


def sound(w):
    v = w.lower().translate(mapping)
    v = (
        v.replace("sh", "s")
        .replace("ch", "c")
        .replace("ph", "f")
        .replace("th", "t")
        .replace("kh", "k")
        .replace("dh", "d")
        .replace("bh", "b")
        .replace("w", "v")
        .replace("ai", "e")
        .replace("ee", "i")
        .replace("oo", "u")
        .replace("q", "k")
        .replace("z", "j")
    )
    v = re.sub("[^a-z0-9]", "", v)
    if v.startswith("a"):
        v = "A" + v[1:]
    return re.sub(r"(.)\1+", r"\1", v.replace("a", "")).lower()


def vote(feats, matches):
    from analysis import context

    feats = context(feats, matches)
    forest = np.load(base / "voice.npz")["forest"]
    n = len(feats)
    r = np.arange(len(forest))[None, :]
    index = np.zeros((n, len(forest)), int)
    for _ in range(15):
        nodes = forest[r, index]
        feat = nodes[:, :, 0].astype(int)
        inds = np.where(
            feats[np.arange(n)[:, None], feat] <= nodes[:, :, 1],
            nodes[:, :, 2],
            nodes[:, :, 3],
        )
        index = np.where(feat < 0, index, inds.astype(int))
    return forest[r, index, 4].mean(axis=1)


def align(script, rows, p):
    tok = [sound(w) for w in re.findall("[a-zA-Z0-9\u0900-\u097f]+", script)]
    tok = [w for w in tok if w]
    seq = [
        (i, j, sound(w["word"]))
        for i, row in enumerate(rows)
        for j, w in enumerate(row)
        if sound(w["word"])
    ]
    evidence = [[] for _ in rows]
    if not seq or not tok:
        return evidence
    # Weighted monotone alignment. Insertions allow false starts. Late ties win.
    n, m = len(seq), len(tok)
    if n * m > 130000000:
        # Use less memory by anchoring shorter subdivisions in long scripts.
        hop = max(1, len(rows) // 2)
        center = max(1, len(script) // 2)
        if len(rows) > 1:
            return align(script[:center], rows[:hop], p[:hop]) + align(
                script[center:], rows[hop:], p[hop:]
            )
        return evidence
    path = np.empty((n, m), np.uint8)
    baseline = np.arange(m + 1, dtype="f") * 0.31
    partial = m > 1.8 * n
    prev = -baseline if not partial else np.zeros_like(baseline)
    size = 250
    for a in range(0, n, size):
        similar = process.cdist(
            [t[2] for t in seq[a : a + size]], tok, scorer=fuzz.ratio, dtype=np.uint8
        )
        for u, sim in enumerate(similar):
            k = u + a
            i, j, w = seq[k]
            precision = min(len(w) / 3, 1.0)
            v = (
                (sim.astype("f") - 61) * (0.029 * precision + 0.013)
                + (0.58 * (p[i] - 0.58))
                - 0.09
            )
            v[sim < 52] = -1.5
            best = prev[:-1] + v
            skip = prev[1:]
            new = np.empty_like(prev)
            new[0] = 0
            new[1:] = np.maximum(best, skip)
            advance = np.maximum.accumulate(new + baseline) - baseline
            path[k] = np.where(advance[1:] > new[1:] + 0.0003, 2, best >= skip)
            prev = advance
    j = m - 1 if not partial else int(np.argmax(prev)) - 1
    for k in range(n - 1, -1, -1):
        while j >= 0 and path[k, j] == 2:
            j -= 1
        if j < 0:
            break
        if path[k, j] == 1:
            i, w, t = seq[k]
            score = fuzz.ratio(t, tok[j])
            if score >= 69:
                evidence[i].append((w, j, score))
            j -= 1
    for x in evidence:
        x.reverse()
    return evidence


def decide(script, rows, segments, feats, matches, prior=None):
    p = vote(feats, matches) if prior is None else prior
    ev = align(script, rows, p)
    text = ["".join(sound(w["word"]) for w in row) for row in rows]
    keep = np.ones(len(p), bool)
    for i, pr in enumerate(p):
        j, dist = matches[i]
        dur = feats[i, 0]
        sig = feats[i, 2]
        a, b = segments[i]
        n = len(rows[i])
        matched = len(ev[i])
        later = j > i and dist < 0.35
        # Strong textual agreement backs up acoustics on longer restarts.
        repeat = False
        if len(text[i]) >= 6:
            for k in range(i + 1, min(i + 12, len(p))):
                if len(text[k]) < len(text[i]) * 0.70:
                    continue
                ratio = fuzz.ratio(text[i], text[k][: len(text[i]) + 1])
                if (
                    ratio > 83
                    and (k == j or k == i + 1)
                    and feats[k, 0] > dur * 0.77
                    and matched <= 1
                ):
                    repeat = True
                    break
        if sig < -16 or (sig < -10 and not n):
            keep[i] = False
            continue
        if dur < 0.60 and not n and not matched:
            keep[i] = False
            continue
        if pr < 0.52:
            keep[i] = False
        if pr < 0.49 and not matched and later:
            keep[i] = False
        if repeat and (pr < 0.75 or later):
            keep[i] = False
        if (
            matched >= 2
            and not repeat
            and (
                pr > 0.42
                or pr > 0.33
                and not later
                and not (i and p[i - 1] < 0.16 and matches[i - 1][0] == i + 1)
            )
        ):
            keep[i] = True
        if matched >= 1 and pr > 0.42 and not repeat and (not later or j - i > 2):
            keep[i] = True
        if (
            pr > 0.40
            and j - i > 3
            and dur > 1.5
            and not repeat
            and not (i > 0 and p[i - 1] < 0.3)
        ):
            keep[i] = True
        if pr < 0.66 and not n and dur < 1.2:
            keep[i] = False
        # If there's no clear restart, be conservative with unique spoken content.
        if (
            (i == 0 or i == len(p) - 1)
            and not repeat
            and not later
            and (n or dur > 1.4)
        ):
            keep[i] = True
        if i == len(p) - 1 and n >= 2 and sig > -9:
            keep[i] = True
    # An isolated short line between confident takes can be a name or a connector.
    saved = keep.copy()
    for i in range(1, len(p) - 1):
        j, d = matches[i]
        if (
            saved[i - 1]
            and saved[i + 1]
            and not saved[i]
            and d > 0.38
            and feats[i, 2] > -8
            and rows[i]
            and p[i] > 0.35
            and segments[i + 1][0] - segments[i][1] < 0.6
        ):
            keep[i] = True
    # A dropped short false start followed by an expanded take often leaves
    # one orphan fragment before the second take. Check the nearest restart.
    for i in range(1, len(p) - 1):
        j, d = matches[i]
        if not keep[i]:
            continue
        if (
            segments[i][1] - segments[i][0] > 0.52
            and i + 1 < len(p)
            and not keep[i - 1]
            and not keep[i + 1]
            and len(ev[i]) == 0
            and p[i] < 0.70
        ):
            keep[i] = False
        if p[i] > 0.86 or ev[i]:
            continue
        if (
            any(
                k <= i - 1 and i < end <= i + 5 and conf < 0.31
                for k, (end, conf) in enumerate(
                    matches[max(0, i - 4) : i], max(0, i - 4)
                )
            )
            and p[i] < 0.58
        ):
            keep[i] = False
    # Check for longer restarts where a speaker combined several earlier takes.
    active = np.flatnonzero(keep)
    for u, i in enumerate(active[:-1]):
        j, dist = matches[i]
        if (
            len(ev[i]) == 0
            and p[i] < 0.88
            and j > i + 1
            and keep[j]
            and len(ev[j]) >= 2
            and i
            and not keep[i - 1]
            and not keep[i + 1]
        ):
            if (
                len(text[i]) > 8
                and sum(
                    1
                    for w in rows[i]
                    if len(w["word"]) > 1 and w["word"] in {t["word"] for t in rows[j]}
                )
                >= 3
            ):
                keep[i] = False
        if u + 2 >= len(active):
            continue
        mid, k = active[u + 1 : u + 3]
        if (
            j == k
            and dist < 0.46
            and k - mid > 2
            and len(ev[i]) <= 2
            and len(ev[mid]) <= 1
            and p[k] > 0.88
        ):
            if (
                len(text[mid]) >= 6
                and len(text[i]) >= 7
                and fuzz.ratio(text[i][:6], text[k][:6]) >= 70
                and fuzz.partial_ratio(text[mid], text[k]) >= 86
            ):
                keep[i] = keep[mid] = False
    # A final take can wrap a shorter phrase in a longer sentence.
    for i in np.flatnonzero(keep):
        j, d = matches[i]
        if not (
            0 < j - i <= 5 and p[i] < 0.63 and len(ev[i]) <= 1 and keep[j] and d < 0.49
        ):
            continue
        if len(rows[i]) < 5 or len(rows[j]) < 4:
            continue
        new = "".join(text[k] for k in range(j, min(j + 2, len(p))) if keep[k])
        words = {
            t["word"] for k in range(j, min(j + 2, len(p))) if keep[k] for t in rows[k]
        }
        shared = {
            w["word"] for w in rows[i] if len(w["word"]) > 1 and w["word"] in words
        }
        if len(shared) >= 4 and len(new) > len(text[i]) * 1.15 and p[j] > 0.78:
            keep[i] = False
    if len(segments) < 8:
        for i, (j, d) in enumerate(matches):
            if (
                feats[i, 2] > -10
                and feats[i, 0] > 0.75
                and (d > 0.41 or j == i)
                and (rows[i] or p[i] > 0.6)
            ):
                keep[i] = True
    return keep, ev


def unscripted(rows, segments, z, matches, prior, careful=True):
    """Keep uncertain standalone speech. Only remove a restart with later evidence."""
    keep = np.ones(len(rows), bool)
    words = [[sound(w["word"]) for w in row if sound(w["word"])] for row in rows]
    for i, phrase in enumerate(words):
        at, end = segments[i]
        dur = end - at
        j, dist = matches[i]
        if not phrase and (
            z[i, 2] < -12 or dur < 0.52 or (dur < 1.35 and prior[i] < 0.42)
        ):
            keep[i] = False
            continue
        if not careful and prior[i] < 0.27 and len(phrase) < 3 and dur < 2:
            keep[i] = False
            continue
        for k in range(i + 1, min(len(rows), i + 10)):
            a, b = segments[k]
            if a - end > 48:
                break
            if b - a < 0.77 * dur or z[k, 2] < -12:
                continue
            other = words[k]
            left = "".join(phrase)
            right = "".join(other[: len(phrase)])
            similar = fuzz.ratio(left, right) if left and right else 0
            audible = k == j and dist < (0.32 if careful else 0.37)
            same_start = (
                len(phrase) >= 2
                and len(left) >= 5
                and similar >= 86
                and len(other) >= len(phrase)
            )
            clear = len(phrase) >= 4 and similar >= 94 and len(other) >= len(phrase)
            # A short emphatic phrase can be intentional. Require an extended take.
            if same_start and (
                len(other) > len(phrase) or clear or (audible and len(phrase) >= 3)
            ):
                keep[i] = False
                break
            if (
                audible
                and dur > 0.65
                and (b - a > dur * 1.15 or dur > 1.45)
                and (prior[i] < 0.46 or similar >= 62)
            ):
                keep[i] = False
                break
    return keep, [[] for _ in rows]
