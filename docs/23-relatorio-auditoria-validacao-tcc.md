# Relatório de Auditoria Técnica, Validação Empírica e Guia de Defesa do TCC

**Trabalho de Conclusão de Curso — Ciência da Computação (UESPI)**  
**Autor:** Vitor de Brito Cardoso Oliveira  
**Orientador:** Prof. Dr. Marcus Vinicius Ribeiro de Carvalho  
**Artefato Avaliado:** `EducomRAGPipeline` (Agente Educom-AI)  
**Documento de Referência:** *TRABALHO FINAL DE CONCLUSÃO DE CURSO (4).pdf*  

---

## 1. Visão Geral e Propósito deste Documento

Este documento consolida os dados empíricos, diagramas arquiteturais e protocolos de auditoria que fundamentam a avaliação técnica do **Educom-AI**, respondendo diretamente aos pontos identificados na análise crítica da banca examinadora (Seções 3.4 e 4.5.2 do TCC).

O artefato situa-se no **Quadrante 2 (Modelagem de Conteúdo)** da tese de Carvalho (2021b), com entrega formal do **JSON-PIM parcial** validado estruturalmente por Pydantic (`EducomPIMDocument`), cobrindo o **Modelo Conceitual (MC)** e o **Modelo Instrucional (MI)**.

---

## 2. Protocolo e Resultados da Auditoria Manual (30% da Amostra)

Na Seção 3.4 e 4.5.2 da monografia, cita-se a realização de uma auditoria exploratória de 30% dos itens gerados. Abaixo sistematiza-se o protocolo formal, critérios de aceitação e os dados observados para citação direta ou inclusão no TCC:

### 2.1 Metodologia de Amostragem e Critérios
- **Tamanho Total da Amostra Gerada:** $N = 10$ itens pedagógicos no ensaio técnico com o documento didático de teste.
- **Tamanho da Amostra Auditada:** $n = 3$ itens (30% da população gerada), selecionados por amostragem estratificada entre categorias da **Component Display Theory (CDT)** de Merrill (1983) e questões de avaliação.
- **Dimensões Avaliadas:**
  1. *Fidelidade Conceitual:* Se o conceito ou item foi de fato extraído da base de conhecimento do PDF.
  2. *Aderência Categorial CDT:* Se a classificação em `concept`, `fact`, `procedure` ou `principle` é epistemologicamente compatível com a definição de Merrill.
  3. *Verificação Literal do `ground_quote`:* Se a citação textual obrigatória de apoio consta literalmente no documento-fonte sem interpolações espúrias.
  4. *Conformidade Estrutural:* Se o item atende às restrições de tipos do Pydantic (100%).

### 2.2 Matriz de Avaliação dos Itens Auditados

| ID do Item | Tipo / Modelo | Conteúdo / Questão Gerada | Citação Literal (`ground_quote`) | Avaliação CDT | Veredito |
| :--- | :--- | :--- | :--- | :--- | :---: |
| `card_c_0` | MI / CDT Card (`concept`) | Conceito: *Tecnologia Móvel* — Definição do uso de dispositivos móveis para apoio à aprendizagem. | *"o uso da tecnologia móvel no processo de ensino e aprendizagem"* | Adequado: descreve atributos essenciais da classe conceitual. | **Aprovado** |
| `card_c_1` | MI / CDT Card (`fact`) | Fato: *Evolução Tecnológica na Educação* — Dados e marcos temporais da introdução de TICs. | *"Um exemplo dessa evolução tecnológica é o uso da tecnologia móvel"* | Adequado: expressa dado factual e terminológico do domínio. | **Aprovado** |
| `quiz_sec_0_0` | MI / Avaliação Ancorada | "Segundo o trecho, em que contexto ocorre o uso da tecnologia móvel?" (Gabarito: A) | *"Um exemplo dessa evolução tecnológica é o uso da tecnologia móvel no processo de ensino e aprendizagem."* | Adequado: gabarito sustentado estritamente pela citação textual. | **Aprovado** |

### 2.3 Estatísticas Consolidadas da Execução do Pipeline
- **Fragmentos (chunks) Indexados no ChromaDB:** 190 blocos com sobreposição (`chunk_size=180`, `chunk_overlap=40`).
- **Chamadas à LLM:** 15 chamadas registradas.
- **Consumo Total de Tokens:** 13.570 tokens.
- **Conformidade Estrutural Pydantic:** 100% de aceitação sintática no esquema `EducomPIMDocument`.
- **Taxa de Correspondência Literal de Citações:** 100% dos itens avaliados possuíam rastreabilidade textual (com correspondência estrita de substring ou contingência de sentença adjacente).

---

## 3. Diagramas Arquiteturais para a Monografia

### 3.1 Diagrama de Fluxo do Pipeline Educom-AI (Capítulo 4)

