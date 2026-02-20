**Prompt customizado por professor — especificação e exemplo de API**

Objetivo
- Permitir que um professor/usuário externo forneça um `prompt` customizado atrelado ao job de ingestão para que o agente gere perguntas, exercícios, guias ou outras saídas direcionadas ao conteúdo do PDF.

Requisitos funcionais
- O professor pode enviar o prompt junto com o upload do PDF (campo `user_prompt`) ou depois, através de um endpoint vinculado ao `job_id`.
- O prompt é armazenado com metadados do job e usado pela task worker quando for gerar perguntas/questões.
- O resultado das perguntas geradas é gravado em `outputs/<job_id>.questions.json` (ou exposto via `outputs/` StaticFiles).
- Deve haver validação, logging/audit e controles de rate-limit/size para o prompt.

Endpoints propostos
- POST `/api/ingest/upload` (multipart) — campos opcionais: `user_prompt` (string), `structured`, `fast`, `no_llm`.
  - Retorna `202 Accepted` com `{"job_id": "<uuid>", "status":"accepted"}`.
- POST `/api/ingest/{job_id}/prompt` — associar/atualizar prompt a um job existente.
  - Body: `{ "prompt": "<texto>", "role": "professor" }`.
  - Retorna `200` com confirmação e link para status/result.
- GET `/api/ingest/status/{job_id}` — checa status do job e inclui `user_prompt` (se presente) de forma segura.
- GET `/outputs/<job_id>.questions.json` — arquivo gerado com as perguntas (montado pelo worker).

Validação e segurança do prompt
- Limitar tamanho máximo do prompt (ex.: 3k–8k chars). Rejeitar prompts maiores com 413.
- Sanitizar entradas: remover caracteres de controle invisíveis, truncar instruções excessivamente longas.
- Verificação de políticas: checar se o prompt solicita conteúdo proibido (PII, instruções para violar políticas) — rejeitar ou bloquear e registrar.
- Autenticação/Autorização: somente usuários autorizados (professores) podem enviar prompts ligados a cursos; registrar `user_id` e `actor`.
- Auditoria: salvar `prompt`, `actor`, timestamp e `job_id` em um log/DB para auditoria (LGPD/GDPR compliance).

Worker: como usar o prompt
- O worker (process_and_stream / run_extraction) ao chegar na etapa de "geração de questões" faz:
  1. Carregar `user_prompt` do registro do job ou `null`.
  2. Construir um prompt maestro combinando: contexto do PDF (sumário ou trechos), instruções do professor e um template padrão. Exemplo:

    "Context: <trecho_resumo>
    Professor request: <user_prompt>
    Instruction: Generate 10 multiple-choice questions with answers and brief justification in JSON format."

- Preferir usar `process_section_batch()` ou prompts agrupados para reduzir chamadas LLM.
- Gerar saída no formato JSON estruturado e salvar em `outputs/<job_id>.questions.json`.

Exemplo de payload de saída (`outputs/<job_id>.questions.json`)
```
{
  "job_id": "<uuid>",
  "generated_by_prompt": true,
  "prompt_preview": "Como elaborar 10 questões sobre o capítulo 2...",
  "questions": [
    {"id":"q1","question":"...","options":["A","B","C","D"],"answer":"B","justification":"..."},
    ...
  ]
}
```

Boas práticas de UX
- No Swagger UI, exibir o campo `user_prompt` no `POST /api/ingest/upload` como textarea para o professor testar rapidamente.
- Oferecer um endpoint de preview: `POST /api/ingest/{job_id}/prompt/preview` que usa uma execução rápida (modo `fast` / sem persistência) para retornar um exemplo de 1–2 questões (útil para iteração rápida do professor).

Exemplo mínimo de FastAPI (trechos relevantes)
```py
# associar prompt no upload
@app.post('/api/ingest/upload')
async def upload(file: UploadFile = File(...), user_prompt: str | None = None, background_tasks: BackgroundTasks = None, ...):
    job_id = str(uuid.uuid4())
    jobs[job_id] = {'status':'pending', 'prompt': None, 'path': path, 'actor': current_user_id}
    if user_prompt:
        jobs[job_id]['prompt'] = sanitize_prompt(user_prompt)
    background_tasks.add_task(process_and_stream, job_id, path, ...)
    return JSONResponse(status_code=202, content={'job_id': job_id})

# atualizar prompt depois do upload
@app.post('/api/ingest/{job_id}/prompt')
def attach_prompt(job_id: str, body: dict):
    p = body.get('prompt','').strip()
    if len(p) > 8000:
        raise HTTPException(status_code=413, detail='prompt too large')
    jobs[job_id]['prompt'] = sanitize_prompt(p)
    # gravar log/audit
    audit_log.save({'job_id': job_id, 'actor': current_user_id, 'prompt_preview': p[:200]})
    return {'job_id': job_id, 'status':'prompt_saved'}
```

Sugestão de implementação para `process_and_stream` (uso do prompt)
- Antes de gerar questões, o worker montará `teacher_prompt`:
```py
teacher_prompt = jobs[job_id].get('prompt')
context = get_section_summary(section_text)
final_prompt = f"Context: {context}\nProfessor request: {teacher_prompt or 'Generate standard questions about the section.'}\nInstructions: Return JSON array of questions with options and answers."
# chamar LLM / process_section_batch(final_prompt)
```

Preview endpoint (rápido)
- `POST /api/ingest/{job_id}/prompt/preview` — recebe `prompt` no body e retorna duas questões geradas usando `fast=True` e sem persistir (útil para iterar sem criar job extra).

Considerações de segurança e ética
- Registrar consentimento e origem dos materiais docentes antes de usar materiais de terceiros.
- Rejeitar prompts que peçam compilações de dados sensíveis ou instruções para facilitar transgressões.
- Rate-limit por usuário e por IP; política de uso aceitável e logs para revisão.

Swagger / UI
- No `POST /api/ingest/upload` documentar `user_prompt` como campo opcional e mostrar `response_model` com `job_id` e links.
- Adicionar um pequeno `example` no OpenAPI para `user_prompt` para facilitar o uso pelo professor.

Comandos curl rápidos
- Upload com prompt:
```bash
curl -F "file=@/caminho/livro.pdf" -F "user_prompt=Elabore 10 questões de múltipla escolha sobre os conceitos principais do PDF" http://localhost:8000/api/ingest/upload
```
- Atualizar prompt em job existente:
```bash
curl -X POST -H "Content-Type: application/json" -d '{"prompt":"Gere 5 questões focadas em aplicações práticas"}' http://localhost:8000/api/ingest/<job_id>/prompt
```

O que mais posso implementar agora
- Incluir o endpoint de preview no `app/api.py` e a lógica para gerar `outputs/<job_id>.questions.json` no worker.
- Adicionar `response_model` Pydantic para `Question`/`QuestionsResult` em `app/models/schema.py` e expor no Swagger.

---
Arquivo criado: `docs/14-custom-prompt.md` (contém instruções, exemplos FastAPI, segurança, preview e exemplos curl).