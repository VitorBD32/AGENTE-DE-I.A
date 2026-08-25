# ==========================================
# Prompts Legados (Compatibilidade)
# ==========================================
SUMMARIZE_PROMPT = "Resuma o texto em até 50 palavras, enfatizando conceitos essenciais em 3 bullets: {section_text}"
QUESTIONS_PROMPT = "Gere 7 questões: 4 múltipla escolha (4 alternativas, resposta correta) e 3 dissertativas. Indique resposta e justificativa. Texto: {section_text}"
CARDS_PROMPT = "Crie um card curto (máx. 30 palavras) com título e conteúdo explicando: {concept_text}"

# ==========================================
# Prompts EDUCOM.ML - Fase 1: Modelo Conceitual (MC - IKNOWLEDGEDOMAIN)
# ==========================================
CONCEPTUAL_MODEL_PROMPT = """Você é um especialista em Modelagem Conceitual Educacional e no Metamodelo EDUCOM.ML.
Analise o texto didático fornecido e extraia a taxonomia do domínio em alto nível, instanciando a raiz IKNOWLEDGEDOMAIN e seus módulos/conceitos.

Tarefas obrigatórias:
1. Extrair os metadados do domínio (nameDomain, autor se citado, descrição geral).
2. Segmentar o conteúdo em módulos de ensino concisos (MODULE).
3. Para cada módulo, extrair os conceitos atômicos mais relevantes (ICONCEPT).
4. Mapear os relacionamentos semânticos e hierárquicos entre conceitos (IREFERENCE):
   - "part_of": Composição (é parte de)
   - "type_of": Classificação/Taxonomia (é um tipo de)
   - Semântica de domínio: "implies" (implica em) ou "uses" (utiliza)

Texto do documento:
{context_text}

Responda EXCLUSIVAMENTE em formato JSON estrito:
{{
  "domain": {{
    "domain_id": "d_01",
    "name_domain": "Título do Domínio do Conhecimento",
    "author": "Autor ou Instituição",
    "description": "Objetivo geral do curso ou disciplina"
  }},
  "modules": [
    {{
      "id": "mod_1",
      "title": "Nome do Módulo de Ensino",
      "summary": "Resumo do módulo",
      "concepts": [
        {{
          "id": "c_1",
          "name": "Nome do Conceito",
          "description": "Breve definição do conceito",
          "relationships": [
            {{
              "source_concept_id": "c_1",
              "target_concept_id": "c_2",
              "relation_type": "part_of",
              "description": "Explicação da relação hierárquica"
            }}
          ]
        }}
      ]
    }}
  ],
  "relationships": []
}}
"""

# ==========================================
# Prompts EDUCOM.ML - Fase 2: Modelo Instrucional (MI - CDT & Avaliação)
# ==========================================
INSTRUCTIONAL_CDT_PROMPT = """Você é um especialista em Design Instrucional baseado na Component Display Theory (CDT) e EDUCOM.ML.
Para o conceito "{concept_name}", utilize EXCLUSIVAMENTE o contexto textual recuperado da base didática para refinar o conteúdo.

Tarefas obrigatórias:
1. Extrair e gerar Itens de Informação classificados estritamente em uma das 4 categorias da CDT:
   - "concept": Definição e atributos essenciais.
   - "fact": Fatos, datas, terminologias concretas ou dados literais do material.
   - "procedure": Algoritmos, etapas sequenciais ou passo a passo prático.
   - "principle": Relações de causa-efeito, regras fundamentais ou leis.
2. Gerar Elementos Instrucionais Complementares:
   - "explanatory": Exemplos didáticos, analogias ou dicas de estudo.
   - "exploratory": Sugestões de simulação, problemas abertos ou cenários práticos.

Contexto didático recuperado:
{retrieved_context}

Responda EXCLUSIVAMENTE em formato JSON estrito:
{{
  "information_items": [
    {{
      "category": "concept",
      "title": "Título do Item",
      "content": "Conteúdo explicativo enxuto e direto ao ponto.",
      "order": 1
    }}
  ],
  "instructional_elements": [
    {{
      "category": "explanatory",
      "title": "Exemplo Prático",
      "content": "Descrição do exemplo ou analogia didática."
    }},
    {{
      "category": "exploratory",
      "title": "Cenário de Aplicação",
      "content": "Proposta de atividade ou exploração pelo aprendiz."
    }}
  ]
}}
"""

ASSESSMENT_GENERATOR_PROMPT = """Você é um gerador de testes educacionais para a camada de Avaliação do Metamodelo EDUCOM.ML.
Com base EXCLUSIVAMENTE no contexto fornecido sobre "{concept_or_module}", gere entre 5 e 10 questões de avaliação (múltipla escolha e/ou discursivas).

Requisitos obrigatórios:
- Total de questões: entre 5 e 10 questões de alta qualidade didática.
- Para questões de múltipla escolha: 4 alternativas claras (A, B, C, D), indicação da correta e justificativa fundamentada no texto.
- VARIE a posição do gabarito: a alternativa correta NÃO deve ser sempre a letra A; distribua entre A, B, C e D.
- Para questões dissertativas: pergunta clara, resposta esperada e justificativa fundamentada.

Contexto recuperado:
{retrieved_context}

Responda EXCLUSIVAMENTE em formato JSON estrito:
{{
  "quizzes": [
    {{
      "question": "Texto claro da pergunta?",
      "type": "multiple_choice",
      "options": ["A) Opção 1", "B) Opção 2", "C) Opção 3", "D) Opção 4"],
      "correct_answer": "A) Opção 1",
      "justification": "Trecho ou explicação baseada no material didático que valida a resposta."
    }}
  ]
}}
"""