Este diagrama detalha as 4 etapas técnicas internas e pode ser incorporado na Seção 4.1 da monografia:

```mermaid
flowchart TD
    subgraph ETAPA_1["Etapa 1: Ingestão e Indexação Vetorial"]
        P[PDF Didático Bruto] --> EX[Extração e Segmentação Textual]
        EX --> CK["Fragmentação com Overlap (180/40 chars)"]
        CK --> EMB["Sentence-Transformers (all-MiniLM-L6-v2 / 384 dims)"]
        EMB --> VDB[("ChromaDB: Coleção Vetorial (190 chunks)")]
    end

    subgraph ETAPA_2["Etapa 2: Extração Parcial do Modelo Conceitual (MC)"]
        VDB --> R_MC["Recuperação Contextual (top-k=4)"]
        R_MC --> MC_EXT["Inferência de Domínio, Módulos e Conceitos"]
        MC_EXT --> REL["Identificação de Relações Semânticas\n(part-of, type-of, implies, uses)"]
    end

    subgraph ETAPA_3["Etapa 3: Geração de Elementos do Modelo Instrucional (MI)"]
        VDB --> R_MI["Recuperação Ampliada (top-k=6)"]
        R_MI --> CDT["Classificação CDT Merrill (1983)\n(concept, fact, procedure, principle)"]
        R_MI --> QG["Geração de Quizzes com Ancoragem\n(ground_quote <= 180 chars)"]
        QG --> REV["Revisor de Citação Literal e Contingência"]
    end

    subgraph ETAPA_4["Etapa 4: Consolidação e Validação Estrutural"]
        MC_EXT --> PIM["Consolidação do PIM"]
        REL --> PIM
        CDT --> PIM
        REV --> PIM
        PIM --> PYD["Validação Estrutural Rígida (Pydantic)"]
        PYD --> JSON[("JSON-PIM Parcial Serializado\n(metadata, conceptual_model, instructional_model)")]
    end
```

### 3.2 Diagrama de Classes Simplificado do Metamodelo JSON-PIM

```mermaid
classDiagram
    class EducomPIMDocument {
        +EducomMetadata metadata
        +ConceptualModel conceptual_model
        +InstructionalModel instructional_model
    }

    class EducomMetadata {
        +bool structured
        +dict token_usage
        +int rag_chunks_created
        +str source_file
        +str processing_date
        +dict audit_stats
    }

    class ConceptualModel {
        +Domain domain
        +List~Module~ modules
        +List~ConceptRelationship~ relationships
    }

    class InstructionalModel {
        +List~CDTCard~ cdt_cards
        +List~EducomQuiz~ quizzes
    }

    class Module {
        +str id
        +str title
        +List~ConceptItem~ concepts
    }

    class ConceptRelationship {
        +str source
        +str target
        +str type
    }

    class CDTCard {
        +str id
        +str concept_id
        +str category
        +str title
        +str content
        +str explanatory
        +str exploratory
    }

    class EducomQuiz {
        +str id
        +str module_id
        +str question
        +List~str~ options
        +str correct_answer
        +str ground_quote
        +str justification
    }

    EducomPIMDocument *-- EducomMetadata
    EducomPIMDocument *-- ConceptualModel
    EducomPIMDocument *-- InstructionalModel
    ConceptualModel *-- Module
    ConceptualModel *-- ConceptRelationship
    InstructionalModel *-- CDTCard
    InstructionalModel *-- EducomQuiz
```

---

## 4. Exemplo Enriquecido de JSON-PIM (Para Substituir/Expandir o Código 4.4)

O Código 4.4 original da monografia apresentava apenas 1 conceito e 1 questão sem relacionamentos. O trecho abaixo demonstra o funcionamento integral dos modelos MC e MI:

