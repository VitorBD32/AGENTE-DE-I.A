# Etapa 0.6 — Implementação do MVP

Sprint de 2-4 semanas para implementar.

## Sprint 1 (Setup Básico):
- Crie estrutura de pastas e requirements.txt.
- Implemente pdf_ingest.py: Extraia texto e salve blocos.
- Implemente schema.py.
- CLI: `python -m app.main ingest path/to/doc.pdf` → JSON bruto.

## Sprint 2 (PLN e LLM):
- Implemente model_manager.py com llama.cpp ou transformers.
- Adicione sumarização, conceitos, questões, cards.
- Teste o pipeline completo.

## Estrutura do Projeto:
- app/main.py
- app/pipelines/
- app/models/
- app/utils/
- tests/
- requirements.txt
- README.md

Use VS Code para editar e testar código Python.