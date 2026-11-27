"""Task-local model routing. Never mutate the shared RAG/embedding service."""
from contextlib import contextmanager
from copy import copy
from contextvars import ContextVar
from functools import wraps
from types import SimpleNamespace
import json

import httpx
from pydantic import ValidationError
from app.core.config import settings

_current = ContextVar("generation_model", default=None)


@contextmanager
def model_scope(config):
    token = _current.set(config)
    try:
        yield
    finally:
        _current.reset(token)


def current_model():
    config = _current.get()
    return config["model"] if config else settings.LLM_MODEL


def uses_custom_model():
    return _current.get() is not None


def routed_revision(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        from app.services.model_connection_service import snapshot, resolve
        selected = snapshot(kwargs['db'], kwargs.get('model_connection_id'), kwargs['current_user'])
        with model_scope(resolve(kwargs['db'], selected, kwargs['current_user'])):
            return function(*args, **kwargs)
    return wrapped


def routed_generation(function):
    """Resolve credentials inside the worker, with the submitting actor's access."""
    @wraps(function)
    def wrapped(*args, **kwargs):
        from app.db.models import TestCaseGenerationRun, User
        from app.services.model_connection_service import resolve
        db = kwargs.get("db") if "db" in kwargs else args[1]
        run_id = kwargs.get("run_id")
        run = db.get(TestCaseGenerationRun, run_id) if run_id else None
        selected = (run.effective_config or {}).get("model") if run else None
        config = None
        if selected:
            actor = db.get(User, run.created_by)
            if not actor or not actor.is_active:
                raise ValueError("生成任务的用户不存在或已停用")
            config = resolve(db, selected, actor)
        with model_scope(config):
            return function(*args, **kwargs)
    return wrapped


class CompatibleModel:
    def __init__(self, config, schema=None, include_raw=False):
        self.config = config
        self.schema = schema
        self.include_raw = include_raw

    def _invoke_responses(self, client, url, headers, messages):
        payload = {
            'model': self.config['model'], 'input': messages, 'store': False,
            'max_output_tokens': 8192, 'stream': True,
        }
        if self.schema:
            payload['text'] = {'format': {'type': 'json_object'}}
        with client.stream('POST', url + '/responses', headers=headers, json=payload) as response:
            if response.status_code != 200:
                raise ValueError(f'模型服务返回 HTTP {response.status_code}，请检查连接或额度')
            if response.headers.get('content-type', '').startswith('application/json'):
                return json.loads(response.read())
            for line in response.iter_lines():
                if not line.startswith('data:') or line[5:].strip() == '[DONE]':
                    continue
                event = json.loads(line[5:])
                event_type = event.get('type')
                if event_type == 'response.completed':
                    return event['response']
                if event_type in {'response.failed', 'response.incomplete', 'error'}:
                    break
        raise ValueError('Responses 模型响应未完整结束')

    def _response_content(self, data):
        if data.get('status') != 'completed':
            raise ValueError('Responses 模型响应未完整结束')
        parts = [part for item in data.get('output', []) if item.get('type') == 'message'
                 for part in item.get('content', [])]
        if any(part.get('type') == 'refusal' for part in parts):
            raise ValueError('模型拒绝返回任务结果')
        return ''.join(part['text'] for part in parts if part.get('type') == 'output_text')

    def invoke(self, messages):
        payload = {"model": self.config["model"], "messages": [], "max_tokens": 8192, "temperature": 0.2}
        if self.config.get('reasoning_effort'):
            payload['reasoning_effort'] = self.config['reasoning_effort']
        for message in messages:
            role = getattr(message, "type", None) or getattr(message, "name", "human").lower().replace("message", "")
            payload["messages"].append({"role": {"human": "user", "ai": "assistant"}.get(role, role), "content": message.content})
        if self.schema:
            instruction = "Return only a JSON object matching this schema: " + json.dumps(self.schema.model_json_schema(), ensure_ascii=False)
            if payload['messages'] and payload['messages'][0]['role'] == 'system':
                payload['messages'][0]['content'] += '\n' + instruction
            else:
                payload['messages'].insert(0, {'role': 'system', 'content': instruction})
            payload["response_format"] = {"type": "json_object"}
        try:
            # Revalidate on each call; do not follow redirects or ambient proxies.
            from app.services.model_connection_service import upstream_headers, validate_endpoint
            url = validate_endpoint(self.config["base_url"])
            responses = self.config.get('protocol') == 'responses'
            with httpx.Client(timeout=120, follow_redirects=False, trust_env=False) as client:
                headers = upstream_headers(self.config)
                if responses:
                    data = self._invoke_responses(client, url, headers, payload['messages'])
                elif self.config.get('stream'):
                    payload.update(stream=True, stream_options={'include_usage': True})
                    with client.stream('POST', url + '/chat/completions', headers=headers, json=payload) as response:
                        if response.status_code != 200:
                            raise ValueError(f"模型服务返回 HTTP {response.status_code}，请检查连接或额度")
                        parts, usage, finish = [], {}, None
                        for line in response.iter_lines():
                            if not line.startswith('data:'):
                                continue
                            value = line[5:].strip()
                            if value == '[DONE]':
                                break
                            chunk = json.loads(value)
                            usage = chunk.get('usage') or usage
                            if chunk.get('error'):
                                raise ValueError('模型流式响应中断，请重试')
                            for choice in chunk.get('choices', []):
                                if choice.get('index', 0) != 0:
                                    continue
                                parts.append(choice.get('delta', {}).get('content') or '')
                                finish = choice.get('finish_reason') or finish
                        if finish != 'stop':
                            raise ValueError('模型流式响应未完整结束，请重试或调整输出限制')
                        data = {'choices': [{'message': {'content': ''.join(parts)}}], 'usage': usage}
                else:
                    response = client.post(url + '/chat/completions', headers=headers, json=payload)
                    if response.status_code != 200:
                        raise ValueError(f"模型服务返回 HTTP {response.status_code}，请检查连接或额度")
                    data = response.json()
                    if data['choices'][0].get('finish_reason') == 'length':
                        raise ValueError('模型输出达到长度限制，请减少单次任务内容')
            content = self._response_content(data) if responses else data['choices'][0]['message']['content']
            if not isinstance(content, str) or not content.strip():
                raise ValueError("模型未返回有效内容")
            raw = SimpleNamespace(content=content, response_metadata={"token_usage": data.get("usage", {})})
            if not self.schema:
                return raw
            parsed = self.schema.model_validate_json(content)
            return {"parsed": parsed, "raw": raw} if self.include_raw else parsed
        except (httpx.HTTPError, KeyError, IndexError, TypeError, json.JSONDecodeError, ValidationError):
            raise ValueError("模型连接或响应格式异常，请检查接口兼容性") from None


def generation_llm(fallback):
    config = _current.get()
    return CompatibleModel(config) if config else fallback.llm_gen


def structured_llm(fallback, schema, include_raw=False, bounded_reasoning=False):
    config = _current.get()
    # DeepSeek v4 defaults to high reasoning, which can exceed a gateway's
    # non-streaming deadline. Tune only bounded analysis, never other providers.
    tune = (
        bounded_reasoning
        and (not config or config.get('protocol') != 'responses')
        and current_model().lower().startswith(('deepseek-v4', 'deepseek-flash'))
    )
    if config:
        return CompatibleModel({**config, **({'reasoning_effort': 'low', 'stream': True} if tune else {})}, schema, include_raw)
    if tune:
        kwargs = dict(fallback.llm_gen.model_kwargs)
        kwargs['extra_body'] = {**kwargs.get('extra_body', {}), 'reasoning_effort': 'low'}
        # Pydantic v1's .copy() drops excluded fields such as callbacks.
        model = copy(fallback.llm_gen)
        model.streaming = True
        model.model_kwargs = kwargs
        return model.with_structured_output(schema, method='json_mode', include_raw=include_raw)
    return fallback.get_structured_llm(schema, include_raw=include_raw)
