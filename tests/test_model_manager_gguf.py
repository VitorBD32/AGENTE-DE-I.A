import os
import glob
import pytest

from app.models.model_manager import ModelManager


def find_gguf():
    for d in ['models', 'app/models', '.']:
        if not os.path.isdir(d):
            continue
        files = glob.glob(os.path.join(d, '*.gguf'))
        if files:
            return files[0]
    return None


def test_warmup_with_local_gguf():
    gguf = find_gguf()
    if not gguf:
        pytest.skip('No local .gguf model found; skipping GGUF warmup test')

    # Set env var to ensure ModelManager picks it up
    os.environ['GGUF_PATH'] = gguf
    mm = ModelManager(gguf_path=gguf)

    # warmup should return True when llama_cpp + gguf are usable
    warmed = mm.warmup()

    assert warmed is True, "Warmup failed for local GGUF model. Check logs for details."