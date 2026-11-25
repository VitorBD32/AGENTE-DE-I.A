Pasta destinada ao corpus experimental de validação do protótipo Educom-AI.

Instruções:
1. Copie para esta pasta entre 3 e 5 documentos didáticos em PDF (preferencialmente de áreas ou disciplinas distintas, evitando utilizar o próprio texto do TCC).
2. Em seguida, execute na raiz do projeto:

   .\.venv\Scripts\python.exe scripts\run_evaluation_corpus.py

O script executará o EducomRAGPipeline separadamente no Modo LLM (gemini-3.5-flash-lite, strict_llm=True) e no Modo Extrativo Offline (force_extractive=True), salvando:
- outputs/evaluation/llm/*.pim.json
- outputs/evaluation/extractive/*.pim.json
- outputs/evaluation/execution_log.txt
- outputs/evaluation/summary.json
- outputs/evaluation/relatorio_execucoes.md
- outputs/evaluation/auditoria_manual_30_itens.csv e .md
