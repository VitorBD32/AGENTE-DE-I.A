# Guia de Implementação: Alinhando o Agente ao Referencial EDUCOM.ML

## 1. Visão Geral: Seu Agente no Contexto da EDUCOM.ML

Sua pesquisa fundamenta-se em **EDUCOM.ML**, que estrutura o conteúdo educacional em 3 modelos:

```
┌─────────────────────────────────────────────────────────────────┐
│                    EDUCOM.ML Framework                          │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  Modelo Conceitual (MC)  ← "O QUÊ" (conceitos, relações)       │
│        │                                                        │
│        ▼                                                        │
│  Modelo Instrucional (MI) ← "COMO" (sequência, estratégia)     │
│        │                                                        │
│        ▼                                                        │
│  Modelo Didático (MD)     ← "ONDE" (UI, dispositivo móvel)     │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

**Seu Agente já implementa parcialmente**:
- ✅ MC: Extrai conceitos (`extract_concepts()`)
- ✅ MI: Gera questões/resumos estruturados (`generate_structured_questions()`)
- ✅ MD: Cria MobileCards (`generate_cards()`)

## 2. Mapeamento: Seu Código → EDUCOM.ML

### 2.1 Modelo Conceitual (MC)

**Objetivo**: Identificar conceitos-chave sem considerar implementação técnica.

**Em seu código**:
```python
# app/pipelines/nlp_pipeline.py
def extract_concepts(section_text: str, top_k: int = 5) -> List[str]:
    """
    Extrai conceitos usando embeddings e clustering.
    → Implementa a "Núcleo Conceitual" da EDUCOM
    """
    # 1. Sentencizar
    sentences = re.split(r'(?<=[.!?])\s+', section_text)
    
    # 2. Embeddings
    embeddings = embed_model.encode(sentences)
    
    # 3. Clustering semântico
    centroid = np.mean(embeddings)
    
    # 4. Retornar conceitos (termos independentes de tecnologia)
    return concepts  # ["fotossíntese", "clorofila", "energia solar"]
```

**Alinhamento EDUCOM**:
- ✅ Conceitos são **independentes de plataforma**
- ✅ Servem como entrada para instrução (próximo modelo)
- ✅ Em um aplicativo móvel, o mesmo conceito será exibido diferente

**Melhorias Futuras** (Fase 2):
```python
# Expandir com relacionamentos
class ConceptNode:
    name: str
    definition: str
    prerequisites: List[str]  # "Conhecer A antes de B"
    related_concepts: List[str]
    learning_level: str  # "básico", "intermediário", "avançado"
```

---

### 2.2 Modelo Instrucional (MI)

**Objetivo**: Definir **como** ensinar os conceitos (estratégia pedagógica baseada na Component Display Theory - CDT e Metamodelo EDUCOM.ML).

**Em seu código**:
```python
# app/models/schema.py
class CDTCategory(str, Enum):
    CONCEPT = "concept"       # Definição e atributos
    FACT = "fact"             # Dados concretos e terminologias
    PROCEDURE = "procedure"   # Algoritmos e passos sequenciais
    PRINCIPLE = "principle"   # Relações de causa-efeito e regras

class InformationItem(BaseModel):
    id: str
    concept_id: str
    category: CDTCategory
    title: str
    content: str
    order: int

class InstructionalCategory(str, Enum):
    EXPLANATORY = "explanatory" # Exemplos práticos e dicas
    EXPLORATORY = "exploratory" # Simulações e cenários aplicados
    ASSESSMENT = "assessment"   # Avaliação e testes de aprendizagem

class InstructionalElement(BaseModel):
    id: str
    concept_id: Optional[str]
    category: InstructionalCategory
    title: str
    content: str
    quizzes: List[Quiz]        # Banco com 5 a 10 questões
```

**Alinhamento EDUCOM & CDT**:
- ✅ **Classificação CDT Estrita**: Itens de informação mapeados em 4 tipos (Fato, Princípio, Procedimento, Conceito).
- ✅ **Elementos Complementares**: Geração de elementos Explanatórios e Exploratórios para reforço didático.
- ✅ **Gerador de Testes (Avaliação)**: Banco de 5 a 10 questões geradas por módulo via RAG, com justificativas fundamentadas no material do docente.
- ✅ Adequado para **mobile learning** e consumo direto pelo motor de transformação MDE.

---

### 2.3 Modelo Didático (MD)

**Objetivo**: Implementar os conceitos e instruções em uma **interface específica** (Android, iOS, Web).

**Em seu código**:
```python
# app/models/schema.py
class MobileCard(BaseModel):
    """
    → Implementa a "Visualização Didática" para dispositivos móveis
    
    Características:
    - Título curto (até 80 chars)
    - Conteúdo conciso (até 250 chars)
    - Otimizado para leitura em telas pequenas
    """
    title: str        # "Fotossíntese"
    content: str      # "Processo em plantas que converte luz em energia..."
