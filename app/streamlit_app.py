import json
import os
import sys
import time
import tempfile
from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import streamlit as st

from app.pipelines.educom_rag_pipeline import EducomRAGPipeline
from app.core.processor import process_pdf_to_document
from app.db.database import SessionLocal, init_db
from app.db.crud import save_document_full_relational
from app.pipelines.nlp_pipeline import format_section_title

def get_pdf_page_count(path: str) -> int:
    """Retorna a contagem total de páginas de um arquivo PDF de forma rápida."""
    try:
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz
        doc = fitz.open(path)
        cnt = len(doc)
        doc.close()
        return cnt
    except Exception:
        try:
            import pdfplumber
            with pdfplumber.open(path) as pdf:
                return len(pdf.pages)
        except Exception:
            return 1


st.set_page_config(
    page_title="Agente Educom-AI | PIM Generator & RAG",
    page_icon="🎓",
    layout="wide"
)

# OWASP: Controle de Acesso ao Frontend
expected_password = os.environ.get("STREAMLIT_PASSWORD")
if expected_password:
    if "authenticated" not in st.session_state:
        st.session_state.authenticated = False
    
    if not st.session_state.authenticated:
        st.title("🔒 Acesso Restrito")
        pwd = st.text_input("Digite a senha de acesso (STREAMLIT_PASSWORD):", type="password")
        if st.button("Entrar"):
            if pwd == expected_password:
                st.session_state.authenticated = True
                st.rerun()
            else:
                st.error("Senha incorreta.")
        st.stop()

# Garante que as tabelas existam na startup do Streamlit
try:
    init_db()
except Exception:
    pass

st.title("🎓 Agente Educom-AI")
st.caption("Instanciação Automatizada de Conteúdos Didáticos Móveis segundo o Framework EDUCOM-ML")

# -----------------------------------------------------------------------------
# SIDEBAR: Configurações da Esteira e Otimizações de Desempenho
# -----------------------------------------------------------------------------
with st.sidebar:
    st.header("⚙️ Configurações da Esteira")
    pipeline_mode = st.radio(
        "Modo de Operação PIM",
        options=["EducomRAGPipeline (Pesquisa PIM)", "Modo Heurístico Rápido"],
        help="O modo EducomRAGPipeline implementa as Fases 0 a 2 com CDT de Merrill, Ancoragem Textual e PIM JSON."
    )
    domain_input = st.text_input("Domínio Temático (Opcional)", placeholder="Ex: Tecnologias Educacionais")

    st.divider()
    st.header("🤖 Motor de IA (LLM)")
    gemini_key_input = st.text_input(
        "Chave API Google Gemini (Opcional)",
        value="",
        type="password",
        help="Opcional: sobrescreva a chave configurada em .env para respostas generativas sem precisar de Ollama local."
    )
    if gemini_key_input:
        os.environ["GEMINI_API_KEY"] = gemini_key_input.strip()

    has_env_gemini = bool(
        os.environ.get("GEMINI_API_KEY")
        or os.environ.get("GOOGLE_GEMINI_API_KEY")
        or os.environ.get("GOOGLE_API_KEY")
    )
    gemini_model_name = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    is_ollama_env = os.environ.get("USE_OLLAMA", "false").lower() == "true"
    if gemini_key_input or has_env_gemini:
        st.success(f"🟢 Motor Generativo Google Gemini ativo ({gemini_model_name})")
    elif is_ollama_env:
        st.info("💻 Motor Ollama Local configurado (.env)")
    else:
        st.caption("📚 Motor Ativo: **Sintetizador Didático Extrativo (Offline / RAG Direto)**")

    st.divider()
    st.header("📄 Escopo do Documento")
    use_page_filter = st.checkbox(
        "Filtrar Intervalo de Páginas",
        value=False,
        help="Ideal para livros ou capítulos: processa apenas as páginas selecionadas para maior eficácia e velocidade."
    )

    max_modules_opt = st.slider(
        "Máx. de Módulos (Limite de Seções)",
        min_value=1,
        max_value=20,
        value=5,
        help="Limita o número de módulos para acelerar a geração do PIM e evitar centenas de chamadas à LLM em livros grandes."
    )

    st.info(
        "💡 **Dica de Paginação (PDF vs. Páginas Impressas)**:\n\n"
        "Em livros e documentos digitais extensos, a numeração impressa no rodapé frequentemente difere do índice "
        "absoluto de páginas do leitor de PDF (devido a elementos pré-textuais como capa, folha de rosto, prefácio e sumário). "
        "Para obter correspondência exata nas buscas e recortes, verifique o número real da página no seu visualizador de PDF."
    )

