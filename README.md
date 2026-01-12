# Agente de IA MVP

Este projeto implementa um agente de inteligência artificial para processamento de documentos PDF, extração de conceitos, geração de resumos, quizzes e cards móveis.

## Estrutura do Projeto
- `app/`: Código principal
  - `pipelines/`: Pipelines de processamento
  - `models/`: Modelos de dados e prompts
  - `utils/`: Utilitários
- `docs/`: Documentação
- `tests/`: Testes
- `models/`: Modelos baixados (LLM)

## Como rodar

1. Criar e ativar o ambiente virtual:

```powershell
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

2. Rodar o pipeline via CLI (exemplo):

```powershell
python -m app.main ingest path\to\document.pdf
```

3. Rodar a API (FastAPI + Uvicorn):

```powershell
uvicorn app.api:app --reload --port 8000
# POST /ingest com um arquivo PDF multipart/form-data
```

## VS Code Tasks & Debugging

- Para instalar dependências via task: **Terminal → Run Task → Install dependencies**
- Para rodar testes: **Terminal → Run Task → Run tests**
- Para iniciar a API via task: **Terminal → Run Task → Run API**
- Para tentar compilar `llama-cpp-python` no Windows use a task **Install llama-cpp-python (dev)** (poderá requerer Developer Command Prompt e privilégios de admin).

## CI

A workflow de CI (`.github/workflows/ci.yml`) agora roda em Ubuntu e Windows com cache de pip. No runner Ubuntu tentamos construir `llama-cpp-python` (instalando dependências do sistema); em Windows tentamos também, mas o job não falhará se o build não for possível. Se preferir builds reproduzíveis, considere usar uma imagem Docker com toolchain ou executar a compilação em um runner Linux/WSL.