import sqlite3
import struct
from pathlib import Path
from struct import pack as wr
from struct import unpack_from as rd


class Tag:
    def __init__(self, k):
        self.k = k
        self.a = {}
        self.children = []

    def at(self, k):
        return self.a[k][1]

    def sub(self, k):
        return [x for x in self.children if x.k == k]

    def __repr__(self):
        return self.k + " " + str({k: v[1] for k, v in self.a.items()})


fmt = {4: "i", 5: "?", 6: "i", 7: "q", 8: "I", 9: "fi", 10: "di"}


def decode(d, b):
    i = 2
    names = {}
    while i < len(d):
        typ, k, n = rd("<BHH", d, i)
        i += 5
        assert typ == 15
        names[k] = d[i : i + n].decode("utf-16-le")
        i += n
    i = 0
    stack = []
    root = None
    while i < len(b):
        t = b[i]
        i += 1
        if t == 12:
            n = rd("<I", b, i)[0]
            i += 4 + n
            prefix = b[:i]
            continue
        k = names[rd("<H", b, i)[0]]
        i += 2
        if t == 1:
            item = Tag(k)
            if stack:
                stack[-1].children.append(item)
            else:
                root = item
            stack.append(item)
        elif t == 2:
            assert stack.pop().k == k
        elif t == 3:
            n = rd("<I", b, i)[0]
            i += 4
            stack[-1].a[k] = (3, b[i : i + n].decode("utf-16-le"))
            i += n
        else:
            f = "<" + fmt[t]
            stack[-1].a[k] = (t,) + rd(f, b, i)
            i += struct.calcsize(f)
    assert not stack
    return root, prefix, {v: k for k, v in names.items()}


def encode(item, ids):
    b = wr("<BH", 1, ids[item.k])
    for k, (t, *v) in item.a.items():
        b += wr("<BH", t, ids[k])
        if t == 3:
            s = v[0].encode("utf-16-le")
            b += wr("<I", len(s)) + s
        else:
            b += wr("<" + fmt[t], *v)
    return (
        b + b"".join(encode(k, ids) for k in item.children) + wr("<BH", 2, ids[item.k])
    )


def summary(z, size):
    q, r = divmod(len(z), size)
    records = (len(z) + 65535) // 65536 * (65536 // size)
    out = np.empty((records, 3), dtype="<f4")
    out[:] = [np.finfo("f").max, -np.finfo("f").max, 0.0]
    if q:
        vs = z[: q * size].reshape(-1, size)
        out[:q, 0] = vs.min(axis=1)
        out[:q, 1] = vs.max(axis=1)
        out[:q, 2] = np.sqrt(np.mean(vs * vs, axis=1, dtype="float64"))
    if r:
        v = z[-r:]
        out[q] = [v.min(), v.max(), np.sqrt(np.mean(v * v, dtype="float64"))]
    return out.tobytes()


def attr(t, k, v):
    t.a[k] = (t.a[k][0], v) + t.a[k][2:]


import copy
import math
import shutil
from contextlib import closing

import numpy as np
from speech import base


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def getdb(p):
    return sqlite3.connect(p.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)


def get(t, k, default=0):
    return t.at(k) if k in t.a else default


