# Etapa 0.0 — Preparação do Ambiente Local

Esta etapa prepara o ambiente no seu notebook usando o VS Code, sem necessidade de Docker.

## Passos:

1. **Instale Python 3.10+**: Baixe e instale do site oficial (python.org). Verifique no terminal do VS Code com `python --version`.

2. **Instale Git**: Se não tiver, baixe do git-scm.com. Inicialize o repositório no VS Code:
   - Abra o terminal integrado (Ctrl + `).
   - Execute: `git init`

3. **Crie um README.md e .gitignore**:
   - No VS Code, crie arquivos na raiz do projeto.
   - README.md: Descrição básica do projeto.
   - .gitignore: Adicione padrões como `__pycache__/`, `.venv/`.

4. **Configure o VS Code**:
   - Instale a extensão Python (ms-python.python).
   - Abra a pasta do projeto no VS Code.

Nota: Pule a instalação de Docker e Tesseract por enquanto; instalaremos dependências conforme necessário.