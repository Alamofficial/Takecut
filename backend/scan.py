import os

os.environ["OPENBLAS_NUM_THREADS"] = "1"
import numpy as np
from analysis import detect, metrics
from aup import check, read


def scan(file, tmp, progress, config, send):
    track, x, fs, scale = read(
        file, tmp, lambda f: progress(f * 0.52, "Reading the Audacity tracks" if file.suffix.lower()=='.aup3' else "Decoding the recording")
    )
    track_shape = track.shape
    del track
    from device import analyse

    p = analyse(
        x,
        config,
        tmp,
        send,
        lambda f: progress(0.52 + 0.28 * f, "Separating speech from pauses"),
    )
    segments = detect(p, len(x) / 16000, 0.35, 7, 4)
    check(segments, "No continuous speech detected.")
    hold = []
    for i, (a, b) in enumerate(segments):
        # Add back weak starting consonants and brief sounds just outside VAD.
        offset = round(a * 16000)
        q = x[max(0, offset - 3200) : min(len(x), offset + 480)]
        if len(q) >= 3680:
            amp = np.sqrt(np.mean(q.reshape(-1, 160) ** 2, axis=1))
            found = np.flatnonzero(amp > 0.014)
            if (
                len(found)
                and found[-1] >= 16
                and found[0] < 19
                and (not i or segments[i - 1][1] < a - 0.21)
            ):
                a = max(0, a - 0.20 + max(0, found[0] - 2) * 0.01)
        hold.append((a, b))
    z, m = metrics(
        x, segments, tmp, lambda f: progress(0.80 + 0.20 * f, "Comparing nearby takes")
    )
    track = np.memmap(tmp / "track.raw", "<f4", "r", shape=track_shape)
    return track, x, fs, scale, segments, hold, z, m