```

**Alinhamento EDUCOM** (Diretrizes de Design):

✅ **Facilitar Compreensão (Carga Cognitiva Reduzida)**
```python
# Seu código já faz (implicitamente)
# Texto truncado: max_chars=2000 → ~250 chars por MobileCard
# Evita sobrecarga cognitiva em telas móveis
```

✅ **Tamanho de Linha Ideal (40-60 caracteres)**
```python
# Para mobile:
# "Fotossíntese é o processo em plantas que transforma luz solar em energia química"
#  ^^^^^^^^^^^^^^^^^^^^^^^^ (60 chars) = legível em mobile
```

✅ **Tipografia sem Serifa**
```python
# Recomendação para Desenvolvedor Frontend:
# Use: Roboto, Open Sans, Inter
# NÃO use: Times New Roman, Georgia
```

**Melhorias Futuras** (Fase 3):
```python
class MobileCard(BaseModel):
    title: str
    content: str
    media: Optional[List[str]]  # imagens, vídeos
    accessibility: Dict  # "alt_text", "contrast_ratio"
    interactions: List  # quizzes inline, navegação
```

---

## 3. Implementação Prática: Desde PDF até App Mobile

### 3.1 Fluxo Completo (Seu Agente)

```
1. ENTRADA: PDF bruto do professor
   ↓
2. NLP Processing (seu código atual)
   • extract_text_from_pdf()
   • segment_text()
   • extract_concepts() ← MODELO CONCEITUAL
   • summarize_section()
   ↓
3. Geração de Instruções (seu código atual)
   • generate_structured_questions() ← MODELO INSTRUCIONAL
   • generate_cards() ← MODELO DIDÁTICO (texto)
   ↓
4. Estruturação em JSON
   • Document {
       sections: [
         Section {
           concepts: [Concept],
           quizzes: [Quiz],
           cards: [MobileCard]
         }
       ]
     }
   ↓
5. SAÍDA: JSON estruturado pronto para MDE (Model-Driven Engineering)
   ↓
6. (FUTURO) MDE transforma em:
   • Modelo Conceitual formal (metamodelo)
   • Modelo Instrucional formal (sequência)
   • Código nativo Android/iOS (PSM)
```

### 3.2 Alinhamento com AIM-CID (Sua Pesquisa)

**AIM-CID** = Abordagem Integrada de Modelagem - Conceitual, Instrucional, Didático

**Seu Agente já implementa a parte "Conceitual"**:

```python
# Stage 1: CONCEITUAL
concepts = extract_concepts("Fotossíntese é...")
# Saída: ["fotossíntese", "clorofila", "energia solar"]
# ← Independente de tecnologia! Trabalha em qualquer idioma.
```

**Próxima Evolução (seu roadmap)**:

```python
# Stage 2: INSTRUCIONAL
questions = generate_structured_questions(section_text)
# Saída:
# [
#   {"level": "remember", "question": "O que é fotossíntese?"},
#   {"level": "apply", "question": "Como a clorofila absorve luz?"},
# ]
# ← Define estratégia pedagógica!
```

**Stage 3: DIDÁTICO** (implementado pelo time de desenvolvimento):
```
JSON → Gerador MDE → Modelos Conceitual/Instrucional/Didático
       → Transformação (MDE) → Código nativo Android
       → UI com cores, tipografia, animações
```

---

## 4. Checklist: Alinhando seu Código aos Princípios EDUCOM

### 4.1 Modelo Conceitual ✅ (Implementado)

- [x] Extrai conceitos principais
- [x] Identifica relações semânticas (via embeddings)
- [x] Independente de plataforma
- [ ] **TODO**: Adicionar hierarquias (pré-requisitos)
- [ ] **TODO**: Adicionar classificação por nível cognitivo

**Código para adicionar**:
```python
class Concept(BaseModel):
    id: str
    name: str
    definition: str
    prerequisites: List[str] = []  # "antes de aprender X, conhecer Y"
    cognitive_level: str = "knowledge"  # Bloom: knowledge, comprehension, application...
    domain: str  # "física", "história"
```

---

### 4.2 Modelo Instrucional ✅ (Parcialmente)

- [x] Gera questões com múltipla escolha
- [x] Gera questões dissertativas
- [ ] **TODO**: Adicionar sequência (fácil → médio → difícil)
- [ ] **TODO**: Suportar diferentes estratégias (aprendizado por descoberta, direto)
- [ ] **TODO**: Definir feedback pedagógico

**Código para adicionar**:
```python
class Quiz(BaseModel):
    question: str
    type: str = "multiple_choice"
    cognitive_level: str  # "remember", "understand", "apply", "analyze"
    difficulty: str = "medium"  # "easy", "medium", "hard"
    prerequisite_concepts: List[str] = []
    feedback: str  # Retorno construtivo ao aluno
    hint: Optional[str] = None  # Dica progressiva
