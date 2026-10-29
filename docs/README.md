# Documentação - Agente de IA MVP

Esta pasta contém os passos para construir o agente de IA sem Docker, usando VS Code.

## Passos Sequenciais:

1. [Preparação do Ambiente](00-preparacao-ambiente.md)
2. [Dependências Iniciais](01-dependencias.md)
3. [LLM Local](02-llm-local.md)
4. [Pipeline MVP](03-pipeline-mvp.md)
5. [Modelos e Prompts](04-modelos-prompts.md)
6. [JSON Schema](05-json-schema.md)
7. [Implementação MVP](06-implementacao-mvp.md)
8. [Arquitetura do Agente (EDUCOM.ML + RAG)](22-agente-revisor-anti-alucinacao.md)
9. [Relatório de Auditoria e Validação TCC](23-relatorio-auditoria-validacao-tcc.md)

## Índice Geral Completo:
Veja o guia detalhado em [INDEX.md](INDEX.md) para alinhamento EDUCOM.ML, benchmarking e TCC.

```
app/
  main.py
  pipelines/
    pdf_ingest.py
    nlp_pipeline.py
    model_manager.py
  models/
    schema.py
  utils/
    storage.py
    cache.py
tests/
requirements.txt
README.md
```

Siga os passos em ordem para montar a estrutura.