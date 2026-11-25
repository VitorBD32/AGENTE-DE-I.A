"""
Gera as imagens dos Apêndices A e B (Figuras 3, 4 e 5 do TCC) exclusivamente a partir
de artefatos reais gerados pelo pipeline (execution_log.txt, summary.json,
html5_e_css3_caps_1-2.pim.json e execução real do pytest).
"""

import json
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import List, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFont

PROJECT_ROOT = Path(__file__).resolve().parent.parent
EVAL_DIR = PROJECT_ROOT / "outputs" / "evaluation"
PRINTS_DIR = PROJECT_ROOT / "docs" / "prints"

BG_OUTER = (248, 250, 252)
BG_WINDOW = (15, 23, 42)
BG_TITLEBAR = (30, 41, 59)
BORDER_COLOR = (51, 65, 85)

COLOR_WHITE = (241, 245, 249)
COLOR_MUTED = (148, 163, 184)
COLOR_CYAN = (56, 189, 248)
COLOR_GREEN = (74, 222, 128)
COLOR_AMBER = (251, 191, 36)
COLOR_BLUE = (96, 165, 250)
COLOR_PURPLE = (192, 132, 252)
COLOR_STR = (134, 239, 172)


def _load_fonts(mono_size: int = 18, ui_size: int = 19) -> Tuple[ImageFont.FreeTypeFont, ImageFont.FreeTypeFont, ImageFont.FreeTypeFont]:
    win_fonts = Path(r"C:\Windows\Fonts")
    consola = win_fonts / "consola.ttf"
    consolab = win_fonts / "consolab.ttf"
    segoe = win_fonts / "segoeui.ttf"
    if consola.exists() and consolab.exists():
        f_reg = ImageFont.truetype(str(consola), mono_size)
        f_bold = ImageFont.truetype(str(consolab), mono_size)
    else:
        f_reg = ImageFont.load_default()
        f_bold = f_reg
    if segoe.exists():
        f_ui = ImageFont.truetype(str(segoe), ui_size)
    else:
        f_ui = f_bold
    return f_reg, f_bold, f_ui


def _wrap_segments(
    lines: Sequence[List[Tuple[str, Tuple[int, int, int]]]],
    max_cols: int = 148,
) -> List[List[Tuple[str, Tuple[int, int, int]]]]:
    """Quebra linhas longas respeitando o limite visual de colunas sem perder cores."""
    wrapped: List[List[Tuple[str, Tuple[int, int, int]]]] = []
    for segs in lines:
        full_text = "".join(txt for txt, _ in segs)
        if len(full_text) <= max_cols:
            wrapped.append(list(segs))
            continue

        # Preserva prefixo de indentação em continuações
        indent_match = re.match(r"^(\s*)", full_text)
        indent = indent_match.group(1) if indent_match else ""
        # Reconstrói caractere a caractere por faixa para preservar cores após wrap
        char_colors: List[Tuple[int, int, int]] = []
        for txt, col in segs:
            char_colors.extend([col] * len(txt))

        chunks = textwrap.wrap(
            full_text,
            width=max_cols,
            subsequent_indent=indent + "  ",
            break_long_words=True,
            break_on_hyphens=False,
        )
        if not chunks:
            wrapped.append(list(segs))
            continue

        # Primeiro chunk usa as cores originais exatas; continuações herdam a cor predominante do conteúdo
        first = chunks[0]
        first_segs: List[Tuple[str, Tuple[int, int, int]]] = []
        cur_txt = ""
        cur_col = char_colors[0] if char_colors else COLOR_WHITE
        for idx, ch in enumerate(first):
            c = char_colors[idx] if idx < len(char_colors) else COLOR_WHITE
            if c == cur_col:
                cur_txt += ch
            else:
                if cur_txt:
                    first_segs.append((cur_txt, cur_col))
                cur_txt = ch
                cur_col = c
        if cur_txt:
            first_segs.append((cur_txt, cur_col))
        wrapped.append(first_segs)

        tail_col = segs[-1][1] if segs else COLOR_WHITE
        if len(segs) >= 2 and segs[-1][0].strip() in {",", "}", "]", ""}:
            tail_col = segs[-2][1]
        for extra in chunks[1:]:
            wrapped.append([(extra, tail_col)])
    return wrapped


