from backend.llm import OllamaLLM, ThinkFilter, strip_thinking


def test_strip_thinking():
    assert strip_thinking('<think>let me see</think>{"a": 1}') == '{"a": 1}'
    assert strip_thinking('{"a": 1}') == '{"a": 1}'


def test_think_filter_across_chunks():
    f = ThinkFilter()
    chunks = ["<thi", "nk>hidden ", "reasoning</th", "ink>The rent", " is ₹15,000 <", "b>[Clause 2.1]"]
    out = "".join(f.feed(c) for c in chunks) + f.flush()
    assert out == "The rent is ₹15,000 <b>[Clause 2.1]"


def test_think_disabled_only_for_thinking_models():
    assert OllamaLLM(model="qwen3.5:9b").extra == {"think": False}
    assert OllamaLLM(model="qwen3:8b").extra == {"think": False}
    assert OllamaLLM(model="qwen2.5:7b").extra == {}
    assert OllamaLLM(model="gemma3:4b").extra == {}


def test_think_filter_keeps_trailing_angle_bracket():
    f = ThinkFilter()
    assert f.feed("a <") + f.flush() == "a <"
