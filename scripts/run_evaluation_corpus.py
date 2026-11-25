"""
Execução comparativa e reproduzível do EducomRAGPipeline sobre o corpus experimental.
Compara explicitamente o Modo LLM (strict_llm=True) e o Modo Extrativo Offline (force_extractive=True),
gerando métricas consolidadas e uma amostra estratificada de até 30 itens para auditoria manual.
"""

import argparse
import csv
import json
import logging
import os
import re
import shutil
import sys
import time
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.pipelines.educom_rag_pipeline import EducomRAGPipeline  # noqa: E402


def _get_pdf_page_count(pdf_path: Path) -> int:
    try:
        import pymupdf as fitz
        with fitz.open(str(pdf_path)) as doc:
            return len(doc)
    except Exception:
        try:
            import pdfplumber
            with pdfplumber.open(str(pdf_path)) as pdf:
                return len(pdf.pages)
        except Exception:
            return 0


def _count_digital_chars(pdf_path: Path) -> int:
    try:
        import pymupdf as fitz
        with fitz.open(str(pdf_path)) as doc:
            return sum(len(pg.get_text().strip()) for pg in doc)
    except Exception:
        return 0


def _collect_items_for_audit(pdf_name: str, pim_dict: dict) -> list[dict]:
    items: list[dict] = []
    mc = pim_dict.get("conceptual_model", {})
    mi = pim_dict.get("instructional_model", {})

    for mod in mc.get("modules", []):
        for conc in mod.get("concepts", []):
            items.append({
                "documento": pdf_name,
                "tipo_item": "conceito",
                "id_item": conc.get("id", ""),
                "titulo_ou_pergunta": conc.get("name", ""),
                "conteudo_ou_resposta": conc.get("description", ""),
                "ground_quote": conc.get("ground_quote") or "",
                "chunk_ids": ", ".join(conc.get("source_chunk_ids") or []),
            })

    for card in mi.get("cdt_cards", []):
        items.append({
            "documento": pdf_name,
            "tipo_item": f"cdt_card ({card.get('category', 'concept')})",
            "id_item": card.get("id", ""),
            "titulo_ou_pergunta": card.get("title", ""),
            "conteudo_ou_resposta": card.get("content", ""),
            "ground_quote": card.get("ground_quote") or "",
            "chunk_ids": ", ".join(card.get("source_chunk_ids") or []),
        })

    for quiz in mi.get("quizzes", []):
        items.append({
            "documento": pdf_name,
            "tipo_item": "quiz",
            "id_item": quiz.get("id", ""),
            "titulo_ou_pergunta": quiz.get("question", ""),
            "conteudo_ou_resposta": f"Gabarito {quiz.get('correct_answer', '')} | {quiz.get('justification', '')}",
            "ground_quote": quiz.get("ground_quote") or "",
            "chunk_ids": ", ".join(quiz.get("source_chunk_ids") or []),
        })

    return items


def _stratified_sample(all_items: list[dict], sample_size: int) -> list[dict]:
    """Seleciona amostra estratificada equilibrada por documento e tipo de item."""
    if len(all_items) <= sample_size:
        selected = list(all_items)
    else:
        buckets: dict[tuple[str, str], list[dict]] = {}
        for item in all_items:
            base_type = "cdt_card" if item["tipo_item"].startswith("cdt_card") else item["tipo_item"]
            key = (item["documento"], base_type)
            buckets.setdefault(key, []).append(item)

        selected = []
        bucket_keys = sorted(buckets.keys())
        idx = 0
        while len(selected) < sample_size and any(buckets.values()):
            k = bucket_keys[idx % len(bucket_keys)]
            if buckets[k]:
                selected.append(buckets[k].pop(0))
            idx += 1

    for n, row in enumerate(selected, start=1):
        row["item_id"] = n
        row["crit1_fidelidade_factual_0a2"] = ""
        row["crit2_ancoragem_quote_0a2"] = ""
        row["crit3_adequacao_pedagogica_0a2"] = ""
        row["observacoes_revisor"] = ""
    return selected


