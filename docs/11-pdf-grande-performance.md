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
import json, time, os, uuid, re
from fastapi import FastAPI, BackgroundTasks, UploadFile, File, HTTPException
from pathlib import Path

app = FastAPI()
JOB_DIR = Path('outputs/jobs')
UPLOAD_DIR = Path('outputs/uploads')
JOB_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# Rastreamento de uploads conhecidos (em produção, use banco de dados)
_known_uploads = {}


def run_pipeline_and_write_ndjson(tmp_path: str, out_file: str, structured: bool, fast: bool):
    # Exemplo de fluxo: pdf_ingest -> nlp_pipeline (pode retornar iterator/generator)
    for item in pipeline_iterator(tmp_path, structured=structured, fast=fast):
        # cada item é um dicionário representando seção / fragmento
        with open(out_file, 'a', encoding='utf-8') as f:
            f.write(json.dumps(item, ensure_ascii=False) + '\n')


def validate_job_id(job_id: str) -> str:
    """Valida job_id para prevenir path traversal. Retorna job_id normalizado."""
    # Aceita apenas caracteres alfanuméricos, hífens e underscores
    if not re.match(r'^[a-zA-Z0-9_-]+$', job_id):
        raise HTTPException(status_code=400, detail='Invalid job_id format')
    return job_id


def get_validated_job_path(job_id: str) -> Path:
    """Valida job_id e retorna caminho seguro do arquivo, prevenindo path traversal."""
    job_id = validate_job_id(job_id)
    file_path = JOB_DIR / f"{job_id}.ndjson"
    # Resolve e verifica que o caminho está dentro de JOB_DIR
    try:
        resolved = file_path.resolve()
        if not resolved.is_relative_to(JOB_DIR.resolve()):
            raise HTTPException(status_code=400, detail='Invalid job_id')
    except (ValueError, OSError):
        raise HTTPException(status_code=400, detail='Invalid job_id')
    return file_path


def get_upload_path(upload_id: str) -> Path:
    """Mapeia upload_id opaco para caminho real do arquivo, prevenindo path traversal."""
    if upload_id not in _known_uploads:
        raise HTTPException(status_code=404, detail='Upload not found')
    return _known_uploads[upload_id]


@app.post('/upload')
async def upload_pdf(file: UploadFile = File(...)):
    """Upload seguro de PDF, retorna upload_id opaco."""
    if not file.filename.lower().endswith('.pdf'):
        raise HTTPException(status_code=400, detail='Only PDF files allowed')
    
    # Gerar ID opaco para o upload
    upload_id = str(uuid.uuid4())
    file_path = UPLOAD_DIR / f"{upload_id}.pdf"
    
    # Salvar arquivo no diretório controlado com validação de tamanho em streaming
    size = 0
    max_size = 200 * 1024 * 1024  # 200MB
    try:
        with open(file_path, 'wb') as f:
            while chunk := await file.read(1024 * 1024):  # lê em chunks de 1MB
                size += len(chunk)
                if size > max_size:
                    raise HTTPException(status_code=413, detail='File too large, try --fast or split the file')
                f.write(chunk)
    except HTTPException:
        # Limpa arquivo se exceder tamanho
        if file_path.exists():
            file_path.unlink()
        raise
    
    # Registrar upload conhecido
    _known_uploads[upload_id] = file_path
    return {'upload_id': upload_id, 'filename': file.filename}


@app.post('/ingest')
async def ingest_pdf(background_tasks: BackgroundTasks, upload_id: str, structured: bool = True, fast: bool = False):
    # Mapeia upload_id para caminho seguro (previne path traversal)
    file_path = get_upload_path(upload_id)
    
    job_id = str(uuid.uuid4())
    out_file = str(JOB_DIR / f"{job_id}.ndjson")
    # SECURITY WARNING: Validate job_id in production to prevent path traversal
    # iniciar o job em background (persistente entre requests)
    background_tasks.add_task(run_pipeline_and_write_ndjson, str(file_path), out_file, structured, fast)
    return {'status':'accepted', 'job': job_id, 'results_path': out_file}


@app.get('/ingest/status/{job_id}')
def job_status(job_id: str):
    # Valida job_id e obtém caminho seguro (previne path traversal)
    f = get_validated_job_path(job_id)
    return {'exists': f.exists(), 'path': str(f)}


@app.get('/ingest/stream/{job_id}')
def stream_job(job_id: str):
    # Valida job_id e obtém caminho seguro (previne path traversal)
    file_path = get_validated_job_path(job_id)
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

**Notas de segurança**:
- O endpoint `/upload` aceita arquivos e retorna um `upload_id` opaco (UUID), evitando que o cliente especifique caminhos arbitrários.
- Upload com validação de tamanho em streaming previne ataques de negação de serviço (DoS) por consumo excessivo de memória.
- `validate_job_id()` restringe `job_id` a caracteres alfanuméricos seguros, prevenindo sequências como `../`.
- `get_upload_path()` mapeia IDs opacos para caminhos reais, impedindo path traversal no parâmetro `upload_id`.
- `get_validated_job_path()` centraliza validação de caminhos, garantindo que permanecem dentro de `JOB_DIR`.
- Validação case-insensitive de extensão `.pdf` previne bypass com variações de capitalização.
- Em produção, substituir `_known_uploads` (dicionário em memória) por banco de dados persistente e adicionar limpeza de arquivos órfãos.
- Requer Python 3.9+ para `Path.is_relative_to()`.

