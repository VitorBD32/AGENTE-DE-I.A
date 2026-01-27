# Arquitetura do Projeto (ASCII)

Este documento descreve a arquitetura do Agente de IA (MVP) em formato ASCII para documentação e apresentação.

Descrição

Diagrama que mostra o fluxo principal: entrada (CLI / API) → ingestão e pré-processamento → NLP/segmentação → embeddings/índice vetorial → modelo (LLM local) → pipelines de saída → persistência/artefatos → infraestrutura de suporte.

```text
                         +----------------------+                         
                         | Usuário / Cliente    |                         
                         | (CLI / API)          |                         
                         +----------+-----------+                         
                                    |                                      
                 +------------------v------------------+                   
                 | Interface / Entradas                 |                   
                 | - app/api.py (FastAPI)               |                   
                 | - app/main.py (CLI)                  |                   
                 +------------------+------------------+                   
                                    |                                      
                                    v                                      
                 +--------------------------------------+                 
                 | Orquestrador / Pipeline (app/)      |                 
                 | - app/pipelines/*                    |                 
                 | - coordena ingestão → processamento  |                 
                 +------------------+-------------------+                 
                                    |                                      
            +-----------------------+------------------------+            
            |                                                |            
            v                                                v            
  +----------------------+                          +----------------------+ 
  | Pré-processamento    |                          | NLP & Chunking       | 
  | (PDF → texto)        |                          | - tokenização,       | 
  | - pdfplumber / mupdf |                          |   segmentação, cache | 
  | - pytesseract (OCR)  |                          | - app/utils/, text_cache |
  +----------+-----------+                          +----------+-----------+ 
             |                                                |            
             v                                                v            
       +--------------------------------------------------------------+   
       | Embeddings & Index (Vector DB)                               |   
       | - sentence-transformers → embeddings                          |   
       | - faiss-cpu (index de busca semântica)                        |   
       +----------------------+---------------------------------------+   
                              |                                           
                              v                                           
       +--------------------------------------------------------------+   
       | Gerenciador de Modelos / LLM                                  |   
       | - modelo local (models/modelo.gguf)                           |   
       | - uso via llama-cpp-python / huggingface_hub                  |   
       +----------------------+---------------------------------------+   
                              |                                           
                              v                                           
       +--------------------------------------------------------------+   
       | Pipelines de Saída / Tarefas                                  |   
       | - sumarização, extração de conceitos, quizzes, flashcards     |   
       | - implementado em app/pipelines/*                             |   
       +----------------------+---------------------------------------+   
                              |                                           
                              v                                           
       +--------------------------------------------------------------+   
       | Persistência & Artefatos                                      |   
       | - outputs/ (json, caches, imagens)                            |   
       | - text_cache/, models/, images/                               |   
       +----------------------+---------------------------------------+   
                              |                                           
                              v                                           
       +--------------------------------------------------------------+   
       | Infra & Suporte                                               |   
       | - Dockerfile, requirements.txt, scripts/, tests/, docs/       |   
       +--------------------------------------------------------------+   
```

Mapeamento dos arquivos principais

- app/api.py: aplicação FastAPI (endpoints, ex.: POST /ingest).
- app/main.py: entrada CLI para execução de pipelines.
- app/pipelines/: pipelines de ingestão e geração de artefatos (resumos, quizzes, flashcards).
- app/models/: definição/gerência de prompts e integração com LLM.
- app/utils/: utilitários (pré-processamento, cache, helpers).
- models/: modelos locais (GGUF) e artefatos de ML.
- outputs/: resultados gerados, caches e arquivos de saída.
- docs/: documentação do projeto (arquivo atual).

Como executar (exemplos)

- Criar ambiente e instalar dependências:
  ```powershell
  py -m venv .venv
  .venv\Scripts\activate
  pip install -r requirements.txt
  ```

- Rodar pipeline via CLI (exemplo):
  ```powershell
  python -m app.main ingest path\to\document.pdf
  ```

- Rodar API (FastAPI + Uvicorn):
  ```powershell
  uvicorn app.api:app --reload --port 8000
  # POST /ingest com multipart/form-data (PDF)
  ```

Observações

- O fluxo é modular: é possível trocar o backend de embeddings (p.ex. outro provedor) ou o LLM (modelo remoto ou local) sem alterar a maior parte das etapas de ingestão e pipelines.
- Este arquivo serve como referência para apresentação ao orientador e documentação do TCC.
