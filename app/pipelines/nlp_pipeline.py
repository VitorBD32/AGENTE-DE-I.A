from sentence_transformers import SentenceTransformer

model = SentenceTransformer('all-MiniLM-L6-v2')

def segment_text(text):
    # Heurística simples: dividir por linhas em branco ou títulos
    sections = text.split('\n\n')
    return [{"id": f"sec_{i}", "content": sec} for i, sec in enumerate(sections)]

def extract_concepts(section_text):
    # Placeholder: use embeddings para conceitos-chave
    embeddings = model.encode([section_text])
    # Lógica simplificada: retorne top palavras (implemente melhor)
    return ["conceito1", "conceito2"]

# Exemplo
sections = segment_text("Texto do PDF...")
print(sections)