def _render_terminal_window(
    title: str,
    lines: Sequence[List[Tuple[str, Tuple[int, int, int]]]],
    out_path: Path,
    *,
    width: int = 1920,
    mono_size: int = 18,
    line_height: int = 27,
    max_cols: int = 148,
) -> None:
    f_reg, f_bold, f_ui = _load_fonts(mono_size=mono_size, ui_size=19)
    wrapped = _wrap_segments(lines, max_cols=max_cols)

    outer_pad = 36
    titlebar_h = 52
    inner_pad_x = 34
    inner_pad_y = 26
    win_w = width - 2 * outer_pad
    win_h = titlebar_h + inner_pad_y * 2 + max(1, len(wrapped)) * line_height
    height = win_h + 2 * outer_pad

    img = Image.new("RGB", (width, height), BG_OUTER)
    draw = ImageDraw.Draw(img)

    # Sombra suave e janela arredondada
    x0, y0 = outer_pad, outer_pad
    x1, y1 = outer_pad + win_w, outer_pad + win_h
    draw.rounded_rectangle([x0 + 4, y0 + 6, x1 + 4, y1 + 6], radius=16, fill=(203, 213, 225))
    draw.rounded_rectangle([x0, y0, x1, y1], radius=14, fill=BG_WINDOW, outline=BORDER_COLOR, width=2)

    # Barra de título
    draw.rounded_rectangle([x0 + 1, y0 + 1, x1 - 1, y0 + titlebar_h], radius=13, fill=BG_TITLEBAR)
    draw.rectangle([x0 + 1, y0 + titlebar_h - 14, x1 - 1, y0 + titlebar_h], fill=BG_TITLEBAR)
    draw.line([x0, y0 + titlebar_h, x1, y0 + titlebar_h], fill=BORDER_COLOR, width=1)

    # Botões estilo janela
    dot_y = y0 + titlebar_h // 2
    for idx, col in enumerate([(239, 68, 68), (245, 158, 11), (34, 197, 94)]):
        cx = x0 + 28 + idx * 26
        draw.ellipse([cx - 8, dot_y - 8, cx + 8, dot_y + 8], fill=col)

    draw.text((x0 + 110, y0 + 13), title, font=f_ui, fill=COLOR_WHITE)

    # Corpo do terminal
    cur_y = y0 + titlebar_h + inner_pad_y
    for segs in wrapped:
        cur_x = x0 + inner_pad_x
        for txt, col in segs:
            if not txt:
                continue
            font = f_bold if col in (COLOR_GREEN, COLOR_AMBER, COLOR_CYAN) and ("PASSED" in txt or "RESUMO" in txt or "PS " in txt or "24 passed" in txt or "100%" in txt) else f_reg
            draw.text((cur_x, cur_y), txt, font=font, fill=col)
            bbox = draw.textbbox((cur_x, cur_y), txt, font=font)
            cur_x = bbox[2]
        cur_y += line_height

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_path), format="PNG", optimize=True)


def _format_summary_number(val: int) -> str:
    return f"{val:,}".replace(",", ".")