def _write_markdown_report(
    records: list[dict],
    out_path: Path,
    excluded_docs: list[dict] | None = None,
) -> None:
    lines = [
        "# Relatório Comparativo de Execução — Corpus Experimental Educom-AI",
        "",
        "| Documento | Modo | Backend | Págs Processadas (Recorte / Total) | Chunks | Chamadas LLM / Fallback | Tokens (In / Out / Total) | Módulos | Conceitos | Relações | CDT Cards | Quizzes | Citação Exata LLM | Rejeitados LLM | Fallback Extrativo Quiz | Pydantic | Tempo (s) |",
        "| :--- | :--- | :--- | :---: | ---: | :---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: |",
    ]
    for r in records:
        calls = f"{r['llm_calls_succeeded']} / {r['extractive_fallback_calls']}"
        toks = f"{r['tokens_in']} / {r['tokens_out']} / {r['total_tokens']}"
        rate_str = f"{r['exact_quote_matches']}/{r['llm_quizzes_evaluated']} ({int(r['quote_exact_match_rate'] * 100)}%)"
        pages_desc = f"{r['pages_processed']} (p. {r['page_range']} de {r['total_pages']})"
        lines.append(
            f"| {r['documento']} | {r['mode']} | `{r['llm_backend']}` | {pages_desc} | "
            f"{r['rag_chunks_created']} | {calls} | {toks} | {r['modules']} | "
            f"{r['concepts']} | {r['relationships']} | {r['cdt_cards']} | {r['quizzes']} | "
            f"{rate_str} | {r['rejected_ungrounded_quizzes']} | {r['extractive_fallback_quizzes']} | "
            f"{r['structural_pydantic_compliance']} | {r['elapsed_s']:.2f} |"
        )

    lines.extend(["", "## Distribuição de Categorias CDT por Execução", ""])
    lines.append("| Documento | Modo | concept | fact | procedure | principle |")
    lines.append("| :--- | :--- | ---: | ---: | ---: | ---: |")
    for r in records:
        d = r["cdt_distribution"]
        lines.append(
            f"| {r['documento']} | {r['mode']} | {d.get('concept', 0)} | "
            f"{d.get('fact', 0)} | {d.get('procedure', 0)} | {d.get('principle', 0)} |"
        )

    if excluded_docs:
        lines.extend(["", "## Documentos Excluídos por Ausência de Camada Textual Digital", ""])
        lines.append("| Arquivo | Páginas Totais | Caracteres Digitais Extraíveis | Motivo |")
        lines.append("| :--- | ---: | ---: | :--- |")
        for ex in excluded_docs:
            lines.append(
                f"| {ex.get('file', ex.get('path', ''))} | {ex.get('total_pages', 0)} | "
                f"{ex.get('extractable_chars', 0)} | {ex.get('reason', '')} |"
            )

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_audit_artifacts(sample: list[dict], out_dir: Path) -> None:
    csv_path = out_dir / "auditoria_manual_30_itens.csv"
    md_path = out_dir / "auditoria_manual_30_itens.md"

    fieldnames = [
        "item_id",
        "documento",
        "tipo_item",
        "id_item",
        "titulo_ou_pergunta",
        "conteudo_ou_resposta",
        "ground_quote",
        "chunk_ids",
        "crit1_fidelidade_factual_0a2",
        "crit2_ancoragem_quote_0a2",
        "crit3_adequacao_pedagogica_0a2",
        "observacoes_revisor",
    ]
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in sample:
            writer.writerow({k: row.get(k, "") for k in fieldnames})

    md_lines = [
        "# Rubrica de Auditoria Manual — Amostra Estratificada (até 30 Itens)",
        "",
        "Escala sugerida por critério: **0** = Inadequado/Falso | **1** = Parcialmente adequado | **2** = Plenamente adequado.",
        "- **Critério 1:** Fidelidade factual em relação ao texto-fonte.",
        "- **Critério 2:** Adequação da ancoragem textual (`ground_quote` realmente sustenta o item).",
        "- **Critério 3:** Adequação pedagógica / coerência com a categoria CDT ou questão.",
        "",
        "| # | Documento | Tipo | ID | Título / Pergunta | `ground_quote` | Crit. 1 (0–2) | Crit. 2 (0–2) | Crit. 3 (0–2) | Observações |",
        "| ---: | :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: | :--- |",
    ]
    for row in sample:
        tp = str(row["titulo_ou_pergunta"]).replace("|", "/").replace("\n", " ")[:90]
        gq = str(row["ground_quote"]).replace("|", "/").replace("\n", " ")[:120]
        md_lines.append(
            f"| {row['item_id']} | {row['documento']} | {row['tipo_item']} | `{row['id_item']}` | "
            f"{tp} | \"{gq}\" | | | | |"
        )
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")


