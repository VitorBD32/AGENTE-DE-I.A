**API de Ingestão Rápida (OCR/Extração) — Visão Geral**

- **Propósito**: fornecer endpoints HTTP leves e rápidos para carregar PDFs, iniciar extração (OCR quando necessário), e acessar resultados gerados em `outputs/` de forma segura e observável através do Swagger (FastAPI).

**Princípios de design**
- Resposta imediata ao cliente: ao iniciar a ingestão retorne um `job_id` e não bloqueie o request. A extração roda em background.  
- Armazenamento de artefatos em disco: resultados (JSON, caches) gravados em `outputs/` e expostos via rota estática para download.  
- Streaming incremental (opcional): expor progresso/sections via NDJSON ou WebSocket para o cliente acompanhar sem esperar o job terminar.  
- Cachê por hash do arquivo: reusar extrações já feitas (nome do arquivo em `outputs/text_cache/<sha256>.txt`).

**Endpoints sugeridos (FastAPI)**
- POST `/api/ingest/upload` — upload do PDF (multipart/form-data). Retorna `{ "job_id": "<id>", "status": "accepted", "message": "ingest started" }`.
  - Parâmetros opcionais: `structured` (bool), `fast` (bool), `grouped` (bool), `no_llm` (bool).

- GET `/api/ingest/status/{job_id}` — checa status do job, retorna `{ "job_id": "<id>", "status": "pending|running|done|failed", "progress": 0.0 }`.

- GET `/api/ingest/result/{job_id}` — quando pronto retorna `application/json` com o documento final ou `202 Accepted` se ainda estiver em processamento.

- GET `/api/ingest/stream/{job_id}` — `StreamingResponse` NDJSON onde cada linha é um JSON de seção/processo parcial. Útil para front-ends renderarem incrementalmente.

- GET `/outputs/{path}` — rota estática (configurada com `StaticFiles`) para baixar artefatos gerados (ex.: `outputs/<job_id>.json`, `outputs/text_cache/<sha>.txt`).

**Fluxo sugerido (simplificado)**

1. Cliente faz POST `/api/ingest/upload` com o PDF.
2. API salva o arquivo em `tmp/` e responde `{ job_id }` imediatamente.
3. Background task inicia: chama `ingest_pdf_structured()` ou `extract_text_from_pdf()` dependendo de `structured`.
4. A task grava progressivamente em `outputs/<job_id>.ndjson` (uma linha por seção) e ao final também grava `outputs/<job_id>.json` com o documento completo.
5. Cliente pode consumir `/api/ingest/stream/{job_id}` para receber atualizações em tempo real ou consultar `/api/ingest/status/{job_id}`.

