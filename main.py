"""Entrypoint sandbox make.fun: salin PREDICTED.json ke /output.

Sandbox berjalan tanpa network dan tanpa secret; satu-satunya tugas
program ini adalah menyalin file bind apa adanya (byte-identical,
dijalankan dua kali oleh grader). Strategi live ada di bot.py dan
dijalankan operator di luar sandbox terhadap predicted.gg.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def main() -> int:
    candidates = [Path("/bot/PREDICTED.json"),
                  Path.cwd() / "PREDICTED.json",
                  Path(__file__).resolve().parent / "PREDICTED.json"]
    source = next((p for p in candidates if p.is_file()), None)
    if source is None:
        print("PREDICTED.json tidak ditemukan (jalankan bind.py dulu)",
              file=sys.stderr)
        return 1
    output_dir = Path(os.environ.get("OUTPUT_DIR", "/output"))
    output_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, output_dir / "PREDICTED.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
