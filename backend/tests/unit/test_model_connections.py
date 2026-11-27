from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import httpx
from fastapi import HTTPException
from pydantic import BaseModel

from app.db.models import ModelConnection
from app.services.model_connection_service import cipher, snapshot, resolve, validate_endpoint
from app.services.model_runtime import CompatibleModel, current_model, model_scope, structured_llm


def test_credentials_authorization_and_revision(db_session):
    secret = 'test-only-key'
    encrypted = cipher().encrypt(secret.encode()).decode()
    item = ModelConnection(name='private', base_url='https://example.com/v1', model='test-model',
                           owner_id=42, api_key_encrypted=encrypted, active=True, shared=False,
                           revision=1, checked_revision=1)
    db_session.add(item)
    db_session.commit()
    owner, other = SimpleNamespace(id=42), SimpleNamespace(id=43)
    selected = snapshot(db_session, item.id, owner)
    assert secret not in str(selected)
    assert secret not in encrypted
    assert resolve(db_session, selected, owner)['api_key'] == secret
    with pytest.raises(HTTPException):
        snapshot(db_session, item.id, other)
    item.shared = True
    assert snapshot(db_session, item.id, other)['connection_id'] == item.id
    item.revision = 2
    with pytest.raises(ValueError):
        resolve(db_session, selected, owner)
    with pytest.raises(HTTPException):
        snapshot(db_session, item.id, owner)


def test_concurrent_model_scopes_and_thread_propagation():
    baseline = current_model()
    def task(name):
        with model_scope({'model': name}):
            with ThreadPoolExecutor(1) as executor:
                return executor.submit(copy_context().run, current_model).result()
    with ThreadPoolExecutor(2) as executor:
        assert list(executor.map(task, ['model-a', 'model-b'])) == ['model-a', 'model-b']
    assert current_model() == baseline
    with pytest.raises(RuntimeError):
        with model_scope({'model': 'temporary'}):
            raise RuntimeError()
    assert current_model() == baseline


@pytest.mark.parametrize('url', ['http://example.com/v1', 'https://user:key@example.com/v1', 'https://127.0.0.1/v1', 'https://example.com/v1?key=secret'])
def test_endpoint_rejects_unsafe_addresses(url):
    with pytest.raises(ValueError):
        validate_endpoint(url)


def test_custom_model_json_and_errors_are_sanitized():
    class Output(BaseModel):
        ok: bool
    config = {'base_url': 'https://example.com/v1', 'model': 'other-model', 'api_key': 'private-test-key'}
    with patch('app.services.model_connection_service.validate_endpoint', return_value=config['base_url']), patch('httpx.Client') as client:
        response = client.return_value.__enter__.return_value.post.return_value
        response.status_code = 200
        response.json.return_value = {'choices': [{'message': {'content': '{"ok": true}'}}], 'usage': {'total_tokens': 12}}
        result = CompatibleModel(config, Output, include_raw=True).invoke([SimpleNamespace(type='human', content='hello')])
        assert result['parsed'].ok
        assert result['raw'].response_metadata['token_usage']['total_tokens'] == 12
        sent = client.return_value.__enter__.return_value.post.call_args.kwargs['json']['messages']
        assert [item['role'] for item in sent] == ['system', 'user']
        response.status_code = 429
        response.text = 'private-test-key provider internal error'
        with pytest.raises(ValueError) as exc:
            CompatibleModel(config).invoke([])
        assert '429' in str(exc.value)
        assert config['api_key'] not in str(exc.value)


def test_bounded_reasoning_tuning_is_provider_specific():
    class Output(BaseModel):
        ok: bool
    for name, expected in [('deepseek-v4-pro', 'low'), ('other-model', None)]:
        config = {'model': name, 'base_url': 'https://example.com/v1', 'api_key': 'test'}
        with model_scope(config):
            model = structured_llm(None, Output, bounded_reasoning=True)
            assert model.config.get('reasoning_effort') == expected
            assert 'reasoning_effort' not in config


