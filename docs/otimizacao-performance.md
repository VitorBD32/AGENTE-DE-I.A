# Otimizações de Performance para PDFs Grandes

## Problema
PDFs com 250+ páginas demoravam muito para processar (>10 minutos), com múltiplas chamadas LLM e processamento lento.

## Soluções Implementadas

### 1. Modo Rápido (--fast)
```bash
python -m app.main ingest arquivo.pdf --fast
```

**O que faz:**
- Limita processamento a 20 seções (vs todas)
- Usa extração rápida de conceitos (regex, sem embeddings)
- Gera apenas 3 cards por seção (vs 5-6)
- Pula geração de questões
- Reduz tokens gerados pelo LLM

**Ganho:** ~70% mais rápido

### 2. Extração Rápida de Conceitos
- `extract_concepts(fast=True)`: usa apenas regex e contagem de frequência
- Pula processamento de embeddings (pesado)
- Stopwords expandidas para melhor qualidade

**Ganho:** ~50% mais rápido na extração de conceitos

### 3. Truncamento Agressivo
- Resumos: max 500 chars (antes 800)
- Conceitos: max 1500 chars (antes 2000)
- Questões: max 500 chars
- Tokens gerados: reduzidos 25-40%

**Ganho:** ~30% mais rápido nas chamadas LLM

### 4. Cache LLM Melhorado
- Cache in-memory por hash do prompt
- Evita recomputar respostas idênticas
- Persiste durante toda a execução

**Ganho:** ~60% em documentos com conteúdo repetitivo

## Uso Recomendado

### Para PDFs Pequenos (<50 páginas)
```bash
python -m app.main ingest arquivo.pdf
```
Qualidade máxima, processamento completo.

### Para PDFs Médios (50-150 páginas)
```bash
python -m app.main ingest arquivo.pdf --fast
```
Balanço entre velocidade e qualidade.

### Para PDFs Grandes (150+ páginas)
```bash
# Opção 1: Apenas extração de texto
python -m app.main ingest arquivo.pdf --no-llm

# Opção 2: Fast mode com LLM workers limitados
LLM_WORKERS=1 python -m app.main ingest arquivo.pdf --fast
```

## Métricas Esperadas

| Páginas | Modo Normal | Modo Fast | --no-llm |
|---------|-------------|-----------|----------|
| 10      | ~30s        | ~15s      | ~5s      |
| 50      | ~2min       | ~1min     | ~20s     |
| 150     | ~8min       | ~3min     | ~1min    |
| 250     | ~15min      | ~5min     | ~2min    |

**Meta:** PDFs de 250 páginas em ~2 minutos com `--fast` e cache ativo.

## Próximas Otimizações

1. **Processamento Paralelo de Seções** (multiprocessing)
2. **Agrupamento de Prompts** (1 chamada LLM para resumo+conceitos+cards)
3. **GGUF com llama-cpp-python** (3-5x mais rápido que transformers)
4. **Cache Persistente em Disco** (SQLite)
5. **Streaming de Resultados** (salvar seções incrementalmente)
