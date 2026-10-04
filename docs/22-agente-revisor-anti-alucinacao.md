# Arquitetura do Agente de IA: Metamodelo EDUCOM.ML e RAG

## 1. Visão Geral e Fundamentação

A proposta central do Agente de Inteligência Artificial para este TCC é automatizar a extração e estruturação pedagógica de conteúdos didáticos brutos (PDFs de professores e ementas) integrando **Processamento de Linguagem Natural (PLN)**, **Engenharia Dirigida por Modelos (MDE)** e **Retrieval-Augmented Generation (RAG)**, com base na tese de referência (*Carvalho, 2025*).

O agente atua primariamente como um **extrator de taxonomia** e um **gerador de contexto didático**, instanciando diretamente as duas primeiras camadas do metamodelo **EDUCOM.ML**:

1. **Modelo Conceitual (MC)**: Extração da raiz de domínio (`IKNOWLEDGEDOMAIN`), módulos (`MODULE`), conceitos (`ICONCEPT`) e arestas de relacionamento (`IREFERENCE`).
2. **Modelo Instrucional (MI)**: Refinamento didático com itens de informação classificados segundo a **Component Display Theory (CDT)** e elementos instrucionais complementares (explanatórios, exploratórios e avaliações com testes de 5 a 10 questões).

```mermaid
flowchart TD
    PDF[PDF Didático Bruto] --> F0[Fase 0: Ingestão, Chunking Semântico & Embeddings]
    F0 --> VectorDB[(PostgreSQL + pgvector / ChromaDB)]
    
    VectorDB --> F1[Fase 1: Consulta de Sumário, Módulos & Relações]
    F1 --> MC[Instanciação do Modelo Conceitual - MC: IKNOWLEDGEDOMAIN + MODULE + ICONCEPT]
    
    MC --> F2[Fase 2: Consultas Direcionadas por Conceito - Retrieval]
    VectorDB --> F2
    F2 --> MI[Instanciação do Modelo Instrucional - MI: CDT + Avaliação 5-10 Questões]
    
    MI --> PSM[JSON Validado Pydantic -> Motor MDE -> App Mobile Flutter/Dart]
```

---

## 2. Comportamento para o Modelo Conceitual (MC)

O objetivo nesta etapa é mapear o domínio do conhecimento em alto nível, criando o esqueleto do aplicativo educacional em formato JSON fortemente tipado:

* **Classe Raiz do Domínio (`IKNOWLEDGEDOMAIN`):** Registra metadados globais da disciplina/curso (`domain_id`, `nameDomain`, `author`, `description`).
* **Segmentação Didática (`MODULE`):** O agente divide o conteúdo educacional em módulos concisos e progressivos de ensino.
* **Extração de Conceitos Atômicos (`ICONCEPT`):** Para cada módulo, extrai os nós conceituais essenciais para a compreensão do domínio.
* **Mapeamento de Relacionamentos (`IREFERENCE`):**
  * Composição (*part-of* / "é parte de").
  * Classificação (*type-of* / "é um tipo de").
  * Regras Semânticas de Domínio (*implies*, *uses*).

---

## 3. Comportamento para o Modelo Instrucional (MI)

Após a construção da hierarquia de módulos e conceitos (MC), o agente refina e expande o conteúdo com componentes didáticos associados a cada nó:

* **Atribuição de Informações:** Refinamento do Modelo Conceitual através da atribuição de itens de informação específicos para detalhar cada conceito.
* **Categorização CDT (Component Display Theory):** Classificação automática dos itens de informação em quatro tipos estritos:
  1. **Conceito (*concept*):** Definições e atributos essenciais.
  2. **Fato (*fact*):** Dados concretos, terminologias, datas ou fatos literais.
  3. **Procedimento (*procedure*):** Algoritmos, métodos ou etapas sequenciais de execução.
  4. **Princípio (*principle*):** Regras fundamentais, leis de causa-efeito ou diretrizes gerais.
* **Geração de Elementos Complementares:**
  * **Explanatórios (*explanatory*):** Exemplos práticos, analogias e dicas de estudo.
  * **Exploratórios (*exploratory*):** Sugestões de simulações, problemas abertos e estudos de caso.
