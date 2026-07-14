# RAG 评测数据集

本目录存放用于 RAG 检索质量评测的标注数据集，格式遵循 `backend/app/evaluation/schemas.py` 中的 `EvalDataset` 定义。

## 数据集格式

```json
{
  "name": "数据集名称",
  "version": "1.0",
  "description": "数据集描述",
  "document_ids": [1, 2],
  "queries": [
    {
      "query": "测试人员的检索问题",
      "relevant_chunks": [
        { "chunk_id": "1_0" },
        { "content_substring": "相关 chunk 中的关键片段" }
      ],
      "metadata": { "module": "登录模块", "test_type": "功能测试" }
    }
  ]
}
```

### 字段说明

- `name`：数据集唯一标识。
- `version`：数据集版本。
- `document_ids`：参与评测的文档 ID 列表，检索时会按这些文档过滤。
- `queries`：评测问题列表。
  - `query`：检索查询。
  - `relevant_chunks`：相关 chunk 列表，支持两种匹配方式：
    - `chunk_id`：精确匹配 chunk ID（格式为 `{document_id}_{index}`）。
    - `content_substring`：内容子串匹配，只要 retrieved chunk 包含该子串即视为相关。
  - `metadata`：可选的元数据，用于后续分组分析。

## 如何构建真实数据集

1. **上传文档**：在「文档管理」中上传 PRD、接口文档、设计文档等，记录生成的 `document_id`。
2. **等待索引完成**：文档解析分块后，每个 chunk 的 ID 为 `{document_id}_{index}`。
3. **编写查询**：基于文档内容编写 50-100 条测试人员可能提出的查询。
4. **标注相关 chunk**：对每个查询，找出最相关的 1-5 个 chunk，记录其 `chunk_id` 或关键内容子串。
5. **保存为 JSON**：按上述格式保存到本目录。

## 运行评测

```bash
cd backend
python scripts/evaluate_rag.py \
    --dataset data/eval_datasets/your-dataset.json \
    --strategies dense dense_rerank hybrid \
    --k 1 3 5 10 \
    --output results/eval_report.json \
    --markdown results/eval_report.md
```

## 现有数据集

| 文件名 | 说明 | 状态 |
|---|---|---|
| `sample-login-system.json` | 登录系统示例数据集，仅作格式参考 | 模板，需替换真实 document_ids / chunk_id |

## 注意事项

- 评测前请确保文档已完成索引，且 Chroma 向量库可访问。
- `document_ids` 必须与数据库中的 `documents.id` 一致。
- 建议每个数据集覆盖不同测试类型（功能、异常、安全、性能），以便分析检索策略在不同场景下的表现。
