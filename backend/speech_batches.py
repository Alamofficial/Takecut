"""Batch speech without changing the source timestamps used for cuts."""
from pathlib import Path
import ctypes as ct
import hashlib
import json
import os
import time
import numpy as np

RATE = 16000


def plan(segments, precise=False):
    """Each span holds (take index, source sample, end, offset in packed input).
    Long continuous takes go through Whisper's sliding-window decoder intact.
    """
    pack = []
    end = 0
    for index, (a, b) in enumerate(segments):
        left, right = round(a * RATE), round(b * RATE)
        gap = max(0, left - pack[-1][2]) if pack else 0
        padding = gap if precise else min(gap, 4000)
        if pack and (end + padding + right - left > (26 if precise else 28) * RATE
                     or (precise and gap > 2.3 * RATE)):
            yield pack
            pack, end, padding = [], 0, 0
        pack.append((index, left, right, end + padding))
        end += padding + right - left
    if pack:
        yield pack


def samples(x, pack):
    _, a, b, offset = pack[-1]
    data = np.empty(offset + b - a, dtype='f')
    pos = 0
    for _, a, b, offset in pack:
        # Preserve the original sounds next to both edges of a shortened gap.
        gap = offset - pos
        if gap:
            n = gap // 2
            data[pos:pos+n] = x[prev:prev+n]
            data[pos+n:offset] = x[a-(gap-n):a]
        data[offset:offset+b-a] = x[a:b]
        prev, pos = b, offset + b - a
    return data


def unpack(pack, words):
    rows = [[] for _ in pack]
    k = 0
    for text, start, end, prob in words:
        mid = (start + end) * RATE / 2
        while k + 1 < len(pack):
            _, a, b, offset = pack[k]
            if mid <= (offset + b - a + pack[k+1][3]) / 2:
                break
            k += 1
        _, a, b, offset = pack[k]
        l = round(max(0., start - offset/RATE), 3)
        r = round(min((b-a)/RATE, end - offset/RATE), 3)
        if text.strip() and r > l:
            rows[k].append(dict(word=text.strip(), start=l, end=r, conf=round(prob, 3)))
    return rows


class Blob(ct.Structure):
    _fields_ = [('size', ct.c_uint32), ('ptr', ct.c_void_p)]


def protect(data, decrypt=False):
    api = ct.windll.crypt32
    fn = api.CryptUnprotectData if decrypt else api.CryptProtectData
    buf = ct.create_string_buffer(data)
    src, dst = Blob(len(data), ct.addressof(buf)), Blob()
    if not fn(ct.byref(src), None, None, None, None, 1, ct.byref(dst)):
        raise OSError('Windows data protection failed')
    try:
        return ct.string_at(dst.ptr, dst.size)
    finally:
        ct.windll.kernel32.LocalFree(ct.c_void_p(dst.ptr))


def low_ram():
    if os.name != 'nt':
        return False
    # MEMORYSTATUSEX: two DWORDs, then total and available physical bytes.
    state = (ct.c_uint64 * 8)()
    state[0] = ct.sizeof(state)
    return bool(ct.windll.kernel32.GlobalMemoryStatusEx(ct.byref(state))
                and state[2] < 900*1024*1024)


class Cache:
    """Per-user encrypted timings. Never store source audio or a script."""
    def __init__(self, path, cfg, mode, beam):
        self.enabled = os.name == 'nt' and cfg.get('reuse', True)
        if not self.enabled:
            return
        self.root = Path(os.environ['LOCALAPPDATA'])/'TakeCut'/'speech-cache-v1'
        stats = []
        for name in ('model.bin','config.json','tokenizer.json','preprocessor_config.json'):
            if (path/name).is_file():
                st = (path/name).stat()
                stats.append((name, st.st_size, st.st_mtime_ns))
        self.seed = hashlib.sha256(json.dumps([str(path), stats, mode, beam,
            cfg.get('hints',''), cfg.get('cuda',False), 'hi-v1']).encode())
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            size = 0
            for f in sorted(self.root.glob('*.tcw'), key=lambda f:f.stat().st_mtime, reverse=True):
                st = f.stat()
                size += st.st_size
                if time.time()-st.st_mtime > 7*86400 or size > 32*1024*1024:
                    f.unlink(missing_ok=True)
        except OSError:
            self.enabled = False

    def key(self, pack, audio):
        if self.enabled:
            h = self.seed.copy()
            h.update(json.dumps([(b-a,offset) for _,a,b,offset in pack]).encode())
            h.update(audio)
            return self.root/(h.hexdigest()+'.tcw')

    def get(self, key):
        if key is None:
            return None
        try:
            return json.loads(protect(key.read_bytes(), True))
        except (OSError, ValueError):
            return None

    def put(self, key, rows):
        if key is None or not any(rows):
            return
        temp = key.with_suffix(f'.{os.getpid()}.tmp')
        try:
            temp.write_bytes(protect(json.dumps(rows, ensure_ascii=False).encode()))
            os.replace(temp, key)
        except OSError:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass


