# Etapa 0.3 — Pipeline Mínimo para o MVP

Implemente o fluxo básico de processamento de PDF.

## Fluxo:

1. **Receber PDF**: Arquivo de entrada.
2. **Extração de texto**: Use pdfplumber ou PyMuPDF. Se scan, aplique OCR com pytesseract.
3. **Segmentação**: Heurísticas (fontes, maiúsculas) ou LLM para dividir em seções.
4. **Por seção**:
   - Resumo (30-60 palavras) via LLM.
   - Conceitos-chave (5-10) via embeddings ou LLM.
   - Questões (5-10) via LLM.
   - 3 cards mobile (definição, exemplo, questão).
5. **Montar JSON**: Use pydantic para validar.
6. **Salvar**: Localmente via CLI ou API.

## Arquivos a criar:
- app/pipelines/pdf_ingest.py
- app/pipelines/nlp_pipeline.py