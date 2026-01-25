# Fases 2–4: Planejamento técnico e melhorias (NLP → JSON → Instanciação)

Resumo
- Objetivo: organizar e melhorar o processamento do PDF (Fase 1 concluída), executar Fase 2 (NLP semântico), Fase 3 (transformação para JSON hierárquico — metamodelo AIM‑CID) e Fase 4 (instanciação e adaptação didática).

Principais problemas detectados (acao imediata)
- Ruído OCR: tabs e quebras estranhas — aplicar limpeza e normalização antes do NLP.
- Perguntas/quiz muito vagas: usar prompts estruturados + validação automática de coerência resposta↔pergunta.
- Estruturação: títulos/subtítulos e intervalos de página inconsistentes — reforçar detecção de títulos.

Fase 2 — Processamento NLP (segmentação, sumarização, conceitos)
- Objetivo: transformar blocos de texto em conteúdo semântico e enxuto.
- Passos técnicos:
  1. Limpeza pré-NLP: remover tabs extras, normalizar espaços, corrigir encodings, manter mapeamento (page, offset).
  2. Segmentação semântica: detectar títulos/subtítulos e delimitar seções (regras heurísticas + fallback LLM):
     - heurísticas: fonte/estilo + padrão de quebra + comprimento de linha;
     - fallback: prompt ao LLM pedindo boundaries quando heurística falhar.
  3. Sumarização: gerar 2 saídas por seção — (a) resumo objetivo (1–3 frases) e (b) pontos-chave (bullets).
     - modelos: T5/BART/Pegasus ou LLM local (ajustar temperatura, max tokens, chunking).
  4. Extração de conceitos e relações:
     - keywords: KeyBERT / YAKE / RAKE;
     - NER: spaCy (pt) para entidades e tipos;
     - embeddings (sentence-transformers) + clustering para agrupar termos relacionados;
     - gerar pares conceito → definição curta (prompt+evidence).
  5. Geração de artefatos instrucionais:
     - Learning objectives (usar verbos de Bloom via prompts);
     - Activities / avaliações (pequenas tarefas + quizzes gerados a partir do conteúdo);
     - Mobile cards: regra de transformação (ex.: 20–40 palavras por card).

Ferramentas e parâmetros sugeridos
- limpeza: heurísticas Python (regex) + regras de normalização em `app/pipelines/pdf_ingest*.py`.
- NER / keywords: `spaCy` (pt), `KeyBERT`.
- embeddings: `sentence-transformers` (all-MiniLM) para similaridade e clustering.
- summarization: testar local LLMs (gguf) ou HuggingFace pipelines.
- checkpoints: auditar amostras (ex.: 50 seções) e ajustar comprimento/temperature.

Qualidade de quizzes e validação
- Gerar quiz candidates via LLM, depois validar coerência:
  - extrair a resposta esperada do texto (span extraction) e verificar que o quiz correta–resposta tem alta similaridade semântica;
  - regras: eliminar perguntas cuja resposta não aparece no texto (ou confiança baixa);
  - normalizar opções (uma correta, 3 distratores plausíveis gerados por LLM com controle de dificuldade).

Fase 3 — Transformação para JSON hierárquico (metamodelo AIM‑CID)
- Objetivo: mapear saídas da Fase 2 para um JSON validado (AIM‑CID).
- Definições essenciais (exemplo resumido):
  - Document { id, title, metadata, sections[] }
  - Section { id, title, page_range, summary, learning_objectives[], concepts[], mobile_cards[], quizzes[], processed_content, provenance }
  - Concept { id, term, definition, examples[] }
  - LearningObjective { id, text, bloom_level }
  - MobileCard { id, type, title, content, est_read_time_sec }

- Requisitos do mapper:
  1. Recebe blocos + metadados (page, offsets) → cria `sections[]` com `provenance` por item.
  2. Valida saída contra `JSON Schema` (incluir validação estrita em pipeline).
  3. Versionamento: incluir `created_at`, `version` e `source_refs` (page/offset/file-hash).

