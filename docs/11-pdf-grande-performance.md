# PDFs grandes (>200 páginas) — Causas da lentidão e como otimizar

Este documento descreve os motivos pelos quais um PDF com mais de ~200 páginas pode demorar a processar/carregar no projeto, e lista as alterações/configurações mínimas nos arquivos do repositório para melhorar o processamento.

## Resumo rápido

Principais causas de lentidão:
- Extração página-a-página com OCR quando necessário (operação custosa em CPU e I/O).
- Várias chamadas síncronas a LLMs por seção (sumário / conceitos / cards / questões).
- Processamento e criação de grandes objetos JSON em memória e envio de resposta só ao final (bloqueio do endpoint).
- Geração/extração de imagens em alta resolução (dpi alto) e operações com PIL/pdfplumber.
- Embeddings/encode de muitas sentenças com modelos pesados.
- Overhead de multiprocessing (criação de processos, IPC) e uso de memória ao mesmo tempo.

## Arquivos que impactam diretamente (quem modificar)

Abaixo os arquivos que devem ser revisados e o tipo de alteração recomendada.

1) app/pipelines/pdf_ingest.py
- Por que: aqui a extração por página, OCR, paralelismo e escrita de cache acontecem (função `extract_text_from_pdf`). Retorna o conteúdo inteiro do cache em memória no fim.
- O que mudar:
  - Reduzir DPI usado em OCR (ex.: 150/200 -> 100 ou 72) para reduzir tempo e memória.
  - Tornar `PDF_WORKERS` configurável (já existe env var, documentar uso) e ajustar default para `min(cpu_count(), 4)` para evitar sobrecarregar a máquina.
  - Evitar carregar o arquivo inteiro em memória no retorno; em vez de `return open(cache_file).read()` retornar o caminho do cache ou suportar streaming incremental.
  - Introduzir um modo `fast`/`lite` que pula OCR e imagens quando `fast=True`.

  Sugestão mínima de código (exemplos):

```py
# topo do arquivo
PDF_DPI = int(os.environ.get('PDF_DPI', '100'))

# dentro das rotinas que geram imagens/OCR
pix = page.get_pixmap(dpi=PDF_DPI)
```

E devolver o caminho do arquivo cache ou escrever em NDJSON para streaming:
```py
# em vez de return open(cache_file).read()
return cache_file  # e alterar quem consome para ler incrementalmente
```

2) app/pipelines/pdf_ingest_layout.py
- Por que: montagem caracter-a-caracter (chars) e heurísticas de fontes podem ser muito lentas em documentos grandes.
- O que mudar:
  - Adicionar um caminho rápido (`fast=True`) que use apenas `page.extract_text()` e não agrupe `chars` em blocos, evitando análise de fonte/tamanho quando o documento é muito grande.
  - Opção para não extrair imagens (`extract_images=False`) por padrão em documentos grandes.

3) app/pipelines/nlp_pipeline.py
- Por que: o pipeline chama LLM várias vezes por seção (summarize, concepts, cards, questions), e também realiza embeddings.
- O que mudar:
  - Priorizar `process_section_batch()` (prompt agrupado) para reduzir número de chamadas LLM por seção.
  - Em detectação automática: se #seções > N (ex.: 50) forçar `fast_mode=True` ou agrupamento.
  - Reduzir `truncate_text` e limites (max_chars) para evitar enviar contextos muito grandes para LLM.
  - Fornecer modo sem embeddings (fast) para geração inicial, e executar embeddings em job separado/offline.

4) app/api.py
- Por que: o endpoint `/ingest` lê todo o PDF, processa tudo e devolve o `Document` completo; para PDFs grandes a serialização e envio do JSON bloqueia o servidor e o cliente demora para carregar.
- O que mudar:
  - Alterar para processamento em background (BackgroundTasks) e devolver imediatamente um job id / status (`202 Accepted`), ou
  - Implementar `StreamingResponse` / NDJSON para enviar resultados incrementais (1 seção por linha) em vez de um JSON monolítico.
  - Adicionar checagem de tamanho/páginas e retornar recomendação automática `use --fast` ou `--no-llm` para arquivos grandes.

**Exemplo ampliado — BackgroundTasks (persistência) + job status + streaming**

A seguir um exemplo completo e prático que demonstra como **1)** aceitar o upload, **2)** enfileirar um job que escreve NDJSON incremental em `outputs/jobs/`, e **3)** expor endpoints para status e streaming.

