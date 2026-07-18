import os
from dotenv import load_dotenv

# Load env variables
load_dotenv('.env')

from app.db.database import init_db

print("Criando as tabelas no banco de dados...")
try:
    init_db()
    print("Tabelas criadas com sucesso!")
except Exception as e:
    print(f"Erro ao criar as tabelas: {e}")
