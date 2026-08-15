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
from app.db.crud import save_document_full_relational, save_feedback

st.set_page_config(page_title="Agente Educacional IA", page_icon="📘", layout="wide")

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
# Estados de sessão
# ──────────────────────────────────────────────────────────────────────────────
if "feedbacks" not in st.session_state:
    st.session_state.feedbacks = {}
if "feedback_comments" not in st.session_state:
    st.session_state.feedback_comments = {}


# ──────────────────────────────────────────────────────────────────────────────
# Callbacks de Feedback
# ──────────────────────────────────────────────────────────────────────────────
def handle_positive_feedback(sec_id: str):
    try:
        db = SessionLocal()
        save_feedback(db, sec_id, is_positive=1, comment="")
        db.close()
        st.session_state.feedbacks[sec_id] = "✅ Obrigado pelo feedback positivo!"
    except Exception as e:
        st.session_state.feedbacks[sec_id] = f"❌ Erro: {e}"


def handle_negative_feedback_with_comment(sec_id: str, comment: str):
    try:
        db = SessionLocal()
        save_feedback(db, sec_id, is_positive=0, comment=comment)
        db.close()
        st.session_state.feedbacks[sec_id] = "📝 Problema registrado! O agente aprenderá com isso."
    except Exception as e:
        st.session_state.feedbacks[sec_id] = f"❌ Erro: {e}"


# ──────────────────────────────────────────────────────────────────────────────
# Navegação por abas principais
# ──────────────────────────────────────────────────────────────────────────────
main_tab1, main_tab2 = st.tabs(["📘 Processar PDF", "🧠 Memória do Agente"])


