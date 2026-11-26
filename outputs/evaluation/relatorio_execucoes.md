# Relatório Comparativo de Execução — Corpus Experimental Educom-AI

| Documento | Modo | Backend | Págs Processadas (Recorte / Total) | Chunks | Chamadas LLM / Fallback | Tokens (In / Out / Total) | Módulos | Conceitos | Relações | CDT Cards | Quizzes | Citação Exata LLM | Rejeitados LLM | Fallback Extrativo Quiz | Pydantic | Tempo (s) |
| :--- | :--- | :--- | :---: | ---: | :---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| Arquitetura Limpa (Caps. 1-2) | llm | `gemini/gemini-3.5-flash-lite` | 18 (p. 46–63 de 489) | 3 | 13 / 0 | 6433 / 2415 / 8848 | 3 | 7 | 4 | 7 | 3 | 3/3 (100%) | 0 | 0 | 100% | 34.20 |
| Arquitetura Limpa (Caps. 1-2) | extractive | `sintetizador_extrativo_offline` | 18 (p. 46–63 de 489) | 3 | 0 / 12 | 5397 / 887 / 6284 | 3 | 9 | 5 | 9 | 3 | 0/0 (0%) | 0 | 3 | 100% | 9.59 |
| HTML5 e CSS3 (Caps. 1-2) | llm | `gemini/gemini-3.5-flash-lite` | 20 (p. 9–28 de 205) | 32 | 10 / 0 | 5977 / 2069 / 8046 | 2 | 6 | 7 | 6 | 2 | 2/2 (100%) | 0 | 0 | 100% | 39.03 |
| HTML5 e CSS3 (Caps. 1-2) | extractive | `sintetizador_extrativo_offline` | 20 (p. 9–28 de 205) | 32 | 0 / 8 | 4277 / 722 / 4999 | 2 | 6 | 1 | 6 | 2 | 0/0 (0%) | 0 | 2 | 100% | 11.38 |
| Kubernetes (Cap. 1 e Cap. 2) | llm | `gemini/gemini-3.5-flash-lite` | 28 (p. 18–45 de 349) | 6 | 18 / 0 | 9328 / 3418 / 12746 | 4 | 10 | 6 | 10 | 4 | 4/4 (100%) | 0 | 0 | 100% | 55.73 |
| Kubernetes (Cap. 1 e Cap. 2) | extractive | `sintetizador_extrativo_offline` | 28 (p. 18–45 de 349) | 6 | 0 / 16 | 8206 / 1601 / 9807 | 4 | 12 | 5 | 12 | 4 | 0/0 (0%) | 0 | 4 | 100% | 11.44 |

## Distribuição de Categorias CDT por Execução

| Documento | Modo | concept | fact | procedure | principle |
| :--- | :--- | ---: | ---: | ---: | ---: |
| Arquitetura Limpa (Caps. 1-2) | llm | 6 | 1 | 0 | 0 |
| Arquitetura Limpa (Caps. 1-2) | extractive | 9 | 0 | 0 | 0 |
| HTML5 e CSS3 (Caps. 1-2) | llm | 6 | 0 | 0 | 0 |
| HTML5 e CSS3 (Caps. 1-2) | extractive | 6 | 0 | 0 | 0 |
| Kubernetes (Cap. 1 e Cap. 2) | llm | 10 | 0 | 0 | 0 |
| Kubernetes (Cap. 1 e Cap. 2) | extractive | 12 | 0 | 0 | 0 |

## Documentos Excluídos por Ausência de Camada Textual Digital

| Arquivo | Páginas Totais | Caracteres Digitais Extraíveis | Motivo |
| :--- | ---: | ---: | :--- |
| Guia Rápido de Rspec.pdf | 107 | 0 | PDF composto exclusivamente por páginas rasterizadas em imagem (0 caracteres digitais extraíveis) e motor OCR Tesseract ausente no ambiente. |
