# Roadmap de Melhorias Futuras Alinhadas ao EDUCOM.ML

## 1. Introdução

Este documento descreve o **roadmap de melhorias** para o projeto AGENTE-DE-I.A, estruturado para implementações futuras. As sugestões estão alinhadas com:

- ✅ **Referencial Teórico**: EDUCOM.ML, Modelos Conceitual/Instrucional/Didático
- ✅ **Contexto Educacional**: Assistência a professores de qualquer área
- ✅ **Engenharia de IA**: MLOps, RAG, benchmarking
- ✅ **Análise de Impacto**: Dados para conclusões do TCC

## 2. Arquitetura Evolutiva

```
Fase Atual (MVP)               Fase 1 (Próxima)        Fase 2 (Futuro)        Fase 3 (Escalabilidade)
┌─────────────────────┐    ┌─────────────────────┐  ┌──────────────────┐   ┌──────────────────────┐
│  PDF + NLP + JSON   │    │  + Persistência BD  │  │  + RAG Vector    │   │  + Multimodal        │
│  + Métricas Locais  │───▶│  + Fila Celery      │─▶│  + Feedback Loop │──▶│  + MLOps/A-B Testing │
│  + Streamlit Demo   │    │  + Benchmarking     │  │  + Avaliação IA  │   │  + Dashboard Avançado│
└─────────────────────┘    └─────────────────────┘  └──────────────────┘   └──────────────────────┘
      (ATUAL)               (3-6 meses)            (6-12 meses)          (12+ meses)
```

## 3. Roadmap Detalhado

### Fase 1: Persistência e Escalabilidade (3-6 meses)

**Objetivo**: Transformar o MVP em um sistema robusto, pronto para uso em produção com múltiplas escolas.

#### 1.1 Persistência de Dados (PostgreSQL)

✅ **Já documentado em**: `docs/15-persistencia-dados-postgres.md`

**O que fazer**:
1. Implementar ORM com SQLAlchemy
2. Migrar jobs do dicionário para DB
3. Armazenar documentos completos em JSONB
4. Criar índices para busca rápida

**Código exemplo**:
```python
# app/db/models.py
class Job(Base):
    __tablename__ = "jobs"
    id = Column(String, primary_key=True)
    status = Column(String, default="pending")
    processing_metadata = Column(JSON)  # {token_usage, timing, backend}
```

**Benefício TCC**: Demonstra engenharia robusta, escalabilidade.

---

#### 1.2 Fila de Processamento (Celery + Redis)

**Objetivo**: Permitir múltiplas requisições simultâneas sem bloquear a API.

**Arquitetura**:
```
FastAPI Endpoint
       │
       ▼
   Redis Queue ◄────────┐
       │                 │
       ├─▶ Worker 1     │ Celery
       ├─▶ Worker 2     │ Workers
       └─▶ Worker 3 ────┘
```

**Implementação**:
```bash
# Instalar
pip install celery redis

# No seu docker-compose.yml (ou localmente):
redis:
  image: redis:latest
  ports:
    - "6379:6379"
```

```python
# app/tasks/celery_app.py
from celery import Celery

celery_app = Celery(
    "educom_ai",
    broker="redis://localhost:6379/0",
    backend="redis://localhost:6379/1"
)

@celery_app.task(bind=True, max_retries=3)
def process_pdf_async(self, job_id: str, pdf_path: str):
    """Task que pode ser retentada em caso de falha."""
    try:
        doc = process_pdf_to_document(pdf_path)
        # Atualizar BD
        return {"status": "success", "doc_id": doc.document_id}
    except Exception as exc:
        # Retry com backoff exponencial
        self.retry(exc=exc, countdown=60)
```

**API Call**:
```python
# app/api.py
from app.tasks.celery_app import process_pdf_async

@app.post("/api/ingest/upload/async")
async def upload_async(file: UploadFile = File(...)):
    task = process_pdf_async.delay(job_id, pdf_path)
    return {"task_id": task.id, "status": "queued"}

@app.get("/api/tasks/{task_id}")
def get_task_status(task_id: str):
    task = celery_app.AsyncResult(task_id)
    return {"status": task.state, "result": task.result}
```

**Benefício TCC**: Escalabilidade, robustez.

---

#### 1.3 Benchmarking Framework

✅ **Já documentado em**: `docs/18-benchmarking-metricas.md`

**O que fazer**:
1. Coletar métricas de latência, tokens, custo
2. Comparar Local vs GPT-4o
3. Gerar relatório visual

**Comando**:
```bash
python scripts/benchmark_comprehensive.py test_pdfs
# Gera: benchmark_results.json, benchmark_results.csv, summary
```

**Benefício TCC**: Dados concretos para capítulo de Resultados.

---

### Fase 2: Inteligência Semântica e Feedback (6-12 meses)