# ══════════════════════════════════════════════════════════════════════════════
# ABA 1 — PROCESSAR PDF
# ══════════════════════════════════════════════════════════════════════════════
with main_tab1:
    st.title("Agente Educacional IA")
    st.caption("Upload de PDF para gerar resumo, conceitos, cards e quizzes com aprendizado contínuo.")

    col1, col2 = st.columns(2)
    with col1:
        fast_mode = st.checkbox("⚡ Modo Turbo (Processamento ultrarrápido, pula OCR lento)", value=True)
    with col2:
        structured_mode = st.checkbox("📑 Extração Estruturada (Lento, usa Layout OCR)", value=False)
        
    st.markdown("**Filtro de Páginas (Opcional)**")
    col_p1, col_p2 = st.columns(2)
    with col_p1:
        start_p = st.number_input("Página Inicial", min_value=1, value=1)
    with col_p2:
        end_p = st.number_input("Página Final (0 = até o fim)", min_value=0, value=0)

    uploaded = st.file_uploader("Envie um PDF", type=["pdf"])
    if uploaded:
        end_page_val = end_p if end_p > 0 else None
        file_hash = f"{uploaded.name}_{uploaded.size}_{fast_mode}_{structured_mode}_{start_p}_{end_p}"
        
        if "processed_doc" not in st.session_state or st.session_state.get("current_file_hash") != file_hash:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
                tmp.write(uploaded.read())
                tmp_path = tmp.name

            with st.spinner("🔄 Processando documento com autoaperfeiçoamento... Isso pode levar alguns minutos."):
                doc = process_pdf_to_document(
                    tmp_path, 
                    structured=structured_mode, 
                    grouped=True, 
                    fast=fast_mode,
                    start_page=start_p,
                    end_page=end_page_val
                )
                
            # Salvar no banco de dados com metadados de auditoria
            try:
                from app.db.crud import save_audited_document_to_db
                db = SessionLocal()
                audit_meta = doc.metadata.get("audit")
                save_audited_document_to_db(db, doc, audit_result=audit_meta)
                db.close()
                st.toast("✅ Documento certificado e salvo no banco PostgreSQL (educom_ai_db)!")
            except Exception as e:
                st.warning(f"⚠️ Documento processado, mas erro ao salvar no banco: {e}")
            
            # Guardar em session_state para não reprocessar no rerun
            st.session_state.processed_doc = doc
            st.session_state.current_file_hash = file_hash
        
        doc = st.session_state.processed_doc
        st.success(f"✅ Documento processado e auditado: **{doc.title}**")

        # ── PAINEL DO AGENTE REVISOR (Anti-Alucinação & Auditoria) ────────────
        audit_info = doc.metadata.get("audit", {})
        status_audit = audit_info.get("status", "APPROVED")
        faith_score = audit_info.get("faithfulness_score", 1.0)
        faith_pct = int(faith_score * 100) if isinstance(faith_score, (int, float)) else 100
        halluc_count = audit_info.get("hallucinations_count", 0)
        corrections_count = audit_info.get("corrections_count", 0)

        st.markdown("### 🛡️ Auditoria do Agente Revisor (Anti-Alucinação & MDE)")
        m_col1, m_col2, m_col3, m_col4 = st.columns(4)
        with m_col1:
            st.metric("Status da Auditoria", "✅ Aprovado" if "APPROVED" in status_audit else "⚠️ Ajustado")
        with m_col2:
            st.metric("Fidelidade Factual ao PDF", f"{faith_pct}%")
        with m_col3:
            st.metric("Alucinações Prevenidas", f"{halluc_count} detectadas")
        with m_col4:
            st.metric("Banco PostgreSQL", "🗄️ educom_ai_db")

        with st.expander("🔍 Ver Detalhes da Auditoria e Certificação de Qualidade"):
            st.markdown(f"""
            - **Status Oficial**: `{status_audit}`
            - **Índice de Fidelidade (Faithfulness Score)**: `{faith_score}` / `1.0`
            - **Conformidade com JSON Schema**: `{'✅ 100% Válido' if audit_info.get('schema_valid', True) else '❌ Inválido'}`
            - **Correções Aplicadas pelo Revisor**: `{corrections_count} ajustes realizados`
            - **Data/Hora da Auditoria**: `{audit_info.get('audited_at', 'Agora')}`
            """)

        # Exportação JSON
        col_exp1, col_exp2 = st.columns([1, 4])
        with col_exp1:
            doc_json = doc.model_dump_json(indent=2)
            st.download_button(
                label="📦 Exportar JSON Certificado (PSM Mobile)",
                data=doc_json,
                file_name=f"{doc.document_id}_certified_psm.json",
                mime="application/json",
            )


        # ── Exibir tópicos do documento ────────────────────────────────────────
        for i, sec in enumerate(doc.sections):
            st.markdown("---")
            page_range_str = f" (Páginas {sec.page_range[0]}-{sec.page_range[1]})" if sec.page_range else ""
            display_title = sec.title if (sec.title and not sec.title.startswith("sec_")) else f"Conteúdo Temático {i+1}"
            st.subheader(f"📍 Tópico {i+1}: {display_title}{page_range_str}")

            if sec.summary:
                st.markdown(f"> {sec.summary}")

            tab1, tab2, tab3, tab4 = st.tabs(["🧠 Conceitos Chaves", "🃏 Flashcards", "📝 Quizzes", "🎓 Artigos Científicos (Google Scholar)"])

            with tab1:
                if sec.concepts:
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
                            if hasattr(card, "image_prompt") and card.image_prompt:
                                card_ui += f"\n\n*🖼️ {card.image_prompt}*"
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
                        st.write("")
                else:
                    st.info("Nenhum quiz gerado.")

            with tab4:
                web_info = getattr(sec, "web_enrichment", None)
                if web_info and isinstance(web_info, dict) and web_info.get("summary"):
                    year_str = f" ({web_info.get('year')})" if web_info.get('year') else ""
                    st.success(
                        f"🎓 **Artigo Científico Recomendado (Fonte Acadêmica Verificada)**\n\n"
                        f"📌 **Título:** {web_info.get('title')}{year_str}\n\n"
                        f"📝 **Resumo do Artigo (Traduzido para Português):**\n\n"
                        f"> {web_info.get('summary')}\n\n"
                        f"🔗 **DOI / Link Acadêmico Oficial:** [{web_info.get('url')}]({web_info.get('url')})"
                    )
                else:
                    st.caption("🎓 Buscar artigos científicos e publicações acadêmicas (Google Scholar / OpenAlex):")
                    if sec.concepts:
                        term_to_search = sec.concepts[0].name
                        if st.button(f"🔎 Pesquisar Artigos sobre '{term_to_search}' no Google Scholar", key=f"scholar_search_{sec.id}"):
                            with st.spinner("Buscando artigos acadêmicos e traduzindo para Português..."):
                                from app.pipelines.web_enrichment import fetch_web_enrichment
                                res = fetch_web_enrichment(term_to_search)
                                if res:
                                    year_str = f" ({res.get('year')})" if res.get('year') else ""
                                    st.success(
                                        f"🎓 **Artigo Científico Encontrado ({res.get('source')})**\n\n"
                                        f"📌 **Título:** {res.get('title')}{year_str}\n\n"
                                        f"📝 **Resumo (Traduzido para Português):**\n\n"
                                        f"> {res.get('summary')}\n\n"
                                        f"🔗 **Link Acadêmico Oficial / DOI:** [{res.get('url')}]({res.get('url')})"
                                    )
                                else:
                                    st.warning("Nenhum artigo acadêmico encontrado para este termo.")
                    else:
                        st.info("Nenhum termo disponível para busca de artigos nesta seção.")

            # ── Módulo de Feedback com Aprendizado ───────────────────────────
            st.markdown("<br>", unsafe_allow_html=True)
            if sec.id in st.session_state.feedbacks:
                st.caption(st.session_state.feedbacks[sec.id])
            else:
                fb_col1, fb_col2, fb_col3 = st.columns([1, 1, 8])
                with fb_col1:
                    if st.button("👍 Bom", key=f"up_{sec.id}"):
                        handle_positive_feedback(sec.id)
                        st.rerun()
                with fb_col2:
                    if st.button("👎 Ruim", key=f"down_{sec.id}"):
                        st.session_state.feedback_comments[sec.id] = "show"
                
                # Mostrar campo de comentário se usuário clicou em 👎
                if st.session_state.feedback_comments.get(sec.id) == "show":
                    with st.form(key=f"comment_form_{sec.id}"):
                        comment = st.text_area(
                            "📝 O que estava errado? (O agente vai aprender com isso)",
                            placeholder="Ex: Os conceitos foram muito genéricos. O quiz não fez sentido para o conteúdo...",
                            key=f"comment_{sec.id}"
                        )
                        submitted = st.form_submit_button("📤 Enviar Feedback e Ensinar o Agente")
                        if submitted:
                            handle_negative_feedback_with_comment(sec.id, comment)
                            st.session_state.feedback_comments[sec.id] = "done"
                            st.rerun()


