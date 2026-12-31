import concurrent.futures as cf
import ctypes as ct
import json
import os
from pathlib import Path

import numpy as np

base = Path(__file__).resolve().parent


def transcribe(x, segments, progress, workers=3):
    path = base / "asr"
    with os.add_dll_directory(str(path)):
        dll = ct.CDLL(str(path / "libvosk.dll"))
    P, S, I, F = ct.c_void_p, ct.c_char_p, ct.c_int, ct.c_float

    def load(k, out, *args):
        f = getattr(dll, "vosk_" + k)
        f.restype = out
        f.argtypes = list(args)
        return f

    load("set_log_level", None, I)(-1)
    model = load("model_new", P, S)(str(path / "hi").encode("utf8"))
    if not model:
        raise ValueError(
            "Hindi model could not load. Keep the entire app folder together."
        )
    create = load("recognizer_new", P, P, F)
    words = load("recognizer_set_words", None, P, I)
    accept = load("recognizer_accept_waveform", I, P, S, I)
    final = load("recognizer_final_result", S, P)
    release = load("recognizer_free", None, P)

    def one(s):
        a, b = s
        rec = create(model, 16000)
        if not rec:
            raise MemoryError("Close other heavy apps and try again.")
        try:
            words(rec, 1)
            buf = (
                np.clip(x[round(a * 16000) : round(b * 16000)] * 30000, -32767, 32767)
                .astype("<i2")
                .tobytes()
            )
            if accept(rec, buf, len(buf)) < 0:
                raise ValueError("Audio recognition failed.")
            return json.loads(final(rec)).get("result", [])
        finally:
            release(rec)

    rows = []
    try:
        with cf.ThreadPoolExecutor(max_workers=workers) as pool:
            for i, row in enumerate(pool.map(one, segments, buffersize=workers + 1)):
                rows.append(row)
                progress(i + 1, len(segments), row)
    finally:
        load("model_free", None, P)(model)
    return rows
