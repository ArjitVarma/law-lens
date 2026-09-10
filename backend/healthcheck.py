import sys

from . import config
from .llm import OllamaLLM


def main() -> int:
    h = OllamaLLM().health()
    print(f"Ollama host     : {h['host']}")
    print(f"RAM detected    : {config.total_ram_gb():.1f} GB")
    print(f"Ollama running  : {'yes' if h['ollama_running'] else 'NO'}")
    print(f"LLM model       : {h['llm_model']} -> {'available' if h['llm_available'] else 'MISSING'}")
    print(f"Embedding model : {h['embed_model']} -> {'available' if h['embed_available'] else 'MISSING'}")
    if h["error"]:
        print("\nPROBLEM: " + h["error"])
        return 1
    print("\nAll good. Law Lens can run fully offline.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
