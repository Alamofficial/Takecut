import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
python = root / "dist/TakeCut/resources/app/backend/engine/python.exe"
if not python.exists():
    raise SystemExit("Run python scripts/build.py first.")
subprocess.run([str(python), "-B", str(root / "tests/check.py")], check=True, cwd=root)
