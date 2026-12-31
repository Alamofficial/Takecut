import os
import sys

os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
import gc
import json
from pathlib import Path


def send(**data):
    print(json.dumps(data), flush=True)


def job(config, tmp):
    import numpy as np
    from aup import check
    from edit import make_cuts, render
    from export import removed_preview, save
    from matching import decide, read_script, unscripted, vote
    from scan import scan
    from assist import recognize, guard, review, tara_check, repeated, denoise, script_restarts, guided_edges, trim_end_clicks

    source = Path(config["audio"])
    script = read_script(Path(config["script"])) if config.get("script") else ""

    def status(f, label):
        if (tmp / "cancel").exists():
            raise InterruptedError("Cancelled")
        send(progress=round(float(f), 2), message=label)

    def span(a, b):
        return lambda f, label: status(a + f * (b - a), label)

    key = config.get("key", "")
    retakes = config.get("retakes", True)
    online = bool(key) and retakes
    track, x, rate, scale, segments, hold, z, match = scan(
        source, tmp, span(1, 28), config, send
    )
    p = vote(z, match)
    track_shape = track.shape
    del track
    rows = [[] for _ in segments]
    speak = [i for i, f in enumerate(z) if f[2] > -16 and f[0] > 0.4]
    check(speak, "No voice found in this recording.")
    partial = {}
    mode = "Local"
    engine=config.get('recognizer','small')
    notice=''
    if retakes:
        status(
            29,
            "Matching narration to script"
            if script
            else "Listening for repeated phrases",
        )

        if script:
            import re
            # Use names and short titles only. Feeding the entire script as a prompt
            # may hide false starts or invent an omitted word.
            hints=re.findall(r'\b[A-Z][a-zA-Z]{2,}(?:[ -][A-Z][a-zA-Z]{1,}){0,3}\b',script)
            config["hints"]=', '.join(dict.fromkeys(hints))[:220]
        rows,notice=recognize(tmp,config,segments,span(29,55 if engine=='tara' else 63 if online else 79))
        if not any(rows):raise ValueError('No reliable words recognized. Try another speech engine or use pause-only mode.')
        status(55 if engine=='tara' else 64 if online else 81, "Checking incomplete lines and later takes")
        if script:
            keep, ev = decide(script, rows, segments, z, match, p)
        else:
            keep, ev = unscripted(
                rows, segments, z, match, p, config.get("careful", True)
            )
        second={}
        if engine=='tara':
            status(56,'Loading Tara mixed-code review')
            second=tara_check(tmp,config,segments,rows,keep,match,ev,span(56,63 if online else 79))
        if online:
            import online as cloud

            keep, partial, mode = cloud.review(
                x,
                segments,
                script,
                rows,
                keep,
                p,
                ev,
                key,
                config.get("model", "gemini-3.5-flash-lite"),
                span(65, 82),
            )
        entries=guard(segments,rows,keep,ev,script,p,match,second)
        if script:
            script_restarts(script,segments,rows,keep,ev,match,p,z,entries)
        if config.get('review',False):
            status(82,'Review the proposed takes')
            review(tmp,entries,keep,partial,send)
    else:
        keep = np.ones(len(segments), bool)
        ev = [[] for _ in rows]
    status(83, "Trimming pauses and softening joins")
    gap = max(80, min(400, int(config.get("gap", 80)))) / 1000
    if retakes and script:
        guided_edges(x,segments,rows,ev,keep,partial,script)
    cuts = make_cuts(x, segments, hold, keep, rows, ev, partial, gap, tmp, retakes and not script)
    if retakes and config.get('repeats',True):
        cuts=repeated(cuts,rows,ev,segments,x,script)
    if retakes and script:
        cuts=trim_end_clicks(x,cuts)
    check(cuts,'No speech retained. Keep at least one spoken take.')
    track = np.memmap(tmp / "track.raw", "<f4", "r", shape=track_shape)
    removed_preview(tmp, x, segments, cuts)
    del x
    gc.collect()
    edited = render(
        track,
        rate,
        scale,
        cuts,
        tmp,
        lambda f: status(83 + f * 4.8, "Merging into one voice track"),
    )
    if config.get('denoise',False):denoise(edited,rate,status)
    if retakes and config.get('captions'):config['_captions']=(rows,segments)
    out = save(source, config, edited, rate, cuts, status, tmp)
    return dict(
        output=out,
        duration=round(len(edited) / rate, 2),
        original=round(len(track) / rate, 2),
        mode=mode,
        guided=bool(script and retakes),
        cuts=len(segments) - len({i for i, *_ in cuts}),
        pieces=len(cuts),
        sampleRate=rate,
        channels=track_shape[1],
        wav=config.get("wav", False),
        report=config.get("report", False),
        captions=bool(config.get('_captions')),
        engine=engine if retakes else 'pause',
        engineNotice=notice,
    )


def main():
    config = json.loads(sys.stdin.buffer.readline().decode("utf-8-sig"))
    tmp = Path(config["work"])
    try:
        send(progress=0, message="Preparing your voice editor")
        result = job(config, tmp)
    except InterruptedError:
        result = {"error": "Cancelled"}
    except PermissionError:
        result = {
            "error": "Cannot open or save here. Close Audacity and check folder access."
        }
    except MemoryError:
        result = {"error": "Memory is low. Close other large apps and try again."}
    except Exception as e:
        result = {
            "error": (
                str(e) or "Could not complete the edit. Check your source project."
            )[:280]
        }
    gc.collect()
    send(**result)


if __name__ == "__main__":
    main()
