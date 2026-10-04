import os
import re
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
    format_section_title,
    normalize_extracted_text,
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
    from app.pipelines.nlp_pipeline import (
        normalize_extracted_text,
        build_randomized_mc_options,
        reshuffle_mc_options,
    )
    quizzes: List[Quiz] = []
    letters = ["A", "B", "C", "D"]
    content_distractors = [
        "Afirmação inconsistente com o material didático.",
        "Informação não mencionada no documento analisado.",
        "Conclusão oposta ao que o texto apresenta.",
        "Detalhe secundário sem apoio no trecho recuperado.",
        "Generalização sem fundamentação no PDF.",
        "Interpretação parcial que distorce o conceito central.",
    ]

    for qi, q in enumerate(raw_questions):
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

        clean_q = normalize_extracted_text(clean_ocr_text(str(question)))
        clean_a = normalize_extracted_text(clean_ocr_text(str(answer)))
        clean_j = normalize_extracted_text(clean_ocr_text(str(justification)))
        clean_opts = [normalize_extracted_text(clean_ocr_text(str(o))) for o in options if str(o).strip()]

        if not clean_j and clean_a:
            clean_j = f"Fundamentado no seguinte trecho extraído do PDF: \"{clean_a[:180]}\""

        is_mc = str(qtype).lower() in ('multiple_choice', 'generated', 'mc', '')
        if is_mc:
            ans_letter = clean_a.strip().upper()[:1] if clean_a.strip().upper()[:1] in letters else None
            if len(clean_opts) >= 4 and ans_letter:
                # Já tem 4 opções: só reembaralha a posição do gabarito
                clean_opts, clean_a = reshuffle_mc_options(clean_opts, ans_letter)
            elif len(clean_opts) >= 4 and not ans_letter:
                # Gabarito veio como texto longo: localiza e embaralha
                clean_opts, clean_a = reshuffle_mc_options(clean_opts, clean_a)
            else:
                # Monta do zero com conteúdo do gabarito/justificativa e posição aleatória
                correct_body = clean_a.strip()
                if not correct_body or correct_body.upper() in letters:
                    # Extrai trecho da justificativa entre aspas, se houver
                    m = re.search(r'"([^"]{20,180})"', clean_j)
                    correct_body = m.group(1) if m else (clean_j[:120] if clean_j else "Conforme o texto do documento.")
                clean_opts, clean_a = build_randomized_mc_options(
                    correct_body,
                    content_distractors,
                )
            qtype = "multiple_choice"

        quizzes.append(Quiz(
            question=clean_q.strip(),
            type=qtype,
            options=clean_opts[:4],
            correct_answer=clean_a.strip(),
            justification=clean_j.strip(),
        ))
    return quizzes


def _is_valid_concept_name(name: str) -> bool:
    """Reject glued sentence fragments mistaken for ICONCEPT atoms."""
    if not name:
        return False
    n = name.strip()
    if len(n) < 3 or len(n) > 60:
        return False
    words = n.split()
    if len(words) > 6:
        return False
    # Too many chars without space → PDF glue artifact
    if len(words) == 1 and len(n) > 28:
        return False
    lower = n.lower()
    junk_prefixes = (
        "este ", "esta ", "isso ", "ode ", "odo ", "como ", "para ",
        "estecap", "odoutorado", "issão", "issao",
    )
    if any(lower.startswith(p) for p in junk_prefixes):
        return False
    # Prefer terms with letters, not pure punctuation
    if not re.search(r'[A-Za-záàâãéèêíïóôõúüçÁÀÂÃÉÈÊÍÏÓÔÕÚÜÇ]{3,}', n):
        return False
    return True


def _normalize_concepts(raw_concepts: List[Any]) -> List[Concept]:
    from app.pipelines.nlp_pipeline import normalize_extracted_text
    concepts: List[Concept] = []
    for i, c in enumerate(raw_concepts):
        if isinstance(c, Concept):
            name = normalize_extracted_text(c.name)
            if not _is_valid_concept_name(name):
                continue
            concepts.append(Concept(id=c.id, name=name, description=c.description or "", relationships=c.relationships))
        elif isinstance(c, dict):
            name = normalize_extracted_text(str(c.get('name') or c.get('concept') or ''))
            if not _is_valid_concept_name(name):
                continue
            cid = c.get('id') or f'c_{i}'
            concepts.append(Concept(id=str(cid), name=name))
        else:
            name = normalize_extracted_text(str(c))
            if not _is_valid_concept_name(name):
                continue
            concepts.append(Concept(id=f'c_{i}', name=name))
    return concepts