```py
# app/api_jobs.py  (exemplo)
import json, time, os
from fastapi import FastAPI, BackgroundTasks, HTTPException
from pathlib import Path

app = FastAPI()
JOB_DIR = Path('outputs/jobs')
JOB_DIR.mkdir(parents=True, exist_ok=True)


def run_pipeline_and_write_ndjson(tmp_path: str, out_file: str, structured: bool, fast: bool):
    # Exemplo de fluxo: pdf_ingest -> nlp_pipeline (pode retornar iterator/generator)
    for item in pipeline_iterator(tmp_path, structured=structured, fast=fast):
        # cada item é um dicionário representando seção / fragmento
        with open(out_file, 'a', encoding='utf-8') as f:
            f.write(json.dumps(item, ensure_ascii=False) + '\n')


@app.post('/ingest')
async def ingest_pdf(background_tasks: BackgroundTasks, file_path: str, structured: bool = True, fast: bool = False):
    # SECURITY WARNING: This example does not validate file_path. In production,
    # only accept upload IDs and map them to server-controlled paths to prevent path traversal.
    
    # verificações rápidas: page_count, size
    if os.path.getsize(file_path) > 200 * 1024 * 1024:  # exemplo: 200MB
        raise HTTPException(status_code=413, detail='file too large, try --fast or split the file')

    job_id = f"job-{int(time.time())}"
    out_file = str(JOB_DIR / f"{job_id}.ndjson")
    # SECURITY WARNING: Validate job_id in production to prevent path traversal
    # iniciar o job em background (persistente entre requests)
    background_tasks.add_task(run_pipeline_and_write_ndjson, file_path, out_file, structured, fast)
    return {'status':'accepted', 'job': job_id, 'results_path': out_file}


@app.get('/ingest/status/{job_id}')
def job_status(job_id: str):
    # SECURITY WARNING: Validate job_id against allowlist to prevent path traversal
    f = JOB_DIR / f"{job_id}.ndjson"
    return {'exists': f.exists(), 'path': str(f)}


@app.get('/ingest/stream/{job_id}')
def stream_job(job_id: str):
    # SECURITY WARNING: Validate job_id against allowlist to prevent path traversal
    file_path = JOB_DIR / f"{job_id}.ndjson"
    def generator():
        # leitura incremental: espera conteúdo ser criado e continua lendo enquanto o job está ativo
        last_pos = 0
        while True:
            if not file_path.exists():
                time.sleep(0.5)
                continue
            with open(file_path, 'r', encoding='utf-8') as f:
                f.seek(last_pos)
                for line in f:
                    last_pos = f.tell()
                    yield line
            # Se job finalizou, saia; caso contrário, aguardar mais conteúdo
            if not is_job_running(job_id):
                break
            time.sleep(0.5)
    from fastapi.responses import StreamingResponse
    return StreamingResponse(generator(), media_type='application/x-ndjson')


# Funções auxiliares (stubs) — implementar de acordo com o projeto
# - pipeline_iterator(tmp_path, structured, fast) -> yields dicts (section objects)
# - is_job_running(job_id) -> bool  (pode checar arquivos lock/status)
```

**Notas**: preferir BackgroundTasks ou uma fila (Celery/RQ) para jobs de longa duração; streaming NDJSON melhora UX, mas precisa de coordenação com o front-end para lidar com reconexões e parcialidade.
5) app/utils/llm_parsing.py
- Por que: caching LLM e embeddings estão aqui; o arquivo já tem suporte a shelf persistente via `LLM_CACHE_PATH`.
- O que mudar:
  - Documentar e ativar `LLM_CACHE_PATH` (ex.: `outputs/llm_cache.shelf`) para persistir respostas e reduzir chamadas repetidas.
  - Limitar `LLM_WORKERS` (env var) para controlar concorrência de chamadas a LLM.
  - Opcional: usar GGUF/llama-cpp (já suportado pelo ModelManager) para reduzir latência localmente.

6) app/main.py
- Por que: CLI usada em `scripts` e `benchmark`.
- O que mudar:
  - Implementar detecção automática de documentos grandes (page_count) e ativar `--fast` por padrão ou imprimir warning sugerindo `--no-llm`.

## Configurações e variáveis de ambiente recomendadas

- PDF_WORKERS=4  # número de workers para extração
- PDF_DPI=100    # reduzir dpi para OCR/imagens
- LLM_WORKERS=1  # limitar chamadas concorrentes ao LLM
- LLM_CACHE_PATH=outputs/llm_cache.shelf  # cache persistente
- Use CLI: `python -m app.main ingest arquivo.pdf --fast` para documentos grandes

Exemplo Windows (cmd):
```
set PDF_WORKERS=4
set PDF_DPI=100
set LLM_WORKERS=1
set LLM_CACHE_PATH=outputs\llm_cache.shelf
python -m app.main ingest large.pdf --fast
```

## Boas práticas e recomendações de arquitetura

1. Processamento assíncrono e job queue
   - Não processar tudo no request HTTP; criar um job (BackgroundTasks, Celery ou RQ) que grava progressivamente o resultado em `outputs/` e disponibiliza um endpoint para consultar status / baixar JSON final.

2. Streaming / NDJSON
   - Serializar seções como NDJSON (uma linha JSON por seção) e usar StreamingResponse para o front-end consumir incrementalmente e renderizar página-a-página.

3. Lazy loading no front-end
   - Não carregar todas as seções na UI; carregar páginas/seções sob demanda (página por página ou por bloco). Se o front-end usar um viewer, pedir páginas específicas ao backend.

4. Separar indexação de busca (embeddings) do enriquecimento com LLM
   - Extração inicial: obtenha apenas texto bruto e salve.
   - Enriquecimento (embeddings, sumários, perguntas) em jobs separados e/ou offline; marque etapas como completas e re-indexe por lote.

5. Uso de modelos locais rápidos
   - Quando possível, usar `gguf` + `llama-cpp-python` (ModelManager já tem um hook) para reduzir latência; ou usar prompts agrupados para reduzir chamadas.

## Testes e medição

- Use `scripts/benchmark_large_pdf.py` para testar modos diferentes (fast / no-llm / grouped).
- Meça tempo e memória com `Measure-Command` (PowerShell) ou `time` (bash).

## Passo a passo mínimo para implantar otimização rápida

1. Definir `PDF_DPI=100` e `PDF_WORKERS=4`.
2. Modificar `app/api.py` para aceitar BackgroundTasks e retornar job id imediatamente.
3. No `pdf_ingest.py`, adicionar `fast` flag que pula OCR/imagens e reduz parsing detalhado.
4. Ajustar `nlp_pipeline` para usar `process_section_batch()` por padrão em `fast` ou quando #seções > 50.
5. Habilitar `LLM_CACHE_PATH` para persistência.

---

## Próximas etapas recomendadas

- Aplicar background tasks com variável de ambiente `PDF_DPI` para controle dinâmico de resolução
- Implementar endpoints de streaming/NDJSON para integração progressiva com o front-end