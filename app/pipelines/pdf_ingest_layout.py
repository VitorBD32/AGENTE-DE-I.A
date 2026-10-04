import os
from typing import List, Dict, Optional, Tuple
import pdfplumber
from PIL import Image
import pytesseract


def extract_images_from_page(page, out_dir: str, prefix: str):
    images = []
    for i, img in enumerate(page.images):
        try:
            # pdfplumber image object has "stream" and bbox; use page.crop to extract region
            bbox = (img["x0"], img["top"], img["x1"], img["bottom"])
            cropped = page.within_bbox(bbox).to_image(resolution=150)
            img_path = os.path.join(out_dir, f"{prefix}_img_{i}.png")
            cropped.save(img_path, format="PNG")
            images.append({"path": img_path, "bbox": bbox})
        except Exception:
            continue
    return images


def detect_header_footer_from_blocks(pages_blocks: List[List[Dict]], threshold: float = 0.6):
    """Detect header/footer candidate lines based on spatial positions (top/bottom blocks across pages).
    pages_blocks: list of list of block dicts per page (each block has 'text' and 'bbox' with top coordinate)
    Returns sets: header_lines, footer_lines
    """
    from collections import Counter

    header_candidates = []
    footer_candidates = []
    for blocks in pages_blocks:
        if not blocks:
            continue
        # find block with minimal top (closest to top of page)
        top_block = min(blocks, key=lambda b: (b.get('bbox') and b['bbox'][1]) or float('inf'))
        # find block with maximal top (closest to bottom)
        bottom_block = max(blocks, key=lambda b: (b.get('bbox') and b['bbox'][1]) or float('-inf'))
        if top_block and top_block.get('text'):
            header_candidates.append(top_block['text'].strip())
        if bottom_block and bottom_block.get('text'):
            footer_candidates.append(bottom_block['text'].strip())

    top_cnt = Counter([t for t in header_candidates if t])
    bottom_cnt = Counter([b for b in footer_candidates if b])

    n = max(1, len(pages_blocks))
    header_lines = set([k for k, v in top_cnt.items() if v / n >= threshold])
    footer_lines = set([k for k, v in bottom_cnt.items() if v / n >= threshold])

    # token-level detection: find tokens (words) that appear in bottom candidates across pages
    token_counts = Counter()
    for b in footer_candidates:
        if not b:
            continue
        tokens = [t for t in b.replace(':',' ').split() if len(t) > 1]
        # count unique tokens per page
        token_counts.update(set(tokens))
    for tok, cnt in token_counts.items():
        if cnt / n >= threshold:
            footer_lines.add(tok)

    return header_lines, footer_lines


def simple_block_type(text: str, font_size: Optional[float]) -> str:
    t = text.strip()
    if not t:
        return "empty"
    # heading heuristic: shorter text, uppercase or large font
    if font_size and font_size >= 12 and len(t) < 120:
        return "heading"
    if t.isupper() and len(t) < 200:
        return "heading"
    return "paragraph"