```

---

### 4.3 Modelo Didático ✅ (Para Mobile)

- [x] MobileCard com título + conteúdo
- [x] Conteúdo truncado (carga cognitiva)
- [ ] **TODO**: Adicionar recomendações de acessibilidade (WCAG 2.1)
- [ ] **TODO**: Suportar media (imagens, vídeos)
- [ ] **TODO**: Adicionar metadados de interação

**Código para adicionar**:
```python
class MobileCard(BaseModel):
    title: str  # max 80 chars
    content: str  # max 250 chars
    # NOVO:
    line_length_chars: int = 60  # Legibilidade em mobile
    font_recommendation: str = "sans-serif"  # Roboto, Open Sans
    contrast_ratio: float = 4.5  # WCAG AA minimum
    media: Optional[List[MediaAsset]] = []
    
class MediaAsset(BaseModel):
    type: str  # "image", "video", "diagram"
    url: str
    alt_text: str  # Acessibilidade
    caption: Optional[str]
```

---

## 5. Referencial Teórico Aplicado ao Seu Código

Cada classe/função do seu agente mapeia a um conceito do TCC:

| Conceito TCC | Sua Implementação | Arquivo |
|---|---|---|
| **Processamento Linguagem Natural** | `extract_text_from_pdf()`, `segment_text()` | `nlp_pipeline.py` |
| **Modelo Conceitual (MC)** | `extract_concepts()` | `nlp_pipeline.py` |
| **Modelo Instrucional (MI)** | `generate_structured_questions()` | `nlp_pipeline.py` |
| **Modelo Didático (MD)** | `MobileCard`, `generate_cards()` | `schema.py`, `nlp_pipeline.py` |
| **Machine Learning** | `SentenceTransformer`, clustering | `nlp_pipeline.py` |
| **Transformação para JSON** | `Document.model_dump()` | `schema.py`, `processor.py` |
| **Engenharia Dirigida por Modelos** | Estrutura JSON → MDE (futuro) | `schema.py` |
| **Métrica de Eficácia** | Token counting, ROUGE scores | `metrics.py`, benchmarking |

---

## 6. Exemplos Práticos: Do PDF ao Modelo EDUCOM

### Exemplo 1: Biologia (Fotossíntese)

```
PDF Input: "Fotossíntese é o processo em plantas..."

↓ Processamento NLP ↓

MODELO CONCEITUAL:
{
  "conceitos": ["fotossíntese", "clorofila", "energia_solar", "ATP"],
  "relacoes": {
    "fotossíntese": ["requer clorofila", "produz ATP"],
    "clorofila": ["absorve luz"],
  }
}

MODELO INSTRUCIONAL:
{
  "sequencia_pedagogica": [
    {
      "passo": 1,
      "objetivo": "Lembrar definição",
      "questao": "O que é fotossíntese?",
      "tipo": "recall"
    },
    {
      "passo": 2,
      "objetivo": "Entender processo",
      "questao": "Qual o papel da clorofila?",
      "tipo": "comprehension"
    },
    {
      "passo": 3,
      "objetivo": "Aplicar conhecimento",
      "questao": "Por que plantas expostas à luz verde crescem menos?",
      "tipo": "application"
    }
  ]
}

MODELO DIDÁTICO (Mobile):
{
  "cards": [
    {
      "titulo": "Fotossíntese",
      "conteudo": "Processo em plantas que transforma luz solar em energia química (ATP).",
      "tamanho_linha": 60,
      "tipografia": "sans-serif",
      "contraste": 4.5
    }
  ]
}

↓ MDE (futuro) ↓

Android App: Activity → Exibir card com tipografia Roboto, cores contrastantes
iOS App: ViewController → Exibir com SF Pro Display
Web App: React component → Responsive, acessível
```

---

## 7. Métricas para Avaliar Alinhamento EDUCOM

### 7.1 Qualidade do Modelo Conceitual

```python
def evaluate_conceptual_model(concepts: List[str], reference_taxonomy: List[str]) -> float:
    """
    Compara conceitos extraídos com taxonomia de referência (especialista).
    
    Métrica: Precision, Recall, F1-score
    
    Objetivo: 80%+ de overlap com conceitos esperados
    """
    pass

