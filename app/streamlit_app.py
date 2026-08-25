import tempfile
import os
import sys
import json

# Garante que o diretório raiz do projeto esteja no sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from dotenv import load_dotenv
load_dotenv()

import streamlit as st

from app.core.processor import process_pdf_to_document
from app.db.database import SessionLocal, init_db
from app.db.crud import save_document_full_relational
from app.pipelines.nlp_pipeline import format_section_title

st.set_page_config(page_title="Agente Educacional IA - EDUCOM.ML", page_icon="📘", layout="wide")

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
init_db()

# ──────────────────────────────────────────────────────────────────────────────
# Título Principal e Configurações
# ──────────────────────────────────────────────────────────────────────────────
st.title("📘 Agente Educacional IA — EDUCOM.ML & RAG")
st.caption("Processamento de material didático em PDF para geração do Modelo Conceitual (MC) e Modelo Instrucional (MI) com exportação MDE.")

col1, col2 = st.columns(2)
with col1:
    fast_mode = st.checkbox("⚡ Modo Turbo (Processamento rápido de texto)", value=True)
with col2:
    structured_mode = st.checkbox("📑 Extração Estruturada (Layout OCR)", value=False)
    
st.markdown("**Filtro de Páginas (Opcional)**")
col_p1, col_p2 = st.columns(2)
with col_p1:
    start_p = st.number_input("Página Inicial", min_value=1, value=1)
with col_p2:
    end_p = st.number_input("Página Final (0 = até o fim)", min_value=0, value=0)

uploaded = st.file_uploader("Envie um arquivo PDF Didático", type=["pdf"])

if uploaded:
    end_page_val = end_p if end_p > 0 else None
    file_hash = f"{uploaded.name}_{uploaded.size}_{fast_mode}_{structured_mode}_{start_p}_{end_p}"
    
    if "processed_doc" not in st.session_state or st.session_state.get("current_file_hash") != file_hash:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            tmp.write(uploaded.read())
            tmp_path = tmp.name

        with st.spinner("🔄 Processando documento com IA e RAG... Aguarde alguns instantes."):
            doc = process_pdf_to_document(
                tmp_path, 
                structured=structured_mode, 
                grouped=True, 
                fast=fast_mode,
                start_page=start_p,
                end_page=end_page_val
            )
            
        # Salvar no banco de dados
        try:
            db = SessionLocal()
            save_document_full_relational(db, doc)
            db.close()
            st.toast("✅ Documento processado e salvo no banco PostgreSQL (educom_ai_db)!")
        except Exception as e:
            st.warning(f"⚠️ Documento processado, mas erro ao salvar no banco: {e}")
        
        # Guardar em session_state para não reprocessar no rerun
        st.session_state.processed_doc = doc
        st.session_state.current_file_hash = file_hash
    
    doc = st.session_state.processed_doc
    if not doc.sections:
        st.error(
            "Fase 0 falhou: nenhum texto/seção foi extraído do PDF "
            f"(rag_chunks={doc.metadata.get('rag_chunks_created', 0)}). "
            "Verifique se o arquivo é PDF com texto selecionável (não só imagem escaneada) "
            "e tente novamente com o Modo Turbo desmarcado."
        )
        st.stop()
    st.success(f"✅ Documento processado com sucesso: **{doc.title}**")

    # Botão de Exportação JSON MDE (PSM)
    col_exp1, col_exp2 = st.columns([1, 4])
    with col_exp1:
        doc_json = doc.model_dump_json(indent=2)
        st.download_button(
            label="📦 Exportar JSON EDUCOM.ML (PSM Mobile)",
            data=doc_json,
            file_name=f"{doc.document_id}_educom_psm.json",
            mime="application/json",
        )

    # ── Exibir tópicos e camadas EDUCOM.ML do documento ───────────────────────
    for i, sec in enumerate(doc.sections):
        st.markdown("---")
        page_range_str = f" (Páginas {sec.page_range[0]}-{sec.page_range[1]})" if sec.page_range else ""
        raw_display = sec.title if (sec.title and not sec.title.startswith("sec_")) else f"Módulo / Tópico {i+1}"
        display_title = format_section_title(raw_display)
        st.subheader(f"📍 Tópico {i+1}: {display_title}{page_range_str}")

        if sec.summary:
            st.markdown(f"> **Resumo Didático:** {sec.summary}")

        tab1, tab2, tab3 = st.tabs(["🧠 Modelo Conceitual (Conceitos)", "🃏 Modelo Instrucional (CDT & Flashcards)", "📝 Elementos de Avaliação (Quizzes)"])

        with tab1:
            if sec.concepts:
                st.markdown("**Conceitos Extraídos:**")
                tags_html = "".join([
                    f"<span style='background-color: #3b82f6; color: white; padding: 6px 12px; "
                    f"border-radius: 16px; margin-right: 8px; font-weight: bold; font-size: 14px; "
                    f"display: inline-block; margin-bottom: 8px;'>{c.name}</span>"
                    for c in sec.concepts
                ])
                st.markdown(tags_html, unsafe_allow_html=True)
            else:
                st.info("Nenhum conceito extraído para esta seção.")

        with tab2:
            if sec.mobile_cards:
                num_cols = min(max(len(sec.mobile_cards), 1), 3)
                cols = st.columns(num_cols)
                for idx, card in enumerate(sec.mobile_cards):
                    with cols[idx % num_cols]:
                        card_ui = f"💡 **{card.title}**\n\n{card.content}"
                        st.info(card_ui)
            else:
                st.info("Nenhum item didático/flashcard gerado.")

        with tab3:
            if sec.quizzes:
                for idx, q in enumerate(sec.quizzes):
                    st.markdown(f"### Questão {idx+1}")
                    st.markdown(f"**{q.question}**")
                    if q.options:
                        for opt in q.options:
                            st.markdown(f"- {opt}")
                    with st.expander("👁️ Revelar Resposta e Justificativa"):
                        st.success(f"**Resposta Correta:** {q.correct_answer}\n\n*Justificativa Fundamentada:* {q.justification}")
                    st.write("")
            else:
                st.info("Nenhum quiz de avaliação gerado para esta seção.")
