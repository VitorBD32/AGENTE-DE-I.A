import logging
import time
from typing import Optional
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
        r'(?i)\b(Figura|Tabela|Quadro)\s+(\d+[a-z]?)\s*[:–-]\s*([^\n\d\.\,]+?)(?=\s+\d+\.\d+|\n|\.|$)',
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
            txt = page.get_text().strip()
            # if page has significant text, it's born-digital -> skip OCR
            if not txt and not fast:
                used_ocr = True
                pix = page.get_pixmap(dpi=dpi)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                if _HAS_PYTESSERACT:
                    try:
                        txt = pytesseract.image_to_string(img, lang='por')
                    except Exception:
                        txt = ''
                else:
                    txt = ''
            d.close()
            duration = time.perf_counter() - start
            logger.debug("page=%s dur=%.3fs used_ocr=%s fast=%s", pnum, duration, used_ocr, fast)
            return clean_ocr_text(txt)
    except Exception:
        # fallthrough to other methods below
        pass

    # fallback: try pdfplumber
    try:
        import pdfplumber
        with pdfplumber.open(pdf_path) as pdf:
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
            return clean_ocr_text(page_text)
    except Exception:
        logger.debug("page=%s failed, fast=%s", pnum, fast)
        return ""


def extract_text_from_pdf(
    pdf_path,
    use_cache=True,
    workers=None,
    fast=False,
    return_cache_path=False,
    start_page: int = 1,
    end_page: Optional[int] = None
):
    """Extract text from PDF with improved performance:

    - Uses PyMuPDF (`pymupdf`) when available.
    - Parallelizes per-page extraction using `ProcessPoolExecutor`.
    - Runs OCR only on pages that return empty text (unless `fast=True`).
    - Writes an incremental cache file under `outputs/text_cache` to avoid high memory peak.

    Args:
        pdf_path: path to PDF
        use_cache: use existing cache if available
        workers: number of parallel workers
        fast: if True skip OCR and image extraction
        return_cache_path: if True return path to cache file instead of reading it all
        start_page: starting page number (1-indexed)
        end_page: ending page number (inclusive)

    Returns the full text string (for backward compatibility) or cache path when `return_cache_path=True`.
    """
    # compute cache key based on file contents
    h = hashlib.sha256()
    with open(pdf_path, "rb") as f:
        while True:
            chunk = f.read(8192)
            if not chunk:
                break
            h.update(chunk)
    cache_file = os.path.join(TEXT_CACHE_DIR, h.hexdigest() + ".txt")
    if use_cache and os.path.exists(cache_file):
        return open(cache_file, "r", encoding="utf-8").read()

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
                page_text = page.get_text().strip()
                if not page_text and not fast:
                    pix = page.get_pixmap(dpi=PDF_DPI)
                    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    if _HAS_PYTESSERACT:
                        try:
                            page_text = pytesseract.image_to_string(img, lang='por')
                        except Exception:
                            page_text = ''
                    else:
                        page_text = ''
                texts.append(clean_ocr_text(page_text))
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
                        texts.append(clean_ocr_text(page_text))
            except Exception:
                raise

        # write cache
        with open(cache_file, "w", encoding="utf-8") as cf:
            cf.write("\n".join(texts))
        if return_cache_path:
            return cache_file
        return "\n".join(texts)

    # process pages in parallel, writing incrementally to cache_file
    with ProcessPoolExecutor(max_workers=workers) as ex:
        # map preserves order; pass (pdf_path, index, fast, dpi)
        args_iter = ((pdf_path, i, fast, PDF_DPI) for i in page_indices)
        with open(cache_file, "w", encoding="utf-8") as cf:
            first = True
            for page_text in ex.map(_worker_extract_page, args_iter):
                # normalize
                if not page_text:
                    page_text = ""
                # write separator and page text
                if not first:
                    cf.write("\n")
                cf.write(page_text)
                first = False

    if return_cache_path:
        return cache_file

    # return content
    return open(cache_file, "r", encoding="utf-8").read()


if __name__ == "__main__":
    text = extract_text_from_pdf("path/to/sample.pdf")
    print(text[:500])  # Preview