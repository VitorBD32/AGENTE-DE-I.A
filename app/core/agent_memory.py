"""
Módulo de Memória e Autoaperfeiçoamento do Agente de IA.

Implementa os 4 pilares:
1. Persistência de Lições Aprendidas (save_learning / get_relevant_learnings)
2. Loop Reflexivo Heurístico (reflect_on_section_output)
3. Injeção Dinâmica de Contexto (build_learning_prompt_injection)
4. Suporte à Interface (get_memory_summary)
"""

from __future__ import annotations

import uuid
import re
from datetime import datetime
from typing import List, Optional, Tuple


# ──────────────────────────────────────────────────────────────────────────────
# 1. PERSISTÊNCIA DE LIÇÕES
# ──────────────────────────────────────────────────────────────────────────────

def save_learning(
    db,
    lesson: str,
    category: str = "general",
    source: str = "reflexao_automatica",
    score: float = 0.5,
) -> None:
    """
    Persiste uma lição aprendida no banco de dados.

    Args:
        db: Sessão SQLAlchemy
        lesson: Texto descrevendo a lição (ex: "Quando há poucos parágrafos, o modelo gera quizzes vazios")
        category: 'quiz' | 'concept' | 'summary' | 'card' | 'general'
        source: 'feedback_negativo' | 'reflexao_automatica' | 'usuario'
        score: Relevância (0.0 a 1.0). Aumenta com feedbacks positivos correlatos.
    """
    from app.db.models import AgentLearning  # import lazy para evitar circular
    learning = AgentLearning(
        id=str(uuid.uuid4()),
        category=category,
        lesson=lesson.strip()[:2000],  # Limitar tamanho
        score=score,
        source=source,
        created_at=datetime.utcnow(),
    )
    db.add(learning)
    db.commit()


def get_relevant_learnings(
    db,
    context_keywords: List[str],
    categories: Optional[List[str]] = None,
    top_k: int = 3,
) -> List[str]:
    """
    Recupera lições relevantes do banco baseado em palavras-chave do contexto.
    Usa correspondência simples de texto (sem LLM) para ser eficiente.

    Args:
        db: Sessão SQLAlchemy
        context_keywords: Palavras-chave do texto atual (ex: ['blockchain', 'smart contracts'])
        categories: Filtrar por categorias específicas
        top_k: Máximo de lições a retornar (limitado para não estourar o contexto do modelo)

    Returns:
        Lista de strings com as lições mais relevantes
    """
    from app.db.models import AgentLearning
    query = db.query(AgentLearning).order_by(AgentLearning.score.desc())
    if categories:
        query = query.filter(AgentLearning.category.in_(categories))

    all_learnings = query.all()
    if not all_learnings:
        return []

    # Calcular relevância por correspondência de keywords
    scored: List[Tuple[float, str]] = []
    kw_lower = [k.lower() for k in context_keywords]
    for learning in all_learnings:
        lesson_lower = learning.lesson.lower()
        matches = sum(1 for kw in kw_lower if kw in lesson_lower)
        # Score combinado: matches de keyword + score do banco
        combined = matches * 0.6 + learning.score * 0.4
        scored.append((combined, learning.lesson))

    # Ordenar por relevância e retornar top_k
    scored.sort(key=lambda x: x[0], reverse=True)
    return [lesson for _, lesson in scored[:top_k] if scored[0][0] > 0]


# ──────────────────────────────────────────────────────────────────────────────
# 2. LOOP REFLEXIVO (sem chamar LLM — apenas heurísticas)
# ──────────────────────────────────────────────────────────────────────────────