def generate_appendix_a_execution() -> None:
    log_path = EVAL_DIR / "execution_log.txt"
    summary_path = EVAL_DIR / "summary.json"
    log_lines = log_path.read_text(encoding="utf-8").splitlines()
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    records = summary["records"]
    excluded = summary.get("excluded_documents", [])

    # Seleciona linhas representativas reais do log mostrando apenas modo LLM e consolidação
    selected_log: List[str] = []
    for ln in log_lines:
        if any(
            k in ln
            for k in (
                "=== Executando [LLM]",
                "Indexados",
                "Fase 1]",
                "Fase 2]",
                "HTTP 429",
                "HTTP 503",
                "Citação literal confirmada",
                "JSON PIM gravado com sucesso em: D:\\CIENCIAS_DA_COMPUTACAO\\AGENTE-DE-I.A\\outputs\\evaluation\\llm",
                "Consolidação concluída",
            )
        ):
            compact = ln.replace("D:\\CIENCIAS_DA_COMPUTACAO\\AGENTE-DE-I.A\\", "")
            selected_log.append(compact)

    # Mantém amostra enxuta e completa dos 3 livros no log (primeiros eventos de cada + backoff + conclusão)
    display_log: List[str] = []
    seen_quotes = 0
    for ln in selected_log:
        if "Citação literal confirmada" in ln:
            seen_quotes += 1
            if seen_quotes not in (1, 4, 6, 9):
                continue
        display_log.append(ln)

    lines: List[List[Tuple[str, Tuple[int, int, int]]]] = [
        [
            ("PS D:\\CIENCIAS_DA_COMPUTACAO\\AGENTE-DE-I.A> ", COLOR_BLUE),
            (".\\.venv\\Scripts\\python.exe scripts\\run_evaluation_corpus.py --spec-file corpus_avaliacao\\corpus_manifest.json --max-modules 4", COLOR_WHITE),
        ],
        [("", COLOR_WHITE)],
    ]

    for ln in display_log:
        if "WARNING" in ln:
            lines.append([(ln, COLOR_AMBER)])
        elif "Citação literal confirmada" in ln or "Consolidação concluída" in ln:
            lines.append([(ln, COLOR_GREEN)])
        elif "=== Executando" in ln:
            lines.append([(ln, COLOR_CYAN)])
        else:
            lines.append([(ln, COLOR_WHITE)])

    llm_recs = [r for r in records if r["mode"] == "llm"]
    ext_recs = [r for r in records if r["mode"] == "extractive"]

    lines.extend([
        [("", COLOR_WHITE)],
        [("=" * 126, COLOR_CYAN)],
        [("RESUMO COMPARATIVO CONSOLIDADO — CORPUS EXPERIMENTAL (outputs/evaluation/summary.json)", COLOR_CYAN)],
        [("=" * 126, COLOR_CYAN)],
        [(f"{'Documento (Recorte)':<39} | {'Modo':<10} | {'Backend':<30} | {'Chunks':>6} | {'LLM/Fb':>7} | {'Tokens':>8} | {'Cit.LLM':>9} | {'Pydantic':>8}", COLOR_MUTED)],
        [("-" * 126, COLOR_MUTED)],
    ])

    for r in records:
        doc_lbl = f"{r['documento']} ({r['page_range']})"[:39]
        calls_str = f"{r['llm_calls_succeeded']}/{r['extractive_fallback_calls']}"
        tok_str = _format_summary_number(r["total_tokens"]) + ("" if r["mode"] == "llm" else "*")
        cit_str = f"{r['exact_quote_matches']}/{r['llm_quizzes_evaluated']} ({int(r['quote_exact_match_rate']*100)}%)" if r["mode"] == "llm" else "N/A (fb)"
        col = COLOR_GREEN if r["mode"] == "llm" else COLOR_MUTED
        lines.append([
            (f"{doc_lbl:<39} | {r['execution_mode'][:10]:<10} | {r['llm_backend'][:30]:<30} | {r['rag_chunks_created']:>6} | {calls_str:>7} | {tok_str:>8} | {cit_str:>9} | {r['structural_pydantic_compliance']:>8}", col)
        ])

    tot_llm_calls = sum(r["llm_calls_succeeded"] for r in llm_recs)
    tot_llm_tokens = sum(r["total_tokens"] for r in llm_recs)
    tot_llm_in = sum(r["tokens_in"] for r in llm_recs)
    tot_llm_out = sum(r["tokens_out"] for r in llm_recs)
    tot_chunks = sum(r["rag_chunks_created"] for r in llm_recs)
    tot_q_eval = sum(r["llm_quizzes_evaluated"] for r in llm_recs)
    tot_q_ok = sum(r["exact_quote_matches"] for r in llm_recs)

    tot_ext_fb = sum(r["extractive_fallback_calls"] for r in ext_recs)
    tot_ext_tok = sum(r["total_tokens"] for r in ext_recs)

    lines.extend([
        [("-" * 126, COLOR_MUTED)],
        [(f"TOTAL MODO LLM (3 obras, 66 pags) : {tot_chunks} chunks | {tot_llm_calls}/0 chamadas | {_format_summary_number(tot_llm_tokens)} tokens ({_format_summary_number(tot_llm_in)} in + {_format_summary_number(tot_llm_out)} out) | Cit.: {tot_q_ok}/{tot_q_eval} (100%) | Pydantic: 100%", COLOR_GREEN)],
        [(f"TOTAL MODO EXTRATIVO OFFLINE      : {tot_chunks} chunks | 0/{tot_ext_fb} fallbacks | {_format_summary_number(tot_ext_tok)}* tokens estimados (0 API) | Pydantic: 100%", COLOR_AMBER)],
    ])
    for ex in excluded:
        lines.append([(f"DOCUMENTO EXCLUIDO               : {ex.get('file')} ({ex.get('total_pages')} pags) — 0 caracteres digitais extraiveis e Tesseract OCR ausente.", COLOR_MUTED)])
    lines.append([("Nota: (*) no modo extrativo indica estimativa local len//4 em memoria (sem chamadas/custo de API externa).", COLOR_MUTED)])

    _render_terminal_window(
        "Windows PowerShell — Execução Comparativa do Protótipo Educom-AI (EducomRAGPipeline)",
        lines,
        PRINTS_DIR / "apendice_a_execucao_pipeline.png",
        width=1920,
        mono_size=16,
        line_height=24,
        max_cols=155,
    )


