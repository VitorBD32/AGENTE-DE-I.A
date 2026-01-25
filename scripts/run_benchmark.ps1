Param(
    [Parameter(Mandatory=$true)][string]$PdfPath,
    [int]$PdfWorkers = 6,
    [int]$LLMWorkers = 2,
    [string]$OutDir = "outputs/benchmarks"
)

# Activate project venv
. .venv\Scripts\Activate.ps1

$env:PDF_WORKERS = "$PdfWorkers"
$env:LLM_WORKERS = "$LLMWorkers"
# ensure Python can import the local `app` package when running temp scripts
$env:PYTHONPATH = (Get-Location).Path

# quick dependency alignment: transformers expects a huggingface-hub <1.0; pin compatible range
Write-Host "Ensuring compatible huggingface-hub/transformers versions (may take a moment)..."
python -m pip install "huggingface-hub>=0.34.0,<1.0" -q
python -m pip install -U transformers -q

# note: warm-up step is executed after creating the run directory to ensure logs are written there

# prepare output folder
$ts = Get-Date -Format "yyyyMMdd-HHmmss"
$runDir = Join-Path $OutDir $ts
New-Item -ItemType Directory -Path $runDir -Force | Out-Null

# temporary python script: extraction timing
$extractPy = Join-Path $runDir "tmp_extract.py"
@"
import time
from app.pipelines.pdf_ingest import extract_text_from_pdf
p = r'''$PdfPath'''

t0 = time.time()
_ = extract_text_from_pdf(p)
t1 = time.time()
print('EXTRACTION_SECONDS={:.3f}'.format(t1-t0))
"@ | Set-Content -Path $extractPy -Encoding UTF8

Write-Host "Running text extraction benchmark..."
$extractTime = Measure-Command { python $extractPy }
$extractSecs = $extractTime.TotalSeconds

# python script: OCR candidate count
$countPy = Join-Path $runDir "tmp_count_ocr.py"
@"
import fitz
p = r'''$PdfPath'''
doc = fitz.open(p)
count=0
for i in range(doc.page_count):
    txt = doc.load_page(i).get_text().strip()
    if not txt or len(txt) < 10:
        count += 1
print('TOTAL_PAGES={}'.format(doc.page_count))
print('LIKELY_OCR_PAGES={}'.format(count))
doc.close()
"@ | Set-Content -Path $countPy -Encoding UTF8

Write-Host "Checking pages that likely need OCR..."
$ocrOutput = & python $countPy 2>&1

# Warm-up models: small embedding encode + a short LLM generate to avoid cold-start overhead
Write-Host "Warming up models (embeddings + LLM)..."
$warmPy = Join-Path $runDir "tmp_warmup.py"
@"
try:
    from sentence_transformers import SentenceTransformer
    _ = SentenceTransformer('all-MiniLM-L6-v2').encode(['warmup'], convert_to_numpy=True)
except Exception as e:
    print('EMBED_WARMUP_FAILED', e)
try:
    from app.models.model_manager import ModelManager
    mm = ModelManager()
    # short generation to load model weights
    _ = mm.generate('Aquecimento rápido para pré-carregar modelos.', max_tokens=8)
    print('LLM_WARMUP_DONE')
except Exception as e:
    print('LLM_WARMUP_FAILED', e)
"@ | Set-Content -Path $warmPy -Encoding UTF8

& python $warmPy 2>&1 | Tee-Object -FilePath (Join-Path $runDir 'warmup.log')

# Full ingest benchmark (uses app.main)
Write-Host "Running full ingest benchmark (this runs the whole pipeline)..."
$ingestTime = Measure-Command { python -m app.main ingest $PdfPath }
$ingestSecs = $ingestTime.TotalSeconds

# write consolidated log
$log = Join-Path $runDir "benchmark.log"
@"
timestamp=$ts
pdf=$PdfPath
pdf_workers=$PdfWorkers
llm_workers=$LLMWorkers

extraction_seconds=$extractSecs
ingest_seconds=$ingestSecs

ocr_check_output:
$ocrOutput
"@ | Set-Content -Path $log -Encoding UTF8

Write-Host "Benchmark completed. Logs in $runDir"
Write-Host "Extraction seconds: $extractSecs"
Write-Host "Ingest seconds: $ingestSecs"
Write-Host "Log file: $log"