def test_platform_sdk_uses_extra_body_without_mutating_shared_model(monkeypatch):
    class Output(BaseModel):
        ok: bool
    class Model:
        model_kwargs = {'extra_body': {'existing': True}}
        streaming = False
        callbacks = object()
        def with_structured_output(self, *args, **kwargs):
            return self
    monkeypatch.setattr('app.services.model_runtime.settings.LLM_MODEL', 'deepseek-v4-pro')
    fallback = SimpleNamespace(llm_gen=Model())
    with model_scope(None):
        model = structured_llm(fallback, Output, bounded_reasoning=True)
    assert model is not fallback.llm_gen
    assert model.streaming
    assert model.callbacks is fallback.llm_gen.callbacks
    assert model.model_kwargs['extra_body'] == {'existing': True, 'reasoning_effort': 'low'}
    assert fallback.llm_gen.model_kwargs == {'extra_body': {'existing': True}}
    assert not fallback.llm_gen.streaming


@pytest.mark.parametrize('finish', ['stop', 'length', None])
def test_stream_assembles_json_usage_and_rejects_incomplete_output(monkeypatch, finish):
    class Output(BaseModel):
        ok: bool
    import json
    chunks = [
        {'choices': [{'index': 0, 'delta': {'reasoning_content': 'private reasoning'}}]},
        {'choices': [{'index': 0, 'delta': {'content': '{"ok":'}}]},
        {'choices': [{'index': 0, 'delta': {'content': 'true}'}, 'finish_reason': finish}]},
        {'choices': [], 'usage': {'total_tokens': 25}},
    ]
    stream = ': keepalive\n\n' + ''.join('data: ' + json.dumps(c) + '\n\n' for c in chunks) + 'data: [DONE]\n\n'
    original = httpx.Client
    monkeypatch.setattr(httpx, 'Client', lambda **kwargs: original(**kwargs, transport=httpx.MockTransport(lambda request: httpx.Response(200, content=stream))))
    monkeypatch.setattr('app.services.model_connection_service.validate_endpoint', lambda value: value)
    model = CompatibleModel({'base_url': 'https://model.test/v1', 'api_key': 'test', 'model': 'deepseek-v4-pro', 'stream': True}, Output, include_raw=True)
    if finish != 'stop':
        with pytest.raises(ValueError, match='未完整结束'):
            model.invoke([])
    else:
        result = model.invoke([])
        assert result['parsed'].ok
        assert result['raw'].response_metadata['token_usage']['total_tokens'] == 25
        assert 'private reasoning' not in result['raw'].content


@pytest.mark.parametrize('status', ['completed', 'incomplete', 'refusal'])
def test_responses_uses_stateless_json_and_checks_terminal_output(monkeypatch, status):
    import json
    class Output(BaseModel):
        ok: bool
    def serve(request):
        assert request.url.path == '/v1/responses'
        payload = json.loads(request.content)
        assert payload['store'] is False and payload['stream'] is True
        assert payload['text']['format'] == {'type': 'json_object'}
        assert 'JSON' in payload['input'][0]['content']
        assert 'temperature' not in payload and 'max_tokens' not in payload
        response = {'status': 'completed' if status == 'refusal' else status, 'usage': {'input_tokens': 4, 'output_tokens': 3}, 'output': [
            {'type': 'reasoning', 'summary': []},
            {'type': 'message', 'content': [{'type': 'refusal', 'refusal': 'test'} if status == 'refusal' else {'type': 'output_text', 'text': '{"ok":true}'}]},
        ]}
        typ = 'response.incomplete' if status == 'incomplete' else 'response.completed'
        return httpx.Response(200, headers={'content-type': 'text/event-stream'}, text='data: ' + json.dumps({'type': typ, 'response': response}) + '\n\n')
    client = httpx.Client
    monkeypatch.setattr(httpx, 'Client', lambda **kw: client(**kw, transport=httpx.MockTransport(serve)))
    monkeypatch.setattr('app.services.model_connection_service.validate_endpoint', lambda url: url)
    instance = CompatibleModel({'base_url': 'https://model.test/v1', 'model': 'gpt-test', 'api_key': 'test', 'protocol': 'responses'}, Output, include_raw=True)
    messages = [SimpleNamespace(type='human', content='Return ok true')]
    if status == 'completed':
        result = instance.invoke(messages)
        assert result['parsed'].ok and result['raw'].response_metadata['token_usage']['output_tokens'] == 3
    else:
        with pytest.raises(ValueError, match='未完整结束|拒绝'):
            instance.invoke(messages)
