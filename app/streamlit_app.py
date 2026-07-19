import tempfile
import os

from dotenv import load_dotenv
load_dotenv()

import streamlit as st

from app.core.processor import process_pdf_to_document
from app.db.database import SessionLocal, init_db
from app.db.crud import save_document_full_relational

st.set_page_config(page_title="Agente Educacional IA", page_icon="📘", layout="wide")
st.title("Agente Educacional IA")
st.caption("Upload de PDF para gerar resumo, conceitos, cards e quizzes.")

if 'feedbacks' not in st.session_state:
    st.session_state.feedbacks = {}

def handle_feedback(sec_id: str, is_positive: int):
    try:
        from app.db.database import SessionLocal
        from app.db.crud import save_feedback
        db = SessionLocal()
        save_feedback(db, sec_id, is_positive)
        db.close()
        st.session_state.feedbacks[sec_id] = "✅ Obrigado pelo feedback!"
    except Exception as e:
        st.session_state.feedbacks[sec_id] = f"❌ Erro ao salvar: {e}"

# Garante que as tabelas existam na startup do Streamlit
init_db()

# Opções de otimização
col1, col2 = st.columns(2)
with col1:
    fast_mode = st.checkbox("⚡ Modo Turbo (Processamento ultrarrápido, pula OCR lento)", value=True)
with col2:
    structured_mode = st.checkbox("📑 Extração Estruturada (Lento, usa Layout OCR)", value=False)

uploaded = st.file_uploader("Envie um PDF", type=["pdf"])
if uploaded:
    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        tmp.write(uploaded.read())
        tmp_path = tmp.name

    with st.spinner("Processando documento... Isso pode levar alguns minutos se o arquivo for muito grande."):
        doc = process_pdf_to_document(tmp_path, structured=structured_mode, grouped=True, fast=fast_mode)

    # Salvar no banco de dados PostgreSQL
    try:
        db = SessionLocal()
        save_document_full_relational(db, doc)
        db.close()
        st.success(f"✅ Documento processado e salvo no banco: {doc.title}")
    except Exception as e:
        st.warning(f"⚠️ Documento processado, mas erro ao salvar no banco: {e}")
        st.success(f"Documento processado: {doc.title}")
        
    # MDE: Exportação PSM para JSON
    col_exp1, col_exp2 = st.columns([1, 4])
    with col_exp1:
        import json
        doc_json = doc.model_dump_json(indent=2)
        st.download_button(
            label="📦 Exportar PSM (Para Aplicativo Móvel)",
            data=doc_json,
            file_name=f"{doc.document_id}_psm.json",
            mime="application/json",
            help="Exportar o pacote JSON completo pronto para ser consumido pelo App Mobile."
        )
    for i, sec in enumerate(doc.sections):
        st.markdown("---")
        st.subheader(f"📖 Seção {i+1}")
        
        # Mostrar título original se parecer legível (sem palavras grudadas)
        if sec.title and not sec.title.startswith("sec_") and " " in sec.title:
            st.caption(f"📌 {sec.title}")
        
        if sec.summary:
            st.markdown(f"> {sec.summary}")

        tab1, tab2, tab3 = st.tabs(["🧠 Conceitos Chaves", "🃏 Flashcards", "📝 Quizzes"])
        
        with tab1:
            if sec.concepts:
                # Gerar tags HTML bonitas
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
                # Distribuir cards em colunas
                num_cols = min(len(sec.mobile_cards), 3)
                num_cols = max(num_cols, 1) # Pelo menos 1 coluna
                cols = st.columns(num_cols)
                
                for idx, card in enumerate(sec.mobile_cards):
                    with cols[idx % num_cols]:
                        card_ui = f"💡 **{card.title}**\n\n{card.content}"
                        if hasattr(card, 'image_prompt') and card.image_prompt:
                            card_ui += f"\n\n*🖼️ Image Prompt: {card.image_prompt}*"
                        st.info(card_ui)
            else:
                st.info("Nenhum flashcard gerado.")

        with tab3:
            if sec.quizzes:
                for idx, q in enumerate(sec.quizzes):
                    st.markdown(f"### Questão {idx+1}")
                    st.markdown(f"**{q.question}**")
                    if q.options:
                        for opt in q.options:
                            st.markdown(f"- {opt}")
                    
                    with st.expander("👁️ Revelar Resposta"):
                        st.success(f"**Resposta Correta:** {q.correct_answer}\n\n*Justificativa:* {q.justification}")
                    st.write("") # Espaço
            else:
                st.info("Nenhum quiz gerado.")
                
        # Módulo de Ajuste e Aprendizado
        st.markdown("<br>", unsafe_allow_html=True)
        if sec.id in st.session_state.feedbacks:
            st.caption(st.session_state.feedbacks[sec.id])
        else:
            fb_col1, fb_col2, fb_col3 = st.columns([1, 1, 8])
            with fb_col1:
                st.button("👍 Bom", key=f"up_{sec.id}", on_click=handle_feedback, args=(sec.id, 1))
            with fb_col2:
                st.button("👎 Ruim", key=f"down_{sec.id}", on_click=handle_feedback, args=(sec.id, 0))