Exemplo curto de JSON Schema (colocar versão final em arquivo separado se desejar):
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "type": "object",
  "required": ["document_id","title","sections"],
  "properties": {
    "document_id": {"type":"string"},
    "title": {"type":"string"},
    "metadata": {"type":"object"},
    "sections": {"type":"array"}
  }
}
```

Fase 4 — Instanciação dos modelos AIM‑CID e adaptação didática
- Objetivo: gerar objetos de domínio (Python) a partir do JSON e aplicar regras instrucionais.
- Passos:
  - Criar Pydantic models (`app/models/schema.py` ou nova subclasse) para validação e tipagem.
  - Implementar mapper → instância (Model Instantiation) em `app/models/model_manager.py`.
  - Regras instrucionais automáticas: sequenciamento, estimativa de tempo, recomendações (ADDIE/Gagné templates).
  - Adaptação mobile: função que transforma `Section` em N cards (configurável por nível e tempo).

Plano de implementação (priorizado)
1. Documentação e JSON Schema (este arquivo + schema separado) — já criado aqui.
2. Limpeza OCR e normalização (pré-NLP) — atualizar `app/pipelines/pdf_ingest.py`/`pdf_ingest_layout.py`.
3. Segmentar e sumarizar: melhorar `app/pipelines/nlp_pipeline.py` com summarization + concept extraction.
4. Implementar mapper e JSON Schema validation (pydantic + jsonschema).
5. Gerar e validar quizzes melhorados (pipeline de geração + verificação por evidência).
6. Tests: criar casos em `tests/` (unit e integration) para cada etapa crítica.

Arquivos que serão mais impactados
- [app/pipelines/nlp_pipeline.py](app/pipelines/nlp_pipeline.py)
- [app/pipelines/pdf_ingest.py](app/pipelines/pdf_ingest.py)
- [app/models/schema.py](app/models/schema.py)
- [app/models/model_manager.py](app/models/model_manager.py)
- [tests/]: adicionar testes para segmentação, summarization, mapper, schema validation

Critérios de aceitação mínimos
- Sections extraídas com page_range e provenance preenchidos.
- Para amostra de 50 seções: resumo < 3 frases + listagem de 3–8 conceitos relevantes com definições.
- Quizzes: ao menos 1 quiz válido por seção com verificação automática de resposta.
- JSON final válido segundo schema e contendo `created_at` e `version`.

Próximos passos sugeridos (se concordar)
- Priorizar ajuste da limpeza OCR e heurísticas de segmentação (trecho rápido de trabalho: 1–2 dias).
- Implementar pipeline de summarization e gerar amostra de 20 seções para revisão.
- Após validação do formato desejado, implementar mapper e testes automáticos.

Onde está a documentação criada
- Documento criado: [docs/07-fase-2-3-4-planejamento.md](docs/07-fase-2-3-4-planejamento.md)

Se quiser, eu já implemento a etapa 1 (limpeza OCR + pequenas mudanças em `app/pipelines/pdf_ingest.py`) e gero uma amostra processada para revisão.

## Status da Implementação ✅

### ✅ Fase 1 Melhorada: Limpeza OCR
- **Implementado**: Função `clean_ocr_text()` em `pdf_ingest.py`
- **Funcionalidades**: Remove tabs, normaliza espaços, limpa quebras de linha excessivas
- **Integração**: Aplicada em todos os caminhos de extração de texto
- **Testado**: Validação com sample de texto OCR mostra limpeza efetiva

### ✅ Fase 2: Processamento NLP Aprimorado
- **Segmentação**: Função `segment_text_from_blocks()` melhorada com heurísticas de detecção de títulos
- **Extração de Conceitos**: Algoritmo aprimorado usando embeddings + clustering semântico
- **Sumarização**: Prompt estruturado para resumos com bullets e conceitos principais
- **Geração de Quizzes**: Sistema melhorado com validação, múltipla escolha + dissertativas, justificativas
- **Testado**: Componentes individuais validados com sucesso

### ✅ Fase 3: Mapeamento JSON AIM-CID
- **Schema Pydantic**: Expandido com classes `Concept`, `LearningObjective`, `MobileCard`, `Quiz`, `Section`, `Document`
- **DocumentMapper**: Classe completa para transformar dados processados em objetos validados
- **Validação**: JSON schema compliance com campos obrigatórios e tipos
- **Testado**: Mapeamento de seções e conceitos funcionando

### ✅ Fase 4: Instanciação e Validação
- **Modelos Pydantic**: Com descrições detalhadas e validação automática
- **Relações**: Conceitos ligados a objetivos de aprendizagem, quizzes e cards
- **Serialização**: Suporte a JSON com encoders para datetime
- **Testado**: Criação e validação de documentos completos

### 📋 Testes e Validação
- **Arquivo de teste**: `tests/test_pipeline_integration.py` criado para validação completa
- **Componentes testados**: Limpeza OCR, extração de conceitos, detecção de títulos, mapeamento
- **Status**: Todos os componentes principais funcionando ✅

### 🎯 Melhorias Implementadas
1. **Texto limpo**: Eliminação de ruído OCR (tabs, espaços irregulares)
2. **Segmentação inteligente**: Detecção de títulos por fonte, padrões e heurísticas
3. **Conceitos relevantes**: Extração baseada em embeddings e centralidade semântica
4. **Resumos estruturados**: Com bullets e conceitos principais
5. **Quizzes específicos**: Com validação e justificativas detalhadas
6. **Schema AIM-CID**: Mapeamento completo para metamodelo educacional

### 📈 Próximos Passos
- Integrar pipeline completo em `app/api.py` para processamento end-to-end
- Adicionar testes automatizados em `tests/`
- Otimizar performance para documentos grandes
- Implementar cache inteligente para evitar reprocessamento

— Implementação concluída com sucesso! 🎉
