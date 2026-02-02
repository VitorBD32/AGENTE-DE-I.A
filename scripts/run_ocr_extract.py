import logging
import os
from app.pipelines.pdf_ingest import extract_text_from_pdf

logging.basicConfig(level=logging.DEBUG)
pdf = r"D:\CONCURSO\AMAZON AWS COMPUTAÇÃO EM NUVEM LIVRO.pdf"
print('Starting extraction (OCR enabled)...')
cache = extract_text_from_pdf(pdf, fast=False, workers=1, return_cache_path=True)
print('CACHE_PATH:', repr(cache))
if cache and os.path.exists(cache):
    print('SIZE:', os.path.getsize(cache))
    with open(cache, 'r', encoding='utf-8') as f:
        preview = f.read(1000)
        print('PREVIEW:\n', preview[:1000])
else:
    print('cache file not found')
