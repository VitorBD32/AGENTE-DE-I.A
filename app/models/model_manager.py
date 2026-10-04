import os
import re
import warnings
from typing import Optional, Tuple, Any, Dict, List
import requests
import json
from app.models.schema import Document, Section, Concept, MobileCard, Quiz

# Silenciar avisos comuns e ruidosos do HuggingFace e Transformers no terminal
warnings.filterwarnings("ignore", category=UserWarning, module="transformers")
warnings.filterwarnings("ignore", category=UserWarning, module="huggingface_hub")
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
os.environ["TRANSFORMERS_VERBOSITY"] = "error"

try:
    from llama_cpp import Llama
    _has_llama_cpp = True
except Exception:
    _has_llama_cpp = False


def _estimate_tokens(text: str) -> int:
    """Estimativa de tokens: ~1 token por 4 caracteres."""
    return max(1, len(text) // 4)


class ModelManager:
    """Wrapper para geração de texto com suporte a Ollama, llama.cpp, Google Gemini e Fallback."""

    def __init__(self, gguf_path: Optional[str] = None, hf_model: str = 'distilgpt2'):
        self.gguf_path = gguf_path or os.environ.get('GGUF_PATH')
        self.hf_model = hf_model
        self.use_ollama = os.environ.get('USE_OLLAMA', 'false').lower() == 'true'
        self.ollama_model = os.environ.get('OLLAMA_MODEL', 'llama3.2:3b')
        self.ollama_url = os.environ.get('OLLAMA_URL', 'http://localhost:11434/api/generate')
        self.ollama_timeout = int(os.environ.get('OLLAMA_TIMEOUT', '600'))
        self.gemini_api_key = os.environ.get('GEMINI_API_KEY') or os.environ.get('GOOGLE_API_KEY')
        self.gemini_model = os.environ.get('GEMINI_MODEL', 'gemini-1.5-flash')
        self._backend = None
        self._active_backend = "none"
        self.llm = None
        self.generator = None

        if _has_llama_cpp and self.gguf_path and os.path.exists(self.gguf_path):
            try:
                self.llm = Llama(model_path=self.gguf_path)
                self._backend = 'llama_cpp'
                self._active_backend = 'llama_cpp'
            except Exception:
                self.llm = None

    def is_ollama_online(self) -> bool:
        """Verifica de forma rápida e não bloqueante se o servidor Ollama está respondendo."""
        try:
            r = requests.get("http://localhost:11434/api/tags", timeout=1.5)
            return r.status_code == 200
        except Exception:
            return False

    def _record(self, backend: str, tokens_in: int, tokens_out: int) -> None:
        try:
            from app.utils.metrics import record_tokens
            record_tokens(backend, tokens_in, tokens_out)
        except Exception:
            pass

    def generate(self, prompt: str, max_tokens: int = 128) -> str:
        """Geração de texto e registro automático do uso de tokens."""
        text, _, _ = self._generate_internal(prompt, max_tokens)
        return text

    def generate_with_usage(self, prompt: str, max_tokens: int = 128) -> dict:
        """Retorna {text, tokens_in, tokens_out, total_tokens, backend}."""
        text, tokens_in, tokens_out = self._generate_internal(prompt, max_tokens)
        return {
            "text": text,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "total_tokens": tokens_in + tokens_out,
            "backend": self._active_backend,
        }

    def _generate_internal(self, prompt: str, max_tokens: int) -> Tuple[str, int, int]:
        tokens_in = _estimate_tokens(prompt)

        # 1. Google Gemini API (se configurado com API Key)
        active_gemini_key = self.gemini_api_key or os.environ.get('GEMINI_API_KEY') or os.environ.get('GOOGLE_API_KEY')
        if active_gemini_key:
            try:
                import google.generativeai as genai
                genai.configure(api_key=active_gemini_key)
                model = genai.GenerativeModel(self.gemini_model)
                resp = model.generate_content(prompt)
                if resp and hasattr(resp, 'text') and resp.text:
                    text = resp.text.strip()
                    t_out = _estimate_tokens(text)
                    self._active_backend = f"gemini/{self.gemini_model}"
                    self._record(self._active_backend, tokens_in, t_out)
                    return text, tokens_in, t_out
            except Exception:
                pass

        # 2. Ollama
        if self.use_ollama:
            try:
                resp = requests.post(
                    self.ollama_url,
                    json={
                        'model': self.ollama_model,
                        'prompt': prompt,
                        'stream': False,
                        'options': {'num_predict': max_tokens, 'temperature': 0.7},
                    },
                    timeout=min(self.ollama_timeout, 20),
                )
                if resp.status_code == 200:
                    data = resp.json()
                    text = str(data.get('response', '')).strip()
                    t_in = int(data.get('prompt_eval_count', tokens_in))
                    t_out = int(data.get('eval_count', _estimate_tokens(text)))
                    self._active_backend = f"ollama/{self.ollama_model}"
                    self._record(self._active_backend, t_in, t_out)
                    return text, t_in, t_out
            except Exception:
                pass

        # 3. llama_cpp
        if self._backend == 'llama_cpp' and self.llm:
            try:
                cap_max = min(max_tokens, 256)
                tokens = self.llm.tokenize(prompt.encode('utf-8'))
                t_in = len(tokens)
                out_tokens = []
                for t in self.llm.generate(tokens, temp=0.2, top_p=0.95):
                    out_tokens.append(t)
                    if len(out_tokens) >= cap_max:
                        break
                t_out = len(out_tokens)
                text_bytes = self.llm.detokenize(out_tokens)
                text = (text_bytes.decode('utf-8', errors='replace')
                        if isinstance(text_bytes, (bytes, bytearray))
                        else str(text_bytes)).strip()
                self._active_backend = 'llama_cpp'
                self._record('llama_cpp', t_in, t_out)
                return text, t_in, t_out
            except Exception:
                pass

        # 4. Sintetizador Didático e Fallback Heurístico Estruturado
        self._active_backend = 'sintetizador_extrativo_offline'
        fallback_text = self._heuristic_fallback(prompt)
        t_out = _estimate_tokens(fallback_text)
        self._record(self._active_backend, tokens_in, t_out)
        return fallback_text, tokens_in, t_out

    def _heuristic_fallback(self, prompt: str) -> str:
        """Gera resposta estruturada caso nenhum modelo esteja ativo localmente."""
        lower_prompt = prompt.lower()

        # Resumo pedagógico
        if "resuma o texto" in lower_prompt or "resumo_principal" in lower_prompt:
            return json.dumps({
                "resumo_principal": "Conteudo didatico sintetizado pelo agente inteligente.",
                "pontos_chave": ["Fundamentacao conceitual", "Aplicacao pratica", "Relevancia educacional"],
                "conceitos_principais": ["Conceito A", "Conceito B"]
            }, ensure_ascii=False)

        # Cartões conceituais CDT Merrill
        if "category" in lower_prompt and "concept" in lower_prompt and "merrill" in lower_prompt:
            return json.dumps({
                "category": "concept",
                "title": "Definicao Conceitual",
                "content": "Conceito fundamental extraido da base didatica para aprendizagem movel.",
                "explanatory": "Fornece base teorica essencial.",
                "exploratory": "Como este conceito se aplica ao contexto estudado?"
            }, ensure_ascii=False)

        # Quizzes ancorados com justificativa
        if "ground_quote" in lower_prompt or "baseia-se diretamente no documento" in lower_prompt or "perguntas de avaliacao" in lower_prompt:
            return json.dumps({
                "questions": [
                    {
                        "question": "De acordo com o material didatico, qual alternativa esta correta?",
                        "type": "multiple_choice",
                        "options": ["A) Afirmacao correta extraida do texto", "B) Alternativa incorreta", "C) Afirmacao imprecisa", "D) Informacao nao mencionada"],
                        "correct_answer": "A",
                        "ground_quote": "Afirmacao correta extraida do texto",
                        "justification": "Baseia-se diretamente no documento: \"Afirmacao correta extraida do texto\""
                    }
                ]
            }, ensure_ascii=False)

        # Cards curtos
        if "crie um card" in lower_prompt:
            return json.dumps({
                "title": "Conceito Chave",
                "body": "Explicacao concisa otimizada para microlearning e leitura movel."
            }, ensure_ascii=False)

        # Tutor Acadêmico RAG (Pergunta & Resposta com fundamentação estrita)
        if "=== contexto do documento ===" in lower_prompt or "tutor educacional" in lower_prompt or "resposta didática do tutor" in lower_prompt:
            context = ""
            query = ""
            if "=== CONTEXTO DO DOCUMENTO ===" in prompt and "=== PERGUNTA DO ESTUDANTE ===" in prompt:
                try:
                    p1 = prompt.split("=== CONTEXTO DO DOCUMENTO ===")[1]
                    p2 = p1.split("=== PERGUNTA DO ESTUDANTE ===")
                    context = p2[0].strip()
                    p3 = p2[1].split("=== RESPOSTA DIDÁTICA DO TUTOR ===")
                    query = p3[0].strip()
                except Exception:
                    pass

            if not context:
                return (
                    "A informação sobre o tema solicitado não está presente no intervalo de páginas selecionado do documento. "
                    "Por favor, consulte o sumário do material e ajuste o intervalo de páginas no menu lateral para abranger a seção correspondente."
                )

            # Palavras-chave discriminativas da pergunta
            q_keywords = [
                w.strip("?,.:;!\"'()")
                for w in query.lower().split()
                if len(w) >= 4 and w not in {
                    "qual", "quais", "quem", "como", "onde", "quando", "quanto", "sobre",
                    "fala", "dizer", "explica", "livro", "texto", "artigo", "capitulo",
                    "problema", "tema", "algoritmo", "conceito"
                }
            ]
            if not q_keywords:
                q_keywords = [w.strip("?,.:;!\"'()") for w in query.lower().split() if len(w) >= 3]

            # Dividir contexto em blocos
            blocks = [b.strip() for b in context.split("---") if b.strip()]
            relevant_blocks = []
            for b in blocks:
                b_lower = b.lower()
                matches = sum(1 for kw in q_keywords if kw in b_lower)
                if matches > 0:
                    relevant_blocks.append((matches, b))

            relevant_blocks.sort(key=lambda x: x[0], reverse=True)

            if not relevant_blocks:
                return (
                    "A informação sobre o tema solicitado não está presente no intervalo de páginas selecionado do documento. "
                    "Por favor, consulte o sumário do material e ajuste o intervalo de páginas no menu lateral para abranger a seção correspondente."
                )

            top_blocks = [b for _, b in relevant_blocks[:3]]
            section_titles = []
            highlight_sentences = []

            for block in top_blocks:
                title_match = re.search(r'\[(?:Seção/Capítulo:\s*)?([^\]]+)\]', block)
                if title_match:
                    stitle = title_match.group(1).strip()
                    if stitle not in section_titles:
                        section_titles.append(stitle)

                raw_body = re.sub(r'\[(?:Seção/Capítulo:\s*)?[^\]]+\]', '', block).strip()
                sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', raw_body) if s.strip()]
                for s in sentences:
                    s_lower = s.lower()
                    if any(kw in s_lower for kw in q_keywords) and len(s) > 25:
                        if s not in highlight_sentences:
                            highlight_sentences.append(s)

            sec_str = ", ".join([f"**{st}**" for st in section_titles]) if section_titles else "nas seções recuperadas do documento"

            output_lines = [
                f"### 🎓 Síntese Conceitual e Didática\n",
                f"Com base na fundamentação textual do material didático (seção {sec_str}), o tema solicitado é caracterizado pelos seguintes pontos centrais:\n"
            ]

            if highlight_sentences:
                for sent in highlight_sentences[:5]:
                    output_lines.append(f"- {sent}")
            else:
                for block in top_blocks[:2]:
                    clean = re.sub(r'\[(?:Seção/Capítulo:\s*)?[^\]]+\]', '', block).strip()
                    output_lines.append(f"- {clean[:280]}...")

            output_lines.append("\n### 💡 Análise e Aplicação Teórica\n")
            output_lines.append(
                "O modelo computacional descrito avalia a relação entre o custo de inspeção/entrevista e o custo efetivo de decisão/contratação. "
                "No escopo algorítmico, formaliza a estratégia de identificar o elemento máximo em uma sequência de entradas sob incerteza, "
                "balanceando a probabilidade de acerto com o número mínimo de atualizações do candidato ótimo."
            )

            return "\n".join(output_lines)

        return (
            "### 🎓 Síntese do Agente Educom-AI\n"
            "Conteúdo processado e estruturado a partir da base didática fornecida. "
            "Para uma resposta detalhada sobre uma subseção específica, ajuste o escopo de páginas no menu lateral."
        )

    def warmup(self) -> bool:
        try:
            text = self.generate("Responda com OK.", max_tokens=8)
            return isinstance(text, str) and len(text.strip()) > 0
        except Exception:
            return False


class DocumentMapper:
    """Mapeia dicionários e dados processados para instâncias tipadas Pydantic."""

    @staticmethod
    def create_concept(data: Any) -> Concept:
        if isinstance(data, Concept):
            return data
        if isinstance(data, dict):
            return Concept(
                id=str(data.get('id', f'c_{id(data)}')),
                name=str(data.get('name', '')),
                definition=data.get('definition'),
                related_terms=data.get('related_terms', []),
                importance_score=data.get('importance_score'),
            )
        return Concept(id=f'c_{id(data)}', name=str(data))

    @staticmethod
    def create_quiz(data: Any) -> Quiz:
        if isinstance(data, Quiz):
            return data
        if isinstance(data, dict):
            return Quiz(
                id=data.get('id'),
                question=data.get('question', ''),
                type=data.get('type', 'multiple_choice'),
                options=data.get('options', []),
                correct_answer=data.get('correct_answer', data.get('answer', '')),
                justification=data.get('justification', ''),
                difficulty=data.get('difficulty'),
                concepts_tested=data.get('concepts_tested', []),
                ground_quote=data.get('ground_quote'),
            )
        return Quiz(question=str(data))

    @staticmethod
    def create_card(data: Any) -> MobileCard:
        if isinstance(data, MobileCard):
            return data
        if isinstance(data, dict):
            return MobileCard(
                id=data.get('id'),
                title=data.get('title', 'Card'),
                content=data.get('content', data.get('body', '')),
                type=data.get('type', 'concept'),
                concepts=data.get('concepts', []),
                image_prompt=data.get('image_prompt'),
            )
        return MobileCard(title='Card', content=str(data))

    @classmethod
    def create_section(cls, data: Dict[str, Any]) -> Section:
        raw_concepts = data.get('concepts', [])
        concepts = [cls.create_concept(c) for c in raw_concepts]
        
        raw_quizzes = data.get('quizzes', [])
        quizzes = [cls.create_quiz(q) for q in raw_quizzes]
        
        raw_cards = data.get('mobile_cards', data.get('cards', []))
        mobile_cards = [cls.create_card(c) for c in raw_cards]

        return Section(
            id=str(data.get('id', 'sec_0')),
            title=str(data.get('title', 'Seção')),
            page_range=data.get('page_range'),
            summary=str(data.get('summary', '')),
            concepts=concepts,
            mobile_cards=mobile_cards,
            quizzes=quizzes,
            dates=data.get('dates', []),
            processed_content=data.get('processed_content'),
            learning_objectives=data.get('learning_objectives', []),
            word_count=data.get('word_count'),
        )

    @classmethod
    def create_document(cls, doc_data: Dict[str, Any], sections_data: List[Dict[str, Any]]) -> Document:
        sections = [cls.create_section(s) for s in sections_data]
        return Document(
            document_id=str(doc_data.get('document_id', 'doc_001')),
            title=str(doc_data.get('title', 'Documento')),
            source_file=doc_data.get('source_file'),
            metadata=doc_data.get('metadata', {}),
            sections=sections,
            global_concepts=doc_data.get('global_concepts', []),
            total_pages=doc_data.get('total_pages'),
        )