def reflect_on_section_output(
    summary: str,
    concepts: List,
    quizzes: List,
    cards: List,
    raw_text: str = "",
) -> Tuple[bool, List[str]]:
    """
    Avalia heuristicamente a qualidade da saída do agente para uma seção.

    Retorna:
        (is_good: bool, lessons: List[str]) — True se qualidade OK, 
        mais lista de lições aprendidas detectadas
    """
    issues: List[str] = []
    lessons: List[str] = []

    # Verificar resumo
    if not summary or len(summary.split()) < 10:
        issues.append("resumo_vazio")
        lessons.append(
            "Quando o resumo tem menos de 10 palavras, o texto de entrada provavelmente "
            "tem formatação não-textual (tabelas, listas numéricas). Use extração estruturada."
        )

    # Verificar conceitos
    valid_concepts = [c for c in concepts if hasattr(c, "name") and c.name and len(c.name) > 2]
    if len(valid_concepts) == 0:
        issues.append("conceitos_vazios")
        lessons.append(
            "Conceitos vazios indicam que o modelo não extraiu termos do texto. "
            "Ative o fallback de extração local por frequência de palavras."
        )
    elif len(valid_concepts) < 3 and raw_text and len(raw_text) > 500:
        issues.append("poucos_conceitos")
        lessons.append(
            "Texto longo mas poucos conceitos gerados. O modelo provavelmente truncou a saída. "
            "Reduza o tamanho do prompt ou aumente max_tokens para geração de conceitos."
        )

    # Verificar quizzes
    valid_quizzes = [
        q for q in quizzes
        if hasattr(q, "question") and q.question and len(q.question) > 10
        and hasattr(q, "correct_answer") and q.correct_answer
    ]
    if len(valid_quizzes) == 0:
        issues.append("quizzes_vazios")
        lessons.append(
            "Quizzes completamente vazios: o modelo não gerou questões válidas. "
            "Verificar se o prompt de geração de questões está chegando com texto suficiente."
        )

    # Verificar cards
    valid_cards = [
        c for c in cards
        if hasattr(c, "title") and c.title and len(c.title) > 2
        and hasattr(c, "content") and c.content and len(c.content) > 5
    ]
    if len(valid_cards) == 0:
        issues.append("cards_vazios")
        lessons.append(
            "Flashcards vazios gerados. O fallback de cards deve usar os conceitos extraídos "
            "para criar cards básicos com formato 'Conceito: explicação breve'."
        )

    is_good = len(issues) == 0
    return is_good, lessons


# ──────────────────────────────────────────────────────────────────────────────
# 3. INJEÇÃO DINÂMICA DE CONTEXTO
# ──────────────────────────────────────────────────────────────────────────────

def build_learning_prompt_injection(learnings: List[str]) -> str:
    """
    Formata as lições aprendidas para injeção no início do prompt do LLM.
    Limitado e conciso para não consumir tokens do modelo pequeno.

    Args:
        learnings: Lista de strings com lições aprendidas

    Returns:
        Bloco de texto para adicionar ao prompt
    """
    if not learnings:
        return ""

    # Truncar cada lição para no máximo 100 caracteres
    short_lessons = [f"- {l[:100]}" for l in learnings[:3]]
    block = "REGRAS APRENDIDAS (siga obrigatoriamente):\n" + "\n".join(short_lessons) + "\n\n"
    return block


def extract_keywords_from_text(text: str, top_k: int = 5) -> List[str]:
    """Extrai palavras-chave simples do texto para busca de lições relevantes."""
    stopwords = {
        "a", "o", "e", "de", "do", "da", "dos", "das", "em", "no", "na",
        "para", "com", "sem", "por", "sobre", "entre", "mais", "como",
        "que", "uma", "isso", "esse", "essa", "este", "esta", "um",
    }
    words = re.findall(r'\w+', text.lower())
    words = [w for w in words if len(w) > 4 and w not in stopwords and not w.isnumeric()]
    from collections import Counter
    counts = Counter(words)
    return [w for w, _ in counts.most_common(top_k)]


# ──────────────────────────────────────────────────────────────────────────────
# 4. SUPORTE À INTERFACE (Streamlit)
# ──────────────────────────────────────────────────────────────────────────────

def get_memory_summary(db) -> List[dict]:
    """
    Retorna um sumário das lições salvas para exibição na interface.

    Returns:
        Lista de dicts com {id, category, lesson, score, source, created_at}
    """
    from app.db.models import AgentLearning
    learnings = (
        db.query(AgentLearning)
        .order_by(AgentLearning.created_at.desc())
        .limit(50)
        .all()
    )
    return [
        {
            "id": l.id,
            "category": l.category,
            "lesson": l.lesson,
            "score": round(l.score, 2),
            "source": l.source,
            "created_at": l.created_at.strftime("%d/%m/%Y %H:%M") if l.created_at else "–",
        }
        for l in learnings
    ]


def delete_learning(db, learning_id: str) -> bool:
    """Remove uma lição da memória do agente."""
    from app.db.models import AgentLearning
    learning = db.query(AgentLearning).filter(AgentLearning.id == learning_id).first()
    if learning:
        db.delete(learning)
        db.commit()
        return True
    return False


def boost_learning_score(db, learning_id: str, delta: float = 0.1) -> None:
    """Aumenta o score de uma lição (chamado quando feedback positivo é correlato)."""
    from app.db.models import AgentLearning
    learning = db.query(AgentLearning).filter(AgentLearning.id == learning_id).first()
    if learning:
        learning.score = min(1.0, learning.score + delta)
        db.commit()
