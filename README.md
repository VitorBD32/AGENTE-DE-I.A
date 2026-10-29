# Protótipo de Agente de IA para Instanciação Parcial dos Modelos Conceitual e Instrucional do Educom-ML a partir de Documentos PDF

**Trabalho de Conclusão de Curso (TCC)**  
**Instituição:** Universidade Estadual do Piauí (UESPI) — Centro de Tecnologia e Urbanismo (CTU)  
**Curso:** Bacharelado em Ciência da Computação  
**Autor:** Vitor de Brito Cardoso Oliveira  
**Orientador:** Prof. Dr. Marcus Vinicius Ribeiro de Carvalho  
**Ano:** 2026  

---

## 📌 Visão Geral e Delimitação Científica

Este projeto implementa o **Educom-AI** (`EducomRAGPipeline`), uma prova de conceito de agente computacional desenvolvido segundo a metodologia **Design Science Research (DSR)** (Hevner et al., 2004; Peffers et al., 2007). O sistema investiga a conversão automatizada de materiais didáticos em formato PDF em uma representação computável estruturada, independente de plataforma (**JSON-PIM**).

### 🎯 Posicionamento no Framework Educom-ML:
O projeto situa-se estritamente no **Quadrante 2 (Modelagem de Conteúdo)** da arquitetura de referência do Educom-ML (Carvalho, 2021b):

- **Modelo Conceitual (MC):** Instanciação parcial do domínio, módulos de ensino, conceitos atômicos e relações semânticas (`part-of`, `type-of`, `implies`, `uses`).
- **Modelo Instrucional (MI):** Organização pedagógica baseada na **Component Display Theory (CDT)** de Merrill (1983) em quatro categorias (`concept`, `fact`, `procedure`, `principle`) e geração de itens avaliativos com **ancoragem textual obrigatória (`ground_quote`)**.
- **Validação Estrutural:** Contrato de dados rigoroso implementado com **Pydantic** (`EducomPIMDocument`), garantindo conformidade sintática da serialização.

> **⚠️ Delimitação de Escopo (Limites da Prova de Conceito):**  
> Em consonância com o TCC aprovado, este protótipo:
> - **NÃO** instancia o Modelo Didático (MD);
> - **NÃO** modela mídias ou layouts de interface;
> - **NÃO** realiza a transformação para Modelo Específico de Plataforma (PSM) nem gera aplicativos móveis (React Native/Flutter);
> - **NÃO** reivindica a eliminação total de alucinações ou substituição da curadoria pedagógica docente, atuando como ferramenta de apoio operacional.

---

## 🏛️ Arquitetura do Pipeline Educom-AI (4 Etapas Internas)

O fluxo técnico do pipeline é composto por 4 operações integradas:

```mermaid
flowchart TD
    A[Documento PDF Didático] --> B[Etapa 1: Ingestão, Fragmentação e Indexação Vetorial]
    B -->|ChromaDB + Sentence-Transformers all-MiniLM-L6-v2| C[Base Vetorial Contextual]
    C --> D[Etapa 2: Extração Parcial do Modelo Conceitual]
    D -->|Domínio, Módulos, Conceitos e Relações| E[Etapa 3: Geração de Elementos do Modelo Instrucional]
    C -.->|Recuperação top-k e fallback| E
    E -->|CDT Merrill + Quizzes com Citação Literal ground_quote| F[Etapa 4: Consolidação e Validação Estrutural]
    F -->|Pydantic: EducomPIMDocument| G[(JSON-PIM Parcial)]
```

1. **Etapa 1 — Ingestão, Fragmentação e Indexação Vetorial:**  
   Segmentação do documento com sobreposição de blocos (`chunk_size=180`, `chunk_overlap=40`) e vetorização densa com `all-MiniLM-L6-v2` (384 dimensões), persistidos no **ChromaDB**.
2. **Etapa 2 — Extração Parcial do Modelo Conceitual (MC):**  
   Identificação do domínio temático, divisão em módulos concisos e extração de conceitos atômicos e relações semânticas direcionadas.
3. **Etapa 3 — Geração de Elementos do Modelo Instrucional (MI):**  
   Categorização instrucional segundo Merrill (1983) e criação de questões de avaliação vinculadas a citações literais extraídas do PDF para rastreabilidade e mitigação de alucinações.
4. **Etapa 4 — Consolidação e Validação Estrutural do JSON:**  
   Serialização no objeto raiz `EducomPIMDocument`, organizado em três nós fundamentais: `metadata`, `conceptual_model` e `instructional_model`.

---

## 📊 Estrutura do JSON-PIM Produzido

