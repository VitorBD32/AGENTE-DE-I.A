import os
import pytest

from app.models.model_manager import ModelManager

GGUF = os.path.join(os.path.dirname(__file__), '..', 'models', 'mistral-7b-instruct-v0.1.Q4_0.gguf')
GGUF = os.path.abspath(GGUF)


def test_llama_generate_smoke():
    try:
        import llama_cpp  # type: ignore
    except Exception:
        pytest.skip("llama_cpp not installed")

    if not os.path.exists(GGUF):
        pytest.skip("GGUF model file not found: %s" % GGUF)

    mm = ModelManager(gguf_path=GGUF)
    assert mm._backend == 'llama_cpp'
    out = mm.generate('Olá, diga olá em uma frase curta.', max_tokens=32)
    assert isinstance(out, str) and len(out) > 0
