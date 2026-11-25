import os
import re
import time
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError
from typing import List, Dict, Optional, Tuple, Any
import pdfplumber
from PIL import Image
import pytesseract
from app.pipelines.pdf_ingest import clean_ocr_text

logger = logging.getLogger(__name__)

# Timeout por página de OCR em segundos
OCR_PAGE_TIMEOUT = 12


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


def _normalize_hf_text(text: str) -> str:
    """Normaliza cabeçalhos/rodapés removendo números de página variáveis."""
    no_digits = re.sub(r'\b\d+\b', '', (text or '').strip())
    return re.sub(r'\s+', ' ', no_digits).strip().lower()


def _is_running_hf_line(text: str, top_y: Optional[float] = None) -> bool:
    """Identifica numeração isolada de página ou cabeçalho corrente com paginação."""
    t = re.sub(r'\s+', ' ', (text or '').strip())
    if not t:
        return True
    if re.match(r'^(?:p[áa]gina\s+)?\d{1,4}$', t, re.IGNORECASE):
        return True
    if (top_y is None or top_y < 85) and re.match(
        r'^(?:Cap[íi]tulo|Cap\.|Se[çc][ãa]o|Ap[êe]ndice|Refer[êe]ncias)\b.+\s+\d{1,4}\s*$',
        t,
        re.IGNORECASE,
    ):
        return True
    return False


def detect_header_footer_from_blocks(pages_blocks: List[List[Dict]], threshold: float = 0.6):
    """Detect header/footer candidate lines based on spatial positions (top/bottom blocks across pages).
    pages_blocks: list of list of block dicts per page (each block has 'text' and 'bbox' with top coordinate)
    Returns sets: header_lines, footer_lines
    """
    from collections import Counter

    header_candidates = []
    footer_candidates = []
    header_norms = []
    footer_norms = []
    for blocks in pages_blocks:
        if not blocks:
            continue
        # find block with minimal top (closest to top of page)
        top_block = min(blocks, key=lambda b: (b.get('bbox') and b['bbox'][1]) or b.get('top', float('inf')))
        # find block with maximal top (closest to bottom)
        bottom_block = max(blocks, key=lambda b: (b.get('bbox') and b['bbox'][1]) or b.get('top', float('-inf')))
        if top_block and top_block.get('text'):
            t_txt = top_block['text'].strip()
            header_candidates.append(t_txt)
            nt = _normalize_hf_text(t_txt)
            if nt:
                header_norms.append(nt)
        if bottom_block and bottom_block.get('text'):
            b_txt = bottom_block['text'].strip()
            footer_candidates.append(b_txt)
            nb = _normalize_hf_text(b_txt)
            if nb:
                footer_norms.append(nb)

    top_cnt = Counter([t for t in header_candidates if t])
    bottom_cnt = Counter([b for b in footer_candidates if b])
    top_norm_cnt = Counter(header_norms)
    bot_norm_cnt = Counter(footer_norms)

    n = max(1, len(pages_blocks))
    header_lines = set([k for k, v in top_cnt.items() if v / n >= threshold])
    footer_lines = set([k for k, v in bottom_cnt.items() if v / n >= threshold])

    norm_headers = {k for k, v in top_norm_cnt.items() if v / n >= threshold and len(k) >= 4}
    norm_footers = {k for k, v in bot_norm_cnt.items() if v / n >= threshold and len(k) >= 4}
    for cand in header_candidates:
        if _normalize_hf_text(cand) in norm_headers:
            header_lines.add(cand)
    for cand in footer_candidates:
        if _normalize_hf_text(cand) in norm_footers:
            footer_lines.add(cand)

    # token-level detection: find tokens (words) that appear in bottom candidates across pages
    token_counts = Counter()
    for b in footer_candidates:
        if not b:
            continue
        tokens = [t for t in b.replace(':', ' ').split() if len(t) > 1]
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


