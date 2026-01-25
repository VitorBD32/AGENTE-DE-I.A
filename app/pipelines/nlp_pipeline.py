from typing import List
import re
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

# lazy-loaded embedding/model manager to avoid heavy imports at module import time
_embed_model = None
_model_manager = None

def get_embed_model():
    global _embed_model
    if _embed_model is None:
        from sentence_transformers import SentenceTransformer
        _embed_model = SentenceTransformer('all-MiniLM-L6-v2')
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

def segment_text_from_blocks(pages_blocks: List[dict]) -> List[dict]:
    """Segment blocks (from ingest_pdf_structured) into logical sections using heading heuristics.

    Input: pages_blocks = list of pages {'page_number', 'blocks': [ ... ]}
    Output: list of sections: {id, title, content, page_range}
    """
    sections = []
    sec_id = 0
    for p in pages_blocks:
        for b in p.get('blocks', []):
            if not b.get('text'):
                continue
            if b.get('type') == 'heading':
                sec_id += 1
                sections.append({'id': f'sec_{sec_id}', 'title': b.get('text'), 'content': '', 'page_range': [p.get('page_number'), p.get('page_number')]})
            else:
                if sections:
                    # append to last section
                    sections[-1]['content'] += '\n' + b.get('text')
                else:
                    # if no heading yet, create intro section
                    sec_id += 1
                    sections.append({'id': f'sec_{sec_id}', 'title': 'Introduction', 'content': b.get('text'), 'page_range': [p.get('page_number'), p.get('page_number')]})
    return sections


def segment_text(text: str) -> List[dict]:
    """Backward-compatible API: segment plain text into sections (previous behavior)."""
    sections = text.split('\n\n')
    cleaned = [s.strip() for s in sections if s.strip()]
    return [{"id": f"sec_{i}", "content": sec} for i, sec in enumerate(cleaned)]

def extract_concepts(section_text: str, top_k: int = 5) -> List[str]:
    # Embedding-based concept extraction (uses _embed_model). Approach:
    # 1) split text into sentences; 2) embed sentences; 3) compute centroid; 4) pick top sentences
    # 5) count candidate words in those top sentences and return most common ones.
    try:
        # split into sentences (simple split by punctuation)
        sents = [s.strip() for s in re.split(r'[\n\.!?;:\t]+', section_text) if s.strip()]
        if not sents:
            return []

        # for long texts, limit number of sentences to encode for performance
        max_sents = 300
        if len(sents) > max_sents:
            sents = sents[:max_sents]

        # compute embeddings in batches to avoid memory spikes
        batch_size = 64
        import numpy as _np
        embed_model = get_embed_model()
        emb_parts = []
        for i in range(0, len(sents), batch_size):
            chunk = sents[i:i+batch_size]
            part = embed_model.encode(chunk, convert_to_numpy=True, batch_size=batch_size)
            emb_parts.append(part)
        emb = _np.vstack(emb_parts)

        # centroid and cosine similarity
        import numpy as np
        centroid = np.mean(emb, axis=0)
        # normalize
        def cos_sim(a, b):
            an = a / (np.linalg.norm(a) + 1e-12)
            bn = b / (np.linalg.norm(b) + 1e-12)
            return float(np.dot(an, bn))

        scores = [cos_sim(e, centroid) for e in emb]
        # pick top sentences (twice the desired keywords to have more context)
        top_n = min(len(sents), max(3, top_k * 2))
        ranked_idx = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:top_n]
        top_text = "\n".join([sents[i] for i in ranked_idx])

        # extract candidate words/phrases via regex and frequency (no heavy deps)
        stopwords = set(["a","o","e","de","do","da","dos","das","em","no","na","para","com","sem","por","sobre","entre"])
        tokens = re.findall(r"\w+", top_text.lower())
        tokens = [t for t in tokens if len(t) > 3 and t not in stopwords and not t.isnumeric()]
        counts = Counter(tokens)
        concepts = [w for w,_ in counts.most_common(top_k)]
        return concepts
    except Exception:
        # fallback to simple heuristic
        stopwords = set(["a","o","e","de","do","da","dos","das","em","no","na","para","com","sem","por","sobre","entre"])
        words = re.findall(r'\w+', section_text.lower())
        words = [w for w in words if len(w) > 3 and w not in stopwords and not w.isnumeric()]
        counts = Counter(words)
        return [w for w,_ in counts.most_common(top_k)]

