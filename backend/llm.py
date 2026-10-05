import json
import re
from typing import Iterator

from . import config


class LLMError(Exception):
    pass


THINKING_FAMILIES = ("qwen3", "deepseek-r1", "magistral", "phi4-reasoning", "cogito")
THINK_RE = re.compile(r"<think>.*?</think>", re.S)


def strip_thinking(text: str) -> str:
    text = THINK_RE.sub("", text)
    if "<think>" in text:
        text = text.split("<think>", 1)[0]
    return text.strip()


class ThinkFilter:
    def __init__(self):
        self.buffer = ""
        self.inside = False

    def feed(self, token: str) -> str:
        self.buffer += token
        out = ""
        while self.buffer:
            if self.inside:
                end = self.buffer.find("</think>")
                if end == -1:
                    self.buffer = self.buffer[-8:]
                    return out
                self.buffer = self.buffer[end + 8 :]
                self.inside = False
            else:
                start = self.buffer.find("<think>")
                if start == -1:
                    keep = 0
                    for k in range(1, min(7, len(self.buffer) + 1)):
                        if "<think>".startswith(self.buffer[-k:]):
                            keep = k
                    out += self.buffer[: len(self.buffer) - keep]
                    self.buffer = self.buffer[len(self.buffer) - keep :]
                    return out
                out += self.buffer[:start]
                self.buffer = self.buffer[start + 7 :]
                self.inside = True
        return out

    def flush(self) -> str:
        rest = "" if self.inside else self.buffer
        self.buffer = ""
        return rest


def _model_names(list_response) -> set[str]:
    models = list_response["models"] if isinstance(list_response, dict) else getattr(list_response, "models", [])
    names = set()
    for m in models:
        name = None
        for key in ("model", "name"):
            try:
                name = m[key]
            except (KeyError, TypeError):
                name = getattr(m, key, None)
            if name:
                break
        if name:
            names.add(name)
            names.add(name.split(":")[0] if name.endswith(":latest") else name)
    return names


def _has_model(available: set[str], wanted: str) -> bool:
    if wanted in available:
        return True
    if ":" not in wanted and f"{wanted}:latest" in available:
        return True
    return False


class OllamaLLM:
    def __init__(self, host: str = config.OLLAMA_HOST, model: str = config.LLM_MODEL,
                 embed_model: str = config.EMBED_MODEL):
        import ollama

        self.host = host
        self.model = model
        self.embed_model = embed_model
        self.client = ollama.Client(host=host, timeout=config.LLM_TIMEOUT)

    @property
    def extra(self) -> dict:
        name = self.model.lower()
        return {"think": False} if any(name.startswith(f) for f in THINKING_FAMILIES) else {}

    @property
    def options(self) -> dict:
        return {"temperature": config.TEMPERATURE, "seed": config.SEED, "num_ctx": config.NUM_CTX}

    def health(self) -> dict:
        result = {"ollama_running": False, "llm_model": self.model, "embed_model": self.embed_model,
                  "llm_available": False, "embed_available": False, "host": self.host, "error": None}
        try:
            available = _model_names(self.client.list())
        except Exception as exc:
            result["error"] = (
                f"Cannot reach Ollama at {self.host}. Start it with 'ollama serve' "
                f"(or open the Ollama app) and try again. Details: {exc}"
            )
            return result
        result["ollama_running"] = True
        result["llm_available"] = _has_model(available, self.model)
        result["embed_available"] = _has_model(available, self.embed_model)
        missing = [m for m, ok in ((self.model, result["llm_available"]),
                                   (self.embed_model, result["embed_available"])) if not ok]
        if missing:
            result["error"] = "Missing model(s): " + ", ".join(missing) + ". Run: " + " ; ".join(
                f"ollama pull {m}" for m in missing)
        return result

    def warmup(self) -> None:
        try:
            self.client.generate(model=self.model, prompt="", keep_alive=config.KEEP_ALIVE)
            self.client.embed(model=self.embed_model, input=["warmup"], keep_alive=config.KEEP_ALIVE)
        except Exception:
            pass

    def chat_json(self, system: str, user: str, schema: dict) -> dict:
        try:
            response = self.client.chat(
                model=self.model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                format=schema,
                options=self.options,
                keep_alive=config.KEEP_ALIVE,
                **self.extra,
            )
            content = strip_thinking(response["message"]["content"])
        except Exception as exc:
            raise LLMError(f"LLM call failed: {exc}") from exc
        try:
            return json.loads(content)
        except json.JSONDecodeError as exc:
            raise LLMError(f"Model returned invalid JSON: {content[:200]}") from exc

    def chat_stream(self, system: str, user: str) -> Iterator[str]:
        try:
            stream = self.client.chat(
                model=self.model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                stream=True,
                options=self.options,
                keep_alive=config.KEEP_ALIVE,
                **self.extra,
            )
            think_filter = ThinkFilter()
            for chunk in stream:
                token = think_filter.feed(chunk["message"]["content"] or "")
                if token:
                    yield token
            tail = think_filter.flush()
            if tail:
                yield tail
        except Exception as exc:
            raise LLMError(f"LLM streaming failed: {exc}") from exc

    def embed(self, texts: list[str], kind: str = "document") -> list[list[float]]:
        prefix = "search_query: " if kind == "query" else "search_document: "
        if "nomic" not in self.embed_model:
            prefix = ""
        vectors = []
        try:
            for i in range(0, len(texts), 32):
                batch = [prefix + t for t in texts[i : i + 32]]
                response = self.client.embed(model=self.embed_model, input=batch, keep_alive=config.KEEP_ALIVE)
                vectors.extend(response["embeddings"])
        except Exception as exc:
            raise LLMError(f"Embedding failed: {exc}") from exc
        return vectors


_llm = None


def get_llm():
    global _llm
    if _llm is None:
        _llm = OllamaLLM()
    return _llm


def set_llm(llm) -> None:
    global _llm
    _llm = llm
