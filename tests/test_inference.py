import json

import httpx
import pytest

from app import inference

MODELS = ("groq/llama-3.3-70b-versatile", "gemini/gemini-2.5-flash")
Client = httpx.AsyncClient
ARGS = {"action": "search", "query": "biryani", "quantity": 2}


@pytest.fixture
def requests(monkeypatch):
    sent = []
    monkeypatch.setenv("GROQ_API_KEY", "groq-test-secret")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-test-secret")
    monkeypatch.setenv("GENIE_MODEL", MODELS[0])

    def handle(request):
        sent.append(request)
        if request.url.host == "api.groq.com":
            function = dict(name="plan_meal", arguments=json.dumps(ARGS))
            return httpx.Response(200, json={
                "choices": [{"message": {"tool_calls": [{"function": function}]}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 5},
            })
        part = {"functionCall": {"name": "plan_meal", "args": ARGS}}
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [part]}}],
            "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 3, "thoughtsTokenCount": 2},
        })

    transport = httpx.MockTransport(handle)
    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(transport=transport, **kw))
    return sent


@pytest.mark.parametrize("model", MODELS)
def test_single_read_only_plan(requests, monkeypatch, model):
    monkeypatch.setenv("GENIE_MODEL", model)
    result, usage = inference.plan("two biryanis")
    assert result == ARGS and usage == dict(model=model, input_tokens=12, output_tokens=5)
    request, = requests
    assert b"two biryanis" in request.content and b"secret" not in request.content
    assert "secret" not in str(request.url)
    body = json.loads(request.content)
    if model.startswith("groq"):
        assert request.url == "https://api.groq.com/openai/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer groq-test-secret"
        assert body["tool_choice"] == "required"
    else:
        assert request.url == "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
        assert request.headers["x-goog-api-key"] == "gemini-test-secret"
        assert body["toolConfig"]["functionCallingConfig"]["mode"] == "ANY"


@pytest.mark.parametrize("bad", [{"action": "place_order"}, {"quantity": True},
                                  {"quantity": 21}, {"approval": True}, {"query": "x" * 201}])
def test_models_cannot_request_writes_or_inject_extra_fields(requests, bad, monkeypatch):
    for key, value in bad.items():
        monkeypatch.setitem(ARGS, key, value)
    with pytest.raises(ValueError, match="^MODEL_UNAVAILABLE$"):
        inference.plan("untrusted")
    assert len(requests) == 1


def test_missing_credential_is_local(requests, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "")
    with pytest.raises(ValueError, match="^MODEL_UNAVAILABLE$"):
        inference.plan("test")
    assert not requests


def test_provider_failure_is_sanitized_and_never_retried(requests, monkeypatch):
    async def failed(client, url, **kwargs):
        requests.append(url)
        return httpx.Response(429, request=httpx.Request("POST", url), text="secret")

    monkeypatch.setattr(Client,
                        "post", failed)
    with pytest.raises(ValueError, match="^MODEL_UNAVAILABLE$") as error:
        inference.plan("test")
    assert len(requests) == 1
    assert "secret" not in str(error.value)


@pytest.mark.parametrize("choice", ["groq/openai/gpt-oss-20b", "gemini/gemini-3.1-flash-lite"])
def test_current_models(requests, monkeypatch, choice):
    monkeypatch.setenv("GENIE_MODEL", choice)
    assert inference.plan("two biryanis")[0] == ARGS
    assert len(requests) == 1

@pytest.mark.parametrize("model", MODELS)
def test_real_system_instruction(requests, monkeypatch, model):
    monkeypatch.setenv("GENIE_MODEL", model)
    inference.plan("hello")
    body = json.loads(requests[0].content)
    if model.startswith("groq"):
        assert body["messages"][0]["role"] == "system"
        prompt = body["messages"][0]["content"]
    else:
        prompt = body["systemInstruction"]["parts"][0]["text"]
    assert "Genie" in prompt and "non veg" in prompt and "greeting" in prompt
    assert "hello" not in prompt
