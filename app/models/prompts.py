"""
Prompts estruturantes do Agente Educom-AI.
Alinhados à Component Display Theory (CDT) de Merrill (1983) e RAG.
Ref: TCC Capítulo 3 (Código 3.2 e Código 3.3).
"""

# Prompt formal de categorização instrucional baseado na CDT (Código 3.2 do TCC)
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

# Prompt estruturado para extração taxonômica e relações do Modelo Conceitual (Fase 1)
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

# Prompt de geração avaliativa ancorada com ground_quote (Código 3.3 do TCC)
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

# Prompts legados para compatibilidade
SUMMARIZE_PROMPT = "Resuma o texto em até 50 palavras, enfatizando conceitos essenciais em 3 bullets: {section_text}"
QUESTIONS_PROMPT = "Gere 7 questões: 4 múltipla escolha (4 alternativas, resposta correta) e 3 dissertativas. Indique resposta e justificativa. Texto: {section_text}"
CARDS_PROMPT = "Crie um card curto (máx. 30 palavras) com título e conteúdo explicando: {concept_text}"

# Prompt do Tutor Acadêmico com persona e restrições anti-alucinação estritas para qualquer documento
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
