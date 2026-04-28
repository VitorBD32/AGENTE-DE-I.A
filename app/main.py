import sys, os, json
from app.core.processor import process_pdf_to_document

def main():
    if len(sys.argv) < 3 or sys.argv[1] != "ingest":
        print("Uso: python -m app.main ingest <pdf_path> [--structured] [--no-llm] [--fast] [--grouped]")
        return
    doc = process_pdf_to_document(
        pdf_path=sys.argv[2],
        structured="--structured" in sys.argv,
        fast="--fast" in sys.argv,
        grouped="--grouped" in sys.argv,
        no_llm="--no-llm" in sys.argv
    )
    os.makedirs("outputs", exist_ok=True)
    out_path = f"outputs/{os.path.basename(sys.argv[2])}.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc.model_dump(mode="json"), f, ensure_ascii=False, indent=2)
    print(f"Salvo em: {out_path}")

if __name__ == "__main__":
    main()