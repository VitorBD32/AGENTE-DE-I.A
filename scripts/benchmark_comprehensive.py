"""
Benchmark comparativo: Agente Local vs Serviços em Nuvem
Coleta métricas para análise TCC
"""

import time
import json
import os
from datetime import datetime
from typing import Dict, List, Any
from pathlib import Path

import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app.core.processor import process_pdf_to_document
from app.utils.metrics import get_metrics, reset, get_token_report

# Configurações de backends
BACKENDS = {
    "llama_cpp": {
        "name": "Llama-3.2-3B (Local)",
        "cost_per_1m_in": 0.0,  # Local = grátis
        "cost_per_1m_out": 0.0,
    },
    "transformers": {
        "name": "DistilGPT-2 (Local, Fast)",
        "cost_per_1m_in": 0.0,
        "cost_per_1m_out": 0.0,
    },
    "ollama": {
        "name": "Ollama Llama-3.2-3B (Local)",
        "cost_per_1m_in": 0.0,
        "cost_per_1m_out": 0.0,
    },
    "gpt_3_5_turbo": {
        "name": "GPT-3.5-Turbo (Simulado - Cloud)",
        "cost_per_1m_in": 0.5,
        "cost_per_1m_out": 1.5,
    },
    "gpt_4o": {
        "name": "GPT-4o (Simulado - Cloud)",
        "cost_per_1m_in": 5.0,
        "cost_per_1m_out": 15.0,
    },
}

class BenchmarkResult:
    """Armazena resultado de um benchmark."""
    
    def __init__(self, pdf_path: str, backend: str, config: Dict):
        self.pdf_path = pdf_path
        self.backend = backend
        self.config = config
        self.timestamp = datetime.now().isoformat()
        
        self.start_time = None
        self.end_time = None
        self.duration_seconds = None
        
        self.tokens_in = 0
        self.tokens_out = 0
        self.total_tokens = 0
        
        self.cost_usd = 0.0
        self.sections_processed = 0
        self.concepts_extracted = 0
        self.questions_generated = 0
        self.cards_created = 0
        
        self.error = None
        self.success = False
    
    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp,
            "pdf_file": Path(self.pdf_path).name,
            "backend": self.backend,
            "config": self.config,
            "duration_seconds": round(self.duration_seconds, 2) if self.duration_seconds else None,
            "tokens": {
                "input": self.tokens_in,
                "output": self.tokens_out,
                "total": self.total_tokens,
            },
            "cost_usd": round(self.cost_usd, 6),
            "processing_stats": {
                "sections": self.sections_processed,
                "concepts": self.concepts_extracted,
                "questions": self.questions_generated,
                "cards": self.cards_created,
            },
            "success": self.success,
            "error": self.error,
        }

def calculate_cost(tokens_in: int, tokens_out: int, backend_config: Dict) -> float:
    """Calcula custo estimado em USD."""
    cost_in = (tokens_in / 1_000_000) * backend_config["cost_per_1m_in"]
    cost_out = (tokens_out / 1_000_000) * backend_config["cost_per_1m_out"]
    return cost_in + cost_out

def run_benchmark(
    pdf_path: str,
    backend_name: str,
    config: Dict = None,
    use_cache: bool = False,
) -> BenchmarkResult:
    """
    Executa benchmark de um PDF com configuração específica.
    
    Args:
        pdf_path: Caminho do PDF
        backend_name: Nome do backend (llama_cpp, transformers, ollama, gpt_3_5_turbo, gpt_4o)
        config: Dict com {structured, fast, grouped, no_llm}
        use_cache: Usar cache LLM
    """
    if config is None:
        config = {"structured": False, "fast": False, "grouped": True, "no_llm": False}
    
    result = BenchmarkResult(pdf_path, backend_name, config)
    
    # Reset métricas antes do benchmark
    reset()
    
    result.start_time = time.perf_counter()
    
    try:
        # Processar PDF
        doc = process_pdf_to_document(
            pdf_path=pdf_path,
            structured=config.get("structured", False),
            fast=config.get("fast", False),
            grouped=config.get("grouped", True),
            no_llm=config.get("no_llm", False),
        )
        
        result.end_time = time.perf_counter()
        result.duration_seconds = result.end_time - result.start_time
        
        # Coletar tokens do metadata
        token_usage = doc.metadata.get("token_usage", {})
        result.tokens_in = token_usage.get("total_tokens_in", 0)
        result.tokens_out = token_usage.get("total_tokens_out", 0)
        result.total_tokens = token_usage.get("total_tokens", 0)
        
        # Calcular custo
        backend_config = BACKENDS.get(backend_name, {})
        result.cost_usd = calculate_cost(result.tokens_in, result.tokens_out, backend_config)
        
        # Coletar stats
        result.sections_processed = len(doc.sections)
        for section in doc.sections:
            result.concepts_extracted += len(section.concepts)
            result.questions_generated += len(section.quizzes)
            result.cards_created += len(section.mobile_cards)
        
        result.success = True
        
    except Exception as e:
        result.error = str(e)
        result.end_time = time.perf_counter()
        if result.start_time:
            result.duration_seconds = result.end_time - result.start_time
    
    return result

