import sys, os
sys.path.insert(0, os.getcwd())
from app.models.schema import Document, Section
sec = Section(id='sec1', title='Conteúdo Principal', page_range=[1,231], summary=None)
d = Document(document_id='doc_1', title='test', metadata={}, sections=[sec])
print('model_dump exists', hasattr(d,'model_dump'))
print(d.model_dump(mode='json'))
import json
print(json.dumps(d.model_dump(mode='json')))