def inspect(p):
    check(p.suffix.lower() == ".aup3" and p.is_file(), "Select an Audacity 3 project.")
    wal = Path(str(p) + "-wal")
    check(
        not wal.exists() or not wal.stat().st_size,
        "Save and close the project in Audacity, then try again.",
    )
    with closing(getdb(p)) as db:
        check(
            not db.execute("select count(*) from autosave").fetchone()[0],
            "Recover and save this project in Audacity first.",
        )
        row = db.execute("select dict,doc from project limit 1").fetchone()
        check(row and row[0] and row[1], "There is no saved audio in this project.")
        try:
            root, _, _ = decode(*row)
        except Exception as e:
            raise ValueError(
                "This project format is unsupported. Save a copy using Audacity 3.7.9."
            ) from e
    seq = []
    n = 0
    rate = 0
    channels = 1
    tracks = root.sub("wavetrack")
    check(tracks, "No voice track found.")
    solos = any(get(t, "solo") for t in tracks)
    for t in tracks:
        if get(t, "mute") or (solos and not get(t, "solo")):
            continue
        fs = int(get(t, "rate", root.at("rate")))
        check(
            8000 <= fs <= 192000 and (not rate or rate == fs),
            "Mix tracks with different sample rates in Audacity first.",
        )
        rate = fs
        side = int(get(t, "channel", 2))
        if side in (0, 1):
            channels = 2
        pan = get(t, "pan")
        gain = get(t, "gain", 1)
        if pan:
            channels = 2
        for clip in t.sub("waveclip"):
            check(
                get(clip, "clipStretchRatio", 1) == 1 and not get(clip, "centShift"),
                "Render pitch and speed changes in Audacity before editing.",
            )
            check(
                not any(get(e, "numpoints") for e in clip.sub("envelope")),
                "Render the volume envelope before editing.",
            )
            off = round(get(clip, "offset") * fs)
            for j, s in enumerate(clip.sub("sequence")):
                sides = side
                if len(clip.sub("sequence")) == 2:
                    channels = 2
                    sides = j
                left = max(-off, round(fs * get(clip, "trimLeft")))
                right = get(s, "numsamples") - round(fs * get(clip, "trimRight"))
                if right <= left:
                    continue
                n = max(n, off + right)
                for block in s.sub("waveblock"):
                    start = block.at("start")
                    end = start + block.at("length")
                    a = max(left, start)
                    b = min(end, right)
                    if b > a:
                        seq.append(
                            (
                                block.at("blockid"),
                                a - start,
                                b - a,
                                off + a,
                                sides,
                                gain,
                                pan,
                            )
                        )
    check(n > 0 and seq, "No audible clips. Check the mute and solo buttons.")
    check(n / rate < 86400, "Please split recordings longer than a day.")
    return seq, n, rate, channels


def read(p, tmp, progress):
    if p.suffix.lower() != '.aup3':
        from assist import audio_input
        return audio_input(p,tmp,progress)
    seq, n, rate, ch = inspect(p)
    check(
        shutil.disk_usage(tmp).free
        > (n * (4 * ch + 5 * ch + 64000 / rate) + 128000000),
        "Free more disk space for temporary audio and try again.",
    )
    raw = np.memmap(tmp / "track.raw", "<f4", "w+", shape=(n, ch))
    with closing(getdb(p)) as db:
        for ix, (bid, skip, length, start, side, gain, pan) in enumerate(sorted(seq)):
            if bid <= 0:
                continue
            row = db.execute(
                "select sampleformat,samples from sampleblocks where blockid=?", (bid,)
            ).fetchone()
            check(row, "Audio missing from the source project.")
            fmt, blob = row
            if fmt == 262159:
                v = np.frombuffer(blob, "<f4")
            elif fmt == 131073:
                v = np.frombuffer(blob, "<i2") / 32768.0
            elif fmt == 262145:
                v = np.frombuffer(blob, "<i4") / 8388608.0
            else:
                raise ValueError("Unknown Audacity sample format.")
            v = v[skip : skip + length]
            check(
                len(v) == length and start + length <= n and start >= 0,
                "Damaged sample block.",
            )
            for c in range(ch):
                if side in (0, 1) and side != c:
                    continue
                raw[start : start + length, c] += v * (
                    gain * min(1.0, 1 + pan if c else 1 - pan)
                )
            if ix % 20 == 0:
                progress(0.73 * ix / len(seq))
    raw.flush()
    return analysis_track(raw,rate,tmp,progress)

def analysis_track(raw,rate,tmp,progress):
    n,ch=raw.shape
    nf = round(n * 16000 / rate)
    check(nf > 1600, "This recording is too short.")
    mono = np.memmap(tmp / "analysis.raw", "<f4", "w+", shape=(nf,))
    peak = 0
    filt = np.arange(-12, 13)
    fc = min(0.95, 15000 / rate)
    filt = fc * np.sinc(filt * fc) * np.hanning(25)
    filt = (filt / filt.sum()).astype("f")
    for i in range(0, nf, 320000):
        idx = np.arange(i, min(i + 320000, nf)) * rate / 16000
        start = max(0, int(idx[0]) - 24)
        end = min(n, int(idx[-1]) + 25)
        y = raw[start:end]
        peak = max(peak, np.max(np.abs(y)))
        m = y.mean(1)
        if ch == 2 and np.mean(m * m) < 0.05 * np.mean(y[:, 0] ** 2):
            m = y[:, 0]
        m = np.convolve(m, filt, "same")
        idx -= start
        t = idx.astype(np.int64)
        w = idx - t
        mono[i : i + len(idx)] = m[t] * (1 - w) + m[np.minimum(t + 1, len(m) - 1)] * w
        progress(0.73 + 0.27 * (i + len(idx)) / nf)
    check(np.isfinite(peak) and peak > 0.0001, "Cannot find usable audio.")
    mono.flush()
    return raw, mono, rate, min(1.0, 0.988 / peak) if peak > 1 else 1.0