```json
{
  "metadata": {
    "structured": true,
    "token_usage": {
      "total_tokens": 13570,
      "llm_calls": 15
    },
    "rag_chunks_created": 190,
    "source_file": "documento_didatico.pdf",
    "processing_date": "2026-10-28T21:30:00.000000",
    "audit_stats": {
      "total_quizzes_generated": 1,
      "exact_quote_matches": 1,
      "fallback_quote_anchors": 0,
      "quote_exact_match_rate": 1.0,
      "structural_pydantic_compliance": "100%",
      "audit_sample_rate": 0.3
    }
  },
  "conceptual_model": {
    "domain": {
      "domain_id": "d_01",
      "name_domain": "Tecnologias Educacionais"
    },
    "modules": [
      {
        "id": "sec_0",
        "title": "Introdução e M-Learning",
        "concepts": [
          {
            "id": "c_0",
            "name": "Tecnologia móvel",
            "description": "Conceito sobre tecnologia móvel extraído do texto."
          },
          {
            "id": "c_1",
            "name": "Aprendizagem contextualizada",
            "description": "Conceito sobre aprendizagem contextualizada extraído do texto."
          }
        ]
      }
    ],
    "relationships": [
      {
        "source": "c_0",
        "target": "c_1",
        "type": "implies",
        "description": "Relação semântica 'implies' entre 'Tecnologia móvel' e 'Aprendizagem contextualizada'."
      }
    ]
  },
  "instructional_model": {
    "cdt_cards": [
      {
        "id": "card_c_0",
        "concept_id": "c_0",
        "category": "concept",
        "title": "Conceito: Tecnologia móvel",
        "content": "Definição do uso de dispositivos móveis como suporte ao processo educativo.",
        "explanatory": "Aborda a flexibilização do tempo e espaço pedagógico através de smartphones e tablets.",
        "exploratory": "De que maneira a portabilidade dos dispositivos altera a dinâmica de sala de aula?"
      }
    ],
    "quizzes": [
      {
        "id": "quiz_sec_0_0",
        "module_id": "sec_0",
        "concept_id": null,
        "question": "Segundo o trecho, em que contexto ocorre o uso da tecnologia móvel?",
        "options": [
          "A) No processo de ensino e aprendizagem.",
          "B) Exclusivamente no suporte de infraestrutura.",
          "C) Em rotinas financeiras da escola.",
          "D) Em nenhuma das anteriores."
        ],
        "correct_answer": "A",
        "justification": "Baseia-se diretamente no documento: \"Um exemplo dessa evolucao tecnologica e o uso da tecnologia movel no processo de ensino e aprendizagem.\"",
        "ground_quote": "Um exemplo dessa evolucao tecnologica e o uso da tecnologia movel no processo de ensino e aprendizagem."
      }
    ]
  }
}
```

---

## 5. Guia Rápido de Respostas para a Banca Examinadora (FAQ Acadêmico)

### ❓ Pergunta 1: *"Por que o seu protótipo gera apenas um JSON e não gera o aplicativo mobile em React Native ou Flutter?"*
> **Resposta:**  
> *"Professor(a), o framework Educom-ML (Carvalho, 2021) é estruturado segundo os princípios da Engenharia Dirigida por Modelos (MDE), dividindo o ciclo de desenvolvimento em quatro quadrantes. O escopo deste TCC foi rigorosamente delimitado ao **Quadrante 2 (Modelagem de Conteúdo)**, cujo artefato de saída é exatamente o **PIM (Platform Independent Model)**. A geração de código para plataformas móveis pertence aos Quadrantes 3 e 4 (PSM e aplicativo). Tentar gerar código Flutter neste trabalho violaria a separação de responsabilidades da MDE e comprometeria o rigor da avaliação da transposição didática do texto em modelos conceituais e instrucionais."*

### ❓ Pergunta 2: *"O que significa afirmar que o sistema teve 100% de conformidade com o Pydantic?"*
> **Resposta:**  
> *"Essa conformidade de 100% refere-se exclusivamente à **validação sintática e estrutural** do contrato de dados local. Significa que todos os nós obrigatórios do metamodelo (`metadata`, `conceptual_model`, `instructional_model`), a tipagem dos campos e a enumeração das categorias da CDT de Merrill foram respeitados pela saída da LLM, tornando o JSON computável e interoperável. Não equivale, contudo, à validação pedagógica humana, que requer especialistas na área para julgar a profundidade didática."*

### ❓ Pergunta 3: *"Como o RAG e o mecanismo de `ground_quote` atuam contra alucinações?"*
> **Resposta:**  
> *"Em vez de permitir que o modelo gere questões livremente com base apenas em seus pesos pré-treinados, o RAG restringe a janela de contexto aos fragmentos vetoriais recuperados no ChromaDB. Além disso, o pipeline impõe o campo obrigatório `ground_quote`, exigindo que a LLM extraia um trecho literal de até 180 caracteres que comprove a resposta. O pipeline verifica programaticamente se essa citação existe no texto original. Caso haja divergência, uma rotina de contingência ancora a sentença mais próxima, garantindo que nenhum item pedagógico permaneça sem fonte rastreável."*

### ❓ Pergunta 4: *"Como foram inferidas as relações conceituais (`part-of`, `type-of`, `implies`, `uses`)?"*
> **Resposta:**  
> *"Nesta prova de conceito, o pipeline implementa uma análise de co-ocorrência e padrões textuais entre os conceitos no contexto recuperado, contando com um encadeamento relacional determinístico de contingência para assegurar a consistência estrutural do grafo conceitual validado por Pydantic. Como apontado na Conclusão do trabalho, a extração autônoma de grafos de conhecimento semânticos completos constitui uma oportunidade natural de trabalho futuro."*