def _process_single_page(page_tuple) -> Dict:
    """
    Processa uma única página do PDF.
    Retorna page_data dict.
    """
    i, page, extract_images, images_out = page_tuple
    page_data = {"page_number": i, "blocks": [], "images": []}

    # 1. Tentar extrair texto digital diretamente (caminho rápido)
    text = None
    try:
        text = page.extract_text()
    except Exception:
        text = None

    lines = text.split("\n") if text else []
    digital_chars = len("".join(lines).strip())

    # 2. Extrair palavras e blocos preservando espaços e fluxo de texto
    blocks = []
    try:
        words = page.extract_words(use_text_flow=True, keep_blank_chars=False)
    except Exception:
        words = []

    if words:
        # Agrupar palavras por linha (baseado em proximidade do 'top')
        words_sorted = sorted(words, key=lambda w: (round(w.get("top", 0) / 4) * 4, w.get("x0", 0)))
        current_line_words = []
        last_top = None

        for w in words_sorted:
            w_top = round(w.get("top", 0) / 4) * 4
            if last_top is None:
                last_top = w_top
            if abs(w_top - last_top) > 4 and current_line_words:
                line_text = " ".join([cw["text"] for cw in current_line_words])
                line_text = clean_ocr_text(line_text)
                if line_text:
                    blocks.append({
                        "text": line_text,
                        "x0": min(cw["x0"] for cw in current_line_words),
                        "top": min(cw["top"] for cw in current_line_words),
                        "x1": max(cw["x1"] for cw in current_line_words),
                        "bottom": max(cw["bottom"] for cw in current_line_words),
                        "fontname": current_line_words[0].get("fontname"),
                        "fontsize": current_line_words[0].get("size"),
                    })
                current_line_words = []
                last_top = w_top
            current_line_words.append(w)

        if current_line_words:
            line_text = " ".join([cw["text"] for cw in current_line_words])
            line_text = clean_ocr_text(line_text)
            if line_text:
                blocks.append({
                    "text": line_text,
                    "x0": min(cw["x0"] for cw in current_line_words),
                    "top": min(cw["top"] for cw in current_line_words),
                    "x1": max(cw["x1"] for cw in current_line_words),
                    "bottom": max(cw["bottom"] for cw in current_line_words),
                    "fontname": current_line_words[0].get("fontname"),
                    "fontsize": current_line_words[0].get("size"),
                })
    else:
        for ln in lines:
            cleaned_ln = clean_ocr_text(ln)
            if cleaned_ln:
                blocks.append({"text": cleaned_ln, "x0": None, "top": None, "x1": None, "bottom": None, "fontname": None, "fontsize": None})

    for b in blocks:
        btype = simple_block_type(b.get("text", ""), b.get("fontsize"))
        page_data["blocks"].append({
            "text": b.get("text", "").strip(),
            "bbox": (b.get("x0"), b.get("top"), b.get("x1"), b.get("bottom")),
            "fontname": b.get("fontname"),
            "fontsize": b.get("fontsize"),
            "type": btype
        })

    if extract_images and getattr(page, "images", None):
        imgs = extract_images_from_page(page, images_out, f"p{i}")
        page_data["images"].extend(imgs)

    # 3. OCR apenas se não houver texto digital (páginas escaneadas)
    if digital_chars < 20:
        ocr_text = ""
        try:
            # Resolução menor para velocidade (100 vs 200) — suficiente para leitura de texto
            img = page.to_image(resolution=100).original
            # Executar OCR com timeout usando threading
            result_holder = [None]
            def _run_ocr():
                try:
                    result_holder[0] = pytesseract.image_to_string(
                        img,
                        lang="por",
                        config="--oem 1 --psm 6"  # LSTM + assume bloco de texto único
                    )
                except Exception as e:
                    result_holder[0] = ""
                    logger.warning(f"OCR falhou na página {i}: {e}")

            import threading
            ocr_thread = threading.Thread(target=_run_ocr, daemon=True)
            ocr_thread.start()
            ocr_thread.join(timeout=OCR_PAGE_TIMEOUT)
            if ocr_thread.is_alive():
                logger.warning(f"Página {i}: OCR ultrapassou {OCR_PAGE_TIMEOUT}s — pulando página.")
                ocr_text = f"[Página {i}: OCR timeout — conteúdo não extraído]"
            else:
                ocr_text = result_holder[0] or ""
        except Exception as e:
            logger.warning(f"Página {i}: erro ao gerar imagem para OCR: {e}")
            ocr_text = ""

        page_data["ocr_text"] = ocr_text
        # Adicionar OCR como bloco de texto também
        if ocr_text and ocr_text.strip():
            for ln in ocr_text.split("\n"):
                ln = ln.strip()
                if ln:
                    page_data["blocks"].append({
                        "text": ln,
                        "bbox": (None, None, None, None),
                        "fontname": "ocr",
                        "fontsize": None,
                        "type": "paragraph"
                    })

    return page_data


