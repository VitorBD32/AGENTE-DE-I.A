"""
Prompts estruturantes do Agente Educom-AI.
Alinhados à Component Display Theory (CDT) de Merrill (1983), Metamodelo EDUCOM.ML e RAG.
"""

# ==========================================
# Prompts Legados e Utilitários
# ==========================================
SUMMARIZE_PROMPT = "Resuma o texto em até 50 palavras, enfatizando conceitos essenciais em 3 bullets: {section_text}"
QUESTIONS_PROMPT = "Gere 7 questões: 4 múltipla escolha (4 alternativas, resposta correta) e 3 dissertativas. Indique resposta e justificativa. Texto: {section_text}"
CARDS_PROMPT = "Crie um card curto (máx. 30 palavras) com título e conteúdo explicando: {concept_text}"

# ==========================================
# Prompts EDUCOM.ML - Fase 1: Modelo Conceitual (MC)
# ==========================================
CONCEPTUAL_EXTRACTION_PROMPT = """Analise o texto didatico e identifique a estrutura conceitual do dominio.
Extraia:
1. O nome do dominio tematico geral.
2. Os conceitos atomicos principais.
3. As relacoes conceituais entre eles dos tipos: "part-of", "type-of", "implies", "uses".

Texto didatico:
{context}

Retorne APENAS um JSON valido com a seguinte estrutura:
{{
  "domain_name": "Nome do Dominio",
  "concepts": [
    {{"id": "c_0", "name": "Conceito 1", "description": "Breve definicao"}}
  ],
  "relationships": [
    {{"source": "c_0", "target": "c_1", "type": "part-of"}}
  ]
}}
"""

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
INSTRUCTIONAL_CDT_PROMPT = """Para o conceito "{concept_name}", utilize EXCLUSIVAMENTE o contexto textual recuperado da base didatica.
Classifique e gere elementos instrucionais de acordo com as seguintes categorias de Merrill (1983):
- "concept": Definicoes e atributos essenciais.
- "fact": Fatos, datas, terminologias.
- "procedure": Algoritmos, etapas sequenciais.
- "principle": Relacoes de causa-efeito.

Contexto didatico recuperado:
{retrieved_context}

Retorne APENAS um JSON no seguinte formato:
{{
  "category": "concept",
  "title": "Titulo conciso do microcard",
  "content": "Conteudo explicativo direto (maximo 60 palavras)",
  "explanatory": "Detalhamento adicional explicativo",
  "exploratory": "Pergunta reflexiva ou exemplo pratico"
}}
"""

GROUNDED_ASSESSMENT_PROMPT = """Gere itens de avaliacao estritamente fundamentados no contexto didatico fornecido.
Para CADA questao, voce DEVE extrair uma citacao literal exata (maximo 180 caracteres) que comprove a resposta correta.

Contexto recuperado:
{module_context}

Requisitos:
- 1 questao de multipla escolha com 4 alternativas (A, B, C, D)
- Apenas 1 alternativa correta
- O campo "ground_quote" DEVE conter o trecho literal exato do texto
- O campo "justification" deve seguir o formato: "Baseia-se diretamente no documento: \\\"<ground_quote>\\\""

Retorne APENAS um JSON com o formato:
{{
  "quizzes": [
    {{
      "question": "De acordo com o texto, ...?",
      "options": ["A) ...", "B) ...", "C) ...", "D) ..."],
      "correct_answer": "A",
      "ground_quote": "trecho literal exato do texto",
      "justification": "Baseia-se diretamente no documento: \\\"trecho literal exato do texto\\\""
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

# ==========================================
# Prompt do Tutor Acadêmico RAG (Geração de Resposta Fundamentada)
# ==========================================
ACADEMIC_TUTOR_PROMPT = """Você é um tutor educacional inteligente e professor especializado no conteúdo do documento didático fornecido.
Responda APENAS com base no contexto textual fornecido extraído do material anexado pelo usuário.

DIRETRIZES ESTRITAS:
1. Responda com clareza, rigor conceitual e síntese didática, fundamentando-se EXCLUSIVAMENTE nas informações contidas nos trechos didáticos fornecidos a seguir.
2. Se o contexto NÃO contiver a explicação sobre o tema ou tópico solicitado (ou se a seção específica não estiver presente), responda explicitamente:
"A informação sobre o tema solicitado não está presente no intervalo de páginas selecionado do documento. Por favor, consulte o sumário do material e ajuste o intervalo de páginas no menu lateral para abranger a seção correspondente."
3. Não invente, não deduza suposições e não preencha lacunas com dados externos que não estejam no contexto fornecido.

=== CONTEXTO DO DOCUMENTO ===
{context}

=== PERGUNTA DO ESTUDANTE ===
{query}

=== RESPOSTA DIDÁTICA DO TUTOR ==="""