def process_pdf_to_document(
    pdf_path: str,
    *,
    structured: bool = False,
    fast: bool = False,
    grouped: bool = False,
    no_llm: bool = False,
    enable_rag: bool = True,
    page_range: Optional[tuple] = None,
    start_page: int = 1,
    end_page: Optional[int] = None,
    max_modules: Optional[int] = None,
) -> Document:
    pipeline_start = time.perf_counter()
    if page_range is None and end_page is not None:
        page_range = (start_page, end_page)

    if structured:
        extraction_start = time.perf_counter()
        doc_blocks = ingest_pdf_structured(pdf_path, extract_images=False, page_range=page_range)
        record_time("extract_structured", time.perf_counter() - extraction_start)
        sections_data = segment_text_from_blocks(doc_blocks.get('pages', []))
    else:
        extraction_start = time.perf_counter()
        text = extract_text_from_pdf(pdf_path, fast=fast, page_range=page_range)
        # Se a Fase 0 devolver vazio (cache quebrado / worker falhou), força reextração
        if not text or len(text.strip()) < 40:
            import logging as _logging
            _logging.getLogger(__name__).warning(
                "Fase 0: texto extraído quase vazio (%s chars). Reextraindo sem cache.",
                len((text or "").strip()),
            )
            text = extract_text_from_pdf(
                pdf_path,
                use_cache=False,
                fast=False,
                page_range=page_range,
            )
        record_time("extract_plain", time.perf_counter() - extraction_start)
        sections_data = segment_text(text)
        if not sections_data and text and len(text.strip()) >= 40:
            # Último recurso: uma seção única com o texto bruto
            eff_start = page_range[0] if page_range else start_page
            eff_end = page_range[1] if page_range else (end_page or start_page)
            sections_data = [{
                "id": "sec_0",
                "title": "Conteúdo do Documento",
                "content": text,
                "page_range": [eff_start, eff_end],
            }]

    if max_modules and max_modules > 0:
        sections_data = sections_data[:max_modules]

    def process_single_section(sec_data, idx: int, total_secs: int) -> Optional[Section]:
        section_start = time.perf_counter()
        content = sec_data.get('content', '') if isinstance(sec_data, dict) else str(sec_data)
        if not content:
            return None

        # PDF costuma vir com palavras grudadas — normalizar antes do NLP/UI
        content = normalize_extracted_text(content)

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
        raw_title = str(sec_data.get('title') or sec_data.get('id') or 'Seção') if isinstance(sec_data, dict) else 'Seção'
        section_title = format_section_title(raw_title)
        page_range = _normalize_page_range(sec_data.get('page_range') if isinstance(sec_data, dict) else None)

        # ── Criação da Seção EDUCOM ──────────────────────────────────────────
        section_obj = Section(
            id=section_id,
            title=section_title,
            page_range=page_range,
            summary=summary,
            concepts=_normalize_concepts(concepts_raw),
            mobile_cards=_normalize_cards(cards_raw),
            quizzes=_normalize_quizzes(questions_raw),
            processed_content=content,
            web_enrichment=None,
        )
        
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

    # ── EDUCOM.ML: Estruturação dos Modelos Conceitual (MC) e Instrucional (MI) ──
    try:
        from app.models.schema import ConceptualModel, InstructionalModel, Module, CDTCategory, InformationItem, InstructionalElement, InstructionalCategory
        modules_list: List[Module] = []
        for s in doc.sections:
            info_items = [
                InformationItem(
                    id=f"info_{s.id}_{i+1}",
                    concept_id=c.id,
                    category=CDTCategory.CONCEPT,
                    title=c.name,
                    content=s.summary or c.description or f"Conceito {c.name}",
                    order=i+1,
                )
                for i, c in enumerate(s.concepts)
            ]
            inst_elements = [
                InstructionalElement(
                    id=f"assessment_{s.id}",
                    module_id=s.id,
                    category=InstructionalCategory.ASSESSMENT,
                    title=f"Avaliação - {s.title}",
                    content=f"Questionário de avaliação com {len(s.quizzes)} questões.",
                    quizzes=s.quizzes,
                )
            ]
            s.information_items = info_items
            s.instructional_elements = inst_elements

            modules_list.append(Module(
                id=s.id,
                title=s.title,
                summary=s.summary,
                page_range=s.page_range,
                concepts=s.concepts,
                information_items=info_items,
                instructional_elements=inst_elements,
            ))
        doc.conceptual_model = ConceptualModel(modules=modules_list, relationships=[])
        doc.instructional_model = InstructionalModel(modules=modules_list)
    except Exception as e:
        import logging as _logging
        _logging.getLogger(__name__).warning(f"Erro ao instanciar modelos EDUCOM.ML: {e}")
    
    record_time("pipeline_total", time.perf_counter() - pipeline_start)
    return doc

