# AI Coding Agent Instructions

## Project Overview
This is an AI agent MVP for processing PDF documents into structured educational content. It extracts text, segments into sections, and uses local LLMs to generate summaries, concepts, quizzes, and mobile learning cards.

## Architecture
- **Entry Points**: `app/api.py` (FastAPI) and `app/main.py` (CLI)
- **Pipelines**: `app/pipelines/` handles PDF ingestion, NLP processing, and LLM generation
- **Models**: Pydantic schemas in `app/models/schema.py` for Document/Section/Concept/Quiz/MobileCard
- **LLM Integration**: Local GGUF models via `llama-cpp-python`, cached responses in `_llm_cache`

## Key Patterns
- **Structured JSON Prompts**: Always use Portuguese prompts requesting JSON output with specific keys (e.g., `{"resumo_principal": "...", "pontos_chave": [...], "conceitos_principais": [...]}`)
- **Caching**: LLM responses cached with MD5 hash of prompt; use `_llm_cache_get/_llm_cache_set`
- **Text Processing**: Truncate to model limits (~1000 chars), clean with `postprocess_text`
- **Error Handling**: Fallback to extractive summaries or empty lists if LLM fails
- **File Outputs**: Save results as JSON in `outputs/` directory with filename-based naming

## Development Workflow
- **Environment**: Create venv with `py -m venv .venv`, activate, `pip install -r requirements.txt`
- **Run CLI**: `python -m app.main ingest path/to/doc.pdf [--structured] [--fast] [--grouped]`
- **Run API**: `uvicorn app.api:app --reload --port 8000`
- **Test LLM**: Use `scripts/test_gguf_and_warmup.py` to verify model loading
- **Debug**: Check `outputs/log_ingest_steps.txt` for processing checkpoints

## Conventions
- **Language**: Portuguese for user-facing content and LLM prompts
- **Models**: Use `model_dump(mode="json")` for Pydantic v2 serialization
- **Imports**: Lazy-load heavy dependencies (sentence-transformers, llama-cpp-python)
- **Fast Mode**: Skip OCR, limit sections/concepts when `--fast` flag used
- **Grouped Prompts**: Use `process_section_batch` for fewer LLM calls in grouped mode

## Examples
- **Summarize Section**: Prompt returns `{"resumo_principal": "frase curta", "pontos_chave": ["item1", "item2"], "conceitos_principais": ["concept1"]}`
- **Extract Concepts**: Use embeddings similarity or LLM to get list of concept names
- **Generate Quiz**: Output `{"question": "...", "options": [...], "answer": "...", "justification": "..."}`
- **Mobile Cards**: Create from concepts with title/content pairs

Reference: `docs/arquitetura_ascii.md` for component relationships, `app/models/schema.py` for data structures.