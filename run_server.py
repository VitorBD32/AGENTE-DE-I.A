#!/usr/bin/env python3
"""Script para iniciar o servidor da API."""

from app.api import app
import uvicorn

if __name__ == "__main__":
    print("Iniciando servidor da API...")
    uvicorn.run(app, host="127.0.0.1", port=8000)