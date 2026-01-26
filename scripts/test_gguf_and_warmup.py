"""Test local GGUF model warmup and a sample generation.

Usage:
  python scripts/test_gguf_and_warmup.py [path/to/model.gguf]

If no path is provided, the script searches `models/` and `app/models/` for files ending with `.gguf`.
"""
import os
import sys
import time
from pathlib import Path

from app.models.model_manager import ModelManager


def find_gguf(provided: str = None):
    if provided:
        p = Path(provided)
        if p.exists():
            return str(p)
        else:
            print(f"Provided path not found: {provided}")
            return None

    candidates = []
    for d in [Path('models'), Path('app/models'), Path.cwd()]:
        if not d.exists():
            continue
        for f in d.glob('**/*.gguf'):
            candidates.append(str(f))
    return candidates[0] if candidates else None


def main():
    arg = sys.argv[1] if len(sys.argv) > 1 else None
    gguf = find_gguf(arg)
    if not gguf:
        print("No .gguf model found in app/models or models. Place your GGUF or pass path as arg.")
        sys.exit(0)

    print(f"Using GGUF: {gguf}")
    os.environ['GGUF_PATH'] = gguf

    mm = ModelManager(gguf_path=gguf)

    print('Initializing backend and warming up...')
    t0 = time.time()
    ok = mm.warmup()
    t1 = time.time()
    print(f"Warmup: {ok} (took {t1-t0:.2f}s)")

    if not ok:
        print("Warmup failed; check logs and model compatibility.")
        sys.exit(2)

    # Short generation test
    t0 = time.time()
    out = mm.generate("Resuma em uma frase: O que é machine learning?", max_tokens=60)
    t1 = time.time()
    print(f"Generation (took {t1-t0:.2f}s):\n{out}")


if __name__ == '__main__':
    main()
