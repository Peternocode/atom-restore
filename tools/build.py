#!/usr/bin/env python3
"""Build the single-file smartsnap: a zipapp of src/smartsnap (spec section 8, E.10).

    python3 tools/build.py [OUTPUT]          default OUTPUT: build/smartsnap

The archive is reproducible: entries are sorted and carry a fixed timestamp, so the same source gives
the same bytes (and the same hash in the capture bundle and on the backup disk). Only .py files are
packed; bytecode is never included. Standard library only.
"""
import io
import os
import stat
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import smartsnap  # noqa: E402

PACKAGE = os.path.dirname(os.path.abspath(smartsnap.__file__))
SHEBANG = b"#!/usr/bin/env python3\n"
FIXED_TIME = (2020, 1, 1, 0, 0, 0)
MAIN = ("import sys\n\nfrom %s.cli import main\n\nsys.exit(main())\n" % smartsnap.__name__).encode()


def sources(package: str):
    for dirpath, dirnames, filenames in os.walk(package):
        dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
        for name in sorted(filenames):
            if name.endswith(".py"):
                full = os.path.join(dirpath, name)
                yield full, os.path.relpath(full, os.path.dirname(package))


def build(output: str) -> int:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        def add(arcname: str, data: bytes) -> None:
            info = zipfile.ZipInfo(arcname, FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, data)

        add("__main__.py", MAIN)
        for full, arcname in sources(PACKAGE):
            with open(full, "rb") as fh:
                add(arcname, fh.read())
    os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
    tmp = output + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(SHEBANG + buf.getvalue())
    os.chmod(tmp, 0o755)
    os.replace(tmp, output)
    return os.stat(output)[stat.ST_SIZE]


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "build", smartsnap.NAME)
    size = build(out)
    print("built %s (%d bytes)" % (out, size))