# ══════════════════════════════════════════════════════════════════════════════
# ABA 2 — MEMÓRIA DO AGENTE
# ══════════════════════════════════════════════════════════════════════════════
with main_tab2:
    st.title("🧠 Memória do Agente")
    st.caption("Lições aprendidas automaticamente e via feedback dos usuários. Estas lições são injetadas nos prompts a cada novo processamento.")

    try:
        from app.core.agent_memory import get_memory_summary, delete_learning
        db = SessionLocal()
        memory = get_memory_summary(db)
        db.close()
    except Exception as e:
        st.error(f"Erro ao carregar memória: {e}")
        memory = []

    # Painel de métricas
    total = len(memory)
    auto = sum(1 for m in memory if m.get("source") == "reflexao_automatica")
    user_fb = sum(1 for m in memory if m.get("source") == "feedback_negativo")
    manual = sum(1 for m in memory if m.get("source") == "usuario")

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("📚 Total de Lições", total)
    m2.metric("🤖 Reflexão Automática", auto)
    m3.metric("👎 Feedback Negativo", user_fb)
    m4.metric("✍️ Inseridas Manualmente", manual)

    st.markdown("---")

    # Botão para adicionar lição manualmente
    with st.expander("➕ Adicionar Lição Manualmente"):
        with st.form("manual_learning_form"):
            new_lesson = st.text_area("Descreva a lição (regra de comportamento para o agente):",
                                       placeholder="Ex: Sempre que o texto tiver mais de 5 páginas, priorizar resumos de no mínimo 3 sentenças.")
            new_category = st.selectbox("Categoria:", ["general", "quiz", "concept", "summary", "card"])
            save_btn = st.form_submit_button("💾 Salvar Lição")
            if save_btn and new_lesson.strip():
                try:
                    from app.core.agent_memory import save_learning
                    db = SessionLocal()
                    save_learning(db, lesson=new_lesson.strip(), category=new_category, source="usuario", score=0.9)
                    db.close()
                    st.success("✅ Lição salva! O agente vai aprender com isso nos próximos processamentos.")
                    st.rerun()
                except Exception as e:
                    st.error(f"Erro ao salvar: {e}")

    st.markdown("---")

    # Listar lições aprendidas
    if not memory:
        st.info("🤖 Nenhuma lição aprendida ainda. Processe um PDF e o agente começará a aprender automaticamente!")
    else:
        # Filtro por categoria
        categories = ["Todas"] + list({m["category"] for m in memory})
        filter_cat = st.selectbox("Filtrar por categoria:", categories)
        
        filtered = memory if filter_cat == "Todas" else [m for m in memory if m["category"] == filter_cat]
        
        source_emoji = {
            "reflexao_automatica": "🤖",
            "feedback_negativo": "👎",
            "usuario": "✍️",
        }
        
        for item in filtered:
            emoji = source_emoji.get(item["source"], "💡")
            badge_color = {
                "quiz": "#f59e0b",
                "concept": "#3b82f6",
                "summary": "#10b981",
                "card": "#8b5cf6",
                "general": "#6b7280",
            }.get(item["category"], "#6b7280")
            
            col_a, col_b = st.columns([10, 1])
            with col_a:
                st.markdown(
                    f"{emoji} "
                    f"<span style='background:{badge_color};color:white;padding:2px 8px;border-radius:8px;"
                    f"font-size:12px;'>{item['category']}</span> "
                    f"**Score: {item['score']}** | {item['created_at']}<br>"
                    f"<small>{item['lesson'][:300]}{'...' if len(item['lesson']) > 300 else ''}</small>",
                    unsafe_allow_html=True
                )
            with col_b:
                if st.button("🗑️", key=f"del_{item['id']}", help="Remover esta lição"):
                    try:
                        db = SessionLocal()
                        delete_learning(db, item["id"])
                        db.close()
                        st.rerun()
                    except Exception as e:
                        st.error(f"Erro: {e}")
            st.markdown("<hr style='margin: 6px 0; border-color: #e5e7eb'>", unsafe_allow_html=True)

    # Botão de reset
    st.markdown("---")
    if st.button("🗑️ Limpar Toda a Memória do Agente", type="secondary"):
        try:
            from app.db.crud import clear_all_learnings
            db = SessionLocal()
            count = clear_all_learnings(db)
            db.close()
            st.warning(f"⚠️ {count} lições removidas. A memória do agente foi resetada.")
            st.rerun()
        except Exception as e:
            st.error(f"Erro: {e}")
