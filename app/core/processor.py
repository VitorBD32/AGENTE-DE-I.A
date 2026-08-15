import os
import time
import concurrent.futures
from datetime import datetime
from typing import Any, List, Optional
from app.pipelines.pdf_ingest import extract_text_from_pdf
from app.pipelines.pdf_ingest_layout import ingest_pdf_structured
from app.pipelines.nlp_pipeline import (
    segment_text,
    segment_text_from_blocks,
    process_section_batch,
    summarize_section,
    extract_concepts,
    generate_cards,
    generate_structured_questions,
)
from app.models.schema import Document, Section, MobileCard, Quiz, Concept
from app.utils.metrics import record_time, get_token_report


def _normalize_page_range(raw_page_range: Optional[Any]) -> Optional[List[int]]:
    if isinstance(raw_page_range, list) and len(raw_page_range) >= 2:
        try:
            return [int(raw_page_range[0]), int(raw_page_range[-1])]
        except (TypeError, ValueError):
            return None

    if isinstance(raw_page_range, str) and '-' in raw_page_range:
        parts = raw_page_range.split('-', 1)
        try:
            return [int(parts[0].strip()), int(parts[1].strip())]
        except (TypeError, ValueError):
            return None

    return None


def _normalize_cards(raw_cards: List[Any]) -> List[MobileCard]:
    cards: List[MobileCard] = []
    for rc in raw_cards:
        if isinstance(rc, dict):
            title = rc.get('title') or rc.get('concept') or rc.get('name') or 'Card'
            content = rc.get('body') or rc.get('card') or rc.get('content') or ''
        else:
            title = str(rc)[:80] or 'Card'
            content = str(rc)[:250]

        if not content:
            content = f'Card sobre {title}'

        cards.append(MobileCard(title=title.strip(), content=content.strip()))
    return cards


def _normalize_quizzes(raw_questions: List[Any]) -> List[Quiz]:
    from app.pipelines.pdf_ingest import clean_ocr_text
    quizzes: List[Quiz] = []
    for q in raw_questions:
        if isinstance(q, dict):
            question = q.get('question') or q.get('prompt') or q.get('q') or ''
            answer = q.get('answer') or q.get('correct_answer') or q.get('a') or ''
            justification = q.get('justification') or q.get('explanation') or ''
            options = q.get('options') or q.get('choices') or []
            qtype = q.get('type') or q.get('question_type') or 'generated'
        else:
            question = str(q)
            answer = ''
            justification = ''
            options = []
            qtype = 'generated'

        clean_q = clean_ocr_text(str(question))
        clean_a = clean_ocr_text(str(answer))
        clean_j = clean_ocr_text(str(justification))
        clean_opts = [clean_ocr_text(str(o)) for o in options]

        # Se justificativa ficou vazia, construir a partir da resposta/contexto
        if not clean_j and clean_a:
            clean_j = f"Fundamentado no seguinte trecho extraído do PDF: \"{clean_a}\""

        quizzes.append(Quiz(
            question=clean_q.strip(),
            type=qtype,
            options=clean_opts,
            correct_answer=clean_a.strip(),
            justification=clean_j.strip(),
        ))
    return quizzes


def _normalize_concepts(raw_concepts: List[Any]) -> List[Concept]:
    concepts: List[Concept] = []
    for i, c in enumerate(raw_concepts):
        if isinstance(c, Concept):
            concepts.append(c)
        elif isinstance(c, dict):
            name = c.get('name') or c.get('concept') or ''
            if not name:
                continue
            cid = c.get('id') or f'c_{i}'
            concepts.append(Concept(id=str(cid), name=str(name)))
        else:
            concepts.append(Concept(id=f'c_{i}', name=str(c)))
    return concepts


