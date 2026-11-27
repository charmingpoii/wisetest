from unittest.mock import patch
from types import SimpleNamespace

from app.db.models import ModelConnection


def test_model_connection_lifecycle_has_no_secret(authorized_client, db_session):
    payload = {'name': 'Personal', 'base_url': 'https://example.com/v1', 'model': 'custom', 'api_key': 'secret-test-key'}
    with patch('app.api.model_connections.validate_endpoint', return_value=payload['base_url']):
        response = authorized_client.post('/model-connections', json=payload)
        assert response.status_code == 200, response.text
        item = response.json()['data']
        assert 'secret-test-key' not in response.text
        assert item['verified'] is False
        assert item['protocol'] == 'chat_completions'
        row = db_session.get(ModelConnection, item['id'])
        assert row.api_key_encrypted != payload['api_key']
        with patch('app.api.model_connections.CompatibleModel.invoke', return_value=SimpleNamespace(ok=True)):
            assert authorized_client.post(f"/model-connections/{item['id']}/check").status_code == 200
        listing = authorized_client.get('/model-connections').json()['data']
        assert listing['items'][0]['verified'] is True
        assert 'secret-test-key' not in str(listing)
        payload['api_key'] = ''
        payload['protocol'] = 'responses'
        before = row.api_key_encrypted
        changed = authorized_client.put(f"/model-connections/{item['id']}", json=payload).json()['data']
        assert changed['verified'] is False
        assert changed['revision'] == 2
        assert changed['protocol'] == 'responses'
        db_session.refresh(row)
        assert row.api_key_encrypted == before


def test_model_headers_are_encrypted_and_used_for_discovery(authorized_client, db_session):
    payload = {
        'name': 'Gateway', 'base_url': 'https://example.com/v1', 'model': 'chosen-model',
        'api_key': 'private-key', 'request_headers': [
            {'name': 'X-OpenAI-Actor-Authorization', 'value': 'extension-token'},
        ],
    }
    with patch('app.api.model_connections.validate_endpoint', return_value=payload['base_url']):
        created = authorized_client.post('/model-connections', json=payload)
    assert created.status_code == 200, created.text
    item = db_session.get(ModelConnection, created.json()['data']['id'])
    assert item.api_key_encrypted != payload['api_key']
    assert item.request_headers_encrypted
    assert 'extension-token' not in item.request_headers_encrypted
    assert 'extension-token' not in created.text
    with patch(
        'app.api.model_connections.discover_models',
        return_value=['available-model', 'second-model'],
    ) as discover:
        result = authorized_client.post('/model-connections/discover', json={
            'connection_id': item.id, 'base_url': payload['base_url'],
        })
    assert result.status_code == 200
    assert result.json()['data']['models'] == ['available-model', 'second-model']
    assert discover.call_args.args[1] == {
        'api_key': payload['api_key'],
        'request_headers': {'x-openai-actor-authorization': 'extension-token'},
    }
    credentials = discover.call_args.args[1]
    assert authorized_client.post(
        '/model-connections/discover',
        json={
            'base_url': payload['base_url'],
            'api_key': payload['api_key'],
            'request_headers': [{'name': 'Authorization', 'value': 'overwrite'}],
        },
    ).status_code == 400


def test_discovery_requires_key_for_new_provider(authorized_client):
    response = authorized_client.post('/model-connections/discover', json={
        'base_url': 'https://example.com/v1',
    })
    assert response.status_code == 400
    assert 'API Key' in response.text
