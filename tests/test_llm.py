from src import llm


def test_working_fallback_model_is_reused(monkeypatch):
    calls = []
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setattr(llm, "_working", None)
    monkeypatch.setattr(llm, "_fallback_models", lambda key, skip: ["lite"])
    monkeypatch.setattr(llm, "_try_model", lambda m, b, k, retries: calls.append(m) or ("{}" if m == "lite" else None))
    llm._call("main", "p")
    llm._call("main", "p")
    assert calls == ["main", "lite", "lite"]
