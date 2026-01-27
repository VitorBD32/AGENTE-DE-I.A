import os
os.environ['LLM_CACHE_PATH'] = 'tests/tmp_llm_cache'
from app.pipelines import nlp_pipeline as nlp
print('llm_shelf before:', getattr(nlp, '_llm_shelf'))
print('path var:', getattr(nlp, '_llm_cache_path'))
print('calling summarize...')
nl = nlp.summarize_section('Texto de teste para cache persistente. ' * 5)
print('len cache:', len(nlp._llm_cache))
print('llm_shelf after:', getattr(nlp, '_llm_shelf'))
import glob
print('files:', glob.glob('tests/tmp_llm_cache*'))
