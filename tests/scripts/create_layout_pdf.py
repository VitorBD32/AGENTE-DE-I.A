from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
import os
os.makedirs('tests/fixtures', exist_ok=True)

c = canvas.Canvas('tests/fixtures/layout_sample.pdf', pagesize=letter)
# header
c.setFont('Helvetica', 9)
c.drawString(72, 780, 'Universidade X - Curso Y')
# title
c.setFont('Helvetica-Bold', 16)
c.drawString(72, 740, 'TÍTULO DO DOCUMENTO')
# body
c.setFont('Helvetica', 11)
c.drawString(72, 700, 'Introdução: Este documento tem como objetivo testar a extração de layout')
# footer
c.setFont('Helvetica', 9)
c.drawString(72, 36, 'Page 1')

# second page with same header/footer
c.showPage()
c.setFont('Helvetica', 9)
c.drawString(72, 780, 'Universidade X - Curso Y')
c.setFont('Helvetica-Bold', 14)
c.drawString(72, 740, 'Segunda Seção')
c.setFont('Helvetica', 11)
c.drawString(72, 700, 'Conteúdo adicional sobre treinamento e avaliação.')
c.setFont('Helvetica', 9)
c.drawString(72, 36, 'Page 2')

c.save()
print('Layout PDF gerado: tests/fixtures/layout_sample.pdf')