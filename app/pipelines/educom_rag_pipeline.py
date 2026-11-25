"""
EducomRAGPipeline - Pipeline principal de pesquisa do Agente Educom-AI.
Instanciação automatizada do Modelo Conceitual (MC) e Modelo Instrucional (MI)
para geração do JSON PIM (Platform Independent Model) segundo o framework EDUCOM-ML.

Fundamentação:
- DSR (Design Science Research) - Peffers et al. (2007)
- Teoria de Componentes Instrucionais (CDT) - Merrill (1983)
- Geração Aumentada por Recuperação (RAG) - Lewis et al. (2020)
- Engenharia Dirigida por Modelos (MDE) - Brambilla et al. (2012)
"""

import hashlib
import os
import re
import json
import subprocess
import time
import logging
from typing import List, Dict, Any, Optional, Tuple
from pydantic import ValidationError

from app.models.schema import (
    EducomPIMDocument,
    EducomMetadata,
    ConceptualModel,
    InstructionalModel,
    Domain,
    Module,
    ConceptItem,
    ConceptRelationship,
    CDTCard,
    EducomQuiz,
    Document,
    KnowledgeDomain,
    Concept,
    RelationshipType,
    InformationItem,
    CDTCategory,
    InstructionalElement,
    InstructionalCategory,
    Quiz,
    Section,
    MobileCard,
)
from app.models.prompts import (
    INSTRUCTIONAL_CDT_PROMPT,
    GROUNDED_ASSESSMENT_PROMPT,
    CONCEPTUAL_EXTRACTION_PROMPT,
    CONCEPTUAL_MODEL_PROMPT,
    ASSESSMENT_GENERATOR_PROMPT,
    ACADEMIC_TUTOR_PROMPT,
)
from app.pipelines.pdf_ingest import extract_text_from_pdf, clean_ocr_text
from app.pipelines.pdf_ingest_layout import ingest_pdf_structured
from app.pipelines.nlp_pipeline import (
    segment_text_from_blocks,
    segment_text,
    extract_concepts,
    extract_concepts_fast,
    call_llm,
    get_model_manager,
    reshuffle_mc_options,
    build_randomized_mc_options,
    is_caption_or_source,
    is_running_header_or_footer,
)
from app.db.vector_store import get_vector_store
from app.utils.llm_parsing import extract_first_json_object
from app.utils.metrics import record_time

logger = logging.getLogger(__name__)


def _normalize_for_literal_match(text: str) -> str:
    """Deshifeniza quebras de linha de PDF e colapsa espaços para comparação literal."""
    dehyphenated = re.sub(r'-\s*\n\s*', '', text or "")
    return re.sub(r'\s+', ' ', dehyphenated).strip()


def _truncate_at_word_boundary(text: str, max_chars: int = 220) -> str:
    """Limita texto ao máximo de caracteres sem cortar palavras ao meio e sem adicionar reticências."""
    clean = _normalize_for_literal_match(text)
    if len(clean) <= max_chars:
        return clean
    cutoff = clean[: max_chars + 1].rfind(" ")
    if cutoff >= max_chars // 2:
        trimmed = clean[:cutoff]
    else:
        trimmed = clean[:max_chars]
    return trimmed.rstrip(" ,;:-")


def _get_git_commit_short() -> str:
    """Obtém o hash curto do commit Git atual sem propagar falhas."""
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    except Exception:
        pass
    return "unknown"


def _compute_file_doc_id(pdf_path: str, page_range: Optional[Tuple[int, int]] = None) -> str:
    """Calcula um identificador determinístico SHA-256 para o PDF e intervalo de páginas."""
    h = hashlib.sha256()
    try:
        with open(pdf_path, "rb") as f:
            while True:
                chunk = f.read(8192)
                if not chunk:
                    break
                h.update(chunk)
    except OSError:
        h.update(os.path.abspath(pdf_path).encode("utf-8"))
    doc_id = f"doc_{h.hexdigest()[:12]}"
    if page_range:
        doc_id = f"{doc_id}_p{page_range[0]}_{page_range[1]}"
    return doc_id


