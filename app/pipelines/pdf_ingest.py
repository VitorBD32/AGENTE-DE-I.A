import logging
import time
from typing import List, Optional, Tuple, Dict, Any
try:
    import pytesseract
    _HAS_PYTESSERACT = True
except Exception:
    pytesseract = None
    _HAS_PYTESSERACT = False

from PIL import Image
import hashlib
import os
import re
from multiprocessing import cpu_count
from concurrent.futures import ProcessPoolExecutor

# cache directory for extracted text
TEXT_CACHE_DIR = os.path.join(os.getcwd(), "outputs", "text_cache")
os.makedirs(TEXT_CACHE_DIR, exist_ok=True)

# configuration
PDF_DPI = int(os.environ.get('PDF_DPI', '100'))

logger = logging.getLogger(__name__)

# Bump when extraction quality changes so empty/broken caches are ignored
TEXT_CACHE_VERSION = "v3_resilient"


def _fix_glued_spaces_light(text: str) -> str:
    """Lightweight spacing fix safe for ProcessPool workers (no NLP imports)."""
    if not text:
        return text
    text = re.sub(r'([a-záàâãéèêíïóôõúüç])([A-ZÁÀÂÃÉÈÊÍÏÓÔÕÚÜÇ])', r'\1 \2', text)
    text = re.sub(r'(\d)([A-Za-záàâãéèêíïóôõúüçÁÀÂÃÉÈÊÍÏÓÔÕÚÜÇ])', r'\1 \2', text)
    text = re.sub(r'([A-Za-záàâãéèêíïóôõúüçÁÀÂÃÉÈÊÍÏÓÔÕÚÜÇ])(\d)', r'\1 \2', text)
    text = re.sub(r'([.;,:!?])([A-Za-záàâãéèêíïóôõúüçÁÀÂÃÉÈÊÍÏÓÔÕÚÜÇ])', r'\1 \2', text)
    text = re.sub(r' {2,}', ' ', text)
    return text.strip()


def _reconstruct_text_from_pymupdf_words(page) -> str:
    """Rebuild page text from word boxes so academic PDFs keep spaces."""
    try:
        words = page.get_text("words") or []
    except Exception:
        return ""
    if not words:
        return ""

    # words: (x0, y0, x1, y1, "word", block_no, line_no, word_no)
    words = sorted(words, key=lambda w: (round(float(w[1]), 1), float(w[0])))
    lines = []
    current_line = []
    prev = None

    for w in words:
        token = (w[4] or "").strip()
        if not token:
            continue
        if prev is None:
            current_line.append(token)
            prev = w
            continue

        y_mid = (float(w[1]) + float(w[3])) / 2
        prev_mid = (float(prev[1]) + float(prev[3])) / 2
        same_line = abs(float(w[1]) - float(prev[1])) < 4.0 or abs(y_mid - prev_mid) < 4.0
        if not same_line:
            if current_line:
                lines.append(" ".join(current_line))
            current_line = [token]
        else:
            current_line.append(token)
        prev = w

    if current_line:
        lines.append(" ".join(current_line))
    return "\n".join(lines).strip()


def _extract_text_from_pymupdf_page(page, fast: bool = False, dpi: int = 100) -> str:
    """Multi-strategy extraction for one PyMuPDF page. Never silently prefer empty."""
    candidates = []

    for getter in (
        lambda: _reconstruct_text_from_pymupdf_words(page),
        lambda: (page.get_text("text") or "").strip(),
        lambda: (page.get_text() or "").strip(),
    ):
        try:
            txt = getter()
            if txt and len(txt.strip()) >= 5:
                candidates.append(txt.strip())
        except Exception:
            continue

    if candidates:
        # Prefer the longest non-empty candidate (usually words-reconstruction)
        return max(candidates, key=len)

    if not fast:
        try:
            pix = page.get_pixmap(dpi=dpi)
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            if _HAS_PYTESSERACT:
                return (pytesseract.image_to_string(img, lang='por') or "").strip()
        except Exception:
            pass
    return ""