# -----------------------------------------------------------------------------
# UPLOAD DO ARQUIVO PDF
# -----------------------------------------------------------------------------
uploaded = st.file_uploader("Selecione um arquivo didático em PDF", type=["pdf"])

if uploaded:
    # Gerenciamento de arquivo temporário com cache na sessão
    if "current_file_name" not in st.session_state or st.session_state["current_file_name"] != uploaded.name:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            tmp.write(uploaded.read())
            st.session_state["temp_pdf_path"] = tmp.name
        st.session_state["current_file_name"] = uploaded.name
        st.session_state["total_pages"] = get_pdf_page_count(st.session_state["temp_pdf_path"])
        # Limpar dados de execuções anteriores ao trocar de documento
        st.session_state.pop("pim_data", None)
        st.session_state.pop("indexed_doc_id", None)
        st.session_state.pop("chat_history", None)

    tmp_path = st.session_state["temp_pdf_path"]
    total_pages = st.session_state.get("total_pages", 1)

    # Alerta educativo caso o documento seja extenso (livro completo) sem filtro ativado
    if total_pages > 30 and not use_page_filter:
        st.warning(
            f"⚡ **Documento extenso detectado ({total_pages} páginas)**: "
            "Recomendamos ativar o **'Filtrar Intervalo de Páginas'** na barra lateral para delimitar o capítulo ou tema de interesse. "
            "Isso reduz o tempo de processamento de minutos para segundos e maximiza a precisão da IA."
        )

    # Configuração de intervalo de páginas no sidebar caso ativado
    page_range = None
    if use_page_filter:
        with st.sidebar:
            st.caption(f"📖 Total de páginas no documento: **{total_pages}**")
            col_p1, col_p2 = st.columns(2)
            with col_p1:
                page_start = st.number_input("Pág. Inicial", min_value=1, max_value=total_pages, value=1)
            with col_p2:
                default_end = min(total_pages, max(1, int(page_start) + 9))
                page_end = st.number_input("Pág. Final", min_value=int(page_start), max_value=total_pages, value=default_end)
            page_range = (int(page_start), int(page_end))
            st.info(f"🎯 Escopo ativo: **Páginas {page_range[0]} a {page_range[1]}**")

    # Banner de status do documento
    scope_desc = f"Páginas {page_range[0]} a {page_range[1]}" if page_range else f"Documento Completo ({total_pages} páginas)"
    col_info1, col_info2 = st.columns([4, 1])
    with col_info1:
        st.info(f"📁 **Arquivo Carregado:** `{uploaded.name}` | **Escopo:** {scope_desc} | **Limite:** {max_modules_opt} módulo(s)")
    with col_info2:
        if st.button("🔄 Resetar Sessão"):
            for k in ["temp_pdf_path", "current_file_name", "pim_data", "indexed_doc_id", "chat_history"]:
                st.session_state.pop(k, None)
            st.rerun()

    # -------------------------------------------------------------------------
    # ABAS PRINCIPAIS: RAG RÁPIDO VS GERAÇÃO PIM COMPLETA
    # -------------------------------------------------------------------------
    tab_quick_rag, tab_full_pipeline = st.tabs([
        "⚡ Consulta Rápida / Chat RAG (Instantâneo)",
        "🎓 Geração Completa do Metamodelo PIM (CDT & Quizzes)"
    ])

    # =========================================================================
    # ABA 1: CONSULTA RÁPIDA / CHAT RAG (Resposta Imediata sem Demora)
    # =========================================================================
    with tab_quick_rag:
        st.subheader("💬 Consulta Direta ao Documento via RAG")
        st.markdown(
            "Faça perguntas específicas sobre o livro ou trecho selecionado e obtenha a **resposta sintetizada pela IA em poucos segundos**, "
            "com indicação precisa dos trechos originais recuperados do PDF."
        )

        pipeline = EducomRAGPipeline()
        if gemini_key_input:
            pipeline.model_manager.gemini_api_key = gemini_key_input.strip()

        doc_key = f"{uploaded.name}_{page_range}"
        is_indexed = st.session_state.get("indexed_doc_key") == doc_key

        col_rag1, col_rag2 = st.columns([3, 1])
        with col_rag1:
            if is_indexed:
                st.success(
                    f"✅ Documento indexado no ChromaDB (`{st.session_state.get('indexed_doc_id')}`) "
                    f"com **{st.session_state.get('indexed_chunks', 0)} chunks vetoriais** prontos para busca."
                )
            else:
                st.warning("⚡ O documento ainda não foi vetorizado para este recorte. Você pode indexar agora ou apenas digitar sua pergunta.")
        with col_rag2:
            if st.button("⚡ Indexar Chunks no ChromaDB", type="secondary"):
                with st.spinner("Indexando fragmentos textuais no ChromaDB..."):
                    doc_id, chunks_count, _ = pipeline.quick_index_pdf(
                        pdf_path=tmp_path,
                        page_range=page_range,
                        structured_layout=True
                    )
                    st.session_state["indexed_doc_id"] = doc_id
                    st.session_state["indexed_doc_key"] = doc_key
                    st.session_state["indexed_chunks"] = chunks_count
                    st.success(f"Indexados {chunks_count} chunks com sucesso!")
                    st.rerun()

        # Formulário de Pergunta Rápida
        with st.form("quick_question_form"):
            user_question = st.text_input(
                "Digite sua pergunta sobre o documento ou capítulo:",
                placeholder="Ex: Qual é a definição conceitual, método ou aplicação explicada neste trecho?"
            )
            top_k_select = st.slider(
                "Trechos recuperados no contexto (Top-K)",
                min_value=3,
                max_value=15,
                value=8,
                help="O Top-K define quantos trechos o ChromaDB envia ao tutor. Recomendamos entre 6 e 12 para cobrir subseções detalhadas."
            )
            submit_question = st.form_submit_button("🔍 Obter Resposta Rápida com IA", type="primary")

        if submit_question and user_question.strip():
            # Auto-indexação transparente se ainda não tiver ocorrido
            if not is_indexed:
                with st.spinner("Indexando automaticamente o trecho do documento..."):
                    doc_id, chunks_count, _ = pipeline.quick_index_pdf(
                        pdf_path=tmp_path,
                        page_range=page_range,
                        structured_layout=True
                    )
                    st.session_state["indexed_doc_id"] = doc_id
                    st.session_state["indexed_doc_key"] = doc_key
                    st.session_state["indexed_chunks"] = chunks_count

            active_doc_id = st.session_state["indexed_doc_id"]
            with st.spinner("Buscando no banco vetorial e gerando resposta fundamentada..."):
                t_start = time.perf_counter()
                rag_result = pipeline.answer_query(
                    query=user_question.strip(),
                    doc_id=active_doc_id,
                    top_k=top_k_select,
                    min_similarity=0.25
                )
                duration = time.perf_counter() - t_start

            # Armazenar no histórico da sessão com todos os metadados da execução
            if "chat_history" not in st.session_state:
                st.session_state["chat_history"] = []

            st.session_state["chat_history"].insert(0, {
                "question": user_question.strip(),
                "answer": rag_result.get("answer", ""),
                "sources": rag_result.get("sources", []),
                "duration": round(duration, 2),
                "scope": scope_desc,
                "top_k": top_k_select,
                "backend": rag_result.get("backend", "sintetizador_extrativo"),
            })

        # Exibir histórico de interações com o documento
        if st.session_state.get("chat_history"):
            st.markdown("### 📋 Histórico de Consultas Recentes")
            for item in st.session_state["chat_history"]:
                with st.chat_message("user"):
                    st.write(f"**Pergunta:** {item['question']}")
                    st.caption(f"🎯 Escopo consultado: {item.get('scope', 'Documento')}")
                with st.chat_message("assistant"):
                    st.markdown(item["answer"])

                    item_k = item.get("top_k", top_k_select)
                    backend_code = item.get("backend", "LLM")
                    backend_map = {
                        "gemini/gemini-3.5-flash-lite": "Google Gemini (3.5 Flash Lite) 🌐",
                        "gemini/gemini-flash-lite-latest": "Google Gemini (Flash Lite Latest) 🌐",
                        "gemini/gemini-2.5-flash": "Google Gemini (2.5 Flash) 🌐",
                        "gemini/gemini-2.5-flash-lite": "Google Gemini (2.5 Flash Lite) 🌐",
                        "gemini/gemini-1.5-flash": "Google Gemini (1.5 Flash) 🌐",
                        "gemini/gemini-2.0-flash": "Google Gemini (2.0 Flash) 🌐",
                        "ollama/llama3.2:3b": "Ollama Local (llama3.2:3b) 🖥️",
                        "sintetizador_extrativo_offline": "Sintetizador Didático Extrativo (Offline) 📚",
                        "heuristic_fallback": "Sintetizador Didático Extrativo (Offline) 📚",
                    }
                    backend_label = backend_map.get(backend_code, backend_code)
                    st.caption(f"⚡ Resposta processada em **{item['duration']}s** | Motor: **{backend_label}** | Contexto: **Top-K={item_k}**")

                    if "não está no intervalo de páginas selecionado" in item["answer"] or "não foi encontrada" in item["answer"]:
                        st.warning("⚠️ **Aviso de Alinhamento**: O tema solicitado não foi localizado neste recorte de páginas. Ajuste o intervalo de páginas no menu lateral e tente novamente.")

                    sources = item.get("sources", [])
                    if sources:
                        with st.expander(f"📖 Ver {len(sources)} trecho(s) literais de fundamentação recuperados"):
                            for idx, s in enumerate(sources, 1):
                                st.markdown(f"**Trecho #{idx}** — *{s.get('title', 'Seção')}* (Relevância Híbrida: `{s.get('similarity', 0)}`)")
                                st.info(f"\"{s.get('text', '')}\"")
                st.divider()

    # =========================================================================
    # ABA 2: GERAÇÃO COMPLETA DO METAMODELO DIDÁTICO (PIM EDUCOM-ML)
    # =========================================================================
    with tab_full_pipeline:
        st.subheader("🎓 Instanciação Completa do Metamodelo EDUCOM-ML")
        st.markdown(
            "Executa todas as camadas da pesquisa: **Fase 0 (Vetorização)** → **Fase 1 (Modelo Conceitual & Ontologias)** "
            "→ **Fase 2 (Modelo Instrucional CDT Merrill & Quizzes Ancorados)**."
        )

        col_btn, col_help = st.columns([2, 3])
        with col_btn:
            run_pim = st.button("🚀 Gerar Metamodelo Didático PIM", type="primary")
        with col_help:
            st.caption(f"💡 Dica de Desempenho: O processamento respeitará o escopo de **{scope_desc}** e no máximo **{max_modules_opt} módulos**.")

        if run_pim:
            with st.spinner("Executando esteira completa EDUCOM-ML (extração conceitual, CDT e quizzes)..."):
                if "EducomRAGPipeline" in pipeline_mode:
                    pipeline = EducomRAGPipeline()
                    pim_doc = pipeline.run(
                        pdf_path=tmp_path,
                        domain_name=domain_input.strip() if domain_input.strip() else None,
                        structured_layout=True,
                        page_range=page_range,
                        max_modules=max_modules_opt,
                    )
                    pim_data = pim_doc.model_dump(mode="json")
                    st.session_state["pim_data"] = pim_data
                    st.session_state["doc_title"] = uploaded.name
                else:
                    legacy_doc = process_pdf_to_document(
                        tmp_path,
                        structured=True,
                        grouped=True,
                        fast=False,
                        page_range=page_range,
                        max_modules=max_modules_opt,
                    )
                    st.session_state["pim_data"] = legacy_doc.to_pim_dict()
                    st.session_state["psm_json"] = legacy_doc.model_dump_json(indent=2)
                    st.session_state["doc_title"] = legacy_doc.title
                    try:
                        db = SessionLocal()
                        save_document_full_relational(db, legacy_doc)
                        db.close()
                        st.toast("✅ Documento salvo no banco relacional (educom_ai_db)!")
                    except Exception as e:
                        st.warning(f"⚠️ Documento processado, mas erro ao salvar no banco: {e}")

        # Exibição dos resultados do PIM gerado
        if "pim_data" in st.session_state:
            pim = st.session_state["pim_data"]
            st.success(f"Metamodelo instanciado com sucesso para: {st.session_state.get('doc_title')}")

            meta = pim.get("metadata", {})
            mc = pim.get("conceptual_model", {})
            mi = pim.get("instructional_model", {})

            # Métricas DSR
            token_usage = meta.get("token_usage", {})
            audit_stats = meta.get("audit_stats", {})
            col1, col2, col3, col4 = st.columns(4)
            with col1:
                st.metric("Chunks Vetorizados (ChromaDB)", meta.get("rag_chunks_created", 0))
            with col2:
                st.metric("Tokens Utilizados", token_usage.get("total_tokens", 0))
            with col3:
                st.metric(
                    "Chamadas LLM / Extrativas",
                    f"{token_usage.get('llm_calls_succeeded', 0)} / {token_usage.get('extractive_fallback_calls', 0)}",
                )
            with col4:
                st.metric(
                    "Taxa Citação Literal LLM",
                    f"{int(float(audit_stats.get('quote_exact_match_rate', 0.0)) * 100)}%",
                )
            st.caption(
                f"🤖 Backend ativo: `{meta.get('llm_backend', 'unknown')}` | "
                f"Modo: `{meta.get('execution_mode', 'unknown')}` | "
                f"Conformidade Pydantic: `{audit_stats.get('structural_pydantic_compliance', 'N/A')}`"
            )

            tab_mc, tab_mi, tab_json = st.tabs([
                "🧠 Modelo Conceitual (MC)",
                "📋 Modelo Instrucional (MI - CDT & Quizzes)",
                "📦 JSON PIM Unificado"
            ])

            with tab_mc:
                domain_info = mc.get("domain", {})
                st.subheader(f"Domínio: {domain_info.get('name_domain', 'Geral')}")

                st.markdown("### 🗂️ Módulos e Conceitos Extraídos")
                for mod in mc.get("modules", []):
                    with st.expander(f"Módulo: {mod.get('title')}", expanded=True):
                        concepts = mod.get("concepts", [])
                        st.write([f"{c.get('name')} ({c.get('id')})" for c in concepts])

                st.markdown("### 🔗 Relações Semânticas (*part-of, type-of, implies, uses*)")
                for rel in mc.get("relationships", []):
                    st.markdown(f"- `{rel.get('source')}` **--[{rel.get('type')}]-->** `{rel.get('target')}`")

            with tab_mi:
                st.subheader("📚 Microcards CDT (Merrill, 1983)")
                cdt_cards = mi.get("cdt_cards", [])
                for card in cdt_cards:
                    cat = card.get("category", "concept").upper()
                    st.markdown(f"**[{cat}] {card.get('title')}**")
                    st.write(card.get("content"))
                    if card.get("explanatory"):
                        st.caption(f"💡 *Explicativo:* {card.get('explanatory')}")
                    if card.get("exploratory"):
                        st.caption(f"🔍 *Exploratório:* {card.get('exploratory')}")
                    st.divider()

                st.subheader("📝 Avaliações com Ancoragem Textual Obrigatória")
                for q in mi.get("quizzes", []):
                    st.markdown(f"**Pergunta:** {q.get('question')}")
                    options = q.get("options", [])
                    if options:
                        st.write("Opções: " + " | ".join(options))
                    st.markdown(f"**Resposta Correta:** `{q.get('correct_answer')}`")
                    st.info(f"📌 **Justificativa:** {q.get('justification')}")
                    if q.get("ground_quote"):
                        st.caption(f"📖 *Trecho literal do PDF:* \"{q.get('ground_quote')}\"")
                    st.divider()

            with tab_json:
                st.subheader("Código JSON PIM / PSM (Metamodelo EDUCOM-ML)")
                json_str = json.dumps(pim, indent=2, ensure_ascii=False)
                col_d1, col_d2 = st.columns(2)
                with col_d1:
                    st.download_button(
                        label="📥 Baixar JSON PIM (Metamodelo EDUCOM-ML)",
                        data=json_str,
                        file_name="educom_pim_model.json",
                        mime="application/json",
                    )
                with col_d2:
                    if st.session_state.get("psm_json"):
                        st.download_button(
                            label="📦 Exportar JSON EDUCOM.ML (PSM Mobile)",
                            data=st.session_state["psm_json"],
                            file_name=f"{st.session_state.get('doc_title', 'doc')}_educom_psm.json",
                            mime="application/json",
                        )
                st.json(pim)