def summarize_section(section_text: str) -> str:
    prompt = f"Resuma o texto em até 50 palavras, enfatizando conceitos essenciais em 3 bullets:\n\n{section_text}"
    mm = get_model_manager()
    return mm.generate(prompt, max_tokens=150)

from app.utils.llm_parsing import extract_first_json_object

def generate_questions(section_text: str) -> str:
    prompt = f"Gere 7 questões: 4 múltipla escolha (4 alternativas, resposta correta) e 3 dissertativas. Indique resposta e justificativa. Texto:\n\n{section_text}"
    mm = get_model_manager()
    return mm.generate(prompt, max_tokens=400)

def generate_structured_questions(section_text: str):
    """Ask the LLM to produce structured JSON with questions and parse it into Python objects.
    Expected schema:
    { "questions": [ {"question": str, "type": "multiple_choice"|"essay", "options": [...], "answer": str, "justification": str}, ... ] }
    Returns a list of dicts (questions) or fallback [{'raw_text': ...}]
    """
    base_instruction = (
        "Formate a resposta como JSON com um campo 'questions' que é uma lista de objetos. "
        "Cada objeto deve ter: question (string), type ('multiple_choice' ou 'essay'), options (lista de strings), answer (string), justification (string). "
    )

    # Try a couple of times with slightly different prompts (few-shot) to encourage valid JSON
    attempts = [
        base_instruction + " Retorne apenas JSON. Texto:\n\n" + section_text,
        base_instruction + " Retorne apenas JSON e exemplo de saída: {\"questions\": [{\"question\": \"Pergunta\", \"type\": \"multiple_choice\", \"options\": [\"A\",\"B\"], \"answer\": \"A\", \"justification\": \"\"}]}\n\nTexto:\n\n" + section_text,
    ]

    mm = get_model_manager()
    for p in attempts:
        raw = mm.generate(p, max_tokens=500)
        parsed = extract_first_json_object(raw)
        if isinstance(parsed, dict) and 'questions' in parsed:
            qs = parsed.get('questions') or []
            return qs

    # If we reach here, LLM did not produce valid JSON. Build a conservative fallback.
    concepts = extract_concepts(section_text, top_k=3)
    qs = []
    for c in concepts:
        # try to generate a short definition for the correct answer (best-effort)
        try:
            mm = get_model_manager()
            correct = mm.generate(f"Defina em 20 palavras: {c}", max_tokens=60)
            correct = correct.strip()
        except Exception:
            correct = f"Definição de {c}"

        options = [correct, "Opção incorreta relacionada", "Opção incorreta 2", "Nenhuma das anteriores"]
        qs.append({
            "question": f"O que significa '{c}'?",
            "type": "multiple_choice",
            "options": options,
            "answer": correct,
            "justification": "Resposta gerada automaticamente"
        })

    if not qs:
        # final fallback: return raw text as single item
        return [{"raw_text": section_text[:400]}]

    return qs


def generate_cards(concepts: List[str]) -> List[dict]:
    cards = []
    # limit and prepare prompts
    prompts = [(c, f"Crie um card curto (máx. 30 palavras) com título e conteúdo explicando: {c}") for c in concepts[:6]]
    # parallelize a few concurrent LLM calls (keep low to minimize backend contention)
    try:
        llm_workers = int(os.environ.get('LLM_WORKERS', '2'))
    except Exception:
        llm_workers = 2

    results = []
    mm = get_model_manager()
    with ThreadPoolExecutor(max_workers=llm_workers) as ex:
        futures = {ex.submit(mm.generate, prompt,  max_tokens=60): concept for concept, prompt in prompts}
        for fut in as_completed(futures):
            concept = futures[fut]
            try:
                out = fut.result()
            except Exception:
                out = f"[FAILED_TO_GENERATE_CARD] {concept}"
            results.append((concept, out))

    for concept, text in results:
        cards.append({"concept": concept, "card": text.strip() if isinstance(text, str) else str(text)})
    return cards