import json
from pathlib import Path

def analyze_costs(benchmark_json: str):
    """Analisa custos acumulados do benchmark."""
    
    with open(benchmark_json) as f:
        results = json.load(f)
    
    # Simular custos dos serviços em nuvem
    backends_cost = {
        "local_llama": {
            "name": "Agente Local (Llama-3.2-3B)",
            "cost_multiplier": 0,  # Grátis após instalação
            "monthly_infra": 0,
        },
        "local_ollama": {
            "name": "Agente Local (Ollama)",
            "cost_multiplier": 0,
            "monthly_infra": 0,
        },
        "gpt_3_5_turbo": {
            "name": "OpenAI GPT-3.5-Turbo (Cloud)",
            "cost_per_1m_in": 0.5,
            "cost_per_1m_out": 1.5,
        },
        "gpt_4o": {
            "name": "OpenAI GPT-4o (Cloud)",
            "cost_per_1m_in": 5.0,
            "cost_per_1m_out": 15.0,
        },
        "claude_sonnet": {
            "name": "Anthropic Claude 3.5 Sonnet",
            "cost_per_1m_in": 3.0,
            "cost_per_1m_out": 15.0,
        },
    }
    
    total_tokens_in = sum(r["tokens"]["input"] for r in results)
    total_tokens_out = sum(r["tokens"]["output"] for r in results)
    
    print("\n" + "="*70)
    print("📊 ANÁLISE DE CUSTO-BENEFÍCIO")
    print("="*70)
    
    print(f"\n📈 Volume Processado:")
    print(f"  - Total de PDFs: {len(results)}")
    print(f"  - Tokens Input: {total_tokens_in:,}")
    print(f"  - Tokens Output: {total_tokens_out:,}")
    print(f"  - Total de Tokens: {total_tokens_in + total_tokens_out:,}")
    
    print(f"\n💰 Custos Estimados (por 1M tokens processados):\n")
    
    costs_per_backend = {}
    
    for backend, config in backends_cost.items():
        if "cost_per_1m_in" in config:
            cost_in = (total_tokens_in / 1_000_000) * config["cost_per_1m_in"]
            cost_out = (total_tokens_out / 1_000_000) * config["cost_per_1m_out"]
            total_cost = cost_in + cost_out
        else:
            total_cost = 0
        
        costs_per_backend[backend] = total_cost
        status = "✓ LOCAL" if total_cost == 0 else "☁️  CLOUD"
        print(f"{status} {config['name']:40} ${total_cost:>10.2f}")
    
    # Calular economia
    local_cost = 0
    cloud_savings = {}
    for backend, cost in costs_per_backend.items():
        if cost > local_cost:
            cloud_savings[backend] = cost - local_cost
    
    print(f"\n💎 Economia com Agente Local vs Cloud:\n")
    for backend in sorted(cloud_savings.keys(), key=lambda x: cloud_savings[x], reverse=True):
        savings = cloud_savings[backend]
        backend_name = backends_cost[backend]["name"]
        print(f"  vs {backend_name:40} ${savings:>10.2f}")
    
    print(f"\n📌 Conclusão para TCC:")
    print(f"  O agente local economizaria ~${sum(cloud_savings.values()):.2f}")
    print(f"  em custos de API ao processar {len(results)} documentos.")
    print(f"  Sem contar economia em latência e privacidade de dados!")
    print("\n" + "="*70 + "\n")

if __name__ == "__main__":
    analyze_costs("benchmark_results/benchmark_results.json")