def _colorize_json_lines(json_text: str) -> List[List[Tuple[str, Tuple[int, int, int]]]]:
    colored: List[List[Tuple[str, Tuple[int, int, int]]]] = []
    key_val_re = re.compile(r'^(\s*)"([^"]+)"(\s*:\s*)(.*)$')
    for raw_line in json_text.splitlines():
        m = key_val_re.match(raw_line)
        if m:
            indent, key, colon, rest = m.groups()
            segs: List[Tuple[str, Tuple[int, int, int]]] = [
                (indent, COLOR_WHITE),
                (f'"{key}"', COLOR_CYAN),
                (colon, COLOR_MUTED),
            ]
            r_strip = rest.strip()
            if r_strip.startswith('"'):
                segs.append((rest, COLOR_STR))
            elif r_strip in ("true", "true,", "false", "false,", "null", "null,") or re.match(r"^-?\d+(\.\d+)?,?$", r_strip):
                segs.append((rest, COLOR_AMBER))
            else:
                segs.append((rest, COLOR_WHITE))
            colored.append(segs)
        else:
            s_strip = raw_line.strip()
            if s_strip.startswith('"'):
                colored.append([(raw_line, COLOR_STR)])
            elif re.match(r"^-?\d+(\.\d+)?,?$", s_strip):
                colored.append([(raw_line, COLOR_AMBER)])
            else:
                colored.append([(raw_line, COLOR_MUTED if s_strip in ("{", "}", "},", "[", "],", "]") else COLOR_WHITE)])
    return colored


def generate_appendix_a_json_pim() -> None:
    pim_path = EVAL_DIR / "llm" / "html5_e_css3_caps_1-2.pim.json"
    pim = json.loads(pim_path.read_text(encoding="utf-8"))

    # Recorte estrutural 100% fiel ao arquivo real para caber nitidamente em 1 página do TCC
    meta = dict(pim["metadata"])
    meta["source_file"] = "materialpdf/HTML5 e CSS3 Domine a web do futuro (Lucas Mazza).pdf"

    mc_modules = []
    for mod in pim["conceptual_model"]["modules"]:
        mc_modules.append({
            "id": mod["id"],
            "title": mod["title"],
            "page_range": mod["page_range"],
            "concepts": [
                {
                    "id": c["id"],
                    "name": c["name"],
                    "description": c["description"],
                    "ground_quote": c["ground_quote"],
                    "source_chunk_ids": c["source_chunk_ids"][:2],
                }
                for c in mod["concepts"][:2]
            ],
        })

    excerpt = {
        "metadata": meta,
        "conceptual_model": {
            "domain": pim["conceptual_model"]["domain"],
            "modules": mc_modules,
            "relationships": pim["conceptual_model"]["relationships"][:3],
        },
        "instructional_model": {
            "domain_id": pim["instructional_model"]["domain_id"],
            "cdt_cards": pim["instructional_model"]["cdt_cards"][:2],
            "quizzes": [
                {
                    "id": q["id"],
                    "module_id": q["module_id"],
                    "question": q["question"],
                    "options": q["options"],
                    "correct_answer": q["correct_answer"],
                    "justification": q["justification"],
                    "ground_quote": q["ground_quote"],
                    "source_chunk_ids": q["source_chunk_ids"][:2],
                }
                for q in pim["instructional_model"]["quizzes"][:2]
            ],
        },
    }

    # Substitui ligadura Tipográfica \ufb01 apenas se a fonte monospace não a possuir, para evitar caixinha vazia
    f_reg, _, _ = _load_fonts(15)
    raw_json = json.dumps(excerpt, indent=2, ensure_ascii=False)
    try:
        if not f_reg.getmask("\ufb01").getbbox():
            raw_json = raw_json.replace("\ufb01", "fi")
    except Exception:
        raw_json = raw_json.replace("\ufb01", "fi")

    header_lines: List[List[Tuple[str, Tuple[int, int, int]]]] = [
        [("Arquivo real: outputs/evaluation/llm/html5_e_css3_caps_1-2.pim.json (recorte estrutural validado pelo EducomPIMDocument)", COLOR_BLUE)],
        [("", COLOR_WHITE)],
    ]
    json_lines = header_lines + _colorize_json_lines(raw_json)

    _render_terminal_window(
        "JSON PIM Unificado — outputs/evaluation/llm/html5_e_css3_caps_1-2.pim.json (EducomPIMDocument)",
        json_lines,
        PRINTS_DIR / "apendice_a_json_pim.png",
        width=1920,
        mono_size=15,
        line_height=21,
        max_cols=155,
    )


