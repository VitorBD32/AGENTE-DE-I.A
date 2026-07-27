import os
import warnings
from typing import Optional
from app.utils.metrics import record_tokens

# Silenciar avisos comuns e ruidosos do HuggingFace e Transformers no terminal
warnings.filterwarnings("ignore", category=UserWarning, module="transformers")
warnings.filterwarnings("ignore", category=UserWarning, module="huggingface_hub")
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
os.environ["TRANSFORMERS_VERBOSITY"] = "error"

try:
    from llama_cpp import Llama
    _has_llama_cpp = True
except Exception:
    _has_llama_cpp = False

try:
    from transformers import pipeline, set_seed, GenerationConfig
    _has_transformers = True
except Exception:
    _has_transformers = False

class ModelManager:
    """Wrapper to generate text using llama.cpp (if available), Hugging Face Transformers, or mock fallback."""
    def __init__(self, gguf_path: Optional[str]=None, hf_model: str='distilgpt2'):
        self.gguf_path = gguf_path
        self.hf_model = hf_model
        self._backend = None
        self.llm = None
        self.generator = None

        if _has_llama_cpp and gguf_path and os.path.exists(gguf_path):
            try:
                self.llm = Llama(model_path=gguf_path)
                self._backend = 'llama_cpp'
            except Exception:
                self.llm = None

        if self._backend is None and _has_transformers:
            try:
                self.generator = pipeline('text-generation', model=hf_model, device='cpu')
                set_seed(42)
                self._backend = 'transformers'
            except Exception:
                self.generator = None
                self._backend = 'mock'

        if self._backend is None:
            self._backend = 'mock'

    def generate(self, prompt: str, max_tokens: int = 128) -> str:
        """Generate text from the chosen backend."""
        if self._backend == 'llama_cpp' and self.llm:
            try:
                cap_max = min(max_tokens, 256)
                tokens = self.llm.tokenize(prompt.encode('utf-8'))
                out_tokens = []
                for t in self.llm.generate(tokens, temp=0.2, top_p=0.95):
                    out_tokens.append(t)
                    if len(out_tokens) >= cap_max:
                        break
                text_bytes = self.llm.detokenize(out_tokens)
                if isinstance(text_bytes, (bytes, bytearray)):
                    text = text_bytes.decode('utf-8', errors='replace')
                else:
                    text = str(text_bytes)
                
                generated_str = text.strip()
                record_tokens(self._backend, len(tokens), len(out_tokens))
                return generated_str
            except Exception as e:
                print(f"llama_cpp generation failed, falling back: {e}")
                if self.generator is not None:
                    gen_cfg = GenerationConfig(
                        max_new_tokens=min(max_tokens, 150),
                        do_sample=True,
                        temperature=0.7,
                        top_p=0.9,
                        pad_token_id=self.generator.tokenizer.eos_token_id
                    )
                    out = self.generator(
                        prompt,
                        generation_config=gen_cfg,
                        truncation=True
                    )
                    
                    generated_str = out[0]['generated_text'].strip()
                    # estimativa aproximada de tokens para transformers
                    record_tokens('transformers', len(prompt) // 4, len(generated_str) // 4)
                    return generated_str
                return "Processamento de modelo indisponível."
        elif self._backend == 'transformers' and self.generator is not None:
            try:
                # Limitar tamanho do prompt para evitar estourar a janela de 1024 tokens do distilgpt2
                max_prompt_chars = 1500
                safe_prompt = prompt[-max_prompt_chars:] if len(prompt) > max_prompt_chars else prompt
                safe_max_new_tokens = min(max_tokens, 150)
                gen_cfg = GenerationConfig(
                    max_new_tokens=safe_max_new_tokens,
                    do_sample=True,
                    temperature=0.7,
                    top_p=0.9,
                    pad_token_id=self.generator.tokenizer.eos_token_id
                )
                out = self.generator(
                    safe_prompt,
                    generation_config=gen_cfg,
                    truncation=True
                )
                generated_str = out[0]['generated_text'].strip()
                record_tokens('transformers', len(safe_prompt) // 4, len(generated_str) // 4)
                return generated_str
            except Exception as e:
                print(f"transformers generation failed: {e}")
                return "Processamento de modelo indisponível."
        else:
            record_tokens('mock', len(prompt) // 4, 10)
            return "Conteúdo gerado via backend offline/fallback."