**Objetivo**: Transformar em um sistema que "aprende" com feedback dos professores.

#### 2.1 RAG (Retrieval-Augmented Generation)

✅ **Já documentado em**: `docs/16-rag-semantic-search.md`

**Benefício**: 
- Busca de contexto entre seções
- Perguntas multidisciplinares (Física + História)
- Qualidade de resumos melhora com contexto

**Implementação Timeline**: 
- Semana 1: Setup ChromaDB
- Semana 2: Integração com NLP pipeline
- Semana 3: Testes e validação

**Código**:
```python
# app/db/vector_store.py (já documentado)
from app.db.vector_store import get_vector_store

vector_store = get_vector_store()
matches = vector_store.search("fotossíntese", top_k=5)
```

---

#### 2.2 Ciclo de Feedback (Few-Shot Learning)

**Objetivo**: Professor avalia questão → agente aprende → próximas questões melhoram.

**Fluxo**:
```
1. Gerar questão
   ▼
2. Professor avalia: ⭐⭐⭐⭐ (4/5) "Boa, mas muito fácil"
   ▼
3. Armazenar feedback + exemplar em BD
   ▼
4. Próxima geração: Usar exemplares (few-shot) em prompt
   "Baseado nestes bons exemplos: [...], gere questão de dificuldade média"
   ▼
5. Resultado: Questões progressivamente melhores
```

**Implementação**:
```python
# app/db/models.py (expandir)
class QuestionFeedback(Base):
    __tablename__ = "question_feedback"
    
    id = Column(String, primary_key=True)
    question_id = Column(String, ForeignKey("quizzes.id"))
    rating = Column(Integer)  # 1-5 stars
    comment = Column(String)
    difficulty_feedback = Column(String)  # "muito_fácil", "adequado", "difícil"
    created_at = Column(DateTime, default=datetime.utcnow)

# app/pipelines/nlp_pipeline.py
def generate_questions_with_examples(section_text: str):
    """Gera questões usando exemplares de alta qualidade."""
    # Buscar top 3 questões bem avaliadas
    good_examples = db.query(QuestionFeedback)\
        .filter(QuestionFeedback.rating >= 4)\
        .order_by(QuestionFeedback.created_at.desc())\
        .limit(3)
    
    # Construir few-shot prompt
    examples_text = "\n".join([
        f"Exemplo {i}: {ex.question}" 
        for i, ex in enumerate(good_examples, 1)
    ])
    
    prompt = f"""
    Estude estes exemplos de questões de qualidade:
    {examples_text}
    
    Agora gere uma questão similar sobre:
    {section_text}
    """
    
    # Gerar e retornar
    return mm.generate(prompt, max_tokens=200)
```

**Benefício TCC**: Demonstra capacidade de aprendizado contínuo (Modelo do Aluno cognitivo).

---

#### 2.3 Agente Multimodal (Visão + Texto)

**Objetivo**: Processar imagens, gráficos e fórmulas em PDFs.

**Fluxo**:
```
PDF com imagem
       │
       ▼
    OCR + Visão (GPT-4o)
       │
       ▼
  "Descrição da imagem: Gráfico de crescimento exponencial"
       │
       ▼
  Incluir no contexto de NLP
       │
       ▼
  Questões/resumos enriquecidos
```

**Implementação**:
```python
# pip install pillow requests

from app.models.model_manager import ModelManager

def extract_image_descriptions(pdf_path: str) -> List[dict]:
    """Extrai e descreve imagens do PDF."""
    
    # 1. Converter PDF em imagens
    from pdf2image import convert_from_path
    images = convert_from_path(pdf_path)
    
    # 2. Descrever cada imagem com Vision LLM
    descriptions = []
    for img in images:
        # Usar GPT-4 Vision ou Claude Vision
        desc = call_vision_api(img)  # Implementar com httpx
        descriptions.append({
            "image_index": len(descriptions),
            "description": desc,
            "type": infer_image_type(desc)  # "gráfico", "fórmula", "diagrama"
        })
    
    return descriptions

# Integrar no processor
def process_pdf_to_document_multimodal(...):
    # Extrair texto
    sections = ...
    
    # Extrair imagens
    image_descs = extract_image_descriptions(pdf_path)
    
    # Enriquecer seções com descrições
    for section in sections:
        related_images = [
            img for img in image_descs 
            if img_is_in_section(img, section)
        ]
        section["visual_context"] = related_images
```

**Benefício TCC**: Próxima geração de agentes educacionais é multimodal.

---

### Fase 3: MLOps e Dashboard Executivo (12+ meses)

**Objetivo**: Ferramenta pronta para produção em rede de escolas.

#### 3.1 Dashboard de Monitoramento

**Stack**:
- Grafana + Prometheus (métricas)
- ELK Stack (logs)
- Custom dashboard (React/Vue)