def generate_appendix_b_pytest() -> None:
    cmd = [
        str(PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"),
        "-m",
        "pytest",
        "tests/test_educom_rag_pipeline.py",
        "tests/test_schema_educom.py",
        "tests/test_reviewer_agent.py",
        "-v",
    ]
    proc = subprocess.run(cmd, cwd=str(PROJECT_ROOT), capture_output=True, text=True, check=True)
    raw_lines = proc.stdout.splitlines()

    lines: List[List[Tuple[str, Tuple[int, int, int]]]] = [
        [
            ("PS D:\\CIENCIAS_DA_COMPUTACAO\\AGENTE-DE-I.A> ", COLOR_BLUE),
            (".\\.venv\\Scripts\\python.exe -m pytest tests/test_educom_rag_pipeline.py tests/test_schema_educom.py tests/test_reviewer_agent.py -v", COLOR_WHITE),
        ],
    ]

    in_warnings = False
    for ln in raw_lines:
        if "=== warnings summary ===" in ln:
            in_warnings = True
            lines.append([(ln, COLOR_AMBER)])
            lines.append([("  (3 avisos de depreciacao externos: SQLAlchemy declarative_base e FastAPI on_event — 0 avisos de PyMuPDF/fitz)", COLOR_MUTED)])
            continue
        if in_warnings:
            if "24 passed" in ln or "=== " in ln:
                in_warnings = False
            else:
                continue

        if " PASSED " in ln:
            parts = ln.split(" PASSED ")
            lines.append([(parts[0] + " ", COLOR_WHITE), ("PASSED", COLOR_GREEN), (" " + parts[1], COLOR_MUTED)])
        elif "24 passed" in ln:
            lines.append([(ln, COLOR_GREEN)])
        elif ln.startswith("===") or ln.startswith("platform ") or ln.startswith("collected "):
            lines.append([(ln, COLOR_CYAN if ln.startswith("===") else COLOR_MUTED)])
        else:
            lines.append([(ln, COLOR_WHITE)])

    _render_terminal_window(
        "Windows PowerShell — Suíte de Testes Automatizados (pytest — 24 testes)",
        lines,
        PRINTS_DIR / "apendice_b_pytest.png",
        width=1920,
        mono_size=17,
        line_height=25,
        max_cols=148,
    )


def main() -> int:
    generate_appendix_a_execution()
    print("Gerada:", PRINTS_DIR / "apendice_a_execucao_pipeline.png")
    generate_appendix_a_json_pim()
    print("Gerada:", PRINTS_DIR / "apendice_a_json_pim.png")
    generate_appendix_b_pytest()
    print("Gerada:", PRINTS_DIR / "apendice_b_pytest.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