class EducomRAGPipeline:
    """
    Fluxo principal de conversão semântica em fases (Capítulo 4 do TCC):
    - Fase 0: Ingestão, Fragmentação e Indexação Vetorial no ChromaDB.
    - Fase 1: Extração do Modelo Conceitual e Recuperação Contextual.
    - Fase 2: Organização Pedagógica CDT (Merrill, 1983) e Ancoragem Textual Obrigatória.
    - Fase 3 (Consolidação): Entrega do JSON PIM unificado validado com Pydantic.
    """

    def __init__(self, doc_id: Optional[str] = None, persist_dir: str = "./chroma_db"):
        self.doc_id = doc_id or "doc_educom"
        self.vector_store = get_vector_store(persist_dir=persist_dir)
        self.model_manager = get_model_manager()
        self.audit_exact_matches = 0
        self.audit_rejected_quotes = 0
        self.audit_llm_quizzes_evaluated = 0
        self.audit_extractive_fallback_quizzes = 0

    def run(
        self,
        pdf_path: str,
        domain_name: Optional[str] = None,
        output_json_path: Optional[str] = None,
        structured_layout: bool = True,
        top_k_concept: int = 4,
        top_k_module: int = 6,
        page_range: Optional[Tuple[int, int]] = None,
        max_modules: Optional[int] = None,
        strict_llm: bool = False,
        force_extractive: bool = False,
        chunk_size: int = 180,
        chunk_overlap: int = 40,
        min_similarity: float = 0.35,
    ) -> EducomPIMDocument:
        """
        Executa a esteira completa de ponta a ponta gerando o JSON PIM.

        Args:
            pdf_path: Caminho do arquivo PDF.
            domain_name: Nome do domínio temático (se None, inferido do texto/arquivo).
            output_json_path: Caminho opcional para gravar o JSON PIM gerado.
            structured_layout: Se True, extrai blocos com base em cabeçalhos do PDF.
            top_k_concept: top_k para busca contextual de conceitos (padrão 4, Código 4.1 do TCC).
            top_k_module: top_k para busca contextual de módulos (padrão 6, Seção 4.3 do TCC).
            page_range: Intervalo opcional de páginas (start_p, end_p) para focar a análise.
            max_modules: Limite máximo de módulos a processar (otimização para documentos grandes).
            strict_llm: Se True, falha se nenhum provedor LLM real responder.
            force_extractive: Se True, força execução determinística offline (sintetizador extrativo).
            chunk_size: Tamanho alvo de cada fragmento vetorial em palavras.
            chunk_overlap: Sobreposição de palavras entre fragmentos consecutivos.
            min_similarity: Limiar mínimo de similaridade cosseno na busca vetorial.

        Returns:
            EducomPIMDocument: Instância Pydantic validada do PIM.
        """
        start_time = time.perf_counter()
        self.audit_exact_matches = 0
        self.audit_rejected_quotes = 0
        self.audit_llm_quizzes_evaluated = 0
        self.audit_extractive_fallback_quizzes = 0
        self._run_tokens_in = 0
        self._run_tokens_out = 0
        self._run_llm_calls = 0
        self._run_llm_calls_succeeded = 0
        self._run_extractive_fallback_calls = 0
        self._run_backends: List[str] = []
        self._active_strict_llm = strict_llm
        self._active_force_extractive = force_extractive
        self._active_min_similarity = min_similarity

        active_doc_id = _compute_file_doc_id(pdf_path, page_range=page_range)

        # -----------------------------------------------------------------
        # FASE 0: Ingestão, Fragmentação e Indexação Vetorial
        # -----------------------------------------------------------------
        logger.info(f"[Educom-AI][Fase 0] Iniciando ingestão vetorial do documento: {pdf_path}")
        raw_text = ""
        sections_data: List[Dict[str, Any]] = []

        if structured_layout:
            try:
                doc_blocks = ingest_pdf_structured(pdf_path, extract_images=False, page_range=page_range)
                pages = doc_blocks.get("pages", [])
                sections_data = segment_text_from_blocks(pages)
                raw_text = "\n\n".join([s.get("content", "") for s in sections_data])
            except Exception as e:
                logger.warning(f"Falha na extração estruturada de layout: {e}. Alternando para plain text.")
                raw_text = clean_ocr_text(extract_text_from_pdf(pdf_path, fast=False, page_range=page_range))
                sections_data = segment_text(raw_text)
        else:
            raw_text = clean_ocr_text(extract_text_from_pdf(pdf_path, fast=False, page_range=page_range))
            sections_data = segment_text(raw_text)

        if not sections_data:
            sections_data = [{"id": "sec_0", "title": "Introdução", "content": raw_text[:2000]}]

        if max_modules and max_modules > 0:
            sections_data = sections_data[:max_modules]

        # Indexar seções e chunks no ChromaDB com sobreposição (overlap) e ancoragem de título
        chunks_to_index = [
            {
                "id": s.get("id", f"sec_{i}"),
                "title": s.get("title", f"Módulo {i}"),
                "content": s.get("content", ""),
                "processed_content": s.get("content", ""),
                "page_range": s.get("page_range", []),
            }
            for i, s in enumerate(sections_data)
        ]
        rag_chunks_created = self.vector_store.add_document_chunks(
            active_doc_id, chunks_to_index, chunk_size=chunk_size, chunk_overlap=chunk_overlap
        )
        logger.info(f"[Educom-AI][Fase 0] Indexados {rag_chunks_created} chunks no ChromaDB para doc_id={active_doc_id}")

        # -----------------------------------------------------------------
        # FASE 1: Extração do Modelo Conceitual e Recuperação Contextual
        # -----------------------------------------------------------------
        logger.info("[Educom-AI][Fase 1] Instanciando Modelo Conceitual (taxonomia e relações)")
        modules_list: List[Module] = []
        all_concept_items: List[ConceptItem] = []
        llm_relationships: List[Dict[str, Any]] = []
        llm_domain_candidates: List[str] = []
        concept_counter = 0

        for i, s in enumerate(sections_data):
            sec_id = s.get("id", f"sec_{i}")
            sec_title = s.get("title", f"Seção {i}")
            sec_content = s.get("content", "")

            module_concepts, mod_rels, mod_domain, concept_counter = self._extract_module_concepts(
                sec_content=sec_content,
                sec_title=sec_title,
                active_doc_id=active_doc_id,
                concept_counter=concept_counter,
                top_k=3,
            )
            if mod_domain:
                llm_domain_candidates.append(mod_domain)
            llm_relationships.extend(mod_rels)
            all_concept_items.extend(module_concepts)

            modules_list.append(Module(
                id=sec_id,
                title=sec_title,
                summary=self._build_module_summary(sec_content),
                page_range=s.get("page_range"),
                concepts=module_concepts,
            ))

        inferred_domain = domain_name or (llm_domain_candidates[0] if llm_domain_candidates else self._infer_domain_name(raw_text, pdf_path))
        domain_obj = Domain(domain_id="d_01", name_domain=inferred_domain)

        # Extrair relações semânticas (part-of, type-of, implies, uses)
        relationships = self._extract_concept_relationships(
            all_concept_items,
            raw_text,
            llm_relationships=llm_relationships,
            modules=modules_list,
        )

        conceptual_model = ConceptualModel(
            domain=domain_obj,
            modules=modules_list,
            relationships=relationships
        )

        # -----------------------------------------------------------------
        # FASE 2: Organização Pedagógica CDT (Merrill) e Avaliações Ancoradas
        # -----------------------------------------------------------------
        logger.info("[Educom-AI][Fase 2] Instanciando Modelo Instrucional com CDT e Ancoragem Textual")
        cdt_cards: List[CDTCard] = []
        quizzes: List[EducomQuiz] = []

        # 1. Geração de Microcards CDT com prompt INSTRUCTIONAL_CDT_PROMPT (Código 4.2 do TCC)
        for mod in modules_list:
            for conc in mod.concepts[:3]:
                # Código 4.1 do TCC: Recuperação vetorial contextual com top_k=4 e contingência
                retrieved_context, chunk_ids, best_excerpt = self._retrieve_concept_context_with_trace(
                    concept_name=conc.name,
                    active_doc_id=active_doc_id,
                    top_k=top_k_concept,
                    fallback_text=conc.description or mod.summary or mod.title
                )
                if not conc.source_chunk_ids and chunk_ids:
                    conc.source_chunk_ids = chunk_ids

                card = self._generate_cdt_card(
                    concept_id=conc.id,
                    concept_name=conc.name,
                    retrieved_context=retrieved_context,
                    ground_quote=conc.ground_quote or best_excerpt,
                    source_chunk_ids=chunk_ids,
                )
                cdt_cards.append(card)

        # 2. Geração de Quizzes Ancorados com ground_quote (Seção 4.4.2 / Código 4.3 do TCC)
        for mod in modules_list:
            # Recuperação contextual a nível de módulo (top_k=6)
            module_context, mod_chunk_ids = self._retrieve_module_context_with_trace(
                module_title=mod.title,
                concepts=[c.name for c in mod.concepts],
                active_doc_id=active_doc_id,
                top_k=top_k_module,
                fallback_text=mod.summary or raw_text[:1000]
            )

            mod_quizzes = self._generate_grounded_quizzes(
                module_id=mod.id,
                module_context=module_context,
                full_text=raw_text,
                source_chunk_ids=mod_chunk_ids,
            )
            quizzes.extend(mod_quizzes)

        instructional_model = InstructionalModel(
            quizzes=quizzes,
            cdt_cards=cdt_cards
        )

        # -----------------------------------------------------------------
        # FASE 3 (CONSOLIDAÇÃO): JSON PIM Unificado e Validação Pydantic
        # -----------------------------------------------------------------
        total_quizzes = len(quizzes)
        llm_evaluated = self.audit_llm_quizzes_evaluated
        exact_matches = self.audit_exact_matches
        rejected_quotes = self.audit_rejected_quotes
        extractive_fallbacks = self.audit_extractive_fallback_quizzes
        verification_rate = round(exact_matches / llm_evaluated, 2) if llm_evaluated > 0 else 0.0
        llm_calls_ok = getattr(self, "_run_llm_calls_succeeded", 0)
        extractive_calls = getattr(self, "_run_extractive_fallback_calls", 0)
        non_offline_backends = [b for b in self._run_backends if b != "sintetizador_extrativo_offline"]
        if non_offline_backends:
            active_backend = non_offline_backends[-1]
        elif self._run_backends:
            active_backend = self._run_backends[-1]
        else:
            active_backend = getattr(self.model_manager, "_active_backend", "none")

        if llm_calls_ok > 0 and extractive_calls == 0:
            execution_mode = "llm"
        elif llm_calls_ok > 0 and extractive_calls > 0:
            execution_mode = "hybrid_fallback"
        else:
            execution_mode = "extractive_offline"

        metadata_obj = EducomMetadata(
            structured=True,
            llm_backend=active_backend,
            execution_mode=execution_mode,
            embedding_model="all-MiniLM-L6-v2",
            token_usage={
                "tokens_in": self._run_tokens_in,
                "tokens_out": self._run_tokens_out,
                "total_tokens": self._run_tokens_in + self._run_tokens_out,
                "llm_calls": self._run_llm_calls,
                "llm_calls_succeeded": llm_calls_ok,
                "extractive_fallback_calls": extractive_calls,
            },
            rag_chunks_created=rag_chunks_created,
            source_file=pdf_path,
            pipeline_config={
                "chunk_size": chunk_size,
                "chunk_overlap": chunk_overlap,
                "min_similarity": min_similarity,
                "top_k_concept": top_k_concept,
                "top_k_module": top_k_module,
                "strict_llm": strict_llm,
                "force_extractive": force_extractive,
                "git_commit": _get_git_commit_short(),
            },
            audit_stats={
                "total_quizzes_generated": total_quizzes,
                "llm_quizzes_evaluated": llm_evaluated,
                "exact_quote_matches": exact_matches,
                "rejected_ungrounded_quizzes": rejected_quotes,
                "extractive_fallback_quizzes": extractive_fallbacks,
                "quote_exact_match_rate": verification_rate,
                "structural_pydantic_valid": False,
                "structural_pydantic_compliance": "0%",
            }
        )

        pim_payload = {
            "metadata": metadata_obj.model_dump(mode="json"),
            "conceptual_model": conceptual_model.model_dump(mode="json"),
            "instructional_model": instructional_model.model_dump(mode="json"),
        }
        try:
            pim_document = EducomPIMDocument.model_validate(pim_payload)
            pim_document.metadata.audit_stats["structural_pydantic_valid"] = True
            pim_document.metadata.audit_stats["structural_pydantic_compliance"] = "100%"
        except ValidationError as exc:
            logger.error("[Educom-AI][Fase 3] Falha na validação estrutural Pydantic: %s", exc)
            raise

        # Gravação em disco se solicitada ou no diretório padrão outputs/
        if output_json_path:
            os.makedirs(os.path.dirname(output_json_path) or ".", exist_ok=True)
            with open(output_json_path, "w", encoding="utf-8") as f:
                json.dump(pim_document.model_dump(mode="json"), f, indent=2, ensure_ascii=False)
            logger.info(f"[Educom-AI] JSON PIM gravado com sucesso em: {output_json_path}")

        record_time("educom_pipeline_total", time.perf_counter() - start_time)
        return pim_document

    # -----------------------------------------------------------------
    # MÉTODOS AUXILIARES: Chamada LLM rastreada e Recuperação Vetorial (Código 4.1)
    # -----------------------------------------------------------------
    def _call_tracked_llm(self, prompt: str, max_tokens: int = 400) -> str:
        """Executa geração via ModelManager contabilizando tokens, chamadas e backend desta execução."""
        gen = self.model_manager.generate_with_usage(
            prompt,
            max_tokens=max_tokens,
            strict_llm=getattr(self, "_active_strict_llm", None),
            force_extractive=getattr(self, "_active_force_extractive", False),
        )
        self._run_tokens_in = getattr(self, "_run_tokens_in", 0) + int(gen.get("tokens_in", 0))
        self._run_tokens_out = getattr(self, "_run_tokens_out", 0) + int(gen.get("tokens_out", 0))
        self._run_llm_calls = getattr(self, "_run_llm_calls", 0) + 1
        backend = gen.get("backend", "unknown")
        if backend == "sintetizador_extrativo_offline":
            self._run_extractive_fallback_calls = getattr(self, "_run_extractive_fallback_calls", 0) + 1
        else:
            self._run_llm_calls_succeeded = getattr(self, "_run_llm_calls_succeeded", 0) + 1
        if hasattr(self, "_run_backends"):
            self._run_backends.append(backend)
        return str(gen.get("text", ""))

    def _has_active_generative_llm(self) -> bool:
        """Indica se há um provedor generativo real (Gemini, Ollama ou llama.cpp) configurado."""
        if getattr(self, "_active_force_extractive", False):
            return False
        mm = self.model_manager
        has_gemini = bool(
            getattr(mm, "gemini_api_key", None)
            or os.environ.get("GEMINI_API_KEY")
            or os.environ.get("GOOGLE_GEMINI_API_KEY")
            or os.environ.get("GOOGLE_API_KEY")
        )
        has_ollama = bool(getattr(mm, "use_ollama", False))
        has_llama = bool(getattr(mm, "_backend", None) == "llama_cpp" and getattr(mm, "llm", None))
        return has_gemini or has_ollama or has_llama

    def _build_module_summary(self, sec_content: str) -> str:
        """Extrai uma síntese inicial fiel do texto bruto do módulo para fallback contextual."""
        sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', sec_content or "") if len(s.strip()) > 20]
        if sentences:
            return " ".join(sentences[:2])[:400]
        return (sec_content or "")[:400].strip()

    def _extract_module_concepts(
        self,
        sec_content: str,
        sec_title: str,
        active_doc_id: str,
        concept_counter: int,
        top_k: int = 3,
    ) -> Tuple[List[ConceptItem], List[Dict[str, Any]], Optional[str], int]:
        """
        Extrai conceitos atômicos e relações intra-módulo via LLM (quando ativo) ou
        via extração de sintagmas nominais + sentença âncora literal no texto-fonte.
        """
        concepts: List[ConceptItem] = []
        rels: List[Dict[str, Any]] = []
        inferred_domain: Optional[str] = None

        if self._has_active_generative_llm() and sec_content.strip():
            prompt = CONCEPTUAL_EXTRACTION_PROMPT.format(
                context=sec_content[:2500],
                max_concepts=top_k,
            )
            raw_resp = self._call_tracked_llm(prompt, max_tokens=450)
            parsed = extract_first_json_object(raw_resp)
            if isinstance(parsed, dict) and isinstance(parsed.get("concepts"), list):
                raw_dom = str(parsed.get("domain_name", "")).strip()
                if raw_dom and raw_dom.lower() not in {"nome do domínio", "geral"}:
                    inferred_domain = raw_dom[:120]

                local_id_map: Dict[str, str] = {}
                for c in parsed["concepts"][:top_k]:
                    if not isinstance(c, dict):
                        continue
                    c_name = str(c.get("name", "")).strip()
                    if len(c_name) < 2:
                        continue
                    c_id = f"c_{concept_counter}"
                    concept_counter += 1
                    orig_id = str(c.get("id", c_id))
                    local_id_map[orig_id] = c_id
                    local_id_map[c_name.lower()] = c_id

                    raw_quote = str(c.get("ground_quote", "")).strip()
                    verified_quote = self._find_literal_match(raw_quote, sec_content, sec_content)
                    if not verified_quote:
                        verified_quote = self._find_sentence_for_term(c_name, sec_content)

                    c_desc = str(c.get("description", "")).strip() or verified_quote or f"Conceito relacionado a {c_name} no módulo {sec_title}."
                    concepts.append(ConceptItem(
                        id=c_id,
                        name=c_name,
                        description=c_desc[:300],
                        ground_quote=_truncate_at_word_boundary(verified_quote, 220) if verified_quote else None,
                    ))

                for r in parsed.get("relationships", []):
                    if not isinstance(r, dict):
                        continue
                    src = local_id_map.get(str(r.get("source", ""))) or local_id_map.get(str(r.get("source", "")).lower())
                    tgt = local_id_map.get(str(r.get("target", ""))) or local_id_map.get(str(r.get("target", "")).lower())
                    rtype = str(r.get("type", "")).strip().lower().replace("_", "-")
                    if src and tgt and src != tgt and rtype in {"part-of", "type-of", "implies", "uses"}:
                        rels.append({
                            "source": src,
                            "target": tgt,
                            "type": rtype,
                            "description": str(r.get("description", "")).strip(),
                        })

        if not concepts:
            # Extração determinística priorizando sintagmas multi-palavras do módulo
            fast_terms = extract_concepts_fast(sec_content, top_k=top_k)
            dense_terms = extract_concepts(sec_content, top_k=top_k, fast=False)
            combined_terms: List[str] = []
            for term in fast_terms + dense_terms:
                cleaned_t = term.strip()
                if cleaned_t and not any(cleaned_t.lower() == x.lower() for x in combined_terms):
                    combined_terms.append(cleaned_t)
                if len(combined_terms) >= top_k:
                    break

            for term in combined_terms:
                c_id = f"c_{concept_counter}"
                concept_counter += 1
                anchor_sentence = self._find_sentence_for_term(term, sec_content)
                concepts.append(ConceptItem(
                    id=c_id,
                    name=term if any(ch.isupper() for ch in term) else term.capitalize(),
                    description=_truncate_at_word_boundary(anchor_sentence, 240) if anchor_sentence else f"Termo '{term}' identificado no módulo {sec_title}.",
                    ground_quote=_truncate_at_word_boundary(anchor_sentence, 220) if anchor_sentence else None,
                ))

        return concepts, rels, inferred_domain, concept_counter

    def _strip_noise_lines(self, text: str) -> str:
        """Remove linhas de legendas, fontes e cabeçalhos/rodapés correntes."""
        kept = [
            ln.strip()
            for ln in (text or "").splitlines()
            if ln.strip() and not is_caption_or_source(ln) and not is_running_header_or_footer(ln)
        ]
        return "\n".join(kept)

    def _find_sentence_for_term(self, term: str, text: str) -> str:
        """Localiza uma sentença literal do texto que mencione o termo."""
        if not text:
            return ""
        cleaned_text = self._strip_noise_lines(text)
        sentences = [
            _normalize_for_literal_match(s)
            for s in re.split(r'(?<=[.!?])\s+|\n+', cleaned_text)
            if len(s.strip()) > 15 and not is_caption_or_source(s) and not is_running_header_or_footer(s)
        ]
        if term:
            pattern = re.compile(rf'\b{re.escape(term)}\b', re.IGNORECASE)
            for s in sentences:
                if pattern.search(s):
                    return s
            for s in sentences:
                if term.lower() in s.lower():
                    return s
        return sentences[0] if sentences else ""

    def _retrieve_concept_context_with_trace(
        self,
        concept_name: str,
        active_doc_id: str,
        top_k: int = 4,
        fallback_text: str = ""
    ) -> Tuple[str, List[str], Optional[str]]:
        """
        Código 4.1 do TCC: Filtragem e recuperação vetorial contextual por conceito,
        retornando também os IDs dos chunks recuperados e o trecho inicial para rastreabilidade.
        """
        threshold = getattr(self, "_active_min_similarity", 0.35)
        try:
            matches = self.vector_store.search(
                query=concept_name,
                top_k=top_k,
                doc_id_filter=active_doc_id,
                min_similarity=threshold,
            )
            if matches:
                texts = [m["text"] for m in matches if m.get("text")]
                chunk_ids = [str(m["id"]) for m in matches if m.get("id")]
                first_clean = re.sub(r'^\[[^\]]+\]\s*', '', texts[0]).strip() if texts else ""
                excerpt = _truncate_at_word_boundary(first_clean, 220) if first_clean else None
                return "\n".join(texts), chunk_ids, excerpt
        except Exception as e:
            logger.warning(f"Erro na busca vetorial por conceito: {e}")

        fb = _truncate_at_word_boundary(fallback_text, 220) if fallback_text else None
        return fallback_text, [], fb

    def _retrieve_concept_context(
        self,
        concept_name: str,
        active_doc_id: str,
        top_k: int = 4,
        fallback_text: str = ""
    ) -> str:
        """
        Código 4.1 do TCC: Filtragem e recuperação vetorial contextual por conceito.
        """
        ctx, _, _ = self._retrieve_concept_context_with_trace(
            concept_name=concept_name,
            active_doc_id=active_doc_id,
            top_k=top_k,
            fallback_text=fallback_text,
        )
        return ctx

    def _retrieve_module_context_with_trace(
        self,
        module_title: str,
        concepts: List[str],
        active_doc_id: str,
        top_k: int = 6,
        fallback_text: str = ""
    ) -> Tuple[str, List[str]]:
        """
        Recuperação vetorial ampliada ao nível do módulo (top_k=6) com IDs dos chunks.
        """
        query = f"{module_title} " + " ".join(concepts)
        threshold = getattr(self, "_active_min_similarity", 0.35)
        try:
            matches = self.vector_store.search(
                query=query,
                top_k=top_k,
                doc_id_filter=active_doc_id,
                min_similarity=threshold,
            )
            if matches:
                texts = [m["text"] for m in matches if m.get("text")]
                chunk_ids = [str(m["id"]) for m in matches if m.get("id")]
                return "\n".join(texts), chunk_ids
        except Exception as e:
            logger.warning(f"Erro na busca vetorial por módulo: {e}")

        return fallback_text, []

    def _retrieve_module_context(
        self,
        module_title: str,
        concepts: List[str],
        active_doc_id: str,
        top_k: int = 6,
        fallback_text: str = ""
    ) -> str:
        """
        Recuperação vetorial ampliada ao nível do módulo (top_k=6) para elaboração de testes.
        """
        ctx, _ = self._retrieve_module_context_with_trace(
            module_title=module_title,
            concepts=concepts,
            active_doc_id=active_doc_id,
            top_k=top_k,
            fallback_text=fallback_text,
        )
        return ctx

    # -----------------------------------------------------------------
    # MÉTODOS AUXILIARES: Categorização CDT (Código 4.2)
    # -----------------------------------------------------------------
    def _generate_cdt_card(
        self,
        concept_id: str,
        concept_name: str,
        retrieved_context: str,
        ground_quote: Optional[str] = None,
        source_chunk_ids: Optional[List[str]] = None,
    ) -> CDTCard:
        """
        Gera microcard classificado segundo a Teoria de Componentes Instrucionais (CDT).
        Categorias: concept, fact, procedure, principle.
        """
        prompt = INSTRUCTIONAL_CDT_PROMPT.format(
            concept_name=concept_name,
            retrieved_context=retrieved_context[:1200]
        )
        raw_response = self._call_tracked_llm(prompt, max_tokens=250)
        parsed = extract_first_json_object(raw_response)

        valid_categories = {"concept", "fact", "procedure", "principle"}
        category = "concept"
        title = f"Conceito: {concept_name}"
        content = f"Definição e aplicação de {concept_name} segundo o material didático."
        explanatory = None
        exploratory = None

        if isinstance(parsed, dict):
            cat = str(parsed.get("category", "")).lower().strip()
            if cat in valid_categories:
                category = cat
            title = parsed.get("title", title)
            content = parsed.get("content", content)
            explanatory = parsed.get("explanatory")
            exploratory = parsed.get("exploratory")

        return CDTCard(
            id=f"card_{concept_id}",
            concept_id=concept_id,
            category=category,  # type: ignore
            title=str(title)[:100],
            content=str(content)[:300],
            explanatory=explanatory,
            exploratory=exploratory,
            ground_quote=_truncate_at_word_boundary(ground_quote, 220) if ground_quote else None,
            source_chunk_ids=source_chunk_ids or [],
        )

    # -----------------------------------------------------------------
    # MÉTODOS AUXILIARES: Ancoragem Textual e Descarte Anti-Alucinação (Seção 4.4.2 / Código 4.3)
    # -----------------------------------------------------------------
    def _generate_grounded_quizzes(
        self,
        module_id: str,
        module_context: str,
        full_text: str,
        source_chunk_ids: Optional[List[str]] = None,
    ) -> List[EducomQuiz]:
        """
        Gera questões avaliativas com citação textual obrigatória (ground_quote).
        Revisor anti-alucinação: descarta itens gerados pelo LLM sem correspondência
        literal verificada no documento-fonte (Seção 4.4.2 do TCC).
        """
        prompt = GROUNDED_ASSESSMENT_PROMPT.format(module_context=module_context[:1800])
        raw_response = self._call_tracked_llm(prompt, max_tokens=400)
        parsed = extract_first_json_object(raw_response)

        quizzes: List[EducomQuiz] = []
        raw_list: List[Any] = []
        if isinstance(parsed, dict):
            raw_list = parsed.get("quizzes") or parsed.get("questions") or []
            if not raw_list and "question" in parsed:
                raw_list = [parsed]

        for q in raw_list:
            if not isinstance(q, dict):
                continue
            self.audit_llm_quizzes_evaluated += 1
            question_text = str(q.get("question", "")).strip()
            raw_options = q.get("options", [])
            raw_correct = str(q.get("correct_answer", "A")).strip()
            ground_quote = str(q.get("ground_quote", "")).strip()

            # Verificação estrita: descarta item do LLM cuja citação não existe literalmente no PDF
            verified_quote = self._verify_quote_in_text(ground_quote, module_context, full_text)
            if verified_quote is None:
                logger.warning(
                    "[Educom-AI][Auditoria] Questão descartada no módulo '%s': citação sem correspondência literal no PDF.",
                    module_id,
                )
                continue

            options_in = raw_options[:4] if isinstance(raw_options, list) and len(raw_options) >= 4 else [
                f"A) {verified_quote[:120]}",
                "B) Afirmação incompatível com o material didático.",
                "C) Interpretação não sustentada pelo documento.",
                "D) Informação ausente no trecho recuperado.",
            ]
            shuffled_options, shuffled_letter = reshuffle_mc_options(options_in, raw_correct)

            verified_clean = _truncate_at_word_boundary(verified_quote, 220)
            justification = f'Baseia-se diretamente no documento: "{verified_clean}"'

            quizzes.append(EducomQuiz(
                id=f"quiz_{module_id}_{len(quizzes)}",
                module_id=module_id,
                question=question_text or f"Sobre o módulo {module_id}, assinale a alternativa correta:",
                options=shuffled_options,
                correct_answer=shuffled_letter if shuffled_letter in ["A", "B", "C", "D"] else "A",
                justification=justification,
                ground_quote=verified_clean,
                source_chunk_ids=source_chunk_ids or [],
            ))

        if not quizzes:
            # Contingência puramente extrativa a partir de sentença literal verificada do PDF
            quote = self._find_best_anchor_quote("Conceito principal", module_context or full_text)
            if quote:
                self.audit_extractive_fallback_quizzes += 1
                clean_quote = _truncate_at_word_boundary(quote, 220)
                options, correct_letter = build_randomized_mc_options(
                    clean_quote,
                    [
                        "O texto refuta completamente essa afirmação.",
                        "Trata-se de uma hipótese não mencionada no material analisado.",
                        "O documento apresenta conclusão oposta ao trecho citado.",
                        "Informação secundária sem respaldo no conteúdo didático.",
                    ],
                )
                quizzes.append(EducomQuiz(
                    id=f"quiz_{module_id}_0",
                    module_id=module_id,
                    question=f"De acordo com o texto do módulo {module_id}, qual afirmativa está fundamentada no material?",
                    options=options,
                    correct_answer=correct_letter,
                    justification=f'Baseia-se diretamente no documento: "{clean_quote}"',
                    ground_quote=clean_quote,
                    source_chunk_ids=source_chunk_ids or [],
                ))

        return quizzes

    def _find_literal_match(self, quote: str, context: str, full_text: str) -> Optional[str]:
        """Verifica se `quote` ocorre literalmente (normalizando espaços e hifenização) em `context` ou `full_text`."""
        clean_q = _normalize_for_literal_match((quote or "").strip().strip('"\''))
        if len(clean_q) < 12:
            return None

        for source in (context, full_text):
            if not source:
                continue
            norm_source = _normalize_for_literal_match(source)
            idx = norm_source.lower().find(clean_q.lower())
            if idx != -1:
                return _truncate_at_word_boundary(norm_source[idx: idx + len(clean_q)], 220)
        return None

    def _verify_quote_in_text(self, quote: str, context: str, full_text: str) -> Optional[str]:
        """
        Verifica a correspondência literal da citação no documento-fonte (Seção 4.4.2 do TCC).
        Retorna o trecho literal confirmado (até 220 chars, sem corte de palavra) ou None caso não exista no texto,
        permitindo o descarte do item não fundamentado em `_generate_grounded_quizzes`.
        """
        matched = self._find_literal_match(quote, context, full_text)
        if matched is not None:
            self.audit_exact_matches += 1
            logger.info(f"[Educom-AI][Auditoria] Citação literal confirmada: \"{matched[:60]}...\"")
            return matched

        self.audit_rejected_quotes += 1
        logger.info("[Educom-AI][Auditoria] Citação sem correspondência literal no documento-fonte; item rejeitado.")
        return None

    def _find_best_anchor_quote(self, query: str, context: str) -> str:
        """Localiza uma sentença âncora literal representativa no contexto (sem prefixos de chunk, legendas ou cabeçalhos)."""
        clean_ctx = self._strip_noise_lines(context or "")
        clean_ctx = re.sub(r'\[[^\]]+\]\s*', '', clean_ctx)
        clean_ctx = self._strip_noise_lines(clean_ctx)
        sentences = [
            _normalize_for_literal_match(s)
            for s in re.split(r'(?<=[.!?])\s+|\n+', clean_ctx)
            if len(s.strip()) > 20 and not is_caption_or_source(s) and not is_running_header_or_footer(s)
        ]
        if sentences:
            return _truncate_at_word_boundary(sentences[0], 220)
        return _truncate_at_word_boundary(clean_ctx, 220)

    # -----------------------------------------------------------------
    # MÉTODOS AUXILIARES: Inferência de Domínio e Relações Semânticas
    # -----------------------------------------------------------------
    def _infer_domain_name(self, text: str, pdf_path: str) -> str:
        """Infere o nome do domínio temático a partir de título representativo ou nome do arquivo."""
        lines = [line.strip() for line in text.split('\n') if len(line.strip()) > 5]
        for candidate in lines[:10]:
            if 6 <= len(candidate) < 80 and not candidate.isdigit() and not re.match(r'^(página|page)\s+\d+', candidate, re.IGNORECASE):
                return candidate.title()
        base_name = os.path.splitext(os.path.basename(pdf_path))[0]
        base_name = re.sub(r'[-_]', ' ', base_name).title()
        return base_name or "Tecnologias Educacionais"

    def _extract_concept_relationships(
        self,
        concepts: List[ConceptItem],
        context: str,
        llm_relationships: Optional[List[Dict[str, Any]]] = None,
        modules: Optional[List[Module]] = None,
    ) -> List[ConceptRelationship]:
        """
        Extrai relações semânticas do Modelo Conceitual: part-of, type-of, implies, uses (Seção 4.3).
        Prioriza relações validadas pelo LLM e co-ocorrência no nível de sentença com delimitadores
        de palavra (\b), evitando falsos positivos globais por substring.
        """
        relationships: List[ConceptRelationship] = []
        if len(concepts) < 2:
            return relationships

        valid_ids = {c.id for c in concepts}
        seen_edges = set()

        # 1. Relações estruturadas extraídas pelo LLM (validadas contra os IDs existentes)
        for r in (llm_relationships or []):
            src_id = r.get("source")
            tgt_id = r.get("target")
            rtype = str(r.get("type", "")).lower().replace("_", "-")
            if src_id in valid_ids and tgt_id in valid_ids and src_id != tgt_id and rtype in {"part-of", "type-of", "implies", "uses"}:
                edge_key = (src_id, tgt_id, rtype)
                if edge_key not in seen_edges:
                    seen_edges.add(edge_key)
                    relationships.append(ConceptRelationship(
                        source=src_id,
                        target=tgt_id,
                        type=rtype,
                        description=r.get("description") or f"Relação '{rtype}' extraída do texto.",
                    ))

        # 2. Análise de co-ocorrência por sentença com fronteiras de palavra (\b)
        sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', context or "") if len(s.strip()) > 10]
        type_of_re = re.compile(r'\b(?:é um tipo de|são tipos de|classifica-se como|categoria de|espécie de)\b', re.IGNORECASE)
        implies_re = re.compile(r'\b(?:implica|resulta em|acarreta|depende de|exige|pré-requisito)\b', re.IGNORECASE)
        uses_re = re.compile(r'\b(?:utiliza|usa|emprega|aplica|baseia-se em|faz uso de)\b', re.IGNORECASE)
        part_of_re = re.compile(r'\b(?:faz parte de|é parte de|compõe|composto por|contém|inclui|integra)\b', re.IGNORECASE)

        for sent in sentences:
            present = [
                c for c in concepts
                if re.search(rf'\b{re.escape(c.name)}\b', sent, re.IGNORECASE)
            ]
            if len(present) < 2:
                continue

            if type_of_re.search(sent):
                inferred_type = "type-of"
            elif implies_re.search(sent):
                inferred_type = "implies"
            elif uses_re.search(sent):
                inferred_type = "uses"
            elif part_of_re.search(sent):
                inferred_type = "part-of"
            else:
                inferred_type = "part-of"

            for idx in range(len(present) - 1):
                src = present[idx]
                tgt = present[idx + 1]
                if src.id == tgt.id:
                    continue
                edge_key = (src.id, tgt.id, inferred_type)
                if edge_key not in seen_edges:
                    seen_edges.add(edge_key)
                    relationships.append(ConceptRelationship(
                        source=src.id,
                        target=tgt.id,
                        type=inferred_type,
                        description=f"Co-ocorrência na sentença ('{inferred_type}'): {sent[:120]}",
                    ))

        # 3. Contingência estrutural mínima caso nenhuma sentença contenha pares co-ocorrentes
        if not relationships:
            if modules:
                for mod in modules:
                    mod_concepts = [c for c in mod.concepts if isinstance(c, ConceptItem)]
                    for j in range(len(mod_concepts) - 1):
                        relationships.append(ConceptRelationship(
                            source=mod_concepts[j].id,
                            target=mod_concepts[j + 1].id,
                            type="part-of",
                            description=f"Conceitos estruturalmente pertencentes ao módulo '{mod.title}'.",
                        ))
            if not relationships:
                for j in range(len(concepts) - 1):
                    relationships.append(ConceptRelationship(
                        source=concepts[j].id,
                        target=concepts[j + 1].id,
                        type="part-of",
                        description=f"Relação estrutural sequencial entre '{concepts[j].name}' e '{concepts[j + 1].name}'.",
                    ))

        return relationships

    def quick_index_pdf(
        self,
        pdf_path: str,
        page_range: Optional[Tuple[int, int]] = None,
        structured_layout: bool = True,
    ) -> Tuple[str, int, int]:
        """
        Indexa rapidamente o documento (ou intervalo de páginas) no ChromaDB sem gerar o PIM completo.
        Permite consulta instantânea (RAG pontual) em poucos segundos.
        Retorna: (doc_id, chunks_indexados, total_paginas)
        """
        doc_id = _compute_file_doc_id(pdf_path, page_range=page_range)

        total_pages = 1
        try:
            import fitz
            doc = fitz.open(pdf_path)
            total_pages = len(doc)
            doc.close()
        except Exception:
            try:
                import pdfplumber
                with pdfplumber.open(pdf_path) as pdf:
                    total_pages = len(pdf.pages)
            except Exception:
                pass

        sections_data: List[Dict[str, Any]] = []
        if structured_layout:
            try:
                doc_blocks = ingest_pdf_structured(pdf_path, extract_images=False, page_range=page_range)
                pages = doc_blocks.get("pages", [])
                sections_data = segment_text_from_blocks(pages)
            except Exception as e:
                logger.warning(f"Falha na extração estruturada rápida: {e}. Alternando para plain text.")
                raw_text = clean_ocr_text(extract_text_from_pdf(pdf_path, fast=True, page_range=page_range))
                sections_data = segment_text(raw_text)
        else:
            raw_text = clean_ocr_text(extract_text_from_pdf(pdf_path, fast=True, page_range=page_range))
            sections_data = segment_text(raw_text)

        if not sections_data:
            raw = clean_ocr_text(extract_text_from_pdf(pdf_path, fast=True, page_range=page_range))
            sections_data = [{"id": "sec_0", "title": "Geral", "content": raw[:4000]}]

        chunks_to_index = [
            {
                "id": s.get("id", f"sec_{i}"),
                "title": s.get("title", f"Módulo {i}"),
                "content": s.get("content", ""),
                "processed_content": s.get("content", ""),
                "page_range": s.get("page_range", []),
            }
            for i, s in enumerate(sections_data)
        ]
        rag_chunks = self.vector_store.add_document_chunks(
            doc_id, chunks_to_index, chunk_size=180, chunk_overlap=40
        )
        return doc_id, rag_chunks, total_pages

    def answer_query(
        self,
        query: str,
        doc_id: str,
        top_k: int = 12,
        min_similarity: float = 0.25,
        distance_threshold: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Responde a uma pergunta diretamente com busca semântica (RAG) em 1 chamada rápida à LLM.
        Adota persona didática de Tutor Acadêmico Especialista com diretrizes restritivas anti-alucinação.
        """
        threshold = min_similarity if distance_threshold is None else distance_threshold
        matches = self.vector_store.search(
            query=query,
            top_k=top_k,
            doc_id_filter=doc_id,
            min_similarity=threshold,
        )

        # Fallback de busca caso o threshold inicial seja muito estrito
        if not matches:
            matches = self.vector_store.search(
                query=query,
                top_k=top_k,
                doc_id_filter=doc_id,
                min_similarity=0.15,
            )

        if not matches:
            return {
                "answer": (
                    "A informação sobre o tema solicitado não está presente no intervalo de páginas selecionado do documento. "
                    "Por favor, consulte o sumário do material e ajuste o intervalo de páginas no menu lateral para abranger a seção correspondente."
                ),
                "sources": [],
            }

        context_parts = []
        sources = []
        for m in matches:
            sec_title = m.get("metadata", {}).get("section_title", "Trecho Didático")
            text = m.get("text", "").strip()
            sim = m.get("similarity", 0)
            context_parts.append(f"[Seção/Capítulo: {sec_title}]\n{text}")
            sources.append({
                "title": sec_title,
                "text": text,
                "similarity": sim,
            })

        combined_context = "\n\n---\n\n".join(context_parts)
        prompt = ACADEMIC_TUTOR_PROMPT.format(
            context=combined_context[:8000],
            query=query
        )

        gen_result = self.model_manager.generate_with_usage(prompt, max_tokens=600)
        return {
            "answer": gen_result.get("text", "").strip(),
            "sources": sources,
            "backend": gen_result.get("backend", "sintetizador_extrativo"),
            "tokens_in": gen_result.get("tokens_in", 0),
            "tokens_out": gen_result.get("tokens_out", 0),
        }

    # =========================================================================
    # Fase 0: Ingestão e Vetorização (O Motor do RAG)
    # =========================================================================
    def phase0_ingest_and_vectorize(
        self,
        sections_data: List[Dict[str, Any]],
        doc_id: Optional[str] = None,
    ) -> int:
        """Segmenta e vetoriza os blocos textuais no banco vetorial."""
        active_id = doc_id or getattr(self, "doc_id", "doc_educom")
        logger.info(f"[Fase 0] Indexando {len(sections_data)} seções no VectorStore para doc_id={active_id}")
        chunks_count = self.vector_store.add_document_chunks(active_id, sections_data)
        logger.info(f"[Fase 0] Concluída: {chunks_count} chunks indexados.")
        return chunks_count

    # =========================================================================
    # Fase 1: Instanciando o Modelo Conceitual (MC) via RAG
    # =========================================================================
    def phase1_generate_conceptual_model(
        self,
        document_text: str,
        doc_id: Optional[str] = None,
        top_k: int = 6,
    ) -> ConceptualModel:
        """Consulta o banco vetorial para identificar índice, tópicos e objetivos gerais."""
        active_doc_id = doc_id or getattr(self, "doc_id", "doc_educom")
        retrieved_overview = self.vector_store.search(
            query="introdução sumário tópicos objetivos conceitos gerais",
            top_k=top_k,
            doc_id_filter=active_doc_id,
        )
        if retrieved_overview:
            context_text = "\n\n".join([r["text"] for r in retrieved_overview])
        else:
            context_text = document_text[:3500]

        prompt = CONCEPTUAL_MODEL_PROMPT.format(context_text=context_text)
        response_text = call_llm(prompt)

        try:
            parsed = self._extract_json_from_response(response_text)
            modules: List[Module] = []
            all_relationships: List[ConceptRelationship] = []

            for mod_data in parsed.get("modules", []):
                concepts_list: List[Concept] = []
                for c_data in mod_data.get("concepts", []):
                    rel_list: List[ConceptRelationship] = []
                    for r_data in c_data.get("relationships", []):
                        rel_obj = ConceptRelationship(
                            source_concept_id=r_data.get("source_concept_id", c_data.get("id", "c_0")),
                            target_concept_id=r_data.get("target_concept_id", ""),
                            relation_type=self._parse_rel_type(r_data.get("relation_type", "part_of")),
                            description=r_data.get("description", ""),
                        )
                        rel_list.append(rel_obj)
                        all_relationships.append(rel_obj)

                    concepts_list.append(Concept(
                        id=str(c_data.get("id", f"c_{len(concepts_list)+1}")),
                        name=str(c_data.get("name", "Conceito")),
                        description=str(c_data.get("description", "")),
                        relationships=rel_list,
                    ))

                modules.append(Module(
                    id=str(mod_data.get("id", f"mod_{len(modules)+1}")),
                    title=str(mod_data.get("title", f"Módulo {len(modules)+1}")),
                    summary=str(mod_data.get("summary", "")),
                    concepts=concepts_list,
                ))

            if not modules:
                raise ValueError("Nenhum módulo retornado no parsing do JSON.")

            domain_data = parsed.get("domain", {})
            knowledge_domain = KnowledgeDomain(
                domain_id=str(domain_data.get("domain_id", "d_01")),
                name_domain=str(domain_data.get("name_domain") or domain_data.get("nameDomain") or "Domínio de Conhecimento"),
                author=str(domain_data.get("author", "Docente")),
                description=str(domain_data.get("description", "")),
                modules=modules,
            )

            return ConceptualModel(
                domain=knowledge_domain,
                modules=modules,
                relationships=all_relationships,
            )

        except Exception as e:
            logger.warning(f"[Fase 1] Fallback heurístico na geração do MC: {e}")
            return self._fallback_conceptual_model(document_text)

    # =========================================================================
    # Fase 2: Instanciando o Modelo Instrucional (MI) via RAG
    # =========================================================================
    def phase2_generate_instructional_model(
        self,
        conceptual_model: ConceptualModel,
        doc_id: Optional[str] = None,
    ) -> InstructionalModel:
        """Itera sobre conceitos gerando itens CDT e avaliações."""
        active_doc_id = doc_id or getattr(self, "doc_id", "doc_educom")
        instructional_modules: List[Module] = []

        for module in conceptual_model.modules:
            mod_information_items: List[InformationItem] = []
            mod_instructional_elements: List[InstructionalElement] = []

            for concept in module.concepts:
                c_name = concept.name if hasattr(concept, "name") else str(concept)
                c_id = concept.id if hasattr(concept, "id") else f"c_{id(concept)}"
                c_desc = concept.description if hasattr(concept, "description") else ""

                matches = self.vector_store.search(
                    query=f"{c_name} {c_desc}",
                    top_k=4,
                    doc_id_filter=active_doc_id,
                )
                retrieved_context = "\n".join([m["text"] for m in matches]) if matches else c_desc or (module.summary or "")

                cdt_prompt = INSTRUCTIONAL_CDT_PROMPT.format(
                    concept_name=c_name,
                    retrieved_context=retrieved_context
                )
                cdt_response = call_llm(cdt_prompt)

                try:
                    parsed_cdt = self._extract_json_from_response(cdt_response)
                    if "information_items" in parsed_cdt or "instructional_elements" in parsed_cdt:
                        for item in parsed_cdt.get("information_items", []):
                            mod_information_items.append(InformationItem(
                                id=f"info_{c_id}_{len(mod_information_items)+1}",
                                concept_id=c_id,
                                category=self._parse_cdt_category(item.get("category", "concept")),
                                title=str(item.get("title", c_name)),
                                content=str(item.get("content", "")),
                                order=int(item.get("order", len(mod_information_items)+1)),
                            ))

                        for elem in parsed_cdt.get("instructional_elements", []):
                            mod_instructional_elements.append(InstructionalElement(
                                id=f"elem_{c_id}_{len(mod_instructional_elements)+1}",
                                concept_id=c_id,
                                module_id=module.id,
                                category=self._parse_inst_category(elem.get("category", "explanatory")),
                                title=str(elem.get("title", f"Elemento {c_name}")),
                                content=str(elem.get("content", "")),
                            ))
                    else:
                        # Formato canônico retornado por INSTRUCTIONAL_CDT_PROMPT (Código 4.2)
                        mod_information_items.append(InformationItem(
                            id=f"info_{c_id}_{len(mod_information_items)+1}",
                            concept_id=c_id,
                            category=self._parse_cdt_category(parsed_cdt.get("category", "concept")),
                            title=str(parsed_cdt.get("title", c_name)),
                            content=str(parsed_cdt.get("content", "")),
                            order=len(mod_information_items) + 1,
                        ))
                        if parsed_cdt.get("explanatory"):
                            mod_instructional_elements.append(InstructionalElement(
                                id=f"elem_{c_id}_{len(mod_instructional_elements)+1}",
                                concept_id=c_id,
                                module_id=module.id,
                                category=InstructionalCategory.EXPLANATORY,
                                title=f"Explicação: {parsed_cdt.get('title', c_name)}",
                                content=str(parsed_cdt["explanatory"]),
                            ))
                        if parsed_cdt.get("exploratory"):
                            mod_instructional_elements.append(InstructionalElement(
                                id=f"elem_{c_id}_{len(mod_instructional_elements)+1}",
                                concept_id=c_id,
                                module_id=module.id,
                                category=InstructionalCategory.EXPLORATORY,
                                title=f"Exploração: {parsed_cdt.get('title', c_name)}",
                                content=str(parsed_cdt["exploratory"]),
                            ))
                except Exception as e:
                    logger.debug(f"[Fase 2] Fallback CDT para conceito '{c_name}': {e}")
                    mod_information_items.append(InformationItem(
                        id=f"info_{c_id}_1",
                        concept_id=c_id,
                        category=CDTCategory.CONCEPT,
                        title=c_name,
                        content=c_desc or f"Detalhes didáticos sobre {c_name}.",
                        order=1,
                    ))

            module_context_matches = self.vector_store.search(
                query=f"{module.title} {' '.join([c.name if hasattr(c, 'name') else str(c) for c in module.concepts])}",
                top_k=6,
                doc_id_filter=active_doc_id,
            )
            module_context = "\n".join([m["text"] for m in module_context_matches]) if module_context_matches else (module.summary or "")

            quiz_prompt = ASSESSMENT_GENERATOR_PROMPT.format(
                concept_or_module=module.title,
                retrieved_context=module_context,
            )
            quiz_response = call_llm(quiz_prompt)

            quizzes_list: List[Quiz] = []
            try:
                parsed_quiz = self._extract_json_from_response(quiz_response)
                for q in parsed_quiz.get("quizzes", []):
                    quizzes_list.append(Quiz(
                        question=str(q.get("question", "")),
                        type=str(q.get("type", "multiple_choice")),
                        options=[str(opt) for opt in q.get("options", [])],
                        correct_answer=str(q.get("correct_answer", "")),
                        justification=str(q.get("justification", "")),
                    ))
            except Exception as e:
                logger.debug(f"[Fase 2] Fallback no gerador de avaliação para módulo '{module.title}': {e}")
                quizzes_list.append(Quiz(
                    question=f"Qual é o foco principal do módulo {module.title}?",
                    type="multiple_choice",
                    options=["A) Compreensão teórica", "B) Aplicação prática", "C) Avaliação conceitual", "D) Todas as anteriores"],
                    correct_answer="D) Todas as anteriores",
                    justification=f"O módulo aborda {', '.join([c.name if hasattr(c, 'name') else str(c) for c in module.concepts])}.",
                ))

            assessment_element = InstructionalElement(
                id=f"assessment_{module.id}",
                module_id=module.id,
                category=InstructionalCategory.ASSESSMENT,
                title=f"Avaliação de Aprendizagem - {module.title}",
                content=f"Questionário de verificação contendo {len(quizzes_list)} questões.",
                quizzes=quizzes_list,
            )
            mod_instructional_elements.append(assessment_element)

            instructional_modules.append(Module(
                id=module.id,
                title=module.title,
                summary=module.summary,
                page_range=module.page_range,
                concepts=module.concepts,
                information_items=mod_information_items,
                instructional_elements=mod_instructional_elements,
            ))

        return InstructionalModel(modules=instructional_modules)

    def run_full_pipeline(
        self,
        document_text: str,
        sections_data: List[Dict[str, Any]],
        doc_id: Optional[str] = None,
    ) -> Document:
        """Executa as Fases 0, 1 e 2 gerando o Documento completo para o Motor MDE."""
        active_doc_id = doc_id or getattr(self, "doc_id", "doc_educom")
        self.phase0_ingest_and_vectorize(sections_data, doc_id=active_doc_id)
        conceptual_model = self.phase1_generate_conceptual_model(document_text, doc_id=active_doc_id)
        instructional_model = self.phase2_generate_instructional_model(conceptual_model, doc_id=active_doc_id)

        sections: List[Section] = []
        for mod in instructional_model.modules:
            mod_quizzes: List[Quiz] = []
            for elem in mod.instructional_elements:
                if elem.category == InstructionalCategory.ASSESSMENT:
                    mod_quizzes.extend(elem.quizzes)

            mod_cards = [
                MobileCard(title=item.title, content=item.content)
                for item in mod.information_items
            ]

            sections.append(Section(
                id=mod.id,
                title=mod.title,
                summary=mod.summary or "",
                page_range=mod.page_range,
                concepts=mod.concepts,
                mobile_cards=mod_cards,
                quizzes=mod_quizzes,
                information_items=mod.information_items,
                instructional_elements=mod.instructional_elements,
            ))

        return Document(
            document_id=active_doc_id,
            title=sections_data[0].get("title", "Documento Educacional") if sections_data else "Documento Educacional",
            metadata={
                "educom_version": "2.0",
                "pipeline": "RAG_EDUCOM_Agent",
                "modules_count": len(instructional_model.modules),
                "total_concepts": sum(len(m.concepts) for m in instructional_model.modules),
            },
            sections=sections,
            conceptual_model=conceptual_model,
            instructional_model=instructional_model,
        )

    def _extract_json_from_response(self, text: str) -> Dict[str, Any]:
        text_clean = text.strip()
        match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text_clean)
        if match:
            text_clean = match.group(1).strip()
        return json.loads(text_clean)

    def _parse_rel_type(self, raw_str: str) -> RelationshipType:
        raw_lower = str(raw_str).lower().strip()
        if "part" in raw_lower:
            return RelationshipType.PART_OF
        if "type" in raw_lower or "is_a" in raw_lower:
            return RelationshipType.TYPE_OF
        if "impli" in raw_lower:
            return RelationshipType.IMPLIES
        if "use" in raw_lower:
            return RelationshipType.USES
        return RelationshipType.ASSOCIATED_WITH

    def _parse_cdt_category(self, raw_str: str) -> CDTCategory:
        raw_lower = str(raw_str).lower().strip()
        if "fact" in raw_lower or "fato" in raw_lower:
            return CDTCategory.FACT
        if "proc" in raw_lower:
            return CDTCategory.PROCEDURE
        if "prin" in raw_lower:
            return CDTCategory.PRINCIPLE
        return CDTCategory.CONCEPT

    def _parse_inst_category(self, raw_str: str) -> InstructionalCategory:
        raw_lower = str(raw_str).lower().strip()
        if "explor" in raw_lower:
            return InstructionalCategory.EXPLORATORY
        if "assess" in raw_lower or "aval" in raw_lower or "test" in raw_lower:
            return InstructionalCategory.ASSESSMENT
        return InstructionalCategory.EXPLANATORY

    def _fallback_conceptual_model(self, text: str) -> ConceptualModel:
        extracted_names = extract_concepts(text, top_k=6, fast=True)
        concepts = [
            Concept(id=f"c_{i+1}", name=name, description=f"Conceito fundamental: {name}")
            for i, name in enumerate(extracted_names)
        ]
        rels = []
        if len(concepts) > 1:
            for i in range(1, len(concepts)):
                rels.append(ConceptRelationship(
                    source_concept_id=concepts[i].id,
                    target_concept_id=concepts[0].id,
                    relation_type=RelationshipType.PART_OF,
                    description=f"{concepts[i].name} é parte do domínio de {concepts[0].name}",
                ))

        module = Module(
            id="mod_1",
            title="Módulo de Introdução e Fundamentos",
            summary=text[:200] + "...",
            concepts=concepts,
        )
        domain = KnowledgeDomain(
            domain_id="d_01",
            name_domain="Fundamentos do Domínio",
            author="Docente",
            description=text[:200] + "...",
            modules=[module],
        )
        return ConceptualModel(domain=domain, modules=[module], relationships=rels)


def convert_document_to_pim(doc: Document) -> EducomPIMDocument:
    """
    Função de interoperabilidade: Converte uma instância padrão de Document
    (gerada pelo processor.py legado) no JSON PIM da abordagem EDUCOM-ML.
    """
    raw_title = doc.title.replace(".pdf", "")
    domain_name = re.sub(r'[-_]', ' ', raw_title).title()
    domain_obj = Domain(domain_id="d_01", name_domain=domain_name)

    modules: List[Module] = []
    all_concepts: List[ConceptItem] = []
    quizzes: List[EducomQuiz] = []
    cdt_cards: List[CDTCard] = []

    concept_idx = 0
    for sec in doc.sections:
        sec_concepts: List[ConceptItem] = []
        for c in sec.concepts:
            c_id = f"c_{concept_idx}"
            concept_idx += 1
            desc = getattr(c, "definition", None) or getattr(c, "description", "") or ""
            item = ConceptItem(id=c_id, name=c.name.capitalize(), description=desc)
            sec_concepts.append(item)
            all_concepts.append(item)

            cdt_cards.append(CDTCard(
                id=f"card_{c_id}",
                concept_id=c_id,
                category="concept",
                title=f"Conceito: {c.name.capitalize()}",
                content=desc or f"Definição pedagógica de {c.name} estruturada para dispositivos móveis.",
                explanatory=sec.summary or None,
                exploratory=f"Como o conceito {c.name} se aplica no contexto estudado?",
                ground_quote=_truncate_at_word_boundary(sec.summary, 220) if sec.summary else None,
            ))

        modules.append(Module(
            id=sec.id,
            title=sec.title,
            summary=sec.summary,
            page_range=sec.page_range,
            concepts=sec_concepts
        ))

        for i, q in enumerate(sec.quizzes):
            quote = _truncate_at_word_boundary(getattr(q, "ground_quote", None) or "", 220)
            justification = q.justification
            if quote and "Baseia-se diretamente" not in justification:
                justification = f'Baseia-se diretamente no documento: "{quote}"'

            quizzes.append(EducomQuiz(
                id=f"quiz_{sec.id}_{i}",
                module_id=sec.id,
                question=q.question,
                options=q.options if q.options else ["A) Opção 1", "B) Opção 2", "C) Opção 3", "D) Opção 4"],
                correct_answer=q.correct_answer or "A",
                justification=justification,
                ground_quote=quote or None,
            ))

    pipeline_helper = EducomRAGPipeline()
    full_sec_text = "\n".join(s.processed_content or s.summary or "" for s in doc.sections)
    relationships = pipeline_helper._extract_concept_relationships(all_concepts, full_sec_text, modules=modules)

    conceptual_model = ConceptualModel(
        domain=domain_obj,
        modules=modules,
        relationships=relationships
    )

    token_meta = doc.metadata.get("token_usage", {})
    exact_quotes_count = sum(1 for q in quizzes if q.ground_quote)
    match_rate = round(exact_quotes_count / len(quizzes), 2) if quizzes else 0.0
    metadata_obj = EducomMetadata(
        structured=True,
        llm_backend=str(doc.metadata.get("llm_backend", "converted_from_document")),
        token_usage={
            "total_tokens": int(token_meta.get("total_tokens", 0)),
            "llm_calls": int(token_meta.get("llm_calls", 0)),
        },
        rag_chunks_created=int(doc.metadata.get("rag_chunks_created", 0)),
        source_file=doc.source_file or doc.title,
        audit_stats={
            "total_quizzes_generated": len(quizzes),
            "exact_quote_matches": exact_quotes_count,
            "rejected_ungrounded_quizzes": 0,
            "quote_exact_match_rate": match_rate,
            "structural_pydantic_valid": True,
            "structural_pydantic_compliance": "100%",
        }
    )

    return EducomPIMDocument(
        metadata=metadata_obj,
        conceptual_model=conceptual_model,
        instructional_model=InstructionalModel(
            quizzes=quizzes,
            cdt_cards=cdt_cards
        )
    )
