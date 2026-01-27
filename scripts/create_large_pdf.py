"""Generate a large PDF for benchmarks (default 200 pages).
Usage: python scripts/create_large_pdf.py [output_path] [num_pages]
"""
import sys
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

out = sys.argv[1] if len(sys.argv) > 1 else 'tests/fixtures/large_sample.pdf'
num = int(sys.argv[2]) if len(sys.argv) > 2 else 200

c = canvas.Canvas(out, pagesize=letter)
width, height = letter
for p in range(1, num+1):
    c.setFont('Helvetica-Bold', 14)
    c.drawString(72, height - 72, f'Page {p} - Large Sample PDF')
    c.setFont('Helvetica', 10)
    text = ("Este é um parágrafo de teste que replica conteúdo típico de um documento técnico. "
            "Ele é repetido para encher a página e medir performance de ingestão e processamento.\n\n")
    y = height - 100
    for i in range(30):
        c.drawString(72, y, text[:150])
        y -= 18
        if y < 72:
            break
    c.showPage()

c.save()
print(f'Generated {out} with {num} pages')