**Notas de implementação**: preferir BackgroundTasks ou uma fila (Celery/RQ) para jobs de longa duração; streaming NDJSON melhora UX, mas precisa de coordenação com o front-end para lidar com reconexões e parcialidade.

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

---

## Estratégias práticas e verificações rápidas ✅

Se um PDF demora muito para começar o processamento (> 1 min), siga esta lista curta e rápida para identificar e mitigar o problema imediatamente:

1. Verificar se a etapa lenta é: upload -> extração (PDF) -> OCR -> LLM / embeddings. Ative logs (`LOG_LEVEL=DEBUG`) e rode um benchmark local com `scripts/measure_pipeline.py`.
2. Tentar o modo rápido: `python -m app.main ingest arquivo.pdf --fast` para validar se o gargalo é OCR/LLM. Se isso acelerar, foque em seleção de OCR / batching de LLM.
3. Conferir se o projeto está carregando modelos grandes no início (warmup) — modelos GGUF/llama-cpp podem demorar no primeiro carregamento. Use script `scripts/test_gguf_and_warmup.py` ou um endpoint de warm-up.
4. Checar se o PDF é "born-digital" (texto extraível) ou "scanned" (imagens). Se for born-digital, **pule OCR** completamente — é a otimização de maior impacto.

### Detecção automática (born-digital x scanned)

Implementar uma verificação simples por página: se `page.get_text("text")` retorna texto significativo, não rodar OCR; caso contrário, rodar OCR apenas nessa página. Exemplo:

```py
# heurística simples
text = page.get_text('text') or ''
if len(text.strip()) > 80:
    # born-digital: usar texto extraído diretamente
    page_text = text
else:
    # scanned: colocar na fila de OCR (com DPI reduzido)
    page_text = ocr_page(page_image, dpi=PDF_DPI)
```

Essa mudança normalmente reduz o tempo do pipeline em ordens de grandeza para livros com muitas páginas textuais.

### OCR seletivo e DPI reduzido

- Só rode OCR em páginas sem texto extraível. Use `PDF_DPI=100` ou `72` para páginas que só precisam de OCR; em casos críticos, 150 DPI costuma equilibrar velocidade x qualidade.
- Faça OCR em paralelo com **ProcessPoolExecutor** limitado para CPU-bound tasks (`max_workers = min(4, cpu_count())`).

Exemplo (esqueleto):

```py
from concurrent.futures import ProcessPoolExecutor, as_completed
with ProcessPoolExecutor(max_workers=PDF_WORKERS) as ex:
    futures = {ex.submit(ocr_page, page_image, PDF_DPI): page_num for page_num, page_image in pages_to_ocr}
    for fut in as_completed(futures):
        text = fut.result()
        yield {'page': futures[fut], 'text': text}
```

### Chunking / streaming incremental

- Não carregue todo o JSON em memória. Processe o PDF em *chunks* (ex.: 5–20 páginas) e escreva resultados em NDJSON incrementalmente para um arquivo temporário (`outputs/jobs/<job>.ndjson`).
- Exponha `StreamingResponse` no endpoint para enviar cada item assim que estiver pronto (melhora UX e reduz memória do servidor).

Código de amostra (chunk generator):

```py
def chunk_pages(doc, chunk_size=10):
    for i in range(0, doc.page_count, chunk_size):
        yield list(range(i, min(i+chunk_size, doc.page_count)))
```

### LLM: batching e desacoplamento

- Agrupe várias seções em um único prompt para reduzir chamadas ao LLM quando possível (`LLM_BATCH_SIZE=8` por exemplo).
- Ofereça `--no-llm` para rodar extração e indexação apenas (ótimo para ingestão inicial). Execute enriquecer/embeddings depois em jobs separados.

### Profiling e debugging (medir onde está o tempo)

- Instruções rápidas:
  - Rode `scripts/benchmark_large_pdf.py --mode fast|no-llm|grouped` e compare tempos.
  - Habilite `LOG_LEVEL=DEBUG` e adicione logs com timestamps nas funções chave: `extract_text_from_pdf`, `ingest_pdf_structured`, `nlp_pipeline.process_section_batch`.
  - Use `cProfile` / `pyinstrument` para investigar hotspots.
  - Meça memória com `psutil` ou `tracemalloc` (útil para identificar picos quando se cria grandes estruturas JSON).

### Splitting de PDF como fallback

- Se não for possível processar o arquivo inteiro de uma vez, ofereça uma ferramenta para dividir o PDF (`scripts/create_large_pdf.py` é um utilitário de exemplo). Para divisão de produção, prefira `qpdf`/`pdftk` ou PyMuPDF.

### Exemplo de checklist curto (para quando o processamento ficar preso):

1. Verificar logs; ativar DEBUG.
2. Rodar `python -m app.main ingest file.pdf --fast` — se rápido, habilitar estratégias seletivas (OCR somente quando necessário).
3. Rodar benchmark `scripts/benchmark_large_pdf.py` para comparar modos.
4. Se for LLM a causa, execute com `--no-llm` e processe enriquecimento em job separado.
5. Considere aumentar o tempo de resposta do cliente usando `StreamingResponse` e NDJSON.

## Testes e medição

- Use `scripts/benchmark_large_pdf.py` para testar modos diferentes (fast / no-llm / grouped).
- Meça tempo e memória com `Measure-Command` (PowerShell) ou `time` (bash).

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