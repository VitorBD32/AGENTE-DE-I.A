# Fase 1 — Ingestão de Documentos (PDF → Texto Estruturado)

## Objetivo
Transformar PDFs brutos em texto estruturado preservando títulos, parágrafos, imagens, tabelas e figuras. A saída será blocos por página com metadados (coordenadas, fonte, tamanho), detecção de headers/footers, e OCR opcional.

## Plano de Ação (resumo)
1. Extrair layout com `pdfplumber` ou `PyMuPDF` (preferência por `pdfplumber` inicialmente).
2. Detectar blocos textuais com bbox, fontname e fontsize.
3. Identificar headings por heurísticas (font_size e texto em maiúsculas) e marcar `block_type`.
4. Detectar headers/footers repetidos entre páginas e marcá-los.
5. Extrair imagens embutidas (opcional) e salvar em `outputs/images/`.
6. OCR fallback via `pytesseract` para páginas sem texto suficiente.
7. Normalização e limpeza: remover headers/footers, limpar espaços e caracteres estranhos.
8. Gerar seções a partir de headings (page_range, title, content) e enviar ao `nlp_pipeline` para sumarização, conceitos, perguntas e cards.

## Arquivos propostos (a serem criados)
- `app/pipelines/pdf_ingest_layout.py` — implementação layout-aware (já criada).
- `tests/scripts/create_layout_pdf.py` — gera PDF de teste com header/footer/headings (já criada).
- `tests/test_pdf_ingest_layout.py` — testes unitários de ingestão (já criada).
- `tests/test_nlp_integration_with_layout.py` — testes de integração com `nlp_pipeline` (já criada).
- `docs/10-fase-1-ingestao.md` — este documento (criado).

## Checklist de implementação
- [x] Extrair blocos com bbox/font
- [x] Heurísticas para heading detection
- [x] Header/footer detection (string/token-level)
- [x] OCR fallback para páginas vazias
- [x] Tests unitários para layout
- [ ] Table/figure detection (próxima iteração)
- [ ] Melhorias para documentos multi-coluna

## Testes e validação
- Unit tests que verificam:
  - headers/footers detectados
  - headings marcados corretamente
  - OCR fallback retorna `ocr_text` quando necessário
  - integração com `nlp_pipeline` produz seções com títulos

## Métricas a monitorar
- Tempo de processamento por página/PDF
- Nº de páginas que precisaram de OCR
- Nº de headings/sections detectadas

## Uso (CLI / API)
- CLI (novo):
  - `python -m app.main ingest path/to/doc.pdf --structured` → gera JSON estruturado em `outputs/` (rica estrutura com pages/blocks).
- API:
  - `POST /ingest?structured=true` com multipart/form-data `file: <pdf>` → retorna JSON estruturado.

---

Se quiser, eu posso adicionar exemplos de payloads JSON de saída e um guia de como adaptar `nlp_pipeline` para usar os blocos (já adicionei `segment_text_from_blocks`).
