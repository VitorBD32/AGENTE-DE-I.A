import urllib.request
import urllib.parse
import json
import logging
import xml.etree.ElementTree as ET
from typing import Optional, Dict

logger = logging.getLogger(__name__)

def translate_to_portuguese(text: str) -> str:
    """Traduz textos em outros idiomas (inglês, espanhol, etc.) para o português."""
    if not text or len(text.strip()) == 0:
        return text

    # Se já estiver em português (heurística rápida), não precisa traduzir
    # Cortar texto para não exceder limites de URL
    chunk_to_translate = text[:1500]

    try:
        url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=pt&dt=t&q={urllib.parse.quote(chunk_to_translate)}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
        with urllib.request.urlopen(req, timeout=4) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                translated = "".join([part[0] for part in data[0] if part and part[0]])
                return translated
    except Exception as e:
        logger.debug(f"Falha na tradução automática: {e}")

    return text


def fetch_web_enrichment(
    concept_or_topic: str, 
    section_text: Optional[str] = None,
    min_similarity: float = 0.30
) -> Optional[Dict[str, str]]:
    """
    Busca artigos científicos acadêmicos (Google Scholar / OpenAlex / arXiv) com validação de relevância semântica.

    Args:
        concept_or_topic: Termo ou conceito chave para busca acadêmica.
        section_text: Texto completo da seção do PDF para validação de similaridade semântica.
        min_similarity: Nota de corte mínima de similaridade por cosseno (0 a 1).

    Returns:
        Dict com 'title', 'summary', 'url', 'source', 'year' ou None se não encontrar ou for irrelevante.
    """
    if not concept_or_topic or len(concept_or_topic.strip()) < 3:
        return None

    clean_query = concept_or_topic.strip()

    # 1. Buscar no OpenAlex (Índice acadêmico do Google Scholar com 250M+ artigos)
    result = _query_openalex(clean_query)
    if not result:
        # 2. Buscar no repositório científico arXiv se OpenAlex falhar
        result = _query_arxiv(clean_query)

    if not result:
        return None

    # 3. Validação de Relevância Semântica Vetorial (se section_text fornecido)
    if section_text and len(section_text.strip()) > 50:
        try:
            from app.db.embeddings import embed_text, cosine_similarity
            doc_vec = embed_text(section_text[:1000])
            article_text = f"{result.get('title', '')} {result.get('summary', '')}"
            article_vec = embed_text(article_text[:1000])

            sim = cosine_similarity(doc_vec, article_vec)
            result["similarity_score"] = round(sim, 2)

            if sim < min_similarity:
                logger.debug(f"Artigo descartado por baixa similaridade semântica ({sim:.2f} < {min_similarity}) para '{concept_or_topic}'")
                return None
        except Exception as e:
            logger.debug(f"Erro na validação de similaridade semântica do artigo: {e}")

    return result


def _query_openalex(term: str) -> Optional[Dict[str, str]]:
    """Consulta artigos científicos no OpenAlex (base do Google Scholar)."""
    try:
        url = f"https://api.openalex.org/works?search={urllib.parse.quote(term)}&per_page=3"
        req = urllib.request.Request(url, headers={"User-Agent": "EducomAI/1.0 (mailto:admin@educom.ai)"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                results = data.get("results", [])
                
                for work in results:
                    title = work.get("title")
                    doi = work.get("doi") or work.get("id")
                    year = work.get("publication_year")
                    
                    # Reconstruir abstract a partir do índice invertido do OpenAlex
                    inv = work.get("abstract_inverted_index")
                    abstract_raw = ""
                    if inv:
                        words_map = {}
                        for word, pos_list in inv.items():
                            for pos in pos_list:
                                words_map[pos] = word
                        abstract_raw = " ".join([words_map[i] for i in sorted(words_map.keys())])

                    if title and (abstract_raw or doi):
                        # Traduzir título e resumo para português se estiverem em inglês/outro idioma
                        title_pt = translate_to_portuguese(title)
                        abstract_pt = translate_to_portuguese(abstract_raw) if abstract_raw else "Resumo acadêmico disponível no artigo original."

                        return {
                            "title": title_pt,
                            "original_title": title,
                            "summary": abstract_pt,
                            "url": doi,
                            "year": str(year) if year else "",
                            "source": "Artigo Científico (Google Scholar / OpenAlex)"
                        }
    except Exception as e:
        logger.debug(f"Erro ao consultar OpenAlex para '{term}': {e}")
    return None


def _query_arxiv(term: str) -> Optional[Dict[str, str]]:
    """Consulta artigos científicos no repositório internacional arXiv."""
    try:
        url = f"http://export.arxiv.org/api/query?search_query=all:{urllib.parse.quote(term)}&max_results=2"
        req = urllib.request.Request(url, headers={"User-Agent": "EducomAI/1.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            if resp.status == 200:
                tree = ET.parse(resp)
                root = tree.getroot()
                ns = {"atom": "http://www.w3.org/2005/Atom"}
                
                for entry in root.findall("atom:entry", ns):
                    title_elem = entry.find("atom:title", ns)
                    summary_elem = entry.find("atom:summary", ns)
                    id_elem = entry.find("atom:id", ns)
                    
                    if title_elem is not None and summary_elem is not None:
                        title_raw = title_elem.text.strip().replace("\n", " ")
                        summary_raw = summary_elem.text.strip().replace("\n", " ")
                        paper_url = id_elem.text.strip() if id_elem is not None else ""

                        title_pt = translate_to_portuguese(title_raw)
                        summary_pt = translate_to_portuguese(summary_raw)

                        return {
                            "title": title_pt,
                            "original_title": title_raw,
                            "summary": summary_pt,
                            "url": paper_url,
                            "year": "",
                            "source": "Artigo Científico (arXiv Repository)"
                        }
    except Exception as e:
        logger.debug(f"Erro ao consultar arXiv para '{term}': {e}")
    return None