def clean_ocr_text(text: str) -> str:
    """Limpa texto extraído de PDF corrigindo artefatos de OCR e layout:

    - Reúne palavras hifenizadas em quebras de linha (ex: "seguri-\n dade" → "segurança")
    - Elimina legendas de figuras, tabelas e quadros intercaladas no meio do texto
    - Remove resíduos de OCR (ex: "w mte:", "w ", letras isoladas como "composta F")
    - Reúne frases interrompidas por quebras de coluna/linha sem pontuação final
    - Remove duplicidades de artigos causadas por quebra de página ("foi \n o substituído" → "foi substituído")
    """
    if not text:
        return text

    text = text.replace('\t', ' ')

    # 1. Reunir palavras hifenizadas divididas em fim de linha
    text = re.sub(r'(\w+)-\s*\n\s*(\w+)', r'\1\2', text)
    text = re.sub(r'(\w+)-\s+(\w+)', r'\1\2', text)

    # 2. Estruturar legendas e referências a Figuras, Tabelas e Quadros no contexto
    # a) Legendas completas com separador (ex: "Figura 8 – Gráfico da função" -> "\n[Figura 8: Gráfico da função]\n")
    text = re.sub(
        r'(?i)(?<!\[)\b(Figura|Tabela|Quadro)\s+(\d+[a-z]?)\s*[:–-]\s*([^\n\d\.\,\]]+?)(?=\s+\d+\.\d+|\n|\.|$)',
        r'\n[\1 \2: \3]\n',
        text
    )
    # b) Referências entre parênteses ou no texto (ex: "(figura 9a)" -> "(ver Figura 9a)")
    text = re.sub(
        r'(?i)\(\s*figura\s+(\d+[a-z]?)\s*\)',
        r'(ver Figura \1)',
        text
    )

    # 3. Limpar ruídos de OCR em expressões matemáticas e rótulos de figuras/diagramas
    # a) Rótulos de formas geométricas grudados no texto (ex: "QUADRADO Verificamos" -> "QUADRADO: Verificamos")
    text = re.sub(r'^(QUADRADO|RETÂNGULO|TRIÂNGULO|CÍRCULO)\s+(?=[A-ZÀ-Úa-zà-ú])', r'\1: ', text, flags=re.MULTILINE)
    # b) Duplicações de variáveis e operadores em gráficos (ex: "y y Para 1 = 2 = =" -> "Para y = 1, y = 2,")
    text = re.sub(r'\b([a-zA-Z])\s+\1\s+Para\s+(\d+)\s*=\s*(\d+)\s*=*\s*=*', r'Para \1 = \2, \1 = \3,', text, flags=re.IGNORECASE)
    text = re.sub(r'\b([a-zA-Z])\s+\1\b', r'\1', text)
    text = re.sub(r'=\s*=\s*=', '=', text)
    text = re.sub(r'\btg\s+x\s+x\s*\d*\s*\d*', r'tg(x)', text, flags=re.IGNORECASE)

    # 4. Remover resíduos comuns de OCR (ex: "w mte:", "w ", letras isoladas no fim de linha)
    text = re.sub(r'\b[wW]\s+mte:\s*', '', text)
    text = re.sub(r'\b[wW]\s+(?=[A-Za-zÀ-ú])', '', text)
    text = re.sub(r'\s+\b[A-Za-z]\b(?=\s*\n|\s*$)', '', text)

    # 5. Remover duplicidades de artigos causadas por quebra de página ("foi \n o substituído" → "foi substituído")
    text = re.sub(r'\b(\w+)\s+[oO]\s+(substituíd[oa]|criad[oa]|feita?|utilizad[oa]|desenvolvid[oa])\b', r'\1 \2', text)

    # 6. Juntar frases interrompidas por quebra de linha sem pontuação
    lines = [l.strip() for l in text.split('\n') if l.strip()]
    merged_lines = []
    for line in lines:
        if not merged_lines:
            merged_lines.append(line)
        else:
            prev_line = merged_lines[-1]
            # Se a linha anterior não termina com pontuação forte (.!? :), une com a linha atual
            if not re.search(r'[.!?:]$', prev_line) and not prev_line.startswith('[Figura') and not prev_line.startswith('[Tabela'):
                merged_lines[-1] = prev_line + " " + line
            else:
                merged_lines.append(line)

    text = "\n\n".join(merged_lines)

    # 7. Normalizar múltiplos espaços seguidos e quebras de linha
    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r'\n{3,}', '\n\n', text)

    # 8. Pós-correção leve de palavras grudadas (SEM importar nlp_pipeline —
    #    isso quebrava ProcessPoolExecutor no Windows e gerava cache vazio)
    text = _fix_glued_spaces_light(text)

    return text.strip()