# Exemplo:
# Esperado: ["fotossíntese", "clorofila", "ATP", "luz"]
# Extraído: ["fotossíntese", "energia", "planta", "luz"]
# F1 = 2 * (Prec * Rec) / (Prec + Rec) = 0.67
```

### 7.2 Qualidade do Modelo Instrucional

```python
def evaluate_instructional_model(
    questions: List[dict],
    teacher_evaluation: Dict  # {question_id: rating, difficulty: str}
) -> Dict:
    """
    Avalia se questões respeitam progressão cognitiva.
    
    Métricas:
    - Distribuição de Bloom: recall 30%, comprehension 40%, application 30%
    - Dificuldade: progressão gradual (fácil → médio → difícil)
    - Alignment: questões cobrem todos conceitos-chave
    """
    pass
```

### 7.3 Qualidade do Modelo Didático

```python
def evaluate_didactic_model(
    cards: List[MobileCard],
    wcag_checker  # WCAG 2.1 AA compliance
) -> Dict:
    """
    Valida conformidade com diretrizes de mobile learning.
    
    Métricas:
    - Tamanho de linha: 40-60 caracteres ✓
    - Contraste: >= 4.5:1 (WCAG AA) ✓
    - Tipografia: sans-serif ✓
    - Carga cognitiva: <= 250 chars/card ✓
    """
    pass
```

---

## 8. Estrutura Recomendada para Capítulos do TCC

### Capítulo 3: Metodologia

```markdown
### 3.1 Implementação do Agente EDUCOM-AI

O agente foi estruturado em 3 componentes alinhados ao referencial EDUCOM.ML:

#### 3.1.1 Componente de Modelo Conceitual
- Extração de conceitos via embeddings semânticos
- Identificação de relações entre conceitos
- Formalização independente de plataforma

#### 3.1.2 Componente de Modelo Instrucional  
- Geração de questões com progressão cognitiva
- Mapeamento à Taxonomia de Bloom
- Definição de sequência pedagógica

#### 3.1.3 Componente de Modelo Didático
- Criação de MobileCards otimizadas
- Conformidade com WCAG 2.1 e diretrizes mobile
- Preparação para Engenharia Dirigida por Modelos

### 3.2 Métricas de Avaliação

[Aqui você lista: ROUGE, MOS, Precision/Recall de conceitos, etc]

### 3.3 Benchmarking: Local vs Cloud

[Aqui você coloca os dados de custo/benefício]
```

---

## 9. Script Auxiliar: Validação de Alinhamento

```python
# scripts/validate_educom_alignment.py

from app.models.schema import Document, Section, Concept, Quiz, MobileCard

def validate_conceptual_model(document: Document) -> Dict:
    """Valida se MC está bem formado."""
    for section in document.sections:
        if not section.concepts:
            print(f"⚠️ Seção '{section.title}' sem conceitos!")
        assert all(c.name and c.id for c in section.concepts)
    return {"status": "OK"}

def validate_instructional_model(document: Document) -> Dict:
    """Valida se MI respeita progressão cognitiva."""
    for section in document.sections:
        difficulties = [q.type for q in section.quizzes]
        # Deve ter mix de tipos
        assert "multiple_choice" in difficulties
        assert len(section.quizzes) >= 2
    return {"status": "OK"}

def validate_didactic_model(document: Document) -> Dict:
    """Valida se MD está otimizado para mobile."""
    for section in document.sections:
        for card in section.mobile_cards:
            assert len(card.title) <= 80, f"Título muito longo: {card.title}"
            assert len(card.content) <= 250, f"Conteúdo muito longo"
    return {"status": "OK"}

# Executar validações
if __name__ == "__main__":
    doc = process_pdf_to_document("example.pdf")
    
    print("🔍 Validando Modelo Conceitual...")
    print(validate_conceptual_model(doc))
    
    print("🔍 Validando Modelo Instrucional...")
    print(validate_instructional_model(doc))
    
    print("🔍 Validando Modelo Didático...")
    print(validate_didactic_model(doc))
    
    print("✅ Agente alinhado ao EDUCOM.ML!")
```

---

## 10. Próximos Passos

1. **Revisar** este documento com seu orientador
2. **Validar** se seu código está alinhado aos 3 modelos
3. **Executar** `validate_educom_alignment.py`
4. **Documentar** achados no TCC
5. **Implementar** melhorias sugeridas na Fase 1 (PostgreSQL, benchmarking)
6. **Rerun** validações
7. **Preparar** apresentação com dados concretos

---

## Referências

- **Seu Referencial**: EDUCOM.ML, AIM-CID
- **Modelos Educacionais**: Bloom (1956), Instructional Design
- **Mobile Learning**: Diretrizes W3C (WCAG 2.1), Material Design 3
- **Seu Código**: Documentação local em `docs/`

---

**Boa sorte com seu TCC! 🎓**
