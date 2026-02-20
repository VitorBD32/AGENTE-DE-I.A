import sys, os
sys.path.insert(0, os.getcwd())
from app.pipelines.pdf_ingest_layout import ingest_pdf_structured
p = r'D:\CONCURSO\AMAZON AWS COMPUTAÇÃO EM NUVEM LIVRO.pdf'
d = ingest_pdf_structured(p, extract_images=False)
print('document_id', d.get('document_id'))
print('pages', len(d.get('pages', [])))
if d.get('pages'):
    print('first page blocks count', len(d.get('pages')[0]['blocks']))
    print('first block sample', d.get('pages')[0]['blocks'][0])