def _worker_extract_page(args):
    """Worker function: opens PDF and extracts text for a single page number.

    Args is a tuple (pdf_path, pnum, fast, dpi)
    Returns page_text (str)."""
    pdf_path, pnum, fast, dpi = args
    start = time.perf_counter()
    used_ocr = False
    try:
        import fitz
    except Exception:
        fitz = None

    try:
        if fitz:
            d = fitz.open(pdf_path)
            page = d.load_page(pnum)
            txt = _extract_text_from_pymupdf_page(page, fast=fast, dpi=dpi)
            used_ocr = (not txt) and (not fast)
            d.close()
            duration = time.perf_counter() - start
            logger.debug("page=%s dur=%.3fs used_ocr=%s fast=%s chars=%s", pnum, duration, used_ocr, fast, len(txt or ""))
            return clean_ocr_text(txt) if txt else ""
    except Exception as e:
        logger.warning("pymupdf page=%s failed: %s", pnum, e)

    # fallback: try pdfplumber
    try:
        import pdfplumber
        with pdfplumber.open(pdf_path) as pdf:
            if pnum >= len(pdf.pages):
                return ""
            page = pdf.pages[pnum]
            page_text = page.extract_text() or ""
            if (not page_text or len(page_text.strip()) < 10) and not fast:
                try:
                    used_ocr = True
                    image = page.to_image(resolution=dpi).original
                    if _HAS_PYTESSERACT:
                        page_text = pytesseract.image_to_string(image, lang='por')
                    else:
                        page_text = page_text or ""
                except Exception:
                    page_text = page_text or ""
            duration = time.perf_counter() - start
            logger.debug("page=%s dur=%.3fs used_ocr=%s fast=%s", pnum, duration, used_ocr, fast)
            return clean_ocr_text(page_text) if page_text else ""
    except Exception as e:
        logger.warning("page=%s failed entirely: %s", pnum, e)
        return ""


def extract_text_from_pdf(
    pdf_path,
    use_cache=True,
    workers=None,
    fast=False,
    return_cache_path=False,
    page_range: Optional[Tuple[int, int]] = None,
    start_page: int = 1,
    end_page: Optional[int] = None,
):
    """Extract text from PDF with improved performance:

    - Uses PyMuPDF (`pymupdf`) when available.
    - Parallelizes per-page extraction using `ProcessPoolExecutor`.
    - Runs OCR only on pages that return empty text (unless `fast=True`).
    - Writes an incremental cache file under `outputs/text_cache` to avoid high memory peak.
    - Supports `page_range=(start_p, end_p)` or `(start_page, end_page)` (1-indexed inclusive) to extract subsets.

    Args:
        pdf_path: path to PDF
        use_cache: use existing cache if available
        workers: number of parallel workers
        fast: if True skip OCR and image extraction
        return_cache_path: if True return path to cache file instead of reading it all
        page_range: optional tuple (start_page, end_page)
        start_page: starting page number (1-indexed)
        end_page: ending page number (inclusive)

    Returns the full text string (for backward compatibility) or cache path when `return_cache_path=True`.
    """
    if page_range and isinstance(page_range, (list, tuple)) and len(page_range) >= 2:
        start_page = int(page_range[0])
        end_page = int(page_range[1])

    # compute cache key based on file contents
    h = hashlib.sha256()
    with open(pdf_path, "rb") as f:
        while True:
            chunk = f.read(8192)
            if not chunk:
                break
            h.update(chunk)
    cache_suffix = f"_p{start_page}_{end_page}" if (start_page > 1 or end_page is not None) else ""
    cache_file = os.path.join(TEXT_CACHE_DIR, f"{h.hexdigest()}{cache_suffix}.{TEXT_CACHE_VERSION}.txt")
    if use_cache and os.path.exists(cache_file):
        cached = open(cache_file, "r", encoding="utf-8").read()
        # Nunca reutilizar cache vazio (foi a causa de sections=[] / rag_chunks=0)
        if cached and len(cached.strip()) >= 40:
            return cached
        try:
            os.remove(cache_file)
        except Exception:
            pass

    try:
        import fitz
        doc = fitz.open(pdf_path)
        page_count = doc.page_count
        doc.close()
    except Exception:
        # try to get page count with pdfplumber, else fallback to assume unknown
        try:
            import pdfplumber
            with pdfplumber.open(pdf_path) as pdf:
                page_count = len(pdf.pages)
        except Exception:
            page_count = None

    # determine workers
    try:
        env_workers = int(os.environ.get('PDF_WORKERS', '0') or 0)
    except Exception:
        env_workers = 0
    if not workers:
        workers = env_workers or max(1, min((cpu_count() or 2), 8))
    # log mode
    logger.debug("extract_text_from_pdf: pdf=%s page_count=%s workers=%s fast=%s DPI=%s", pdf_path, page_count, workers, fast, PDF_DPI)

    # Calculate actual page indices (0-indexed)
    sp = max(1, start_page)
    ep = min(page_count, end_page) if (page_count and end_page) else (end_page if end_page else (page_count or 1))
    page_indices = list(range(sp - 1, ep))

    # If page_count unknown, do single-pass extraction
    if not page_count or page_count <= 1:
        # fallback to simple extraction (sequential)
        texts = []
        try:
            import fitz
            d = fitz.open(pdf_path)
            for page in d:
                page_text = _extract_text_from_pymupdf_page(page, fast=fast, dpi=PDF_DPI)
                texts.append(clean_ocr_text(page_text) if page_text else "")
            d.close()
        except Exception:
            try:
                import pdfplumber
                with pdfplumber.open(pdf_path) as pdf:
                    for page in pdf.pages:
                        page_text = page.extract_text() or ""
                        if (not page_text or len(page_text.strip()) < 10) and not fast:
                            try:
                                image = page.to_image(resolution=PDF_DPI).original
                                if _HAS_PYTESSERACT:
                                    try:
                                        page_text = pytesseract.image_to_string(image, lang='por')
                                    except Exception:
                                        page_text = page_text or ""
                                else:
                                    page_text = page_text or ""
                            except Exception:
                                page_text = page_text or ""
                        texts.append(clean_ocr_text(page_text) if page_text else "")
            except Exception:
                raise

        joined = "\n".join(texts)
        if joined.strip():
            with open(cache_file, "w", encoding="utf-8") as cf:
                cf.write(joined)
        if return_cache_path:
            return cache_file
        return joined

    # process pages in parallel, writing incrementally to cache_file
    page_texts = []
    try:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            args_iter = ((pdf_path, i, fast, PDF_DPI) for i in page_indices)
            page_texts = list(ex.map(_worker_extract_page, args_iter))
    except Exception as e:
        logger.warning("ProcessPool extraction failed (%s); falling back to sequential", e)
        page_texts = []

    joined = "\n".join(page_texts)
    # Se o pool devolveu vazio, tenta sequencial (mais confiável no Windows)
    if len(joined.strip()) < 40:
        logger.warning(
            "Parallel extraction returned %s chars; retrying sequential pymupdf/pdfplumber",
            len(joined.strip()),
        )
        page_texts = []
        try:
            import fitz
            d = fitz.open(pdf_path)
            for i in page_indices:
                page = d.load_page(i)
                page_texts.append(clean_ocr_text(_extract_text_from_pymupdf_page(page, fast=fast, dpi=PDF_DPI)))
            d.close()
        except Exception as e:
            logger.warning("Sequential pymupdf failed: %s", e)
            try:
                import pdfplumber
                with pdfplumber.open(pdf_path) as pdf:
                    for i in page_indices:
                        if i >= len(pdf.pages):
                            page_texts.append("")
                            continue
                        page_text = pdf.pages[i].extract_text() or ""
                        page_texts.append(clean_ocr_text(page_text))
            except Exception as e2:
                logger.error("All PDF extractors failed: %s", e2)
        joined = "\n".join(page_texts)

    if joined.strip():
        with open(cache_file, "w", encoding="utf-8") as cf:
            cf.write(joined)
    elif os.path.exists(cache_file):
        try:
            os.remove(cache_file)
        except Exception:
            pass

    if return_cache_path:
        return cache_file

    if len(joined.strip()) < 40:
        logger.error(
            "extract_text_from_pdf produced almost no text (%s chars). "
            "PDF may be scanned (needs OCR) or extraction failed.",
            len(joined.strip()),
        )

    return joined


