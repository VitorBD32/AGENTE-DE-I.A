import json
import logging
import re
from typing import List, Dict, Any, Optional
from app.models.schema import (
    KnowledgeDomain,
    ConceptualModel,
    InstructionalModel,
    Module,
    Concept,
    ConceptRelationship,
    RelationshipType,
    InformationItem,
    CDTCategory,
    InstructionalElement,
    InstructionalCategory,
    Quiz,
    Document,
    Section,
    MobileCard,
)
from app.models.prompts import (
    CONCEPTUAL_MODEL_PROMPT,
    INSTRUCTIONAL_CDT_PROMPT,
    ASSESSMENT_GENERATOR_PROMPT,
)
from app.pipelines.nlp_pipeline import call_llm, extract_concepts
from app.db.vector_store import get_vector_store

logger = logging.getLogger(__name__)


class EducomRAGPipeline:
    """
    Pipeline Oficial do Agente de Inteligência Artificial para EDUCOM.ML com RAG:
    - Fase 0: Ingestão Semântica e Vetorização
    - Fase 1: Geração do Modelo Conceitual (MC)
    - Fase 2: Geração do Modelo Instrucional (MI com CDT e 5-10 Questões de Teste)
    """

    def __init__(self, doc_id: Optional[str] = None):
        self.doc_id = doc_id or "doc_educom"
        self.vector_store = get_vector_store()

    # =========================================================================
    # Fase 0: Ingestão e Vetorização (O Motor do RAG)
    # =========================================================================
    def phase0_ingest_and_vectorize(
        self,
        sections_data: List[Dict[str, Any]],
        doc_id: Optional[str] = None,
    ) -> int:
        """
        Segmenta e vetoriza os blocos textuais no banco vetorial.
        """
        if doc_id:
            self.doc_id = doc_id
        logger.info(f"[Fase 0] Indexando {len(sections_data)} seções no VectorStore para doc_id={self.doc_id}")
        chunks_count = self.vector_store.add_document_chunks(self.doc_id, sections_data)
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
        """
        Consulta o banco vetorial para identificar índice, tópicos e objetivos gerais,
        segmentando módulos e extraindo conceitos com relacionamentos part-of, type-of e de domínio.
        """
        active_doc_id = doc_id or self.doc_id
        
        # Retrieval para visão geral do documento
        retrieved_overview = self.vector_store.search(
            query="introdução sumário tópicos objetivos conceitos gerais",
            top_k=top_k,
            doc_id_filter=active_doc_id,
        )
        
        if retrieved_overview:
            context_text = "\n\n".join([r["text"] for r in retrieved_overview])
        else:
            # Fallback para o início do texto bruto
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
        """
        Itera sobre cada conceito do MC, realizando buscas semânticas direcionadas para:
        1. Gerar Itens de Informação categorizados na CDT (conceito, fato, procedimento, princípio).
        2. Gerar Elementos Instrucionais Complementares (explanatórios, exploratórios).
        3. Gerar Elementos de Avaliação (5 a 10 questões com fundamentação).
        """
        active_doc_id = doc_id or self.doc_id
        instructional_modules: List[Module] = []

        for module in conceptual_model.modules:
            mod_information_items: List[InformationItem] = []
            mod_instructional_elements: List[InstructionalElement] = []

            # 1. Refinamento por conceito via RAG
            for concept in module.concepts:
                # Retrieval direcionado para o conceito
                matches = self.vector_store.search(
                    query=f"{concept.name} {concept.description}",
                    top_k=4,
                    doc_id_filter=active_doc_id,
                )
                retrieved_context = "\n".join([m["text"] for m in matches]) if matches else concept.description or module.summary

                # CDT & Elementos complementares
                cdt_prompt = INSTRUCTIONAL_CDT_PROMPT.format(
                    concept_name=concept.name,
                    retrieved_context=retrieved_context
                )
                cdt_response = call_llm(cdt_prompt)

                try:
                    parsed_cdt = self._extract_json_from_response(cdt_response)
                    for item in parsed_cdt.get("information_items", []):
                        mod_information_items.append(InformationItem(
                            id=f"info_{concept.id}_{len(mod_information_items)+1}",
                            concept_id=concept.id,
                            category=self._parse_cdt_category(item.get("category", "concept")),
                            title=str(item.get("title", concept.name)),
                            content=str(item.get("content", "")),
                            order=int(item.get("order", len(mod_information_items)+1)),
                        ))

                    for elem in parsed_cdt.get("instructional_elements", []):
                        mod_instructional_elements.append(InstructionalElement(
                            id=f"elem_{concept.id}_{len(mod_instructional_elements)+1}",
                            concept_id=concept.id,
                            module_id=module.id,
                            category=self._parse_inst_category(elem.get("category", "explanatory")),
                            title=str(elem.get("title", f"Elemento {concept.name}")),
                            content=str(elem.get("content", "")),
                        ))
                except Exception as e:
                    logger.debug(f"[Fase 2] Fallback CDT para conceito '{concept.name}': {e}")
                    mod_information_items.append(InformationItem(
                        id=f"info_{concept.id}_1",
                        concept_id=concept.id,
                        category=CDTCategory.CONCEPT,
                        title=concept.name,
                        content=concept.description or f"Detalhes didáticos sobre {concept.name}.",
                        order=1,
                    ))

            # 2. Gerador de Testes do Módulo (5 a 10 questões com Grounding RAG)
            module_context_matches = self.vector_store.search(
                query=f"{module.title} {' '.join([c.name for c in module.concepts])}",
                top_k=6,
                doc_id_filter=active_doc_id,
            )
            module_context = "\n".join([m["text"] for m in module_context_matches]) if module_context_matches else module.summary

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
                    justification=f"O módulo aborda {', '.join([c.name for c in module.concepts])}.",
                ))

            # Adicionar elemento de avaliação com as questões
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

    # =========================================================================
    # Execução Ponta a Ponta e Exportação MDE (PSM)
    # =========================================================================
    def run_full_pipeline(
        self,
        document_text: str,
        sections_data: List[Dict[str, Any]],
        doc_id: Optional[str] = None,
    ) -> Document:
        """Executa as Fases 0, 1 e 2 gerando o Documento completo para o Motor MDE."""
        active_doc_id = doc_id or self.doc_id

        # Fase 0
        self.phase0_ingest_and_vectorize(sections_data, doc_id=active_doc_id)

        # Fase 1
        conceptual_model = self.phase1_generate_conceptual_model(document_text, doc_id=active_doc_id)

        # Fase 2
        instructional_model = self.phase2_generate_instructional_model(conceptual_model, doc_id=active_doc_id)

        # Construir Sections compatíveis com UI e downstream
        sections: List[Section] = []
        for mod in instructional_model.modules:
            # Extrair quizzes do elemento de avaliação
            mod_quizzes: List[Quiz] = []
            for elem in mod.instructional_elements:
                if elem.category == InstructionalCategory.ASSESSMENT:
                    mod_quizzes.extend(elem.quizzes)

            # Extrair cards dos itens de informação
            mod_cards = [
                MobileCard(title=item.title, content=item.content)
                for item in mod.information_items
            ]

            sections.append(Section(
                id=mod.id,
                title=mod.title,
                summary=mod.summary,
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

    # =========================================================================
    # Helpers Internos
    # =========================================================================
    def _extract_json_from_response(self, text: str) -> Dict[str, Any]:
        """Extrai bloco JSON mesmo se o LLM enviar markdown delimitado por backticks."""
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
        """Fallback determinístico usando extração de conceitos básica."""
        extracted_names = extract_concepts(text, top_k=6, fast=True)
        concepts = [
            Concept(id=f"c_{i+1}", name=name, description=f"Conceito fundamental: {name}")
            for i, name in enumerate(extracted_names)
        ]
        
        # Criar relação hierárquica básica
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
