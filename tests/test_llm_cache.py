import os
import glob
import shutil

from app.pipelines.nlp_pipeline import summarize_section


def test_llm_cache_file_created(tmp_path, monkeypatch):
    # Use temporary cache path
    cache_base = str(tmp_path / 'llm_cache')
    monkeypatch.setenv('LLM_CACHE_PATH', cache_base)

    # ensure no pre-existing files
    for f in glob.glob(cache_base + '*'):
        try:
            os.remove(f)
        except Exception:
            shutil.rmtree(f, ignore_errors=True)

    # call summarize (causes cache to be written if persist enabled)
    out = summarize_section('Texto de teste para cache persistente. ' * 10)
    # allow shelf to create files
    files = glob.glob(cache_base + '*')
    assert files, "No cache files created; persistent cache may not be enabled or working"
