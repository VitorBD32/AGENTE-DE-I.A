# Etapa 0.1 — Dependências Iniciais

Instale as bibliotecas Python necessárias usando o terminal do VS Code.

## Passos:

1. **Crie e ative um ambiente virtual** (opcional, mas recomendado):
   - No terminal: `python -m venv .venv`
   - Ative: `.venv\Scripts\activate` (Windows)

2. **Instale dependências**:
   - Execute: `pip install pdfplumber pymupdf pytesseract pillow sentence-transformers transformers[torch]==4.* faiss-cpu fastapi uvicorn pydantic`

3. **Verifique instalação**:
   - Teste importando: `python -c "import pdfplumber; print('OK')"`

Nota: Para Tesseract, se necessário, baixe o instalador do GitHub (tesseract-ocr) e adicione ao PATH.