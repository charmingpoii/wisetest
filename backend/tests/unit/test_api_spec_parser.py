import json

import pytest

from app.services.api_spec_parser import ApiSpecError, parse_api_document


def test_openapi_yaml_refs_composition_servers_examples_and_multipart(tmp_path):
    path = tmp_path / "openapi.yaml"
    path.write_text(
        """
openapi: 3.1.0
info: {title: Upload API, version: '1'}
servers:
  - url: https://{tenant}.example.test
    variables: {tenant: {default: sandbox}}
components:
  schemas:
    Base: {type: object, properties: {id: {type: integer, example: 3}}}
    Upload:
      allOf:
        - {$ref: '#/components/schemas/Base'}
        - {type: object, properties: {name: {type: string}}}
  securitySchemes:
    apiKey: {type: apiKey, in: header, name: X-API-Key}
paths:
  /uploads/{uploadId}:
    post:
      operationId: uploadFile
      tags: [Uploads]
      parameters:
        - {name: uploadId, in: path, required: true, schema: {type: integer}}
      requestBody:
        content:
          multipart/form-data:
            schema: {$ref: '#/components/schemas/Upload'}
      responses:
        '201':
          description: created
          content:
            application/json:
              example: {id: 3}
""",
        encoding="utf-8",
    )
    parsed = parse_api_document(str(path))
    operation = parsed["operations"][0]
    assert parsed["document_type"] == "openapi"
    assert parsed["auth_schemes"][0]["parameter_name"] == "X-API-Key"
    assert operation["group"] == "Uploads"
    assert operation["operation_id"] == "uploadFile"
    assert "tenant" in operation["variables"]
    assert operation["request_body"]["content"]["multipart/form-data"]["schema"]["allOf"]
    assert {"id": 3} in operation["examples"]


def test_postman_folders_variables_auth_body_and_ignored_scripts(tmp_path):
    collection = {
        "info": {"name": "Orders", "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
        "variable": [{"key": "baseUrl", "value": "https://example.test"}],
        "auth": {"type": "bearer", "bearer": [{"key": "token", "value": "{{token}}"}]},
        "item": [
            {
                "name": "Orders",
                "item": [
                    {
                        "name": "Create order",
                        "event": [{"listen": "test", "script": {"exec": ["pm.test('ok')"]}}],
                        "request": {
                            "method": "POST",
                            "header": [{"key": "X-Trace", "value": "{{traceId}}"}],
                            "url": {"raw": "{{baseUrl}}/orders?dryRun=true", "path": ["orders"], "query": [{"key": "dryRun", "value": "true"}]},
                            "body": {"mode": "raw", "raw": "{\"sku\": \"A-1\"}"},
                        },
                    }
                ],
            }
        ],
    }
    path = tmp_path / "collection.json"
    path.write_text(json.dumps(collection), encoding="utf-8")
    parsed = parse_api_document(str(path))
    operation = parsed["operations"][0]
    assert parsed["document_type"] == "postman"
    assert operation["group"] == "Orders"
    assert operation["auth"][0]["type"] == "bearer"
    assert any(item["in"] == "query" for item in operation["parameters"])
    assert any(item["code"] == "postman_script_ignored" for item in parsed["warnings"])


def test_rejects_openapi_2_and_external_refs(tmp_path):
    swagger = tmp_path / "swagger.json"
    swagger.write_text(json.dumps({"swagger": "2.0", "paths": {}}), encoding="utf-8")
    with pytest.raises(ApiSpecError):
        parse_api_document(str(swagger))
