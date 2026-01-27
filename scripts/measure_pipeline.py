import time, sys, os
sys.path.insert(0, os.getcwd())
from app.pipelines.pdf_ingest import extract_text_from_pdf
from app.pipelines.pdf_ingest_layout import ingest_pdf_structured
from app.pipelines.nlp_pipeline import segment_text_from_blocks, summarize_section, extract_concepts_fast

pdf='tests/fixtures/sample.pdf'
print('Testing with',pdf)
start=time.time()
text=extract_text_from_pdf(pdf, use_cache=False)
print('extract_text_from_pdf: ',time.time()-start)

start=time.time()
layout=ingest_pdf_structured(pdf)
print('ingest_pdf_structured: ',time.time()-start)

pages=layout.get('pages',[])
start=time.time()
sections=segment_text_from_blocks(pages)
print('segment_text_from_blocks: ',time.time()-start)

if sections:
    s=sections[0]['content']
    start=time.time()
    ssum=summarize_section(s)
    print('summarize_section: ',time.time()-start)
    from app.pipelines.nlp_pipeline import process_section_batch
    start=time.time()
    batch = process_section_batch(s, fast_mode=False)
    print('process_section_batch: ',time.time()-start, '->', {k: (len(v) if isinstance(v,list) else None) for k,v in batch.items()})
    start=time.time()
    fast=extract_concepts_fast(s, top_k=5)
    print('extract_concepts_fast: ',time.time()-start, '->', fast)

print('Done')
