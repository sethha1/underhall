#!/usr/bin/env bash
# Bygger Underhall-setup-<version>.exe på Linux (kräver python3.12, python3, pip, curl, makensis, zstandard).
# Windows-Python hämtas från conda-forge, Python-paketen som Windows-hjul från PyPI.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); ROOT=$(dirname "$HERE"); W=$(mktemp -d)
PYVER=${PYVER:-3.12}
echo "Arbetsmapp: $W"
curl -sf -o "$W/repo.json.zst" https://conda.anaconda.org/conda-forge/win-64/repodata.json.zst
python3 - "$W" "$PYVER" <<'PY'
import json, sys, io, zipfile, tarfile, subprocess, zstandard
from packaging.version import Version, InvalidVersion
from packaging.specifiers import SpecifierSet
W, PYVER = sys.argv[1], sys.argv[2]
d = json.loads(zstandard.ZstdDecompressor().stream_reader(open(f"{W}/repo.json.zst", "rb")).read())
pk = {**d.get("packages", {}), **d.get("packages.conda", {})}
by = {}
for fn, v in pk.items(): by.setdefault(v["name"], []).append((fn, v))
def V(s):
    try: return Version(s)
    except InvalidVersion: return Version("0")
def ok(v, spec):
    p = spec.split()
    if len(p) == 1: return True
    if len(p) > 2 and v["build"] != p[2] and not (p[2].endswith("*") and v["build"].startswith(p[2][:-1])): return False
    for alt in p[1].split("|"):
        good = True
        for c in filter(None, (x.strip() for x in alt.split(","))):
            if c[0] in "<>=!~":
                try: good &= V(v["version"]) in SpecifierSet(c, prereleases=True)
                except Exception: pass
            elif c.endswith("*"): good &= (v["version"] + ".").startswith(c[:-1]) or v["version"] == c[:-2]
            else: good &= v["version"] == c
        if good: return True
    return False
pys = [x for x in by["python"] if x[1]["version"].startswith(PYVER + ".") and "cpython" in x[1]["build"] and "freethreading" not in x[1]["build"]]
pys.sort(key=lambda kv: (V(kv[1]["version"]), kv[1]["build_number"]))
fn, v = pys[-1]
queue, cons, sel = [f"python {v['version']} {v['build']}"], {}, {}
while queue:
    spec = queue.pop(0); n = spec.split()[0]
    if n.startswith("__") or n == "tzdata": continue
    cons.setdefault(n, []).append(spec)
    c = [x for x in by.get(n, []) if all(ok(x[1], s) for s in cons[n])]
    if not c: raise SystemExit(f"Hittar inget som passar {n}: {cons[n]}")
    c.sort(key=lambda kv: (V(kv[1]["version"]), kv[1]["build_number"], kv[1].get("timestamp", 0)))
    if sel.get(n) == c[-1]: continue
    sel[n] = c[-1]; queue += c[-1][1]["depends"]
for n, (fn, v) in sel.items():
    print("  ", fn)
    data = subprocess.run(["curl", "-sf", f"https://conda.anaconda.org/conda-forge/win-64/{fn}"], capture_output=True, check=True).stdout
    z = zipfile.ZipFile(io.BytesIO(data)); inner = [x for x in z.namelist() if x.startswith("pkg-")][0]
    raw = zstandard.ZstdDecompressor().stream_reader(io.BytesIO(z.read(inner))).read()
    tarfile.open(fileobj=io.BytesIO(raw)).extractall(f"{W}/python", filter="fully_trusted")
PY
cd "$W/python"
cp -n Library/bin/*.dll . 2>/dev/null || true
rm -rf Library include libs Tools info etc Scripts conda-meta Lib/test Lib/idlelib Lib/tkinter Lib/turtledemo Lib/ensurepip Lib/lib2to3 \
  DLLs/_tkinter.pyd DLLs/_test*.pyd DLLs/xxlimited*.pyd DLLs/_ctypes_test.pyd tcl86t.dll tk86t.dll
find . -name "*.pdb" -delete
mkdir -p "$W/whl"
pip download -q --only-binary=:all: --platform win_amd64 --python-version "$PYVER" --implementation cp --abi "cp${PYVER/./}" \
  -d "$W/whl" -r "$ROOT/requirements-windows.txt"
for w in "$W"/whl/*.whl; do python3 -m zipfile -e "$w" Lib/site-packages; done
find . -name __pycache__ -prune -exec rm -rf {} +
mkdir -p "$W/stage" && mv "$W/python" "$W/stage/python"
cp -r "$ROOT/app" "$W/stage/app"; rm -rf "$W/stage/app/__pycache__"
cp "$ROOT/Underhall.pyw" "$HERE/underhall.ico" "$W/stage/"
cp "$W/stage/python/LICENSE_PYTHON.txt" "$W/stage/LICENS.txt"
printf 'Den här mappen är en installerad version av Underhåll.\r\nDin data ligger i %%LOCALAPPDATA%%\\Underhall\\data\r\n' > "$W/stage/installerad.txt"
"$(command -v python$PYVER || command -v python3)" -m compileall -q -j0 "$W/stage/python/Lib" "$W/stage/app" >/dev/null 2>&1 || true
VER=$(grep -o 'VERSION = "[0-9.]*"' "$ROOT/app/main.py" | grep -o '[0-9.]*')
SIZE=$(du -sk "$W/stage" | cut -f1)
mkdir -p "$ROOT/dist"
makensis -V2 -DVERSION="$VER" -DSTAGE="$W/stage" -DSIZE_KB="$SIZE" -DOUTFILE="$ROOT/dist/Underhall-setup-$VER.exe" "$HERE/underhall.nsi"
echo "Klart: $ROOT/dist/Underhall-setup-$VER.exe"