**Exemplo mínimo de implementação (FastAPI)
**
```py
from fastapi import FastAPI, UploadFile, File, BackgroundTasks, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
import tempfile, os, uuid, json
from app.pipelines.pdf_ingest import extract_text_from_pdf
from app.pipelines.pdf_ingest_layout import ingest_pdf_structured

app = FastAPI()
app.mount('/outputs', StaticFiles(directory='outputs'), name='outputs')

# job store (in-memory simple) — em produção usar DB/Redis
jobs = {}


def process_and_stream(job_id, path, structured, fast, grouped, no_llm):
    """Background worker that writes NDJSON to outputs/<job_id>.ndjson and final JSON."""
    out_nd = os.path.join('outputs', f"{job_id}.ndjson")
    out_json = os.path.join('outputs', f"{job_id}.json")
    os.makedirs('outputs', exist_ok=True)
    try:
        jobs[job_id]['status'] = 'running'
        if structured:
            doc = ingest_pdf_structured(path, extract_images=not fast)
            sections = doc.get('pages', [])
            # simple mapping: each page -> section
            with open(out_nd, 'w', encoding='utf-8') as f:
                for p in sections:
                    json_line = json.dumps({'page_number': p.get('page_number'), 'blocks': p.get('blocks')}, ensure_ascii=False)
                    f.write(json_line + '\n')
        else:
            cache_path = extract_text_from_pdf(path, use_cache=True, workers=None)
            # If extract_text_from_pdf returns path to cache, stream lines
            if os.path.exists(cache_path):
                with open(cache_path, 'r', encoding='utf-8') as src, open(out_nd, 'w', encoding='utf-8') as f:
                    for i, line in enumerate(src):
                        json_line = json.dumps({'line_no': i, 'text': line.strip()}, ensure_ascii=False)
                        f.write(json_line + '\n')
            else:
                with open(out_nd, 'w', encoding='utf-8') as f:
                    f.write(json.dumps({'text': cache_path}, ensure_ascii=False) + '\n')

        # write a final combined JSON (simple aggregation)
        with open(out_nd, 'r', encoding='utf-8') as f:
            lines = [json.loads(l) for l in f if l.strip()]
        with open(out_json, 'w', encoding='utf-8') as oj:
            json.dump({'job_id': job_id, 'parts': lines}, oj, ensure_ascii=False, indent=2)

        jobs[job_id]['status'] = 'done'
        jobs[job_id]['result'] = out_json
    except Exception as e:
        jobs[job_id]['status'] = 'failed'
        jobs[job_id]['error'] = str(e)


@app.post('/api/ingest/upload')
async def upload(file: UploadFile = File(...), background_tasks: BackgroundTasks, structured: bool = False, fast: bool = False, grouped: bool = False, no_llm: bool = False):
    if not file.filename.lower().endswith('.pdf'):
        raise HTTPException(status_code=400, detail='Apenas PDFs')
    tmpd = tempfile.mkdtemp()
    path = os.path.join(tmpd, file.filename)
    with open(path, 'wb') as f:
        f.write(await file.read())
    job_id = str(uuid.uuid4())
    jobs[job_id] = {'status': 'pending', 'path': path}
    background_tasks.add_task(process_and_stream, job_id, path, structured, fast, grouped, no_llm)
    return JSONResponse(status_code=202, content={'job_id': job_id, 'status': 'accepted'})


@app.get('/api/ingest/status/{job_id}')
def status(job_id: str):
    return JSONResponse(content=jobs.get(job_id, {'status': 'unknown'}))


@app.get('/api/ingest/stream/{job_id}')
def stream_job(job_id: str):
    out_nd = os.path.join('outputs', f"{job_id}.ndjson")
    if not os.path.exists(out_nd):
        return JSONResponse(status_code=202, content={'status': 'pending'})

    def generator():
        with open(out_nd, 'r', encoding='utf-8') as f:
            for line in f:
                yield line
    return StreamingResponse(generator(), media_type='application/x-ndjson')
```

**Notas de implementação**
- Ajustar `extract_text_from_pdf` para, em modo fast, retornar o caminho do cache em vez do conteúdo em memória (veja docs/11-pdf-grande-performance.md).
- Em produção, não manter o dicionário `jobs` em memória — usar um banco de dados ou fila (Redis, RabbitMQ, Celery).
- Garantir limpeza de `tmp/` periódica para evitar disco cheio.
- Controlar concorrência com `PDF_WORKERS` e `LLM_WORKERS`.

**Como usar no front-end**
- Após upload, abrir conexão para `/api/ingest/stream/{job_id}` e processar cada linha NDJSON para renderizar seção/página incrementalmente.
- Quando `/api/ingest/status/{job_id}` retornar `done`, baixar `/outputs/{job_id}.json`.

**Checklist mínima para completar a integração**
- [ ] Ajustar `app/pipelines/pdf_ingest.extract_text_from_pdf` para retornar caminho do cache quando `use_cache=True`.
- [ ] Implementar `BackgroundTasks` no endpoint (exemplo acima).
- [ ] Montar rota `/outputs/` via StaticFiles para expor artefatos.
- [ ] Testar com `scripts/benchmark_large_pdf.py` em modos `--fast`, `--no-llm` e agrupado.
- [ ] Documentar variáveis de ambiente: `PDF_WORKERS`, `PDF_DPI`, `LLM_WORKERS`, `LLM_CACHE_PATH`.

**Considerações finais**
- Esta implementação é um exemplo mínimo que equilibra simplicidade e melhorias de UX para documentos grandes; em produção, transformar o processamento em uma fila e usar um serviço de background mais robusto é recomendado.  