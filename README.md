# Agente de IA para EDUCOM.ML e MDE (TCC)

Este projeto implementa um **Agente de Inteligência Artificial** baseado no metamodelo **EDUCOM.ML**, integrando **Processamento de Linguagem Natural (PLN)**, **Engenharia Dirigida por Modelos (MDE)** e **Retrieval-Augmented Generation (RAG)** para automatizar a geração de aplicativos educacionais móveis (Flutter/Dart).

---

## 🏛️ Arquitetura do Agente de IA

O agente atua em 3 fases complementares:

```
[PDF Didático Bruto]
       │
       ▼
[Fase 0: Ingestão Semântica & Vetorização (pgvector / ChromaDB)]
       │
       ▼
[Fase 1: Modelo Conceitual - MC] ──► Módulos, Conceitos e Relações (part-of, type-of, domínio)
       │
       ▼
[Fase 2: Modelo Instrucional - MI] ──► CDT (Fato, Princípio, Procedimento, Conceito) + 5 a 10 Questões
       │
       ▼
[JSON Tipado Pydantic] ──► [Motor de Transformação MDE] ──► [Aplicativo Mobile Flutter/Dart]
```

### Principais Fases:
- **Fase 0: Ingestão e Vetorização (Motor RAG)**: Segmentação semântica e armazenamento vetorial.
- **Fase 1: Modelo Conceitual (MC)**: Extração do domínio em alto nível, segmentação de módulos e identificação de relações hierárquicas (*part-of*, *type-of*) e de domínio (*implies*, *uses*).
- **Fase 2: Modelo Instrucional (MI)**: Refinamento didático com busca direcionada por conceito, categorização na **Component Display Theory (CDT)** e banco de **5 a 10 questões de avaliação** fundamentadas no texto.

---

## 📁 Estrutura do Projeto

```
app/
  core/
    processor.py            # Orquestrador de processamento
  db/
    vector_store.py         # Gerenciador de vetores (ChromaDB / pgvector)
  models/
    schema.py               # Schemas Pydantic do Metamodelo EDUCOM.ML (MC & MI)
    prompts.py              # Templates de prompts para MC, CDT e Avaliações
  pipelines/
    educom_rag_pipeline.py  # Pipeline oficial EDUCOM.ML (Fases 0, 1 e 2)
    nlp_pipeline.py         # Processamento de linguagem natural e LLM
    pdf_ingest.py           # Ingestão de PDFs e OCR
  api.py                    # API FastAPI
  streamlit_app.py          # Dashboard visual e interface web
docs/                       # Documentação técnica e guias de alinhamento ao TCC
tests/                      # Testes automatizados
```

---

## 🚀 Como Rodar

1. **Ativar o ambiente virtual e instalar dependências**:
```powershell
.venv\Scripts\activate
pip install -r requirements.txt
```

2. **Rodar a API (FastAPI)**:
```powershell
uvicorn app.api:app --reload --port 8000
```

3. **Rodar a Interface Visual (Streamlit)**:
```powershell
streamlit run app/streamlit_app.py
```

4. **Rodar a Suíte de Testes**:
```powershell
pytest
```