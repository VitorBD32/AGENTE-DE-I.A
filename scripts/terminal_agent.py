import os
import sys

# Adiciona o diretório raiz ao sys.path para importar app
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from dotenv import load_dotenv
load_dotenv()

from app.core.processor import process_pdf_to_document
from app.db.vector_store import get_vector_store
from app.models.model_manager import ModelManager
from app.db.database import SessionLocal, init_db
from app.db.crud import save_document_full_relational


def ingest_pdf_full(pdf_path: str) -> str:
    """Extrai texto, roda o LLM para estruturar em JSON, salva no SQL (Postgres) e no ChromaDB (RAG)."""
    print(f"📄 Lendo PDF e Extraindo Estrutura JSON com IA (Isso pode demorar dependendo do tamanho)...")
    
    # Executa a pipeline completa (Ollama vai gerar resumos, conceitos, quizzes e cards!)
    doc = process_pdf_to_document(
        pdf_path, 
        structured=False, 
        fast=False, 
        grouped=True, # Usa lotes maiores para o LLM ser mais rápido
        no_llm=False  # O LLM é ativado para preencher a estrutura JSON
    )

    print(f"✅ Estrutura JSON gerada com sucesso! Identificadas {len(doc.sections)} seções.")

    # Conectar ao banco de dados relacional PostgreSQL para salvar as informações
    print("💾 Salvando os dados estruturados no banco de dados PostgreSQL...")
    try:
        # Garante que as tabelas existam
        init_db()
        db = SessionLocal()
        try:
            save_document_full_relational(db, doc)
            print("✅ Dados salvos com sucesso no PostgreSQL! Confira no DBeaver.")
        except Exception as e:
            error_str = str(e).encode('ascii', errors='replace').decode('ascii')
            print(f"⚠️ Erro ao salvar no PostgreSQL: {error_str}")
        finally:
            db.close()
    except Exception as e:
        error_str = str(e).encode('ascii', errors='replace').decode('ascii')
        print(f"⚠️ Não foi possível conectar ao PostgreSQL: {error_str}")
        print("⚠️ O agente continuará funcionando apenas com ChromaDB para RAG.")
        
    return doc.document_id


def chat_loop(doc_id: str):
    """Loop de chat interativo usando RAG com o documento indexado."""
    print("\n" + "="*60)
    print("🤖 Agente de I.A. Pronto! (Digite 'sair' para encerrar)")
    print("="*60)
    print("💡 Dica: Faça perguntas sobre o conteúdo do documento.")
    print()

    vs = get_vector_store()
    mm = ModelManager()

    while True:
        try:
            user_input = input("Você: ").strip()

            if not user_input:
                continue

            if user_input.lower() in ['sair', 'exit', 'quit', 'q']:
                print("👋 Encerrando o agente. Até logo!")
                break

            # Busca semântica nos trechos BRUTOS indexados do documento (evita alucinação)
            results = vs.search(user_input, top_k=4, doc_id_filter=doc_id)

            if results:
                print(f"🔍 Encontrei {len(results)} trecho(s) relevante(s) no documento...")
                context = "\n\n---\n\n".join([r['text'] for r in results])
            else:
                print("⚠️  Nenhum trecho relevante encontrado. Respondendo sem contexto...")
                context = "Nenhum trecho relevante encontrado no documento."

            # Prompt com instruções claras para usar o contexto
            prompt = (
                "Você é um assistente de I.A. especializado em análise de documentos.\n"
                "Responda à pergunta do usuário usando EXCLUSIVAMENTE o contexto fornecido abaixo.\n"
                "Se a resposta não estiver no contexto, diga isso claramente.\n"
                "Responda em português, de forma clara e objetiva.\n\n"
                f"=== CONTEXTO DO DOCUMENTO ===\n{context}\n\n"
                f"=== PERGUNTA ===\n{user_input}\n\n"
                "=== RESPOSTA ==="
            )

            print("🤖 Pensando...")
            answer = mm.generate(prompt, max_tokens=400)

            # Remove o eco do prompt se o modelo repetir
            if "=== RESPOSTA ===" in answer:
                answer = answer.split("=== RESPOSTA ===")[-1]

            print(f"\n🤖 Agente: {answer.strip()}\n")

        except KeyboardInterrupt:
            print("\n👋 Encerrando o agente.")
            break
        except Exception as e:
            print(f"❌ Erro: {e}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        pdf_path = sys.argv[1]
    else:
        pdf_path = input("📂 Caminho do PDF: ").strip()

    if not os.path.exists(pdf_path):
        print(f"❌ Arquivo não encontrado: {pdf_path}")
        sys.exit(1)

    doc_id = ingest_pdf_full(pdf_path)
    chat_loop(doc_id)
