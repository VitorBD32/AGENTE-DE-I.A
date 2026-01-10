from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
c = canvas.Canvas('tests/fixtures/sample.pdf', pagesize=letter)
c.drawString(72, 720, 'Introdução')
c.drawString(72, 700, 'Este é um PDF de teste. Contém conceitos importantes: aprendizado de máquina, redes neurais, classificação.')
c.drawString(72, 660, 'Segunda seção')
c.drawString(72, 640, 'Mais texto com detalhes sobre treinamento e avaliação.')
c.save()
print('PDF gerado: tests/fixtures/sample.pdf')