"""Build the standalone Windows edition from pinned, verified upstream archives."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from urllib.request import urlopen

root = Path(__file__).resolve().parents[1]
cache = Path(os.environ.get("TAKECUT_CACHE", root / ".cache")).resolve()
release = root / "dist"
out = release / "TakeCut"
app = out / "resources/app"
backend = app / "backend"
version = json.loads((root / "package.json").read_text(encoding="utf-8-sig"))["version"]


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(name, url, sha):
    p = cache / name
    if not p.exists():
        part = cache / (name + ".partial")
        print("Fetching", name, flush=True)
        with urlopen(url, timeout=150) as data, part.open("wb") as dst:
            shutil.copyfileobj(data, dst)
        if digest(part) != sha:
            raise ValueError("Unexpected checksum for " + name)
        part.replace(p)
    if digest(p) != sha:
        raise ValueError("Remove stale file " + str(p))
    return p


def wheels():
    req = root / "scripts/requirements.txt"
    match = {
        line.split("sha256:")[1]
        for line in req.read_text().splitlines()
        if line.strip()
    }

    def find():
        return {digest(p): p for p in cache.glob("*.whl")}

    paths = find()
    if not match <= paths.keys():
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "download",
                "--only-binary=:all:",
                "--no-deps",
                "--require-hashes",
                "--dest",
                str(cache),
                "-r",
                str(req),
            ],
            check=True,
        )
        paths = find()
    return [paths[h] for h in sorted(match)]


def sources():
    app.mkdir(parents=True, exist_ok=True)
    for name in ("main.cjs", "preload.cjs", "package.json"):
        shutil.copyfile(root / name, app / name)
    for name in ("assets", "ui", "backend", "licenses"):
        shutil.copytree(
            root / name,
            app / name,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
    compiler = (
        Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    )
    subprocess.run(
        [
            str(compiler),
            "/nologo",
            "/optimize+",
            "/target:exe",
            "/out:" + str(backend / "frames.exe"),
            str(backend / "Frames.cs"),
        ],
        check=True,
    )
    shutil.copyfile(root / "docs/START-HERE.txt", out / "START-HERE.txt")
    shutil.copyfile(root / "README.md",out / "README.md")

def voice_engine():
    target=backend/"voice"
    py=fetch("python312.zip","https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip",
        (root/"scripts/python312.sha256").read_text().strip().lower())
    with zipfile.ZipFile(py) as z:z.extractall(target)
    subprocess.run([sys.executable,"-m","pip","install","--no-compile","--target",str(target),
      "--platform","win_amd64","--python-version","3.12","--implementation","cp","--abi","cp312",
      "--only-binary=:all:","--no-deps","-r",str(root/"scripts/voice.txt")],check=True)
    dest=target/"small"
    dest.mkdir(exist_ok=True)
    for name,sha in {
       'model.bin':'3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671',
       'config.json':'b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828',
       'tokenizer.json':'fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab',
       'vocabulary.txt':'34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913'
    }.items():
        f=fetch("small-"+name,"https://huggingface.co/Systran/faster-whisper-small/resolve/536b0662742c02347bc0e980a01041f333bce120/"+name+"?download=true",sha)
        shutil.copyfile(f,dest/name)


    spec=json.loads((root/"scripts/turbo.json").read_text("utf8"))
    turbo=target/"turbo"
    turbo.mkdir(exist_ok=True)
    for name, sha in spec["files"].items():
        url=f"https://huggingface.co/{spec['repo']}/resolve/{spec['revision']}/{name}?download=true"
        shutil.copyfile(fetch("turbo-"+name,url,sha),turbo/name)


def build():
    if (
        sys.platform != "win32"
        or sys.version_info[:2] != (3, 14)
        or sys.maxsize < 2**32
    ):
        sys.exit("Use Windows x64 with CPython 3.14 x64.")
    if out.exists():
        sys.exit(
            "Please move the previous dist/TakeCut folder or use --refresh to update its app files."
        )
    cache.mkdir(parents=True, exist_ok=True)
    el = fetch(
        "electron.zip",
        "https://github.com/electron/electron/releases/download/v45.8.2/electron-v45.8.2-win32-x64.zip",
        "995589212d0daceb6e37e828dcc565765c343aba9bf2b7acbc4f912c8b1be3b3",
    )
    py = fetch(
        "python.zip",
        "https://www.python.org/ftp/python/3.14.7/python-3.14.7-embed-amd64.zip",
        "d297e5ff019966817ad8502465176139f2d3d840fa4ed84b13bed399a6ab1f15",
    )
    model = fetch(
        "model.zip",
        "https://alphacephei.com/vosk/models/vosk-model-small-hi-0.22.zip",
        "7c50a10866889f0ac21d912c20537a055a597ed09fc1d3e5bcd798f9f0017e48",
    )
    rc = fetch(
        "rcedit.exe",
        "https://github.com/electron/rcedit/releases/download/v2.0.0/rcedit-x64.exe",
        "3e7801db1a5edbec91b49a24a094aad776cb4515488ea5a4ca2289c400eade2a",
    )
    packages = wheels()
    print("Assembling Electron and speech runtime", flush=True)
    with zipfile.ZipFile(el) as archive:
        archive.extractall(out)
    (out / "resources/default_app.asar").unlink(missing_ok=True)
    exe = out / "TakeCut.exe"
    (out / "electron.exe").rename(exe)
    subprocess.run(
        [
            str(rc),
            str(exe),
            "--set-icon",
            str(root / "assets/TakeCut.ico"),
            "--set-version-string",
            "ProductName",
            "TakeCut",
            "--set-version-string",
            "FileDescription",
            "TakeCut Voiceover Studio",
            "--set-version-string",
            "CompanyName",
            "TakeCut",
            "--set-version-string",
            "OriginalFilename",
            "TakeCut.exe",
            "--set-product-version",
            version,
            "--set-file-version",
            version,
        ],
        check=True,
    )
    sources()
    voice_engine()
    runtime = backend / "engine"
    asr = backend / "asr"
    with zipfile.ZipFile(py) as z:
        z.extractall(runtime)
    (runtime / "python314._pth").write_text("python314.zip\n.\n..\n")
    for wheel in packages:
        with zipfile.ZipFile(wheel) as z:
            if wheel.name.startswith("vosk-"):
                asr.mkdir(exist_ok=True)
                for item in z.namelist():
                    if item.endswith(".dll"):
                        (asr / Path(item).name).write_bytes(z.read(item))
            else:
                for item in z.namelist():
                    if not any(k in item for k in ["/tests/", "/test/", "__pycache__"]):
                        z.extract(item, runtime)
    with zipfile.ZipFile(model) as z:
        z.extractall(asr)
    (asr / "vosk-model-small-hi-0.22").rename(asr / "hi")
    shutil.copyfile(root / "scripts/model.conf", asr / "hi/conf/model.conf")
    for path in runtime.rglob("*.pyc"):
        path.unlink()
    print("Ready", exe)


def archive():
    name = release / ("TakeCut-" + version + "-Windows-x64.zip")
    with zipfile.ZipFile(name, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in sorted(out.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                z.write(p, p.relative_to(release))
    with zipfile.ZipFile(name) as z:
        if z.testzip():
            raise IOError("Archive verification failed")
    print(name, digest(name))


if __name__ == "__main__":
    if "--refresh" in sys.argv:
        sources()
    elif "--zip" not in sys.argv:
        build()
    if "--zip" in sys.argv:
        archive()
