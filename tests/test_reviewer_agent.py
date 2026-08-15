import pytest
from app.pipelines.reviewer_agent import ContentReviewerAgent, AuditResult
from app.models.schema import Document, Section, Quiz, MobileCard, Concept


def test_reviewer_agent_faithfulness_high():
    reviewer = ContentReviewerAgent()
    source_text = "As mitocôndrias são organelas celulares responsáveis pela respiração celular e síntese de ATP."
    generated_text = "A mitocôndria realiza respiração celular e sintetiza ATP para as células."

    score = reviewer.compute_faithfulness_score(source_text, generated_text)
    assert score >= 0.70


def test_reviewer_agent_faithfulness_low():
    reviewer = ContentReviewerAgent()
    source_text = "A Revolução Francesa iniciou em 1789 e transformou a política europeia."
    generated_text = "Computação quântica utiliza qubits para realizar operações em superposição."

    score = reviewer.compute_faithfulness_score(source_text, generated_text)
    assert score < 0.40


def test_reviewer_agent_validate_and_fix_quiz():
    reviewer = ContentReviewerAgent()
    source_text = "O sistema solar é composto por oito planetas principais orbitando ao redor do Sol."

    # Quiz com gabarito inválido e opções faltantes
    bad_quiz = Quiz(
        question="Quantos planetas existem no sistema solar?",
        type="multiple_choice",
        options=["A) 8 planetas", "B) 5 planetas"],
        correct_answer="X",  # Inválido
        justification=""  # Vazio
    )

    fixed_quiz, corrections = reviewer.validate_and_fix_quiz(source_text, bad_quiz, 0)
    assert len(fixed_quiz.options) == 4
    assert fixed_quiz.correct_answer in ["A", "B", "C", "D"]
    assert len(fixed_quiz.justification) > 10
    assert len(corrections) >= 2


def test_reviewer_agent_audit_document():
    reviewer = ContentReviewerAgent()
    source_text = "Python é uma linguagem de programação de alto nível, interpretada e com tipagem dinâmica."

    doc = Document(
        document_id="doc_test_123",
        title="Python Basics",
        metadata={},
        sections=[
            Section(
                id="sec_0",
                title="Introdução ao Python",
                summary="Python é uma linguagem de alto nível interpretada.",
                concepts=[Concept(id="c_0", name="Python")],
                mobile_cards=[MobileCard(title="Python", content="Linguagem de alto nível interpretada.")],
                quizzes=[
                    Quiz(
                        question="Qual é a característica de tipagem do Python?",
                        type="multiple_choice",
                        options=["A) Tipagem dinâmica", "B) Tipagem estática", "C) Sem tipagem", "D) Apenas binária"],
                        correct_answer="A",
                        justification="Python possui tipagem dinâmica conforme o documento."
                    )
                ],
                processed_content=source_text
            )
        ]
    )

    certified_doc, audit_summary = reviewer.audit_document(source_text, doc)
    assert isinstance(audit_summary, AuditResult)
    assert audit_summary.schema_valid is True
    assert audit_summary.faithfulness_score >= 0.70
    assert "audit" in certified_doc.metadata
    assert certified_doc.metadata["audit"]["status"] in ["APPROVED", "APPROVED_WITH_MODIFICATIONS"]
