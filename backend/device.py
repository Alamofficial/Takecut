"""Benchmark the actual voice detector and isolate driver faults in a child process."""

import json
import sys
import time
from pathlib import Path

import numpy as np


def session(device, profile=False):
    import onnxruntime as rt

    opt = rt.SessionOptions()
    opt.inter_op_num_threads = opt.intra_op_num_threads = 1
    opt.enable_cpu_mem_arena = False
    opt.log_severity_level = 3
    providers = ["CPUExecutionProvider"]
    opt.enable_profiling = profile
    if device == "gpu":
        if "DmlExecutionProvider" not in rt.get_available_providers():
            raise RuntimeError("DirectML provider missing")
        opt.enable_mem_pattern = False
        opt.execution_mode = rt.ExecutionMode.ORT_SEQUENTIAL
        providers.insert(0, ("DmlExecutionProvider", {"device_id": 0}))
    model = rt.InferenceSession(
        str(Path(__file__).with_name("speech.onnx")),
        sess_options=opt,
        providers=providers,
    )
    if device == "gpu" and "DmlExecutionProvider" not in model.get_providers():
        raise RuntimeError("DirectML could not start")
    return model


def probe():
    frames = np.random.default_rng(2).normal(0, 0.06, (1600, 576)).astype("f")
    x = {
        "input": frames,
        "h": np.zeros((1, 1, 128), "f"),
        "c": np.zeros((1, 1, 128), "f"),
    }

    def speed(device):
        model = session(device, True)
        expected = model.run(None, x)[0]
        t = time.monotonic()
        for _ in range(3):
            model.run(None, x)
        ms = round(1000 * (time.monotonic() - t) / 3, 2)
        p = Path(model.end_profiling())
        events = json.loads(p.read_text(encoding="utf8"))
        p.unlink()
        if device == "gpu":
            if not any(
                e.get("args", {}).get("provider") == "DmlExecutionProvider"
                for e in events
            ):
                raise RuntimeError("No graph nodes ran on the GPU")
        return ms, expected

    cpu, a = speed("cpu")
    gpu, b = speed("gpu")
    if not np.isfinite(b).all() or np.max(np.abs(a - b)) > 0.02:
        raise RuntimeError("GPU accuracy check failed")
    return dict(cpu=cpu, gpu=gpu)


def analyse(x, config, tmp, send, progress):
    import subprocess

    from analysis import vad

    selected = config.get("device", "auto")
    score = config.get("score")

    def run(arg, timeout):
        return subprocess.run(
            [sys.executable, "-B", str(Path(__file__).resolve()), arg],
            cwd=tmp,
            capture_output=True,
            creationflags=0x08000000,
            check=True,
            timeout=timeout,
        ).stdout

    note = ""
    if selected != "cpu":
        try:
            if not score:
                send(progress=15, message="Testing DirectML and CPU speed")
                score = json.loads(run("probe", 55))
                send(score=score)
            if selected == "gpu" or score["gpu"] < score["cpu"] * 0.98:
                send(deviceName="DirectML GPU")
                # A separate process lets us recover even from a graphics driver crash.
                send(progress=16, message="Detecting speech on your GPU")
                run("infer", max(80, len(x) / 16000 * 0.25))
                p = np.load(tmp / "speech.npy", allow_pickle=False)
                if not np.isfinite(p).all() or len(p) != (len(x) + 511) // 512:
                    raise ValueError()
                progress(1)
                return p
        except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError):
            note = "GPU unavailable. Using CPU."
    send(deviceName="CPU", deviceNote=note)
    return vad(x, progress)


if __name__ == "__main__":
    if "infer" in sys.argv:
        from analysis import vad

        x = np.memmap("analysis.raw", "<f4", "r")
        np.save("speech.npy", vad(x, lambda f: None, "gpu"))
    else:
        print(json.dumps(probe()))
