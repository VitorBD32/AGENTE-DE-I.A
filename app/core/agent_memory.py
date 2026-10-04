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
    context_keywords: Optional[List[str]] = None,
    context_text: Optional[str] = None,
    categories: Optional[List[str]] = None,
    top_k: int = 3,
) -> List[str]:
    """
    Recupera lições relevantes do banco baseado em embeddings/similaridade vetorial do contexto,
    com fallback para correspondência de palavras-chave.

    Args:
        db: Sessão SQLAlchemy
        context_keywords: Palavras-chave do texto atual (opcional)
        context_text: Texto completo ou resumo da seção para busca semântica por embedding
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

    # 1. Tentativa de Busca Semântica por Embedding (Vetorial)
    if context_text and len(context_text.strip()) > 10:
        try:
            from app.db.embeddings import embed_text, embed_batch, cosine_similarity
            context_vec = embed_text(context_text[:1000])
            lessons_text = [l.lesson for l in all_learnings]
            lessons_vecs = embed_batch(lessons_text)

            scored: List[Tuple[float, str]] = []
            for i, learning in enumerate(all_learnings):
                sim = cosine_similarity(context_vec, lessons_vecs[i])
                # Combinação da similaridade semântica (70%) + score da lição (30%)
                norm_score = (learning.score / 10.0) if learning.score > 1.0 else learning.score
                combined_score = (sim * 0.7) + (norm_score * 0.3)
                scored.append((combined_score, learning.lesson))

            scored.sort(key=lambda x: x[0], reverse=True)
            relevant = [lesson for score, lesson in scored[:top_k] if score > 0.25]
            if relevant:
                return relevant
        except Exception:
            pass  # Fallback gracioso para palavra-chave caso falhe o embedding

    # 2. Fallback: Correspondência de Palavras-Chave
    kw_list = context_keywords or []
    if not kw_list and context_text:
        kw_list = extract_keywords_from_text(context_text)

    if not kw_list:
        return [l.lesson for l in all_learnings[:top_k]]

    scored_kw: List[Tuple[float, str]] = []
    kw_lower = [k.lower() for k in kw_list]
    for learning in all_learnings:
        lesson_lower = learning.lesson.lower()
        matches = sum(1 for kw in kw_lower if kw in lesson_lower)
        norm_score = (learning.score / 10.0) if learning.score > 1.0 else learning.score
        combined = matches * 0.6 + norm_score * 0.4
        scored_kw.append((combined, learning.lesson))

    scored_kw.sort(key=lambda x: x[0], reverse=True)
    return [lesson for _, lesson in scored_kw[:top_k] if scored_kw[0][0] > 0]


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
            "[RESUMO] Quando o resumo tem menos de 10 palavras, o texto de entrada provavelmente "
            "tem formatação não-textual. Extraia os pontos chave em bullet points."
        )

    # Verificar conceitos
    valid_concepts = [c for c in concepts if hasattr(c, "name") and c.name and len(c.name) > 2]
    if len(valid_concepts) == 0:
        issues.append("conceitos_vazios")
        lessons.append(
            "[CONCEITOS] Extraia obrigatoriamente termos técnicos e conceitos chave citados diretamente no texto."
        )
    elif len(valid_concepts) < 3 and raw_text and len(raw_text) > 500:
        issues.append("poucos_conceitos")
        lessons.append(
            "[CONCEITOS] Para textos mais longos, extraia pelo menos 3 a 5 conceitos fundamentais."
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
            "[QUIZ] Gere sempre perguntas claras que possam ser respondidas exclusivamente pelo texto fornecido."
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
            "[CARD] Crie cartões com conceito e explicação direta baseados no texto lido."
        )

    is_good = len(issues) == 0
    return is_good, lessons


# ──────────────────────────────────────────────────────────────────────────────
# 3. INJEÇÃO DINÂMICA DE CONTEXTO
# ──────────────────────────────────────────────────────────────────────────────

def build_learning_prompt_injection(learnings: List[str]) -> str:
    """
    Formata as lições aprendidas para injeção no início do prompt do LLM
    em formato de diretrizes orientadoras Few-Shot.

    Args:
        learnings: Lista de strings com lições aprendidas

    Returns:
        Bloco de texto formatado para adicionar ao prompt
    """
    if not learnings:
        return ""

    short_lessons = [f"• {l[:150]}" for l in learnings[:3]]
    block = (
        "--- DIRECTIVES APRENDIDAS (APLIQUE ESTAS REGRAS NA SUA RESPOSTA) ---\n"
        + "\n".join(short_lessons)
        + "\n-------------------------------------------------------------------\n\n"
    )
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
