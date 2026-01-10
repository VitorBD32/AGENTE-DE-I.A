# Etapa 0.2 — Escolha e Configuração de LLM Local

Configure um modelo de linguagem local leve para rodar no notebook via VS Code.

## Estratégias:

- **Para CPU apenas**: Use llama.cpp com modelo quantizado (GGML). Baixe um modelo como Mistral-7B-Instruct-v0.1-Q4_0.gguf do Hugging Face.
- **Para GPU (se disponível)**: Use transformers com bitsandbytes para quantização 4-bit.

## Passos:

1. **Instale llama.cpp** (se usando):
   - Clone o repositório: `git clone https://github.com/ggerganov/llama.cpp`
   - Compile: Siga instruções no README (pode precisar de CMake).

2. **Baixe um modelo**:
   - Use Hugging Face CLI: `pip install huggingface_hub` e `huggingface-cli download TheBloke/Mistral-7B-Instruct-v0.1-GGUF mistral-7b-instruct-v0.1.Q4_0.gguf`

3. **Para embeddings**: Instale sentence-transformers/all-MiniLM-L6-v2.

4. **Implemente model_manager.py**: Crie uma classe para chamar o LLM via subprocess ou API Python.