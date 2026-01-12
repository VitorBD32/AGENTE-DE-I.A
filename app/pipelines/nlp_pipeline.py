from sentence_transformers import SentenceTransformer
from typing import List
from app.models.model_manager import ModelManager
import re
import os
from collections import Counter

_embed_model = SentenceTransformer('all-MiniLM-L6-v2')
_model_manager = ModelManager(gguf_path='models/mistral-7b-instruct-v0.1.Q4_0.gguf' if os.path.exists('models/mistral-7b-instruct-v0.1.Q4_0.gguf') else None, hf_model='distilgpt2')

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
    # Heurística simples: contagem de palavras sem stopwords
    stopwords = set(["a","o","e","de","do","da","dos","das","em","no","na","para","com","sem","por","sobre","entre"])
    words = re.findall(r'\w+', section_text.lower())
    words = [w for w in words if len(w) > 3 and w not in stopwords]
    counts = Counter(words)
    return [w for w,_ in counts.most_common(top_k)]

def summarize_section(section_text: str) -> str:
    prompt = f"Resuma o texto em até 50 palavras, enfatizando conceitos essenciais em 3 bullets:\n\n{section_text}"
    return _model_manager.generate(prompt, max_tokens=150)

from app.utils.llm_parsing import extract_first_json_object

def generate_questions(section_text: str) -> str:
    prompt = f"Gere 7 questões: 4 múltipla escolha (4 alternativas, resposta correta) e 3 dissertativas. Indique resposta e justificativa. Texto:\n\n{section_text}"
    return _model_manager.generate(prompt, max_tokens=400)

def generate_structured_questions(section_text: str):
    """Ask the LLM to produce structured JSON with questions and parse it into Python objects.
    Expected schema:
    { "questions": [ {"question": str, "type": "multiple_choice"|"essay", "options": [...], "answer": str, "justification": str}, ... ] }
    Returns a list of dicts (questions) or fallback [{'raw_text': ...}]
    """
    prompt = (
        "Formate a resposta como JSON com um campo 'questions' que é uma lista de objetos. "
        "Cada objeto deve ter: question (string), type ('multiple_choice' ou 'essay'), options (lista de strings), answer (string), justification (string). "
        "Retorne apenas JSON. Texto:\n\n" + section_text
    )
    raw = _model_manager.generate(prompt, max_tokens=500)
    parsed = extract_first_json_object(raw)
    if isinstance(parsed, dict) and 'questions' in parsed:
        qs = parsed.get('questions') or []
        return qs
    # fallback: return raw text wrapped
    return [{'raw_text': raw}]


def generate_cards(concepts: List[str]) -> List[dict]:
    cards = []
    for c in concepts[:3]:
        prompt = f"Crie um card curto (máx. 30 palavras) com título e conteúdo explicando: {c}"
        text = _model_manager.generate(prompt, max_tokens=60)
        cards.append({"concept": c, "card": text.strip()})
    return cards