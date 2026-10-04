import logging
import time
from typing import List, Optional, Tuple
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
    """Clean OCR-extracted text by normalizing tabs, spaces, and line breaks.

    - Replace tabs with single spaces
    - Normalize multiple spaces to single space
    - Remove excessive line breaks while preserving paragraph structure
    - Strip leading/trailing whitespace
    """
    if not text:
        return text

    # Replace tabs with spaces
    text = text.replace('\t', ' ')

    # Normalize multiple spaces to single space
    text = re.sub(r' +', ' ', text)

    # Normalize line breaks: multiple consecutive newlines to double newline (paragraph separator)
    text = re.sub(r'\n\s*\n\s*\n+', '\n\n', text)

    # Remove trailing spaces from each line
    lines = [line.rstrip() for line in text.split('\n')]
    text = '\n'.join(lines)

    # Strip overall leading/trailing whitespace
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


def extract_text_from_pdf(pdf_path, use_cache=True, workers=None, fast=False, return_cache_path=False, page_range=None):
    """Extract text from PDF with improved performance:

    - Uses PyMuPDF (`pymupdf`) when available.
    - Parallelizes per-page extraction using `ProcessPoolExecutor`.
    - Runs OCR only on pages that return empty text (unless `fast=True`).
    - Writes an incremental cache file under `outputs/text_cache` to avoid high memory peak.
    - Supports `page_range=(start_p, end_p)` (1-indexed inclusive) to extract subsets.

    Args:
        pdf_path: path to PDF
        use_cache: use existing cache if available
        workers: number of parallel workers
        fast: if True skip OCR and image extraction
        return_cache_path: if True return path to cache file instead of reading it all
        page_range: optional tuple (start_page, end_page)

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
    cache_suffix = f"_p{page_range[0]}_{page_range[1]}" if (page_range and len(page_range) >= 2) else ""
    cache_file = os.path.join(TEXT_CACHE_DIR, f"{h.hexdigest()}{cache_suffix}.txt")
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
    if page_range and isinstance(page_range, (list, tuple)) and len(page_range) >= 2:
        start_idx = max(0, int(page_range[0]) - 1)
        end_idx = min(page_count, int(page_range[1]))
        page_indices = list(range(start_idx, end_idx))
    else:
        page_indices = list(range(page_count))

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