```json
{
  "metadata": {
    "structured": true,
    "token_usage": { "total_tokens": 13570, "llm_calls": 15 },
    "rag_chunks_created": 190,
    "source_file": "documento_didatico.pdf"
  },
  "conceptual_model": {
    "domain": { "domain_id": "d_01", "name_domain": "Tecnologias Educacionais" },
    "modules": [
      {
        "id": "sec_0",
        "title": "Introdução e M-Learning",
        "concepts": [
          { "id": "c_0", "name": "Tecnologia móvel", "description": "..." }
        ]
      }
    ],
    "relationships": [
      { "source": "c_0", "target": "c_1", "type": "part-of" }
    ]
  },
  "instructional_model": {
    "cdt_cards": [
      {
        "id": "card_c_0",
        "concept_id": "c_0",
        "category": "concept",
        "title": "Conceito: Tecnologia móvel",
        "content": "Definição do uso de dispositivos móveis na educação...",
        "explanatory": "Detalhamento e contextualização teórica...",
        "exploratory": "Como a mobilidade afeta o engajamento discente?"
      }
    ],
    "quizzes": [
      {
        "id": "quiz_sec_0_0",
        "module_id": "sec_0",
        "question": "Segundo o trecho, em que contexto ocorre o uso da tecnologia móvel?",
        "options": [
          "A) No processo de ensino e aprendizagem.",
          "B) Exclusivamente no suporte de TI.",
          "C) Em rotinas meramente administrativas.",
          "D) Em nenhuma das anteriores."
        ],
        "correct_answer": "A",
        "ground_quote": "Um exemplo dessa evolução tecnológica é o uso da tecnologia móvel no processo de ensino e aprendizagem.",
        "justification": "Baseia-se diretamente no documento: \"Um exemplo dessa evolução tecnológica...\""
      }
    ]
  }
}
```

---

## 📁 Estrutura do Repositório

```
├── app/
│   ├── core/               # Orquestrador e memória do agente
│   ├── db/                 # Gerenciamento de vetores (ChromaDB) e persistência
│   ├── models/
│   │   ├── schema.py       # Esquemas Pydantic do PIM Educom-ML (EducomPIMDocument)
│   │   └── prompts.py      # Prompts formais para MC, CDT de Merrill e Quizzes
│   ├── pipelines/
│   │   ├── educom_rag_pipeline.py  # Pipeline oficial do TCC (Fases 0 a 4)
│   │   ├── pdf_ingest.py           # Ingestão de PDF e tratamento de texto
│   │   └── nlp_pipeline.py         # Rotinas de NLP, clustering e chamadas LLM
│   ├── api.py              # API FastAPI com endpoints /ingest/pim e /metrics
│   └── streamlit_app.py    # Interface gráfica exploratória para demonstração
├── docs/                   # Documentação técnica e relatórios de auditoria
├── outputs/                # Artefatos JSON gerados nas demonstrações
├── tests/                  # Suíte de testes automatizados (pytest)
│   └── test_educom_rag_pipeline.py  # Testes do contrato Educom-ML PIM
└── requirements.txt        # Dependências do projeto
```

---

## 🚀 Como Executar

### 1. Configurar o Ambiente Virtual e Dependências
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Executar a Suíte de Testes Automatizados
```powershell
python -m pytest tests/test_educom_rag_pipeline.py -v
```

### 3. Executar a API (FastAPI)
```powershell
uvicorn app.api:app --reload --port 8000
```
*Acesse a documentação interativa OpenAPI em: `http://localhost:8000/docs`.*  
*Endpoint principal de geração do PIM: `POST /ingest/pim`.*

### 4. Executar a Interface Visual (Streamlit)
```powershell
streamlit run app/streamlit_app.py
```

---

## 🎓 Referências Fundamentais do Trabalho

- **CARVALHO, M. V. R. de.** *Uma abordagem de modelagem de conteúdo educacional para plataforma de aprendizagem móvel baseada na engenharia dirigida por modelos.* Tese (Doutorado) — ICMC/USP, São Carlos, 2021.
- **HEVNER, A. R. et al.** Design science in information systems research. *MIS Quarterly*, p. 75–105, 2004.
- **LEWIS, P. et al.** Retrieval-augmented generation for knowledge-intensive nlp tasks. *NeurIPS*, 2020.
- **MERRILL, M. D.** Component Display Theory. In: *Instructional-design theories and models*, p. 279–333, 1983.
- **PEFFERS, K. et al.** A design science research methodology for information systems research. *JMIS*, v. 24, n. 3, p. 45–77, 2007.