def ingest_pdf_structured(
    pdf_path: str,
    extract_images: bool = False,
    images_out: str = "outputs/images",
    max_workers: int = 4,
    start_page: int = 1,
    end_page: Optional[int] = None,
    page_range: Optional[Tuple[int, int]] = None
) -> Dict:
    """
    Retorna representação estruturada do PDF com páginas e blocos de texto.
    Usa PyMuPDF (fitz) para velocidade ultra-rápida se disponível, com fallback para pdfplumber.

    Args:
        pdf_path: Caminho do arquivo PDF
        extract_images: Se True, extrai imagens das páginas
        images_out: Diretório de saída das imagens
        max_workers: Workers paralelos (padrão 4)
        start_page: Página inicial (1-indexada)
        end_page: Página final (inclusiva)
        page_range: Opcional tupla (start_page, end_page)
    """
    if page_range and isinstance(page_range, (list, tuple)) and len(page_range) >= 2:
        start_page = int(page_range[0])
        end_page = int(page_range[1])

    os.makedirs(images_out, exist_ok=True)
    doc = {"document_id": os.path.basename(pdf_path), "pages": []}

    # 1. Extração ultra-rápida via PyMuPDF - 50x a 100x mais veloz para livros e documentos longos
    try:
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz
        with fitz.open(pdf_path) as d_fitz:
            total_p = len(d_fitz)
            sp = max(1, start_page)
            ep = min(total_p, end_page) if end_page else total_p
            selected_pages = [(p_num, d_fitz[p_num - 1]) for p_num in range(sp, ep + 1)]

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

            norm_h = {_normalize_hf_text(h) for h in headers if len(_normalize_hf_text(h)) >= 4}
            norm_f = {_normalize_hf_text(f) for f in footers if len(_normalize_hf_text(f)) >= 4}
            for p in doc["pages"]:
                if p["blocks"]:
                    top_idx = min(range(len(p['blocks'])), key=lambda idx: (p['blocks'][idx].get('bbox') and p['blocks'][idx]['bbox'][1]) or float('inf'))
                    bot_idx = max(range(len(p['blocks'])), key=lambda idx: (p['blocks'][idx].get('bbox') and p['blocks'][idx]['bbox'][1]) or float('-inf'))
                    for idx, blk in enumerate(p['blocks']):
                        txt = blk['text'].strip()
                        top_y = blk['bbox'][1] if blk.get('bbox') else None
                        n_txt = _normalize_hf_text(txt)
                        if (
                            txt in headers
                            or (idx == top_idx and (n_txt in norm_h or _is_running_hf_line(txt, top_y)))
                            or (top_y is not None and top_y < 75 and _is_running_hf_line(txt, top_y))
                        ):
                            blk['type'] = 'header'
                        elif txt in footers or (idx == bot_idx and (n_txt in norm_f or _is_running_hf_line(txt, None))):
                            blk['type'] = 'footer'

            if any(len(p["blocks"]) > 0 for p in doc["pages"]):
                return doc
    except Exception:
        # Fallback para pdfplumber caso fitz não consiga processar
        doc = {"document_id": os.path.basename(pdf_path), "pages": []}

    # Coletar todas as páginas primeiro (pdfplumber precisa abrir 1 vez)
    page_tuples = []
    with pdfplumber.open(pdf_path) as pdf:
        total_pdf_pages = len(pdf.pages)
        sp = max(1, start_page)
        ep = min(total_pdf_pages, end_page) if end_page else total_pdf_pages
        
        pages_to_process = list(range(sp - 1, ep))
        total = len(pages_to_process)
        
        logger.info(f"PDF com {total_pdf_pages} páginas. Iniciando extração estruturada (páginas {sp} a {ep})...")
        print(f"[Ingest] Processando {total} páginas (de {sp} a {ep})...")

        # Processar páginas de forma SEQUENCIAL dentro do contexto aberto
        # (pdfplumber não suporta acesso paralelo ao mesmo arquivo)
        results = {}
        for i_idx in pages_to_process:
            i = i_idx + 1 # 1-indexed page number
            page = pdf.pages[i_idx]
            t0 = time.perf_counter()
            try:
                page_data = _process_single_page((i, page, extract_images, images_out))
                results[i] = page_data
            except Exception as e:
                logger.error(f"Erro ao processar página {i}: {e}")
                results[i] = {"page_number": i, "blocks": [], "images": []}
            elapsed = time.perf_counter() - t0
            print(f"[Ingest] Página {i}/{total} concluída em {elapsed:.1f}s")

    # Ordenar resultados por número de página
    for i in sorted(results.keys()):
        doc["pages"].append(results[i])

    # Detectar cabeçalhos/rodapés
    pages_blocks = [[b for b in p["blocks"]] for p in doc["pages"]]
    headers, footers = detect_header_footer_from_blocks(pages_blocks)
    doc["detected_headers"] = list(headers)
    doc["detected_footers"] = list(footers)

    # Marcar blocos de cabeçalho/rodapé
    norm_h_pl = {_normalize_hf_text(h) for h in headers if len(_normalize_hf_text(h)) >= 4}
    norm_f_pl = {_normalize_hf_text(f) for f in footers if len(_normalize_hf_text(f)) >= 4}
    for p in doc["pages"]:
        if p["blocks"]:
            top_idx = min(range(len(p["blocks"])), key=lambda i: (p["blocks"][i].get("bbox") and p["blocks"][i]["bbox"][1]) or p["blocks"][i].get("top", float("inf")))
            bot_idx = max(range(len(p["blocks"])), key=lambda i: (p["blocks"][i].get("bbox") and p["blocks"][i]["bbox"][1]) or p["blocks"][i].get("top", float("-inf")))
            for idx, blk in enumerate(p["blocks"]):
                txt = blk["text"].strip()
                top_y = blk["bbox"][1] if blk.get("bbox") else blk.get("top")
                n_txt = _normalize_hf_text(txt)
                if (
                    txt in headers
                    or (idx == top_idx and (n_txt in norm_h_pl or _is_running_hf_line(txt, top_y)))
                    or (top_y is not None and top_y < 75 and _is_running_hf_line(txt, top_y))
                ):
                    blk["type"] = "header"
                elif txt in footers or (idx == bot_idx and (n_txt in norm_f_pl or _is_running_hf_line(txt, None))):
                    blk["type"] = "footer"

    print(f"[Ingest] Extração concluída: {len(doc['pages'])} páginas processadas.")
    return doc