def run_full_benchmark_suite(
    pdf_dir: str = "test_pdfs",
    output_dir: str = "benchmark_results"
) -> None:
    """
    Executa benchmarks completos: múltiplos PDFs × múltiplas configurações.
    
    Gera relatório JSON e CSV para análise.
    """
    os.makedirs(output_dir, exist_ok=True)
    
    # Coletar PDFs de teste
    pdf_files = list(Path(pdf_dir).glob("*.pdf"))
    if not pdf_files:
        print(f"Nenhum PDF encontrado em {pdf_dir}")
        return
    
    print(f"🔍 Encontrados {len(pdf_files)} PDFs")
    print(f"📊 Iniciando benchmarks...")
    
    results: List[BenchmarkResult] = []
    
    # Variações de configuração
    configs = [
        {"name": "grouped_fast", "structured": False, "fast": True, "grouped": True, "no_llm": False},
        {"name": "grouped_full", "structured": False, "fast": False, "grouped": True, "no_llm": False},
        {"name": "full", "structured": False, "fast": False, "grouped": False, "no_llm": False},
        {"name": "no_llm", "structured": False, "fast": False, "grouped": False, "no_llm": True},
    ]
    
    total_tasks = len(pdf_files) * len(configs)
    current = 0
    
    for pdf_file in pdf_files:
        for config in configs:
            current += 1
            print(f"[{current}/{total_tasks}] Processando {pdf_file.name} ({config['name']})")
            
            try:
                result = run_benchmark(
                    str(pdf_file),
                    backend_name="ollama",  # ou outro backend padrão
                    config={
                        "structured": config["structured"],
                        "fast": config["fast"],
                        "grouped": config["grouped"],
                        "no_llm": config["no_llm"],
                    }
                )
                results.append(result)
                
                if result.success:
                    print(f"  ✓ OK - {result.duration_seconds:.2f}s - "
                          f"{result.total_tokens} tokens - ${result.cost_usd:.6f}")
                else:
                    print(f"  ✗ ERRO - {result.error}")
            
            except Exception as e:
                print(f"  ✗ Exceção: {e}")
    
    # Salvar resultados
    save_benchmark_results(results, output_dir)
    print(f"\n✅ Benchmarks completos! Resultados salvos em {output_dir}")

def save_benchmark_results(results: List[BenchmarkResult], output_dir: str) -> None:
    """Salva resultados em JSON e CSV."""
    
    # JSON detalhado
    json_path = os.path.join(output_dir, "benchmark_results.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump([r.to_dict() for r in results], f, indent=2, ensure_ascii=False)
    print(f"📄 JSON: {json_path}")
    
    # CSV para análise em Excel/Sheets
    csv_path = os.path.join(output_dir, "benchmark_results.csv")
    import csv
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        if results:
            writer = csv.DictWriter(f, fieldnames=results[0].to_dict().keys())
            writer.writeheader()
            for r in results:
                writer.writerow(r.to_dict())
    print(f"📊 CSV: {csv_path}")
    
    # Sumário por backend
    summary_path = os.path.join(output_dir, "benchmark_summary.json")
    summary = {}
    for result in results:
        backend = result.backend
        if backend not in summary:
            summary[backend] = {
                "name": BACKENDS.get(backend, {}).get("name", backend),
                "count": 0,
                "total_duration": 0,
                "avg_tokens": 0,
                "total_cost": 0,
                "success_count": 0,
            }
        
        summary[backend]["count"] += 1
        if result.duration_seconds is not None:
            summary[backend]["total_duration"] += result.duration_seconds
        summary[backend]["avg_tokens"] += result.total_tokens
        summary[backend]["total_cost"] += result.cost_usd
        if result.success:
            summary[backend]["success_count"] += 1
    
    # Calcular médias
    for backend in summary:
        count = summary[backend]["count"]
        if count > 0:
            summary[backend]["avg_duration"] = round(summary[backend]["total_duration"] / count, 2)
            summary[backend]["avg_tokens"] = round(summary[backend]["avg_tokens"] / count, 0)
    
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    print(f"📋 Sumário: {summary_path}")

if __name__ == "__main__":
    import sys
    
    if len(sys.argv) > 1:
        pdf_dir = sys.argv[1]
    else:
        pdf_dir = "test_pdfs"
    
    run_full_benchmark_suite(pdf_dir=pdf_dir)
