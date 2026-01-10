from sentence_transformers import SentenceTransformer
from typing import List
from app.models.model_manager import ModelManager
import re
import os
from collections import Counter

_embed_model = SentenceTransformer('all-MiniLM-L6-v2')
_model_manager = ModelManager(gguf_path='models/mistral-7b-instruct-v0.1.Q4_0.gguf' if os.path.exists('models/mistral-7b-instruct-v0.1.Q4_0.gguf') else None, hf_model='distilgpt2')

def segment_text(text: str) -> List[dict]:
    # Dividir por dois ou mais quebras de linha ou por títulos em maiúsculas
    sections = re.split(r'\n{2,}', text)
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

def generate_questions(section_text: str) -> str:
    prompt = f"Gere 7 questões: 4 múltipla escolha (4 alternativas, resposta correta) e 3 dissertativas. Indique resposta e justificativa. Texto:\n\n{section_text}"
    return _model_manager.generate(prompt, max_tokens=400)

def generate_cards(concepts: List[str]) -> List[dict]:
    cards = []
    for c in concepts[:3]:
        prompt = f"Crie um card curto (máx. 30 palavras) com título e conteúdo explicando: {c}"
        text = _model_manager.generate(prompt, max_tokens=60)
        cards.append({"concept": c, "card": text.strip()})
    return cards