def decode_batch(model, pending, options, precise):
    if precise or any(len(item[1]) > 28*RATE for item in pending):
        results = []
        for pack, audio, _ in pending:
            parts, _ = model.transcribe(audio, without_timestamps=False, **options)
            results.append(unpack(pack, [(w.word, w.start, w.end, w.probability)
                for part in parts for w in (part.words or [])]))
        return results

    from faster_whisper import BatchedInferencePipeline
    pipe = BatchedInferencePipeline(model=model)
    clips, offsets, words = [], {}, [[] for _ in pending]
    # Whole-second clip offsets make Whisper's 10 ms seek indices unambiguous.
    size = 0
    for i, (_, audio, _) in enumerate(pending):
        offsets[size*100] = (i, size)
        clips.append(dict(start=size, end=size+(len(audio)+0.01)/RATE))
        size += (len(audio)+RATE-1)//RATE
    data = np.zeros(size*RATE, dtype='f')
    for clip, (_, audio, _) in zip(clips, pending):
        a = clip['start'] * RATE
        data[a:a+len(audio)] = audio
    parts, _ = pipe.transcribe(data, batch_size=len(clips), clip_timestamps=clips,
                               without_timestamps=True, **options)
    for part in parts:
        i, offset = offsets[part.seek]
        words[i].extend((w.word, w.start-offset, w.end-offset, w.probability)
                        for w in (part.words or []))
    return [unpack(item[0], ww) for item, ww in zip(pending, words)]


def run(cfg, x, path, load, status):
    mode = cfg.get('speed', 'balanced')
    segments = cfg['segments']
    beam = 1 if cfg['recognizer']=='quick' else {'fast':1,'balanced':2,'precise':5}[mode]
    options = dict(language='hi', task='transcribe', word_timestamps=True,
                   beam_size=beam, condition_on_previous_text=False, temperature=0.,
                   vad_filter=False, hotwords=cfg.get('hints') or None)
    packs = list(plan(segments, mode=='precise'))
    cache = Cache(path, cfg, mode, beam)
    rows = [[] for _ in segments]
    model = None
    gpu = bool(cfg.get('cuda'))
    limit = 1 if mode=='precise' else min(8 if gpu else 2, cfg.get('batchSize') or (4 if gpu else 2))
    done = reused = 0
    started = time.monotonic()

    def progress(n=0):
        detail = f'Whisper · {done}/{len(packs)} chunks'
        if n:
            detail += f' · {"CUDA" if gpu else "CPU"} batch ×{n}'
        if reused:
            detail += f' · {reused} reused'
        if done > reused and done < len(packs):
            sec = round((time.monotonic()-started)*(len(packs)-done)/(done-reused))
            detail += f' · ~{sec//60}:{sec%60:02} left'
        status(fraction=done/len(packs),label=detail)

    def flush(batch):
        nonlocal done, model, gpu, limit
        while batch:
            subset = batch[:limit]
            progress(len(subset))
            try:
                if model is None:
                    model = load('cuda' if gpu else 'cpu')
                if not gpu and len(subset)>1 and low_ram():
                    limit = 1
                    continue
                result = decode_batch(model, subset, options, mode=='precise')
            except (RuntimeError, MemoryError, OSError):
                if len(subset)>1 and model is not None:
                    limit = max(1, len(subset)//2)
                    continue
                if not gpu:
                    raise
                model, gpu, limit = None, False, 1
                status(notice='CUDA unavailable. Continuing on CPU.')
                continue
            for (pack, _, key), values in zip(subset, result):
                cache.put(key, values)
                rows[pack[0][0]:pack[-1][0]+1] = values
            done += len(subset)
            del batch[:len(subset)]
            progress()

    pending = []
    for pack in packs:
        audio = samples(x, pack)
        key = cache.key(pack, audio)
        values = cache.get(key)
        if values is not None:
            rows[pack[0][0]:pack[-1][0]+1] = values
            done += 1
            reused += 1
            progress()
            continue
        pending.append((pack, audio, key))
        if len(pending) >= limit:
            flush(pending)
    flush(pending)
    return rows
