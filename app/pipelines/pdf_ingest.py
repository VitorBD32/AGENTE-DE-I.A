import pdfplumber
import pytesseract
from PIL import Image

def extract_text_from_pdf(pdf_path):
    text = ""
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if not page_text:  # Se for imagem, use OCR
                image = page.to_image(resolution=300).original
                page_text = pytesseract.image_to_string(image)
            text += page_text + "\n"
    return text

# Exemplo de uso
if __name__ == "__main__":
    text = extract_text_from_pdf("path/to/sample.pdf")
    print(text[:500])  # Preview