#!/usr/bin/env python3
"""Simple DLP/PII scanner for CI: extracts text and searches for patterns.

Usage: python scripts/scan_for_pii.py --paths "path1 path2" --fail-on-detection
"""
import re
import sys
from pathlib import Path
import argparse

try:
    import pdfplumber
except Exception:
    pdfplumber = None

PATTERNS = {
    "cpf": re.compile(r"(?:\b\d{3}\.\d{3}\.\d{3}-\d{2}\b|\b\d{11}\b)", re.IGNORECASE),
    "email": re.compile(r"\b[\w\.-]+@[\w\.-]+\.\w{2,}\b", re.IGNORECASE),
    "phone": re.compile(r"(\+?55)?\s?\(?\d{2,3}\)?\s?\d{4,5}-?\d{4}", re.IGNORECASE),
}


def extract_text(path: Path) -> str:
    try:
        if path.suffix.lower() == ".pdf" and pdfplumber:
            with pdfplumber.open(path) as pdf:
                pages = [p.extract_text() or "" for p in pdf.pages]
            return "\n".join(pages)
        else:
            return path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""


def scan_path(path: Path):
    findings = []
    for f in path.rglob("*"):
        if not f.is_file():
            continue
        text = extract_text(f)
        if not text:
            continue
        for name, pattern in PATTERNS.items():
            m = pattern.search(text)
            if m:
                findings.append({"file": str(f), "type": name, "match": m.group(0)})
    return findings


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--paths", nargs="*", default=["."], help="Paths to scan")
    parser.add_argument("--exclude", nargs="*", default=[".git", ".venv", "venv", "outputs", "models", "app/models", ".gguf"], help="Paths or names to exclude from scanning")
    parser.add_argument("--fail-on-detection", action="store_true", help="Exit with code 1 if any PII is detected")
    args = parser.parse_args()

    all_findings = []
    excludes = [e.strip() for e in args.exclude]
    for p in args.paths:
        path = Path(p)
        if not path.exists():
            print(f"Warning: path {p} does not exist", file=sys.stderr)
            continue
        # skip scanning .git and other excluded directories
        def _is_excluded(fpath: Path) -> bool:
            for ex in excludes:
                # match by path segment or name
                try:
                    if ex in str(fpath):
                        return True
                    if fpath.match(ex):
                        return True
                except Exception:
                    continue
            return False

        # scan but ignore excluded paths
        for f in path.rglob("*"):
            if _is_excluded(f):
                continue
            if not f.is_file():
                continue
            text = extract_text(f)
            if not text:
                continue
            for name, pattern in PATTERNS.items():
                m = pattern.search(text)
                if m:
                    all_findings.append({"file": str(f), "type": name, "match": m.group(0)})

    if all_findings:
        print("PII/Pattern findings:")
        for f in all_findings:
            print(f"- {f['file']}: {f['type']} -> {f['match']}")
    else:
        print("No PII patterns detected.")

    if args.fail_on_detection and all_findings:
        sys.exit(1)


if __name__ == "__main__":
    main()