def split_text_with_overlap(
    text: str,
    chunk_size_words: int = 180,
    overlap_words: int = 40,
    section_title: Optional[str] = None
) -> List[str]:
    """
    Divide o texto em chunks com sobreposição (overlap) preservando fronteiras de sentenças.
    
    Projetado para documentos didáticos e livros densos, garantindo que títulos de seções,
    definições conceituais e fórmulas permaneçam integradas ao corpo da explicação sem cortes isolados.
    """
    if not text or not text.strip():
        return []

    sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', text) if s.strip()]
    if not sentences:
        sentences = [text.strip()]

    chunks = []
    current_chunk = []
    current_count = 0

    for sent in sentences:
        sent_w = len(sent.split())

        if current_count + sent_w > chunk_size_words and current_chunk:
            body = " ".join(current_chunk)
            if section_title and not body.startswith(f"[{section_title}]"):
                body = f"[{section_title}] {body}"
            chunks.append(body)

            # Janela de sobreposição (overlap)
            overlap_sents = []
            overlap_count = 0
            for prev in reversed(current_chunk):
                pw = len(prev.split())
                if overlap_count + pw <= overlap_words:
                    overlap_sents.insert(0, prev)
                    overlap_count += pw
                else:
                    break

            current_chunk = overlap_sents
            current_count = overlap_count

        current_chunk.append(sent)
        current_count += sent_w

    if current_chunk:
        body = " ".join(current_chunk)
        if section_title and not body.startswith(f"[{section_title}]"):
            body = f"[{section_title}] {body}"
        chunks.append(body)

    return chunks


if __name__ == "__main__":
    text = extract_text_from_pdf("path/to/sample.pdf")
    print(text[:500])  # Preview