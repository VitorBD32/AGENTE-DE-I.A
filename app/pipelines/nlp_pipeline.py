from typing import List
import re
import os
import hashlib
import atexit
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

# lazy-loaded embedding/model manager to avoid heavy imports at module import time
_embed_model = None
_model_manager = None
# simple in-memory cache for LLM responses (key: hash of prompt)
_llm_cache = {}
_llm_shelf = None
_atexit_registered = False
_shelf_lock = threading.Lock()
# Optional persistent cache path via env var LLM_CACHE_PATH or LLM_CACHE_FILE
_llm_cache_path = os.environ.get('LLM_CACHE_PATH') or os.environ.get('LLM_CACHE_FILE')


def _ensure_shelf():
    """Initialize the persistent shelf lazily using current env vars.
    This checks for LLM_CACHE_PATH/LLM_CACHE_FILE at call time so tests that
    set the environment dynamically will work.
    """
    global _llm_shelf, _llm_cache_path, _atexit_registered
    if _llm_shelf is not None:
        return
    # Re-read env var at call-time to support dynamic setting in tests
    path = os.environ.get('LLM_CACHE_PATH') or os.environ.get('LLM_CACHE_FILE')
    if not path:
        return
    _llm_cache_path = path
    try:
        # Ensure parent dir exists
        parent = os.path.dirname(str(_llm_cache_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        import shelve
        _llm_shelf = shelve.open(_llm_cache_path)
        for k in _llm_shelf:
            _llm_cache[k] = _llm_shelf[k]
        # Register cleanup handler only once to ensure shelf is properly closed (thread-safe)
        with _shelf_lock:
            if not _atexit_registered:
                atexit.register(_close_shelf)
                _atexit_registered = True
    except Exception:
        _llm_shelf = None


def _close_shelf():
    """Close the persistent shelf if it's open. Called automatically at exit via atexit."""
    global _llm_shelf
    if _llm_shelf is not None:
        try:
            _llm_shelf.close()
        except Exception:
            # Suppress any exceptions during shutdown to avoid error messages
            pass
        finally:
            _llm_shelf = None


def _llm_cache_get(key):
    _ensure_shelf()
    return _llm_cache.get(key)


def _llm_cache_set(key, value):
    _ensure_shelf()
    _llm_cache[key] = value
    try:
        if _llm_shelf is not None:
            _llm_shelf[key] = value
            try:
                _llm_shelf.sync()
            except Exception:
                pass
    except Exception:
        pass

def get_embed_model():
    global _embed_model
    if _embed_model is None:
        from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
        _embed_model = DefaultEmbeddingFunction()
    return _embed_model

def get_model_manager():
    global _model_manager
    if _model_manager is None:
        from app.models.model_manager import ModelManager
        gguf_path = None
        model_dir = os.path.join(os.getcwd(), 'models')
        if os.path.isdir(model_dir):
            for fn in os.listdir(model_dir):
                if fn.lower().endswith('.gguf'):
                    gguf_path = os.path.join(model_dir, fn)
                    break
        _model_manager = ModelManager(gguf_path=gguf_path, hf_model='distilgpt2')
    return _model_manager

def normalize_extracted_text(text: str) -> str:
    """Fix garbled PDF text: insert spaces between concatenated words.
    
    Many PDFs have text extracted without proper spacing (e.g.,
    'computaçãoemnuvem' instead of 'computação em nuvem').
    This heuristic inserts spaces before uppercase letters that follow
    lowercase letters and before lowercase letters that follow periods.
    """
    if not text:
        return text
    # Insert space between a lowercase letter and an uppercase letter
    text = re.sub(r'([a-záàâãéèêíïóôõúüç])([A-ZÁÀÂÃÉÈÊÍÏÓÔÕÚÜÇ])', r'\1 \2', text)
    # Insert space after period/comma/semicolon if followed directly by a letter
    text = re.sub(r'([.;,])([A-Za-záàâãéèêíïóôõúüçÁÀÂÃÉÈÊÍÏÓÔÕÚÜÇ])', r'\1 \2', text)
    # Insert space between a lowercase letter and a digit or vice versa when clearly concatenated
    text = re.sub(r'([a-záàâãéèêíïóôõúüç]{3,})([a-záàâãéèêíïóôõúüç]{3,})', lambda m: m.group(0) if len(m.group(0)) < 20 else m.group(1) + ' ' + m.group(2), text)
    # Normalize multiple spaces
    text = re.sub(r'  +', ' ', text)
    return text.strip()


def truncate_text(text: str, max_chars: int = 2000) -> str:
    """Truncate text to max_chars to avoid model context limits."""
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rsplit(' ', 1)[0] + '...'  # cut at word boundary

def segment_text_from_blocks(pages_blocks: List[dict]) -> List[dict]:
    """Segment blocks (from ingest_pdf_structured) into logical sections using heading heuristics.

    Input: pages_blocks = list of pages {'page_number', 'blocks': [ ... ]}
    Output: list of sections: {id, title, content, page_range}
    """
    sections = []
    sec_id = 0
    current_content = []
    current_title = None
    start_page = None

    for p in pages_blocks:
        page_num = p.get('page_number')
        for b in p.get('blocks', []):
            text = b.get('text', '').strip()
            if not text:
                continue

            # Enhanced heading detection: type == 'heading' OR heuristics
            is_heading = (b.get('type') == 'heading' or
                         detect_heading_heuristic(text, b.get('fontsize', 0)))

            if is_heading:
                # Save previous section if exists
                if current_title and current_content:
                    sections.append({
                        'id': f'sec_{sec_id}',
                        'title': current_title,
                        'content': '\n'.join(current_content),
                        'page_range': [start_page, page_num]
                    })
                    sec_id += 1

                # Start new section
                current_title = text
                current_content = []
                start_page = page_num
            else:
                # Add to current section content
                current_content.append(text)

    # Add final section
    if current_title and current_content:
        sections.append({
            'id': f'sec_{sec_id}',
            'title': current_title,
            'content': '\n'.join(current_content),
            'page_range': [start_page, page_num]
        })

    # If no sections found, create one big section
    if not sections:
        all_content = []
        for p in pages_blocks:
            for b in p.get('blocks', []):
                text = b.get('text', '').strip()
                if text:
                    all_content.append(text)
        sections = [{
            'id': 'sec_1',
            'title': 'Conteúdo Principal',
            'content': '\n'.join(all_content),
            'page_range': [pages_blocks[0]['page_number'] if pages_blocks else 1,
                          pages_blocks[-1]['page_number'] if pages_blocks else 1]
        }]

    return sections


def detect_heading_heuristic(text: str, fontsize: float) -> bool:
    """Heuristic to detect headings based on text patterns and font size."""
    text = text.strip()

    # Font size heuristic (assuming normal text is ~10-12pt, headings larger)
    if fontsize and fontsize >= 14:
        return True

    # Text pattern heuristics
    if len(text) < 100:  # Short text likely heading
        # Check for uppercase words, numbers at start, etc.
        words = text.split()
        if len(words) <= 10:
            # All caps or starts with number
            if text.isupper() or (words and words[0].isdigit()):
                return True
            # Title case (first letters capitalized)
            if all(w[0].isupper() for w in words if w):
                return True

    # Common heading patterns
    if re.match(r'^\d+\.?\s+', text):  # "1. ", "2. ", etc.
        return True
    if re.match(r'^Capítulo\s+\d+', text, re.IGNORECASE):
        return True
    if re.match(r'^Seção\s+\d+', text, re.IGNORECASE):
        return True

    return False


def segment_text(text: str) -> List[dict]:
    """Backward-compatible API: segment plain text into sections (previous behavior)."""
    sections = text.split('\n\n')
    cleaned = [s.strip() for s in sections if s.strip()]
    return [{"id": f"sec_{i}", "content": sec} for i, sec in enumerate(cleaned)]

def extract_concepts_fast(section_text: str, top_k: int = 5) -> List[str]:
    """Fast concept extraction using only regex and frequency (no embeddings)."""
    stopwords = set(["a","o","e","de","do","da","dos","das","em","no","na","para","com","sem","por","sobre","entre","mais","como","que","uma","isso","esse","essa"])
    words = re.findall(r'\w+', section_text.lower())
    words = [w for w in words if len(w) > 4 and w not in stopwords and not w.isnumeric()]
    counts = Counter(words)
    return [w for w,_ in counts.most_common(top_k)]

def extract_concepts(section_text: str, top_k: int = 5, fast: bool = False) -> List[str]:
    """Enhanced concept extraction using embeddings and clustering for better relevance.

    Approach:
    1. Split text into sentences
    2. Embed sentences
    3. Cluster embeddings to find representative sentences
    4. Extract key terms from representative sentences
    5. Rank by TF-IDF and semantic centrality
    """
    if fast:
        return extract_concepts_fast(section_text, top_k)

    try:
        # Truncate for performance
        truncated_text = truncate_text(section_text, max_chars=2000)

        # Split into sentences (improved regex)
        sentences = re.split(r'(?<=[.!?])\s+', truncated_text)
        sentences = [s.strip() for s in sentences if len(s.strip()) > 10]

        if len(sentences) < 3:
            return extract_concepts_fast(section_text, top_k)

        # Limit sentences for performance
        max_sentences = min(100, len(sentences))
        sentences = sentences[:max_sentences]

        # Get embeddings
        embed_model = get_embed_model()
        import numpy as np
        embeddings = np.array(embed_model(sentences))

        # Simple clustering: find centroid and select closest sentences
        import numpy as np
        centroid = np.mean(embeddings, axis=0)

        # Cosine similarity to centroid
        def cos_sim(a, b):
            a_norm = a / (np.linalg.norm(a) + 1e-12)
            b_norm = b / (np.linalg.norm(b) + 1e-12)
            return np.dot(a_norm, b_norm)

        similarities = [cos_sim(emb, centroid) for emb in embeddings]

        # Select top sentences (more than needed for diversity)
        num_select = min(len(sentences), max(5, top_k * 2))
        top_indices = np.argsort(similarities)[-num_select:][::-1]
        representative_sentences = [sentences[i] for i in top_indices]

        # Extract candidate terms from representative sentences
        candidate_terms = []
        for sent in representative_sentences:
            # Extract noun phrases and important words
            words = re.findall(r'\b\w+\b', sent.lower())
            # Filter: remove stopwords, short words, numbers
            stopwords = set(["a","o","e","de","do","da","dos","das","em","no","na","para","com","sem","por","sobre","entre","mais","como","que","uma","isso","esse","essa","este","esta","estes","estas","ser","ter","ir","ver","dar","saber","querer","lhe","te","me","se","lhe","nos","lhes","vos"])
            filtered = [w for w in words if len(w) > 3 and w not in stopwords and not w.isdigit() and not re.match(r'^\d', w)]
            candidate_terms.extend(filtered)

        # Count frequencies
        term_counts = Counter(candidate_terms)

        # Score terms by frequency and semantic centrality
        scored_terms = []
        for term, count in term_counts.items():
            # Simple semantic score: how often it appears in representative sentences
            semantic_score = count / len(representative_sentences)
            final_score = count * semantic_score
            scored_terms.append((term, final_score))

        # Sort by score and return top_k
        scored_terms.sort(key=lambda x: x[1], reverse=True)
        concepts = [term for term, _ in scored_terms[:top_k]]

        return concepts if concepts else extract_concepts_fast(section_text, top_k)

    except Exception as e:
        print(f"Concept extraction error: {e}")
        return extract_concepts_fast(section_text, top_k)

def summarize_section(section_text: str) -> str:
    """Enhanced summarization with better structured output and validation."""
    truncated_text = truncate_text(section_text, max_chars=800)  # increased for better context

    prompt = (
        "Resuma o texto em português de forma clara e objetiva. Retorne APENAS JSON válido com esta estrutura exata:\n"
        '{"resumo_principal": "frase única com até 50 palavras", '
        '"pontos_chave": ["ponto1", "ponto2", "ponto3"], '
        '"conceitos_principais": ["conceito1", "conceito2"]}\n\n'
        "Exemplo de saída:\n"
        '{"resumo_principal": "A computação em nuvem permite acesso remoto a recursos computacionais.", '
        '"pontos_chave": ["Redução de custos", "Escalabilidade automática", "Acesso global"], '
        '"conceitos_principais": ["IaaS", "PaaS", "SaaS"]}\n\n'
        f"Texto para resumir:\n{truncated_text}"
    )

    prompt_hash = hashlib.md5(prompt.encode()).hexdigest()
    cached = _llm_cache_get(prompt_hash)
    if cached is not None:
        raw = cached
    else:
        mm = get_model_manager()
        raw = mm.generate(prompt, max_tokens=200)
        _llm_cache_set(prompt_hash, raw)

    parsed = extract_first_json_object(raw)
    if isinstance(parsed, dict) and 'resumo_principal' in parsed:
        resumo = parsed.get('resumo_principal', 'Resumo não disponível')
        pontos = parsed.get('pontos_chave', [])
        conceitos = parsed.get('conceitos_principais', [])

        # Format output
        output = f"**Resumo:** {resumo}\n\n"
        if pontos:
            output += "**Pontos-chave:**\n" + "\n".join(f"- {p}" for p in pontos[:4]) + "\n\n"
        if conceitos:
            output += "**Conceitos principais:** " + ", ".join(conceitos[:3])

        return output.strip()

    # Fallback: simple extractive summary
    sentences = re.split(r'(?<=[.!?])\s+', truncated_text)
    if sentences:
        # Return first and last sentences as simple summary
        first = sentences[0].strip()
        last = sentences[-1].strip() if len(sentences) > 1 else ""
        return f"**Resumo:** {first} {' '.join(last.split()[:20]) if last else ''}"

    return f"**Resumo:** {truncated_text[:150]}..."

from app.utils.llm_parsing import extract_first_json_object

def process_section_batch(section_text: str, fast_mode: bool = False) -> dict:
    """Process entire section in one LLM call for speed.
    Returns: {summary, concepts, questions, cards}
    """
    # Normalizar texto antes de truncar (corrige palavras grudadas do PDF)
    cleaned_text = normalize_extracted_text(section_text)
    truncated_text = truncate_text(cleaned_text, max_chars=1000 if fast_mode else 2000)
    
    # ── Injeção de contexto: buscar lições aprendidas relevantes ──────────────
    learning_injection = ""
    try:
        from app.core.agent_memory import extract_keywords_from_text, get_relevant_learnings, build_learning_prompt_injection
        from app.db.database import SessionLocal
        keywords = extract_keywords_from_text(truncated_text, top_k=5)
        db = SessionLocal()
        relevant_learnings = get_relevant_learnings(db, context_keywords=keywords, top_k=3)
        db.close()
        learning_injection = build_learning_prompt_injection(relevant_learnings)
    except Exception:
        pass  # Não bloquear o pipeline se o banco não estiver acessível
    
    # Prompt sem exemplo de conteúdo específico para evitar papagaiamento
    prompt = (
        learning_injection  # Lições aprendidas injetadas aqui (vazio se nenhuma)
        + "Você é um assistente educacional. Analise o TEXTO FORNECIDO abaixo e retorne um JSON.\n"
        "REGRAS:\n"
        "- O resumo DEVE ser sobre o conteúdo do texto fornecido.\n"
        "- Os conceitos DEVEM ser termos que aparecem no texto.\n"
        "- Gere 5 PERGUNTAS (questions) que possam ser respondidas pelo texto.\n"
        "- Os cards DEVEM explicar conceitos do texto e incluir um 'image_prompt' curto em inglês descrevendo uma imagem visual para ilustrar o card.\n"
        "- NÃO copie os exemplos de formato, gere conteúdo NOVO baseado no texto.\n\n"
        "Formato do JSON (CRIE CONTEÚDO NOVO INSPIRADO NO TEXTO):\n"
        '{"summary": "escreva um resumo do texto", '
        '{"concepts": ["termoA", "termoB", "termoC"], '
        '{"questions": [{"q": "escreva a pergunta 1", "a": "escreva a resposta 1"}, {"q": "escreva a pergunta 2", "a": "escreva a resposta 2"}], '
        '{"cards": [{"title": "termo chave", "body": "explicação curta", "image_prompt": "english visual description"}]}\n\n'
        f"TEXTO FORNECIDO:\n{truncated_text}"
    )
    
    prompt_hash = hashlib.md5(prompt.encode()).hexdigest()
    cached = _llm_cache_get(prompt_hash)
    if cached is not None:
        raw = cached
    else:
        mm = get_model_manager()
        raw = mm.generate(prompt, max_tokens=600)
        _llm_cache_set(prompt_hash, raw)
    
    parsed = extract_first_json_object(raw)
    if isinstance(parsed, dict) and 'summary' in parsed:
        summary = parsed.get('summary', '')
        # Verificar se o modelo papagaiou o placeholder ou falhou miseravelmente
        if 'escreva um resumo' in summary.lower() or 'seu resumo' in summary.lower() or not summary.strip():
            summary = truncated_text[:200] + '...'
            
        concepts_extracted = [c for c in parsed.get('concepts', [])[:5] if isinstance(c, str) and c.strip() and 'termo' not in c.lower()]
        questions_extracted = [q for q in parsed.get('questions', [])[:5] if isinstance(q, dict) and q.get('q') and 'escreva' not in q.get('q', '').lower()]
        cards_extracted = [c for c in parsed.get('cards', [])[:3] if isinstance(c, dict) and c.get('title') and 'termo chave' not in c.get('title', '').lower()]
        
        # Se os conceitos, perguntas e cards estiverem vazios, isso indica um JSON inútil (papagaiamento), então caímos pro fallback
        if not concepts_extracted and not questions_extracted and not cards_extracted:
            pass # Pula pro fallback abaixo
        else:
            return {
                'summary': summary,
                'concepts': concepts_extracted,
                'questions': questions_extracted,
                'cards': cards_extracted,
            }
    
    # Fallback robusto: gera conceitos e resumo localmente
    concepts = extract_concepts_fast(cleaned_text, 3)
    sentences = re.split(r'(?<=[.!?])\s+', truncated_text)
    fallback_summary = ' '.join(sentences[:3]) if sentences else truncated_text[:200]
    
    # Gera quizzes e cards básicos a partir dos conceitos
    fallback_questions = []
    fallback_cards = []
    for concept in concepts:
        fallback_questions.append({'q': f'O que é {concept}?', 'a': f'Conceito abordado no texto sobre {concept}.'})
        fallback_cards.append({'title': concept.capitalize(), 'body': f'Termo-chave identificado no documento.', 'image_prompt': f'A simple illustration of {concept}'})
    
    return {
        'summary': fallback_summary,
        'concepts': concepts,
        'questions': fallback_questions,
        'cards': fallback_cards[:3],
    }

def generate_questions(section_text: str) -> str:
    prompt = f"Gere 7 questões: 4 múltipla escolha (4 alternativas, resposta correta) e 3 dissertativas. Indique resposta e justificativa. Texto:\n\n{section_text}"
    mm = get_model_manager()
    return mm.generate(prompt, max_tokens=400)

def generate_structured_questions(section_text: str) -> List[dict]:
    """Generate high-quality structured questions with better validation and variety.

    Returns questions with proper validation and fallback generation.
    """
    truncated_text = truncate_text(section_text, max_chars=2000)

    # Extract key concepts first for better question targeting
    concepts = extract_concepts(section_text, top_k=4, fast=True)

    prompt = (
        "Gere perguntas de avaliação em português baseadas no texto fornecido. "
        "Retorne APENAS JSON válido com esta estrutura exata:\n"
        '{"questions": [\n'
        '  {"question": "pergunta completa", "type": "multiple_choice", "options": ["A) alternativa correta", "B) alternativa incorreta", "C) alternativa incorreta", "D) alternativa incorreta"], "correct_answer": "A", "justification": "explicação curta"},\n'
        '  {"question": "pergunta dissertativa", "type": "essay", "correct_answer": "resposta modelo concisa", "justification": "critérios de avaliação"}\n'
        ']}\n\n'
        "Requisitos:\n"
        "- 4 perguntas de múltipla escolha (4 alternativas cada, uma correta)\n"
        "- 2 perguntas dissertativas\n"
        "- Foque nos conceitos principais do texto\n"
        "- Justificativas curtas mas informativas\n"
        "- Dificuldade progressiva (fácil a difícil)\n\n"
        f"Conceitos principais: {', '.join(concepts)}\n\n"
        f"Texto:\n{truncated_text}"
    )

    mm = get_model_manager()
    parsed = None
    working_prompt = prompt
    for attempt in range(2):
        prompt_hash = hashlib.md5(working_prompt.encode()).hexdigest()
        cached = _llm_cache_get(prompt_hash)
        if cached is not None:
            raw = cached
        else:
            raw = mm.generate(working_prompt, max_tokens=800)
            _llm_cache_set(prompt_hash, raw)

        parsed = extract_first_json_object(raw)
        if isinstance(parsed, dict) and 'questions' in parsed and isinstance(parsed.get('questions'), list):
            if len(parsed.get('questions', [])) >= 2:
                break

        if attempt == 0:
            working_prompt = (
                "ATENÇÃO: Sua resposta anterior não era JSON válido. "
                "Responda APENAS com JSON válido, sem markdown e sem texto adicional.\n\n"
                + prompt
            )

    if isinstance(parsed, dict) and 'questions' in parsed:
        questions = parsed['questions']
        valid_questions = []

        for q in questions:
            if not isinstance(q, dict):
                continue

            q_type = q.get('type')
            if q_type == 'multiple_choice':
                # Validate multiple choice format
                if (q.get('question') and q.get('options') and
                    len(q['options']) >= 4 and q.get('correct_answer') and
                    q.get('justification')):
                    # Ensure correct_answer is a valid option letter
                    correct = q['correct_answer'].upper()
                    if correct in ['A', 'B', 'C', 'D'] and len(q['options']) >= ord(correct) - ord('A') + 1:
                        valid_questions.append({
                            'question': q['question'],
                            'type': 'multiple_choice',
                            'options': q['options'][:4],  # Limit to 4
                            'answer': correct,
                            'justification': q['justification']
                        })

            elif q_type == 'essay':
                # Validate essay format
                if q.get('question') and q.get('correct_answer') and q.get('justification'):
                    valid_questions.append({
                        'question': q['question'],
                        'type': 'essay',
                        'answer': q['correct_answer'],
                        'justification': q['justification']
                    })

        if len(valid_questions) >= 3:  # At least 3 valid questions
            return valid_questions[:6]  # Limit total

    # Fallback: generate questions based on concepts
    fallback_questions = []
    for i, concept in enumerate(concepts[:4]):
        # Multiple choice for concepts
        fallback_questions.append({
            'question': f"Explique o conceito de '{concept}' em suas próprias palavras.",
            'type': 'essay',
            'answer': f"Definição e explicação do conceito {concept} baseada no contexto do texto.",
            'justification': 'Avaliar compreensão e capacidade de síntese do conceito.'
        })

        # Simple multiple choice
        fallback_questions.append({
            'question': f"Qual das seguintes opções melhor descreve '{concept}'?",
            'type': 'multiple_choice',
            'options': [
                f"A) {concept} é um conceito fundamental explicado no texto",
                "B) Alternativa incorreta relacionada ao tema",
                "C) Alternativa genérica incorreta",
                "D) Nenhuma das anteriores"
            ],
            'answer': 'A',
            'justification': f'Baseado na explicação de {concept} no texto fornecido.'
        })

    return fallback_questions[:6] if fallback_questions else [{
        'question': 'O que é abordado neste texto?',
        'type': 'essay',
        'answer': 'O texto discute conceitos e informações específicas.',
        'justification': 'Questão básica para avaliar leitura compreensiva.'
    }]


def generate_structured_questions_with_rag(
    section_text: str,
    section_id: str = None,
    doc_id: str = None,
    use_rag: bool = True
) -> List[dict]:
    """
    Gera questões com contexto enriquecido via RAG.
    
    Se use_rag=True, busca contexto semântico de seções relacionadas.
    """
    truncated_text = truncate_text(section_text, max_chars=2000)
    concepts = extract_concepts(section_text, top_k=4, fast=True)
    
    # RAG: Buscar contexto relacionado
    rag_context = ""
    if use_rag and doc_id:
        try:
            from app.db.vector_store import get_vector_store
            vector_store = get_vector_store()
            # Buscar seções relacionadas aos conceitos
            for concept in concepts:
                matches = vector_store.search(
                    query=concept,
                    top_k=2,
                    doc_id_filter=doc_id,
                    distance_threshold=0.2
                )
                for match in matches:
                    if match["text"] != truncated_text:  # Evitar duplicar texto atual
                        rag_context += f"\n[Contexto relacionado] {match['text'][:200]}"
        except ImportError:
            # Fallback se vector_store não estiver disponível
            pass
    
    # Prompt enriquecido com contexto RAG
    base_prompt = (
        "Gere perguntas de avaliação em português baseadas no texto fornecido. "
        "Retorne APENAS JSON válido com esta estrutura exata:\n"
        '{"questions": [\n'
        '  {"question": "pergunta completa", "type": "multiple_choice", "options": ["A) ...", ...], "correct_answer": "A", "justification": "..."},\n'
        '  {"question": "pergunta dissertativa", "type": "essay", "correct_answer": "resposta", "justification": "..."}\n'
        ']}\n\n'
        "Requisitos:\n"
        "- 4 perguntas de múltipla escolha (4 alternativas cada, uma correta)\n"
        "- 2 perguntas dissertativas\n"
        "- Foque nos conceitos principais do texto\n"
        f"- Conceitos-chave: {', '.join(concepts)}\n"
    )
    
    if rag_context:
        base_prompt += f"\nContexto relacionado de outras seções:\n{rag_context}\n"
    
    base_prompt += f"\nTexto principal:\n{truncated_text}"
    
    prompt = base_prompt
    
    mm = get_model_manager()
    parsed = None
    working_prompt = prompt
    
    for attempt in range(2):
        prompt_hash = hashlib.md5(working_prompt.encode()).hexdigest()
        cached = _llm_cache_get(prompt_hash)
        if cached is not None:
            raw = cached
        else:
            raw = mm.generate(working_prompt, max_tokens=800)
            _llm_cache_set(prompt_hash, raw)
        
        parsed = extract_first_json_object(raw)
        if isinstance(parsed, dict) and 'questions' in parsed and isinstance(parsed.get('questions'), list):
            if len(parsed.get('questions', [])) >= 2:
                break
        
        if attempt == 0:
            working_prompt = (
                "ATENÇÃO: Sua resposta anterior não era JSON válido. "
                "Responda APENAS com JSON válido, sem markdown e sem texto adicional.\n\n"
                + prompt
            )
    
    # Validação e processamento similar ao generate_structured_questions
    if isinstance(parsed, dict) and 'questions' in parsed:
        questions_list = parsed.get('questions', [])
        validated_questions = []
        
        for i, q in enumerate(questions_list):
            if isinstance(q, dict) and 'question' in q and 'type' in q:
                question_type = q.get('type', 'multiple_choice')
                if question_type == 'multiple_choice':
                    if 'options' in q and 'correct_answer' in q:
                        validated_questions.append({
                            'question': q.get('question', ''),
                            'type': 'multiple_choice',
                            'options': q.get('options', []),
                            'answer': q.get('correct_answer', ''),
                            'justification': q.get('justification', '')
                        })
                elif question_type == 'essay':
                    if 'correct_answer' in q:
                        validated_questions.append({
                            'question': q.get('question', ''),
                            'type': 'essay',
                            'answer': q.get('correct_answer', ''),
                            'justification': q.get('justification', '')
                        })
        
        if validated_questions:
            return validated_questions
    
    # Fallback: usar generate_structured_questions sem RAG
    return generate_structured_questions(section_text)


def _generate_card_cached(mm, prompt: str) -> str:
    """Generate card with caching."""
    prompt_hash = hashlib.md5(prompt.encode()).hexdigest()
    cached = _llm_cache_get(prompt_hash)
    if cached is not None:
        return cached
    else:
        out = mm.generate(prompt, max_tokens=60)  # reduced
        _llm_cache_set(prompt_hash, out)
        return out


def generate_cards(concepts: List[str]) -> List[dict]:
    cards = []
    # limit and prepare prompts
    prompts = [(c, f"Crie um card em português (máx. 30 palavras) com campos JSON: {{\"title\":\"...\",\"body\":\"...\"}} para o conceito: {c}") for c in concepts[:6]]
    # parallelize a few concurrent LLM calls (keep low to minimize backend contention)
    try:
        llm_workers = int(os.environ.get('LLM_WORKERS', '2'))
    except Exception:
        llm_workers = 2

    results = []
    mm = get_model_manager()
    with ThreadPoolExecutor(max_workers=llm_workers) as ex:
        futures = {ex.submit(_generate_card_cached, mm, prompt): concept for concept, prompt in prompts}
        for fut in as_completed(futures):
            concept = futures[fut]
            try:
                out = fut.result()
                parsed = extract_first_json_object(out)
                if isinstance(parsed, dict) and 'title' in parsed and 'body' in parsed:
                    cards.append({"concept": concept, "card": parsed['body'], "title": parsed['title']})
                else:
                    cards.append({"concept": concept, "card": out.strip()[:100], "title": concept})
            except Exception:
                cards.append({"concept": concept, "card": f"[FAILED] {concept}", "title": concept})

    return cards


def postprocess_text(text: str) -> str:
    """Normalize text: remove extra spaces, dedupe lines, clean short lines."""
    lines = text.split('\n')
    cleaned = []
    for line in lines:
        line = line.strip()
        if len(line) > 5:  # skip very short lines
            cleaned.append(line)
    # dedupe similar lines (simple fuzzy)
    unique = []
    for line in cleaned:
        if not any(line in u or u in line for u in unique):
            unique.append(line)
    return '\n'.join(unique)


def extract_dates(text: str) -> List[dict]:
    """Extract important dates from text using regex."""
    date_pattern = r'(\d{2}/\d{2}/\d{4})'
    matches = re.findall(date_pattern, text)
    dates = []
    for match in matches:
        # find context around date
        context = text[max(0, text.find(match)-50):text.find(match)+50]
        dates.append({"date": match, "context": context.strip()})
    return dates

def generate_chat_response_with_rag(user_message: str, doc_id: str, chat_history: list = None) -> str:
    """
    Gera uma resposta no chat usando RAG (ChromaDB) e histórico de conversa.
    
    Args:
        user_message: A mensagem atual do usuário.
        doc_id: ID do documento para limitar a busca no RAG.
        chat_history: Lista de dicionários com 'role' e 'content'.
    """
    if chat_history is None:
        chat_history = []
        
    rag_context = ""
    
    # 1. Recuperar contexto do documento usando RAG
    if doc_id:
        try:
            from app.db.vector_store import get_vector_store
            vector_store = get_vector_store()
            # Buscar contexto baseado na mensagem do usuário
            matches = vector_store.search(
                query=user_message,
                top_k=3,
                doc_id_filter=doc_id,
                distance_threshold=0.3
            )
            
            if matches:
                rag_context = "\n".join(
                    f"- {m['text'][:500]}" for m in matches
                )
        except Exception as e:
            print(f"Erro ao buscar no RAG para chat: {e}")
            
    # 2. Formatar o histórico do chat
    formatted_history = ""
    for msg in chat_history:
        role_pt = "Usuário" if msg['role'] == "user" else "Assistente"
        formatted_history += f"\n{role_pt}: {msg['content']}"
        
    # 3. Construir o Prompt Final
    prompt = (
        "Você é um assistente de inteligência artificial ajudando um usuário a entender um documento em PDF.\n"
        "Use APENAS o contexto fornecido abaixo para responder. Se a resposta não estiver no contexto, "
        "diga que não sabe com base nas informações disponíveis (não alucine).\n\n"
    )
    
    if rag_context:
        prompt += f"CONTEXTO RECUPERADO DO DOCUMENTO:\n{rag_context}\n\n"
    else:
        prompt += "AVISO: Não foi encontrado contexto específico para essa pergunta no documento.\n\n"
        
    if formatted_history:
        prompt += f"HISTÓRICO DA CONVERSA:{formatted_history}\n\n"
        
    prompt += f"Usuário: {user_message}\nAssistente:"
    
    # 4. Gerar resposta
    mm = get_model_manager()
    try:
        response = mm.generate(prompt, max_tokens=400)
        return redact_pii(response.strip())
    except Exception as e:
        print(f"Erro ao gerar resposta do chat: {e}")
        return "Desculpe, ocorreu um erro ao gerar a resposta."

def redact_pii(text: str) -> str:
    """Detecta e redige PIIs (CPFs, Emails, Telefones) no texto."""
    if not text:
        return text
    # Regex adaptados do scanner de PII
    cpf_pattern = re.compile(r"(?:\b\d{3}\.\d{3}\.\d{3}-\d{2}\b|\b\d{11}\b)", re.IGNORECASE)
    email_pattern = re.compile(r"\b[\w\.-]+@[\w\.-]+\.\w{2,}\b", re.IGNORECASE)
    phone_pattern = re.compile(r"(\+?55)?\s?\(?\d{2,3}\)?\s?\d{4,5}-?\d{4}", re.IGNORECASE)

    text = cpf_pattern.sub("[REDACTED CPF]", text)
    text = email_pattern.sub("[REDACTED EMAIL]", text)
    text = phone_pattern.sub("[REDACTED PHONE]", text)
    return text