"""Benchmark ingestion on a large PDF with various modes.
Generates the PDF if missing (requires reportlab).
Run: python scripts/benchmark_large_pdf.py
"""
import subprocess
import time
import os

import sys
PY = sys.executable  # ensure we use the same python interpreter running this script
PDF = 'tests/fixtures/large_sample.pdf'
NUM_PAGES = 200

if not os.path.exists(PDF):
    print('Large PDF not found; attempting to generate...')
    try:
        subprocess.check_call([PY, 'scripts/create_large_pdf.py', PDF, str(NUM_PAGES)])
    except Exception as e:
        print('Could not generate large PDF (reportlab may be missing):', e)
        raise SystemExit(1)

cases = [
    {'label': 'extract_only_structured_false', 'cmd': [PY, '-m', 'app.main', 'ingest', PDF, '--no-llm']},
    {'label': 'extract_only_structured_true', 'cmd': [PY, '-m', 'app.main', 'ingest', PDF, '--no-llm', '--structured']},
    {'label': 'fast_structured_false', 'cmd': [PY, '-m', 'app.main', 'ingest', PDF, '--fast']},
    {'label': 'fast_structured_true', 'cmd': [PY, '-m', 'app.main', 'ingest', PDF, '--fast', '--structured']},
    {'label': 'grouped_structured_false', 'cmd': [PY, '-m', 'app.main', 'ingest', PDF, '--grouped']},
    {'label': 'grouped_structured_true', 'cmd': [PY, '-m', 'app.main', 'ingest', PDF, '--grouped', '--structured']},
    {'label': 'fast_grouped_structured_false', 'cmd': [PY, '-m', 'app.main', 'ingest', PDF, '--fast', '--grouped']},
    {'label': 'fast_grouped_structured_true', 'cmd': [PY, '-m', 'app.main', 'ingest', PDF, '--fast', '--grouped', '--structured']},
]

results = []

for case in cases:
    print('\nRunning:', case['label'])
    start = time.time()
    try:
        subprocess.check_call(case['cmd'])
        ok = True
    except subprocess.CalledProcessError as e:
        print('Command failed with exit', e.returncode)
        ok = False
    except Exception as e:
        print('Command error:', e)
        ok = False
    elapsed = time.time() - start
    print(f"{case['label']}: {'OK' if ok else 'FAILED'}, time={elapsed:.2f}s")
    results.append((case['label'], ok, elapsed))

print('\nSummary:')
for r in results:
    print(r)