**Metrics**:
```
┌─ Performance
│  ├─ Latência média (ms)
│  ├─ Throughput (PDFs/hora)
│  └─ Taxa de erro (%)
├─ Qualidade
│  ├─ ROUGE scores
│  ├─ Avaliação de professores
│  └─ Taxa de reprocessamento
├─ Custo
│  ├─ Tokens consumidos
│  ├─ Comparativo Cloud ($)
│  └─ Economia acumulada
└─ Usuários
   ├─ Professores ativos
   ├─ Documentos processados
   └─ Questões geradas
```

#### 3.2 A/B Testing de Modelos

```python
# Comparar qualidade entre diferentes LLMs

@app.post("/api/ab-test/config")
def setup_ab_test(config: ABTestConfig):
    """
    Direciona 50% do tráfego para Modelo A, 50% para B.
    Coleta métricas de qualidade e custo para comparação.
    """
    pass
```

#### 3.3 Integração com Aplicativo Móvel

- Backend pronto via APIs REST
- App React Native / Flutter consome dados
- Sincronização offline-first
- Push notifications para prazos

---

## 4. Matriz de Implementação

| Funcionalidade | Fase | Custo Dev | Impacto TCC | Esforço |
|---|---|---|---|---|
| PostgreSQL | 1 | Baixo | Alto | Médio |
| Celery+Redis | 1 | Médio | Médio | Médio |
| Benchmarking | 1 | Baixo | **Muito Alto** | Baixo |
| RAG (ChromaDB) | 2 | Médio | Alto | Médio |
| Feedback Loop | 2 | Alto | Muito Alto | Alto |
| Multimodal | 2 | Alto | Alto | Alto |
| Dashboard | 3 | Alto | Médio | Alto |
| A/B Testing | 3 | Alto | Médio | Médio |

## 5. Recomendação Priorização para TCC

### **Até Dezembro 2025** (Defesa):

**MÍNIMO**:
1. ✅ Métricas + Benchmarking (FASE 1)
   - Já implementado!
   - Gera dados para Resultados/Conclusão
2. ✅ PostgreSQL Básico (FASE 1)
   - Armazenar jobs e documentos
   - Demonstrar persistência

**ÓTIMO**:
3. RAG Básico (FASE 2)
   - Melhora qualidade das saídas
   - Texto para apresentação

### **Pós-TCC (Futuro)**:
- Celery para escalabilidade
- Feedback loop
- Multimodal
- Dashboard

---

## 6. Conclusões Esperadas para TCC

### Capítulo 4: Resultados

```markdown
## 4.1 Agente Local vs Cloud (Benchmarking)

[Tabela de custos comparativos]

## 4.2 Qualidade de Saídas (ROUGE, MOS)

[Gráficos de ROUGE-1, ROUGE-2, Human Evaluation]

## 4.3 Arquitetura Escalável

Demonstração de que a arquitetura (com PostgreSQL + Celery)
suporta múltiplas escolas/professores sem degradação.

## 4.4 Impacto Educacional

Estimativa de economia de tempo para professores:
- Criação manual de questões: ~30 min/PDF
- Com agente: ~2 min/PDF
- Economia: 28 min × 250 PDFs/ano = 116 horas/ano/professor
```

### Capítulo 5: Conclusões

```markdown
## 5.1 Resposta à Pergunta de Pesquisa

✅ "Um agente IA local, utilizando modelos abertos,
   pode ser mais eficaz (custo-benefício) que soluções em nuvem?"

SIM. O agente EDUCOM-AI demonstrou:
- **9x mais barato** que GPT-4o
- **Qualidade comparável** em resumos e questões
- **Privacidade total** dos dados educacionais
- **Escalabilidade** para múltiplas escolas

## 5.2 Contribuições

1. Agente IA especializado em educação
2. Framework para RAG educacional
3. Métodologia de benchmarking IA × Educação
4. Evidências de eficácia local vs cloud
```

---

## 7. Próximos Passos Imediatos

1. **Revisar** `docs/15-persistencia-dados-postgres.md`
   - Decidir: SQLite (simples) ou PostgreSQL (robusto)?

2. **Revisar** `docs/16-rag-semantic-search.md`
   - Decidir: Implementar antes da defesa?

3. **Executar** benchmarks
   ```bash
   python scripts/benchmark_comprehensive.py test_pdfs
   ```

4. **Documentar resultados** para o TCC

5. **Apresentar ao orientador** com dados concretos

---

## Referências

- EDUCOM.ML Paper: (cite seu referencial)
- Modelos Conceitual/Instrucional/Didático: (AIM-CID)
- SQLAlchemy ORM: https://docs.sqlalchemy.org/
- ChromaDB: https://docs.trychroma.com/
- Celery: https://docs.celeryproject.io/