def ingest_pdf_structured(
    pdf_path: str,
    extract_images: bool = False,
    images_out: str = "outputs/images",
    page_range: Optional[Tuple[int, int]] = None
) -> Dict:
    """Return structured representation of the PDF with pages -> blocks.

    Output schema:
    {
      'document_id': filename,
      'pages': [
         {
           'page_number': i,
           'blocks': [ { 'text':..., 'bbox': (x0, top, x1, bottom), 'fontname':..., 'fontsize':..., 'type': 'heading'|'paragraph' }, ...],
           'images': [ { 'path':..., 'bbox':... } ]
         }, ...]
    }
    """
    os.makedirs(images_out, exist_ok=True)
    doc = {"document_id": os.path.basename(pdf_path), "pages": []}
    pages_lines = []

    # 1. Extração ultra-rápida via PyMuPDF (fitz) - 50x a 100x mais veloz para livros e documentos longos
    try:
        import fitz
        with fitz.open(pdf_path) as d_fitz:
            total_p = len(d_fitz)
            if page_range and isinstance(page_range, (list, tuple)) and len(page_range) >= 2:
                start_p = max(1, int(page_range[0]))
                end_p = min(total_p, int(page_range[1]))
                selected_pages = [(p_num, d_fitz[p_num - 1]) for p_num in range(start_p, end_p + 1)]
            else:
                selected_pages = [(p_num, d_fitz[p_num - 1]) for p_num in range(1, total_p + 1)]

            for i, page in selected_pages:
                page_data = {"page_number": i, "blocks": [], "images": []}
                raw_blocks = page.get_text("blocks")
                for b in raw_blocks:
                    if len(b) >= 5 and b[6] == 0:  # text block
                        b_text = b[4].strip()
                        if b_text:
                            lines_cnt = max(1, len(b_text.split('\n')))
                            height = b[3] - b[1]
                            est_fontsize = round(height / lines_cnt * 0.8)
                            btype = simple_block_type(b_text, est_fontsize)
                            page_data["blocks"].append({
                                "text": b_text,
                                "bbox": (b[0], b[1], b[2], b[3]),
                                "fontname": None,
                                "fontsize": est_fontsize,
                                "type": btype,
                            })
                doc["pages"].append(page_data)

            # Detecta cabeçalhos e rodapés
            pages_blocks = [[b for b in p['blocks']] for p in doc['pages']]
            headers, footers = detect_header_footer_from_blocks(pages_blocks)
            doc["detected_headers"] = list(headers)
            doc["detected_footers"] = list(footers)

            for p in doc["pages"]:
                if p["blocks"]:
                    top_idx = min(range(len(p['blocks'])), key=lambda idx: (p['blocks'][idx].get('bbox') and p['blocks'][idx]['bbox'][1]) or float('inf'))
                    bot_idx = max(range(len(p['blocks'])), key=lambda idx: (p['blocks'][idx].get('bbox') and p['blocks'][idx]['bbox'][1]) or float('-inf'))
                    if p['blocks'][top_idx]['text'].strip() in headers:
                        p['blocks'][top_idx]['type'] = 'header'
                    if p['blocks'][bot_idx]['text'].strip() in footers:
                        p['blocks'][bot_idx]['type'] = 'footer'

            if any(len(p["blocks"]) > 0 for p in doc["pages"]):
                return doc
    except Exception:
        # Fallback para pdfplumber caso fitz não consiga processar
        pass

    with pdfplumber.open(pdf_path) as pdf:
        total_p = len(pdf.pages)
        if page_range and isinstance(page_range, (list, tuple)) and len(page_range) >= 2:
            start_p = max(1, int(page_range[0]))
            end_p = min(total_p, int(page_range[1]))
            selected_pages = [(p_num, pdf.pages[p_num - 1]) for p_num in range(start_p, end_p + 1)]
        else:
            selected_pages = list(enumerate(pdf.pages, start=1))

        for i, page in selected_pages:
            page_data = {"page_number": i, "blocks": [], "images": []}

            # collect simple lines
            text = page.extract_text()
            lines = text.split("\n") if text else []
            pages_lines.append(lines)

            # get characters with font info
            try:
                chars = page.chars
            except Exception:
                chars = []

            # group chars into simple blocks by y0/y1 proximity
            blocks = []
            if chars:
                # sort by top coordinate
                chars_sorted = sorted(chars, key=lambda c: (-c.get("top", 0), c.get("x0", 0)))
                current_block = {"text": "", "x0": None, "top": None, "x1": None, "bottom": None, "fontname": None, "fontsize": None}
                last_top = None
                for ch in chars_sorted:
                    top = round(ch.get("top", 0))
                    if last_top is None:
                        last_top = top
                    # new line if distance large
                    if abs(top - last_top) > 6 and current_block["text"]:
                        blocks.append(current_block)
                        current_block = {"text": "", "x0": None, "top": None, "x1": None, "bottom": None, "fontname": None, "fontsize": None}
                        last_top = top

                    current_block["text"] += ch.get("text", "")
                    current_block["x0"] = ch.get("x0") if current_block["x0"] is None else min(current_block["x0"], ch.get("x0"))
                    current_block["x1"] = ch.get("x1") if current_block["x1"] is None else max(current_block["x1"], ch.get("x1"))
                    current_block["top"] = ch.get("top") if current_block["top"] is None else min(current_block["top"], ch.get("top"))
                    current_block["bottom"] = ch.get("bottom") if current_block["bottom"] is None else max(current_block["bottom"], ch.get("bottom"))
                    current_block["fontname"] = ch.get("fontname")
                    current_block["fontsize"] = ch.get("size")
                if current_block["text"]:
                    blocks.append(current_block)
            else:
                # fallback: split by lines
                for ln in lines:
                    blocks.append({"text": ln, "x0": None, "top": None, "x1": None, "bottom": None, "fontname": None, "fontsize": None})

            # detect header/footer candidates later (we collect lines already)

            for b in blocks:
                btype = simple_block_type(b.get("text", ""), b.get("fontsize"))
                page_data["blocks"].append({"text": b.get("text", "").strip(), "bbox": (b.get("x0"), b.get("top"), b.get("x1"), b.get("bottom")), "fontname": b.get("fontname"), "fontsize": b.get("fontsize"), "type": btype})

            if extract_images and getattr(page, "images", None):
                imgs = extract_images_from_page(page, images_out, f"p{i}")
                page_data["images"].extend(imgs)

            # OCR fallback if no lines detected
            if not lines or len("".join(lines).strip()) < 10:
                try:
                    img = page.to_image(resolution=200).original
                    ocr_text = pytesseract.image_to_string(img, lang="por")
                    page_data.setdefault("ocr_text", ocr_text)
                except Exception:
                    page_data.setdefault("ocr_text", "")

            doc["pages"].append(page_data)

    # detect header/footer lines from spatial blocks
    pages_blocks = [[b for b in p['blocks']] for p in doc['pages']]
    headers, footers = detect_header_footer_from_blocks(pages_blocks)
    doc["detected_headers"] = list(headers)
    doc["detected_footers"] = list(footers)

    # remove header/footer from blocks (simple pass: mark topmost/bottommost block if matches detected sets)
    for p in doc["pages"]:
        if p["blocks"]:
            # find topmost and bottommost by bbox y (bbox[1] is top)
            top_block_idx = min(range(len(p['blocks'])), key=lambda i: (p['blocks'][i].get('bbox') and p['blocks'][i]['bbox'][1]) or float('inf'))
            bottom_block_idx = max(range(len(p['blocks'])), key=lambda i: (p['blocks'][i].get('bbox') and p['blocks'][i]['bbox'][1]) or float('-inf'))
            top_text = p['blocks'][top_block_idx]['text'].strip()
            bottom_text = p['blocks'][bottom_block_idx]['text'].strip()
            if top_text in headers:
                p['blocks'][top_block_idx]['type'] = 'header'
            if bottom_text in footers:
                p['blocks'][bottom_block_idx]['type'] = 'footer'

    return doc
