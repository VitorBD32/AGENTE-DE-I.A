import tempfile

import streamlit as st

from app.core.processor import process_pdf_to_document

st.set_page_config(page_title="Agente Educacional IA", page_icon="📘", layout="wide")
st.title("Agente Educacional IA")
st.caption("Upload de PDF para gerar resumo, conceitos, cards e quizzes.")

uploaded = st.file_uploader("Envie um PDF", type=["pdf"])
if uploaded:
    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        tmp.write(uploaded.read())
        tmp_path = tmp.name

    with st.spinner("Processando documento..."):
        doc = process_pdf_to_document(tmp_path, structured=True, grouped=True, fast=False)

    st.success(f"Documento processado: {doc.title}")
    for sec in doc.sections:
        st.subheader(sec.title)
        st.write(sec.summary)

        with st.expander("Conceitos"):
            st.write([c.name for c in sec.concepts])

        with st.expander("Cards"):
            for card in sec.mobile_cards:
                st.markdown(f"**{card.title}**  ")
                st.write(card.content)

        with st.expander("Quizzes"):
            for q in sec.quizzes:
                st.markdown(f"*{q.question}*")
                if q.options:
                    st.write("Opções: " + ", ".join(q.options))
                st.caption(f"✅ {q.correct_answer} – {q.justification}")