def project_file(dest, z, rate, progress):
    n, ch = z.shape
    d = (base / "format.dat").read_bytes()
    doc = (base / "layout.dat").read_bytes()
    root, prefix, ids = decode(d, doc)
    for k in ("sel0", "sel1", "h"):
        attr(root, k, 0.0)
    attr(root, "rate", float(rate))
    attr(root, "zoom", max(0.01, min(50.0, 950 * rate / n)))
    if ch == 1:
        root.children.remove(root.sub("wavetrack")[1])
    with closing(sqlite3.connect(dest)) as db:
        db.executescript("""pragma application_id=1096107097;
        pragma user_version=50790400;
        create table project(id INTEGER PRIMARY KEY,dict BLOB,doc BLOB);
        create table autosave(id INTEGER PRIMARY KEY,dict BLOB,doc BLOB);
        create table sampleblocks(blockid INTEGER PRIMARY KEY AUTOINCREMENT,sampleformat INTEGER,summin REAL,summax REAL,sumrms REAL,summary256 BLOB,summary64k BLOB,samples BLOB);""")
        for channel, t in enumerate(root.sub("wavetrack")):
            attr(t, "name", "Voiceover")
            attr(t, "rate", float(rate))
            if ch == 1:
                attr(t, "channel", 2)
                attr(t, "linked", 0)
            clip = t.sub("waveclip")[0]
            t.children = [c for c in t.children if c.k != "waveclip"] + [clip]
            attr(clip, "name", "Clean voiceover")
            seq = clip.sub("sequence")[0]
            attr(seq, "numsamples", n)
            attr(seq, "effectivesampleformat", 262159)
            template = seq.children[0]
            seq.children = []
            nb = math.ceil(n / 262144)
            for i in range(nb):
                a = i * n // nb
                b = (i + 1) * n // nb
                q = z[a:b, channel].copy()
                check(np.isfinite(q).all(), "Audio contains invalid samples.")
                bid = db.execute(
                    "insert into sampleblocks(sampleformat,summin,summax,sumrms,summary256,summary64k,samples) values(?,?,?,?,?,?,?)",
                    (
                        262159,
                        float(q.min()),
                        float(q.max()),
                        math.sqrt(np.mean(q * q, dtype="float64")),
                        summary(q, 256),
                        summary(q, 65536),
                        q.tobytes(),
                    ),
                ).lastrowid
                block = copy.deepcopy(template)
                attr(block, "start", a)
                attr(block, "length", len(q))
                attr(block, "blockid", bid)
                seq.children.append(block)
                if i % 8 == 0:
                    progress(0.82 * (channel + i / nb) / ch)
        db.execute("insert into project values(1,?,?)", (d, prefix + encode(root, ids)))
        db.commit()
    progress(0.85)
    with closing(getdb(dest)) as db:
        check(
            db.execute("pragma integrity_check").fetchone() == ("ok",),
            "Could not verify saved project.",
        )
        new = decode(*db.execute("select dict,doc from project").fetchone())[0]
        check(len(new.sub("wavetrack")) == ch, "Track verification failed.")
        for j, t in enumerate(new.sub("wavetrack")):
            pos = 0
            for b in t.sub("waveclip")[0].sub("sequence")[0].children:
                length = b.at("length")
                data = db.execute(
                    "select samples from sampleblocks where blockid=?",
                    (b.at("blockid"),),
                ).fetchone()[0]
                check(
                    b.at("start") == pos and data == z[pos : pos + length, j].tobytes(),
                    "Block verification failed.",
                )
                pos += length
            check(pos == n, "Audio verification failed.")
            progress(0.85 + 0.15 * (j + 1) / ch)
