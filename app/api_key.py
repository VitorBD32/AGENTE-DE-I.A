"""Inicializador seguro para Google Gemini (Generative AI).

Este módulo não armazena chaves em texto plano. Ele tenta carregar a
variável de ambiente `GOOGLE_GEMINI_API_KEY`. Se não estiver definida, tenta
carregar um arquivo `.env` (se `python-dotenv` estiver instalado).

A função `init_gemini()` retorna True quando a inicialização foi bem-sucedida
e False caso contrário. Chame essa função no startup da aplicação (FastAPI)
e em workers (Celery) para garantir que o cliente esteja configurado.
"""
import os
import logging

logger = logging.getLogger(__name__)


def init_gemini() -> bool:
	"""Inicializa o cliente Google Gemini a partir da variável de ambiente.

	Procura pela variável `GOOGLE_GEMINI_API_KEY`. Se não existir, tenta
	carregar um arquivo `.env` usando `python-dotenv` (se disponível).
	"""
	api_key = os.getenv("GOOGLE_GEMINI_API_KEY")
	if not api_key:
		# Tentar carregar .env se disponível
		try:
			from dotenv import load_dotenv

			load_dotenv()
			api_key = os.getenv("GOOGLE_GEMINI_API_KEY")
		except Exception:
			# dotenv não instalado ou .env ausente
			pass

	if not api_key:
		logger.warning("GOOGLE_GEMINI_API_KEY não definida. Gemini não inicializado.")
		return False

	try:
		import google.generativeai as genai

		genai.configure(api_key=api_key)
		# Não instanciamos modelos aqui — deixe que partes do código que
		# precisam do modelo o solicitem via get_model / factory, depois de
		# verificar que o cliente foi configurado.
		logger.info("Google Gemini configurado com sucesso.")
		return True
	except Exception as e:
		logger.exception("Falha ao configurar Google Gemini: %s", e)
		return False


def is_gemini_configured() -> bool:
	"""Checa rapidamente se a variável de ambiente está disponível.

	Útil para health checks ou rotinas de startup mínimas.
	"""
	return bool(os.getenv("GOOGLE_GEMINI_API_KEY"))
