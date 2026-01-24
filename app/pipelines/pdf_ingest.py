import pytesseract
from PIL import Image
import hashlib
import os
from multiprocessing import cpu_count

# cache directory for extracted text
TEXT_CACHE_DIR = os.path.join(os.getcwd(), "outputs", "text_cache")
os.makedirs(TEXT_CACHE_DIR, exist_ok=True)


def extract_text_from_pdf(pdf_path):
    """Extract text from PDF. Prefer PyMuPDF (faster) if available, otherwise fall back to pdfplumber.

    For large PDFs, using PyMuPDF (`pymupdf`) is significantly faster.
    """
    # Try PyMuPDF first
    try:
        import fitz  # pymupdf
        doc = fitz.open(pdf_path)
        page_count = doc.page_count

        # If PDF is large, process pages in parallel (each worker opens the file).
        # compute cache key based on file contents
        h = hashlib.sha256()
        with open(pdf_path, "rb") as f:
            while True:
                chunk = f.read(8192)
                if not chunk:
                    break
                h.update(chunk)
        cache_file = os.path.join(TEXT_CACHE_DIR, h.hexdigest() + ".txt")
        if os.path.exists(cache_file):
            return open(cache_file, "r", encoding="utf-8").read()

        if page_count >= 20:
            from multiprocessing import Pool

            def _extract_page_text(args):
                pnum = args
                try:
                    import fitz
                    d = fitz.open(pdf_path)
                    page = d.load_page(pnum)
                    txt = page.get_text().strip()
                    if not txt:
                        pix = page.get_pixmap(dpi=100)
                        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                        txt = pytesseract.image_to_string(img, lang='por')
                    d.close()
                    return txt
                except Exception:
                    return ""

            workers = max(1, min( (cpu_count() or 2), 8))
            with Pool(processes=workers) as pool:
                texts = pool.map(_extract_page_text, list(range(page_count)))
            doc.close()
            return "\n".join(texts)

        # small document: sequential extraction
        texts = []
        for page in doc:
            page_text = page.get_text().strip()
            if not page_text:
                # fallback to rendering image and OCR
                pix = page.get_pixmap(dpi=150)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                page_text = pytesseract.image_to_string(img, lang='por')
            texts.append(page_text)
        doc.close()
        return "\n".join(texts)
    except Exception:
        # fallback to pdfplumber (slower)
        try:
            import pdfplumber
            text = ""
            with pdfplumber.open(pdf_path) as pdf:
                for page in pdf.pages:
                    page_text = page.extract_text() or ""
                    if not page_text or len(page_text.strip()) < 10:  # Se for imagem ou vazio, use OCR
                        try:
                            image = page.to_image(resolution=300).original
                            page_text = pytesseract.image_to_string(image, lang='por')
                        except Exception:
                            page_text = page_text or ""
                    text += page_text + "\n"
            return text
        except Exception:
            # last resort: raise
            raise

# Exemplo de uso
if __name__ == "__main__":
    text = extract_text_from_pdf("path/to/sample.pdf")
    print(text[:500])  # Preview