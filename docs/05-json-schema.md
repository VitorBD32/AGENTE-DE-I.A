# Etapa 0.5 — Definição de JSON Schema

Crie modelos Pydantic para validar o JSON de saída.

## Estrutura:

- **Campos**: document_id, title, metadata, sections[].
- **Por seção**: id, title, page_range, summary, concepts[], mobile_cards[], quizzes[].

## Arquivo:
- app/models/schema.py: Use Pydantic BaseModel.

Exemplo:
```python
from pydantic import BaseModel

class Section(BaseModel):
    id: str
    title: str
    # etc.
```