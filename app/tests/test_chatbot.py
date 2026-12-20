"""FAQ chatbot hookup tests - Person 4's chatbot is replaced by fakes (no network or secrets)."""

from langchain_core.messages import AIMessage, ToolMessage

from app.api import tools
from app.api.agent import faq_sources


def test_return_policy_uses_the_chatbot(monkeypatch):
    def fake_answer_question(question):
        return {"answer": "30 days [1]", "sources": ["03_returns_policy | 1. Return window"],
                "retrieved": [{"text": "long passage"}]}

    monkeypatch.setattr(tools, "_chatbot", lambda: fake_answer_question)
    result = tools.return_policy("How long can I return?")

    assert result == {"answer": "30 days [1]", "sources": ["03_returns_policy | 1. Return window"]}


def test_return_policy_is_polite_when_the_chatbot_fails(monkeypatch):
    def broken():
        raise RuntimeError("endpoint down")

    monkeypatch.setattr(tools, "_chatbot", broken)
    result = tools.return_policy("Can I return it?")

    assert result == {"answer": tools.FAQ_DOWN, "sources": []}


def test_faq_sources_are_collected_from_the_tool_results():
    messages = [
        AIMessage(content=""),
        ToolMessage(content='{"answer": "a", "sources": ["03_returns_policy | 5. Return shipping cost"]}',
                    name="return_policy", tool_call_id="1"),
        ToolMessage(content='[{"product_id": "p1"}]', name="check_stock", tool_call_id="2"),
        ToolMessage(content="Error: something broke", name="return_policy", tool_call_id="3"),
    ]
    assert faq_sources(messages) == ["03_returns_policy | 5. Return shipping cost"]


def test_reasoning_model_reply_keeps_only_the_text():
    from app.api.agent import _text

    reply = [{"type": "reasoning", "summary": [{"text": "thinking..."}]},
             {"type": "text", "text": "Hello there!"}]
    assert _text(reply) == "Hello there!"
    assert _text("plain answer") == "plain answer"


def test_chatbot_patch_uses_sdk_and_keeps_only_the_text(monkeypatch, tmp_path):
    import types

    from databricks.sdk.errors.platform import RequestLimitExceeded

    from app.api import agent

    calls = {"embed": 0, "limited_once": False}

    class FakeEndpoints:
        def query(self, name, input=None, messages=None, max_tokens=None, temperature=None):
            if input is not None:  # embeddings call
                if not calls["limited_once"]:  # first call hits the Free Edition limit
                    calls["limited_once"] = True
                    raise RequestLimitExceeded("Exceeded workspace QPS rate limit")
                calls["embed"] += 1
                return types.SimpleNamespace(data=[types.SimpleNamespace(embedding=[0.1, 0.2]) for _ in input])
            assert max_tokens >= 1500
            msg = types.SimpleNamespace(content=[{"type": "reasoning", "summary": []},
                                                 {"type": "text", "text": "30 days [1]"}])
            return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)])

    monkeypatch.setattr(agent, "_workspace", lambda: types.SimpleNamespace(serving_endpoints=FakeEndpoints()))
    monkeypatch.setattr(tools, "EMBED_CACHE", str(tmp_path / "embeddings.json"))
    monkeypatch.setattr(tools.time, "sleep", lambda s: None)  # don't really wait in tests
    cb = types.SimpleNamespace(CHAT_ENDPOINT="databricks-gpt-oss-120b",
                               EMBED_ENDPOINT="databricks-gte-large-en", chat=None, embed=None)
    tools._text_only_answers(cb)

    assert cb.chat([{"role": "user", "content": "hi"}]) == "30 days [1]"
    assert cb.embed(["a", "b"]) == [[0.1, 0.2], [0.1, 0.2]]   # works after one rate-limit retry
    before = calls["embed"]
    assert cb.embed(["a", "b"]) == [[0.1, 0.2], [0.1, 0.2]]   # second time: from the cache file
    assert calls["embed"] == before                           # ...no new model calls