* **Geração de Elementos de Avaliação (*assessment*):** Banco de testes de **5 a 10 questões** (múltipla escolha com 4 alternativas e/ou dissertativas), incluindo gabarito oficial e justificativa fundamentada no material.

---

## 4. Pipeline de Execução RAG Passo a Passo

O uso de RAG permite processar materiais didáticos extensos com precisão e consistência:

### Fase 0: Ingestão e Vetorização (O Motor do RAG)
1. **Chunking Semântico:** O texto bruto é segmentado em fragmentos menores mantendo coerência contextual (seções, subtítulos e parágrafos).
2. **Embeddings e Persistência:** Os fragmentos são convertidos em vetores densos e armazenados no banco vetorial (PostgreSQL com `pgvector` ou ChromaDB), viabilizando consultas semânticas por similaridade de cosseno.

### Fase 1: Instanciação do Modelo Conceitual (MC) via RAG
1. **Query de Sumário:** O agente executa buscas semânticas na base vetorial recuperando objetivos gerais, sumários e títulos de seções.
2. **Extração e Relacionamentos:** O LLM infere a taxonomia, preenche o `IKNOWLEDGEDOMAIN` e mapeia as relações `IREFERENCE` (`part_of`, `type_of`, `implies`).
3. **Saída Estruturada:** Geração do schema `ConceptualModel` em Pydantic.

### Fase 2: Instanciação do Modelo Instrucional (MI) via RAG
1. **Consultas Direcionadas (*Retrieval*):** Para cada nó de conceito do MC, o agente consulta o banco vetorial e resgata apenas os *chunks* específicos daquele conceito.
2. **Geração CDT (*Generation*):** Com base no contexto recuperado, o agente classifica a explicação nas 4 categorias da CDT.
3. **Módulo Gerador de Testes:** O agente sintetiza de 5 a 10 questões de avaliação amparadas diretamente no texto recuperado.
4. **Saída Estruturada:** Geração do schema `InstructionalModel` em Pydantic.

---

## 5. Exemplo de JSON Validado pelo Agente

```json
{
  "conceptual_model": {
    "domain": {
      "domain_id": "d_01",
      "name_domain": "Algoritmos e Estruturas de Dados",
      "author": "Prof. Dr. Silva",
      "description": "Introdução a estruturas de controle e laços de repetição."
    },
    "modules": [
      {
        "id": "mod_1",
        "title": "Módulo 1: Estruturas de Controle",
        "summary": "Fundamentos de desvios condicionais e laços iterativos.",
        "concepts": [
          {
            "id": "c_1",
            "name": "Controle de Fluxo",
            "description": "Mecanismo que determina a ordem de execução das instruções.",
            "relationships": []
          },
          {
            "id": "c_2",
            "name": "Estruturas de Repetição",
            "description": "Comandos que permitem executar blocos de código repetidamente.",
            "relationships": [
              {
                "source_concept_id": "c_2",
                "target_concept_id": "c_1",
                "relation_type": "part_of",
                "description": "Estruturas de repetição são parte de controle de fluxo."
              }
            ]
          }
        ]
      }
    ],
    "relationships": [
      {
        "source_concept_id": "c_2",
        "target_concept_id": "c_1",
        "relation_type": "part_of"
      }
    ]
  }
}
```

---

## 6. Impacto na Geração do Aplicativo Móvel (PSM - Flutter/Dart)

O JSON final gerado pelo pipeline do Agente de IA é 100% tipado e compatível com as classes do metamodelo EDUCOM. Ao ser injetado no **Motor de Transformação MDE**:

* **Módulos (`MODULE`) e Conceitos (`ICONCEPT`)** são transformados em rotas de navegação, telas de tópicos e árvores de progressão.
* **Itens de Informação (CDT)** e **Mídias** são renderizados em cards didáticos e componentes de leitura otimizados para dispositivos móveis.
* **Elementos de Avaliação** tornam-se questionários interativos com feedback imediato e explicação pedagógica na interface do aplicativo em Flutter.
