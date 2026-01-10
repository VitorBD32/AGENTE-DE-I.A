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