def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Execução comparativa do EducomRAGPipeline em corpus de PDFs.")
    parser.add_argument("--corpus-dir", default="corpus_avaliacao", help="Pasta contendo os PDFs de entrada.")
    parser.add_argument("--spec-file", default=None, help="Arquivo JSON opcional com lista de documentos, page_range e domain_name.")
    parser.add_argument("--out-dir", default="outputs/evaluation", help="Diretório de saída para JSONs e relatórios.")
    parser.add_argument("--max-modules", type=int, default=5, help="Máximo de módulos por documento.")
    parser.add_argument("--modes", default="llm,extractive", help="Modos separados por vírgula: llm,extractive")
    parser.add_argument("--sample-size", type=int, default=30, help="Tamanho da amostra de auditoria manual.")
    args = parser.parse_args()

    corpus_dir = (PROJECT_ROOT / args.corpus_dir).resolve() if not os.path.isabs(args.corpus_dir) else Path(args.corpus_dir)
    out_dir = (PROJECT_ROOT / args.out_dir).resolve() if not os.path.isabs(args.out_dir) else Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    log_path = out_dir / "execution_log.txt"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-5s | %(message)s",
        datefmt="%H:%M:%S",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(log_path, mode="w", encoding="utf-8"),
        ],
    )
    logger = logging.getLogger("eval_corpus")

    doc_specs: list[dict] = []
    excluded_docs: list[dict] = []

    if args.spec_file:
        spec_path = (PROJECT_ROOT / args.spec_file).resolve() if not os.path.isabs(args.spec_file) else Path(args.spec_file)
        if not spec_path.exists():
            logger.error("Manifesto não encontrado: %s", spec_path)
            return 1
        spec_data = json.loads(spec_path.read_text(encoding="utf-8"))
        for entry in spec_data.get("documents", []):
            raw_p = entry["path"]
            pdf_p = (PROJECT_ROOT / raw_p).resolve() if not os.path.isabs(raw_p) else Path(raw_p)
            if not pdf_p.exists():
                logger.error("PDF do manifesto não encontrado: %s", pdf_p)
                return 1
            pr = entry.get("page_range")
            doc_specs.append({
                "pdf_path": pdf_p,
                "label": entry.get("label") or pdf_p.name,
                "domain_name": entry.get("domain_name"),
                "page_range": (int(pr[0]), int(pr[1])) if pr and len(pr) >= 2 else None,
                "max_modules": int(entry.get("max_modules") or args.max_modules),
            })
        excluded_docs = list(spec_data.get("excluded", []))
    else:
        pdfs = sorted(corpus_dir.glob("*.pdf"))
        if not pdfs:
            logger.warning("Nenhum PDF encontrado em: %s", corpus_dir)
            logger.info("Copie de 3 a 5 PDFs didáticos para a pasta e execute novamente.")
            return 1
        has_ocr = shutil.which("tesseract") is not None
        for pdf_p in pdfs:
            d_chars = _count_digital_chars(pdf_p)
            total_p = _get_pdf_page_count(pdf_p)
            if d_chars == 0 and not has_ocr:
                excluded_docs.append({
                    "file": pdf_p.name,
                    "total_pages": total_p,
                    "extractable_chars": 0,
                    "reason": "PDF composto apenas por imagens (0 caracteres digitais) e Tesseract OCR ausente no ambiente.",
                })
                logger.warning("Excluindo %s (0 caracteres digitais, sem OCR).", pdf_p.name)
                continue
            doc_specs.append({
                "pdf_path": pdf_p,
                "label": pdf_p.name,
                "domain_name": None,
                "page_range": None,
                "max_modules": args.max_modules,
            })

    if not doc_specs:
        logger.error("Nenhum documento processável com camada textual encontrado.")
        return 1

    modes = [m.strip().lower() for m in args.modes.split(",") if m.strip() in ("llm", "extractive")]
    if not modes:
        modes = ["llm", "extractive"]

    records: list[dict] = []
    audit_pool: list[dict] = []

    for spec in doc_specs:
        pdf_path = spec["pdf_path"]
        label = spec["label"]
        page_range = spec["page_range"]
        total_pages = _get_pdf_page_count(pdf_path)
        pages_processed = (page_range[1] - page_range[0] + 1) if page_range else total_pages
        page_range_str = f"{page_range[0]}–{page_range[1]}" if page_range else f"1–{total_pages}"
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", label.lower()).strip("_") or pdf_path.stem

        for mode in modes:
            mode_dir = out_dir / mode
            mode_dir.mkdir(parents=True, exist_ok=True)
            json_out = mode_dir / f"{slug}.pim.json"
            chroma_dir = out_dir / "chroma_db_eval" / f"{mode}_{slug}"

            logger.info(
                "=== Executando [%s] em %s (recorte %s | %d de %d págs) ===",
                mode.upper(),
                label,
                page_range_str,
                pages_processed,
                total_pages,
            )
            pipeline = EducomRAGPipeline(persist_dir=str(chroma_dir))
            t0 = time.perf_counter()
            pim_doc = pipeline.run(
                pdf_path=str(pdf_path),
                domain_name=spec["domain_name"],
                output_json_path=str(json_out),
                structured_layout=True,
                page_range=page_range,
                max_modules=spec["max_modules"],
                strict_llm=(mode == "llm"),
                force_extractive=(mode == "extractive"),
            )
            elapsed = time.perf_counter() - t0
            pim_dict = pim_doc.model_dump(mode="json")

            meta = pim_dict["metadata"]
            tok = meta["token_usage"]
            aud = meta["audit_stats"]
            mc = pim_dict["conceptual_model"]
            mi = pim_dict["instructional_model"]

            concepts_count = sum(len(m.get("concepts", [])) for m in mc.get("modules", []))
            cdt_dist = dict(Counter(c.get("category", "concept") for c in mi.get("cdt_cards", [])))

            rec = {
                "documento": label,
                "source_file": pdf_path.name,
                "mode": mode,
                "execution_mode": meta.get("execution_mode", mode),
                "llm_backend": meta.get("llm_backend", "unknown"),
                "pages": pages_processed,
                "pages_processed": pages_processed,
                "total_pages": total_pages,
                "page_range": page_range_str,
                "rag_chunks_created": meta.get("rag_chunks_created", 0),
                "tokens_in": tok.get("tokens_in", 0),
                "tokens_out": tok.get("tokens_out", 0),
                "total_tokens": tok.get("total_tokens", 0),
                "llm_calls": tok.get("llm_calls", 0),
                "llm_calls_succeeded": tok.get("llm_calls_succeeded", 0),
                "extractive_fallback_calls": tok.get("extractive_fallback_calls", 0),
                "modules": len(mc.get("modules", [])),
                "concepts": concepts_count,
                "relationships": len(mc.get("relationships", [])),
                "cdt_cards": len(mi.get("cdt_cards", [])),
                "cdt_distribution": cdt_dist,
                "quizzes": len(mi.get("quizzes", [])),
                "llm_quizzes_evaluated": aud.get("llm_quizzes_evaluated", 0),
                "exact_quote_matches": aud.get("exact_quote_matches", 0),
                "rejected_ungrounded_quizzes": aud.get("rejected_ungrounded_quizzes", 0),
                "extractive_fallback_quizzes": aud.get("extractive_fallback_quizzes", 0),
                "quote_exact_match_rate": aud.get("quote_exact_match_rate", 0.0),
                "structural_pydantic_valid": aud.get("structural_pydantic_valid", False),
                "structural_pydantic_compliance": aud.get("structural_pydantic_compliance", "0%"),
                "elapsed_s": round(elapsed, 2),
                "json_path": str(json_out.relative_to(PROJECT_ROOT)),
            }
            records.append(rec)
            if mode == "llm":
                audit_pool.extend(_collect_items_for_audit(label, pim_dict))
                time.sleep(2.0)

    summary_payload = {
        "records": records,
        "excluded_documents": excluded_docs,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    _write_markdown_report(records, out_dir / "relatorio_execucoes.md", excluded_docs=excluded_docs)
    sample = _stratified_sample(audit_pool, args.sample_size)
    _write_audit_artifacts(sample, out_dir)
    logger.info("Consolidação concluída: %d execuções registradas, %d itens na amostra de auditoria.", len(records), len(sample))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
