import os
import psycopg2
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT
from dotenv import load_dotenv

# Load env variables
load_dotenv('.env')

# Fix encoding issue for localized postgres error messages on Windows
os.environ['PGCLIENTENCODING'] = 'utf8'

# Default postgres credentials to connect and create the new db and user
# Normally, default is postgres/postgres or postgres with no password
try:
    # Try connecting to the default 'postgres' database
    # Please adjust password if your postgres superuser has a different password
    conn = psycopg2.connect(
        dbname="postgres",
        user="postgres",
        password="postgres", # commonly 'postgres' or empty, we can try 'postgres' first
        host="localhost",
        port="5432"
    )
    conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
    cursor = conn.cursor()
    
    # Create User
    try:
        cursor.execute("CREATE USER educom_user WITH PASSWORD 'sua_senha_segura';")
        print("User 'educom_user' created successfully.")
    except psycopg2.errors.DuplicateObject:
        print("User 'educom_user' already exists.")
        
    # Create Database
    try:
        cursor.execute("CREATE DATABASE educom_ai_db;")
        print("Database 'educom_ai_db' created successfully.")
    except psycopg2.errors.DuplicateDatabase:
        print("Database 'educom_ai_db' already exists.")
        
    # Grant privileges
    try:
        cursor.execute("GRANT ALL PRIVILEGES ON DATABASE educom_ai_db TO educom_user;")
        print("Privileges granted to 'educom_user'.")
    except Exception as e:
        print(f"Could not grant privileges: {e}")
        
    cursor.close()
    conn.close()
    
    # Now run the SQLAlchemy init_db
    print("Running SQLAlchemy metadata creation...")
    from app.db.database import init_db
    init_db()
    print("Database tables created successfully! Check your DBeaver.")

except Exception as e:
    print(f"Failed to setup database: {e}")