def process_pdf_to_document(
    pdf_path: str,
    *,
    structured: bool = False,
    fast: bool = False,
    grouped: bool = False,
    no_llm: bool = False,
    enable_rag: bool = True,  # Novo parâmetro
    start_page: int = 1,
    end_page: Optional[int] = None
) -> Document:
    pipeline_start = time.perf_counter()
    if structured:
        extraction_start = time.perf_counter()
        doc_blocks = ingest_pdf_structured(
            pdf_path, 
            extract_images=False,
            start_page=start_page,
            end_page=end_page
        )
        record_time("extract_structured", time.perf_counter() - extraction_start)
        sections_data = segment_text_from_blocks(doc_blocks.get('pages', []))
    else:
        extraction_start = time.perf_counter()
        text = extract_text_from_pdf(
            pdf_path, 
            fast=fast,
            start_page=start_page,
            end_page=end_page
        )
        record_time("extract_plain", time.perf_counter() - extraction_start)
        sections_data = segment_text(text)

    def process_single_section(sec_data, idx: int, total_secs: int) -> Optional[Section]:
        section_start = time.perf_counter()
        content = sec_data.get('content', '') if isinstance(sec_data, dict) else str(sec_data)
        if not content:
            return None

        print(f"[NLP] Iniciando IA na seção {idx+1}/{total_secs} ({len(content)} caracteres)...")

        if no_llm:
            summary = ''
            concepts_raw: List[Any] = []
            cards_raw: List[Any] = []
            questions_raw: List[Any] = []
        elif grouped:
            llm_start = time.perf_counter()
            batch = process_section_batch(content, fast_mode=fast)
            elapsed = time.perf_counter() - llm_start
            record_time("llm_section_grouped", elapsed)
            print(f"[NLP] IA concluiu seção {idx+1}/{total_secs} em {elapsed:.1f}s")
            summary = batch.get('summary', '')
            concepts_raw = batch.get('concepts', [])
            cards_raw = batch.get('cards', [])
            questions_raw = batch.get('questions', [])
        else:
            llm_start = time.perf_counter()
            summary = summarize_section(content)
            concepts_raw = extract_concepts(content, fast=fast)
            cards_raw = generate_cards(concepts_raw)
            questions_raw = generate_structured_questions(content)
            elapsed = time.perf_counter() - llm_start
            record_time("llm_section_full", elapsed)
            print(f"[NLP] IA concluiu seção {idx+1}/{total_secs} em {elapsed:.1f}s")

        section_id = str(sec_data.get('id', f'sec_{idx}')) if isinstance(sec_data, dict) else f'sec_{idx}'
        section_title = str(sec_data.get('title') or sec_data.get('id') or 'Seção') if isinstance(sec_data, dict) else 'Seção'
        page_range = _normalize_page_range(sec_data.get('page_range') if isinstance(sec_data, dict) else None)

        # ── Enriquecimento Web (Pesquisa em Fontes Confiáveis) ─────────────
        web_info = None
        try:
            from app.pipelines.web_enrichment import fetch_web_enrichment
            search_term = None
            norm_concepts = _normalize_concepts(concepts_raw)
            if norm_concepts:
                search_term = norm_concepts[0].name
            elif section_title and not section_title.startswith("sec_"):
                search_term = section_title

            if search_term:
                web_info = fetch_web_enrichment(search_term, section_text=content)
        except Exception as e:
            logger.debug(f"Falha ao buscar enriquecimento web: {e}")

        # ── Loop Reflexivo: avaliar qualidade da saída ──────────────────────
        section_obj = Section(
            id=section_id,
            title=section_title,
            page_range=page_range,
            summary=summary,
            concepts=_normalize_concepts(concepts_raw),
            mobile_cards=_normalize_cards(cards_raw),
            quizzes=_normalize_quizzes(questions_raw),
            processed_content=content,
            web_enrichment=web_info,
        )
        
        try:
            from app.core.agent_memory import reflect_on_section_output, save_learning
            from app.db.database import SessionLocal
            is_good, lessons = reflect_on_section_output(
                summary=section_obj.summary,
                concepts=section_obj.concepts,
                quizzes=section_obj.quizzes,
                cards=section_obj.mobile_cards,
                raw_text=content,
            )
            if lessons:
                db = SessionLocal()
                for lesson in lessons:
                    save_learning(db, lesson=lesson, category="general", source="reflexao_automatica", score=0.6)
                db.close()
        except Exception:
            pass  # Não interromper o pipeline se a reflexão falhar
        
        return section_obj

    sections: List[Section] = []
    # Processamento paralelo inteligente
    use_ollama = os.environ.get('USE_OLLAMA', '').lower() == 'true'
    # Se usar Ollama local, limitar workers para não engasgar a GPU e dar TimeOut
    workers = 2 if use_ollama else 5 
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        total_secs = len(sections_data)
        futures = {
            executor.submit(process_single_section, sec_data, i, total_secs): i
            for i, sec_data in enumerate(sections_data)
        }
        
        # Guardar os resultados ordenados pelo índice original
        results = [None] * len(sections_data)
        for future in concurrent.futures.as_completed(futures):
            idx = futures[future]
            try:
                sec_obj = future.result()
                if sec_obj:
                    results[idx] = sec_obj
            except Exception as e:
                import logging
                logging.getLogger(__name__).error(f"Erro processando seção {idx}: {e}")

    # Filtrar Nones e popular a lista final
    sections = [r for r in results if r is not None]

    # Print de token acumulado usado durante esta execução do pipeline
    token_snapshot = get_token_report()

    doc = Document(
        document_id=f'doc_{abs(hash(pdf_path)) % 100000}',
        title=os.path.basename(pdf_path),
        source_file=pdf_path,
        processing_date=datetime.utcnow(),
        metadata={
            'structured': structured,
            'fast': fast,
            'grouped': grouped,
            'no_llm': no_llm,
            'token_usage': {
                'total_tokens_in': token_snapshot.get('total_tokens_in', 0),
                'total_tokens_out': token_snapshot.get('total_tokens_out', 0),
                'total_tokens': token_snapshot.get('total_tokens', 0),
                'llm_calls': token_snapshot.get('llm_calls', 0),
            },
        },
        sections=sections,
    )
    
    # Armazenar no banco vetorizado para RAG
    if enable_rag:
        try:
            from app.db.vector_store import get_vector_store
            vector_store = get_vector_store()
            sections_data = [
                {
                    "id": s.id,
                    "title": s.title,
                    "content": s.processed_content or s.summary or "",  # Texto BRUTO para o RAG!
                    "page_range": s.page_range,
                }
                for s in doc.sections
            ]
            num_chunks = vector_store.add_document_chunks(doc.document_id, sections_data)
            doc.metadata["rag_chunks_created"] = num_chunks
        except Exception as e:
            import logging as _logging
            _logging.getLogger(__name__).warning(f"Erro ao indexar para RAG: {e}")

    # ── AGENTE REVISOR: Auditoria Pedagógica e Anti-Alucinação ──────────────
    try:
        audit_start = time.perf_counter()
        from app.pipelines.reviewer_agent import ContentReviewerAgent
        raw_combined_text = "\n\n".join([s.processed_content or "" for s in doc.sections])
        reviewer = ContentReviewerAgent()
        doc, audit_summary = reviewer.audit_document(raw_combined_text, doc)
        record_time("reviewer_audit", time.perf_counter() - audit_start)
    except Exception as e:
        import logging as _logging
        _logging.getLogger(__name__).warning(f"Erro na auditoria do Agente Revisor: {e}")
    
    record_time("pipeline_total", time.perf_counter() - pipeline_start)
    return doc

