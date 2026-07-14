# data-flow-agent-v2 - Design Spec

> 数据加工流程 × 多 Agent 协同 — 3 页详细展开版，风格与原 PPT 保持一致

## I. Project Information

| Item | Value |
| ---- | ----- |
| **Project Name** | data-flow-agent-v2 |
| **Canvas Format** | ppt169 (16:9, 1280×720) |
| **Page Count** | 3 |
| **Design Style** | 与原 PPT 一致的简洁商务科技风 |
| **Target Audience** | 技术团队、项目汇报、测试平台相关干系人 |
| **Use Case** | 详细展示 8 步数据加工流程与 6 Agent 协同关系 |
| **Content Strategy** | 严格遵循源材料，第一页概览，后两页每页 4 个流程详细展开 |
| **Created Date** | 2026-07-12 |

## II. Canvas Specification

| Property | Value |
| -------- | ----- |
| **Format** | ppt169 |
| **Dimensions** | 1280×720 px |
| **viewBox** | `0 0 1280 720` |
| **Margins** | 左右 60px，上下 50px |
| **Content Area** | 1160×620 px |

## III. Visual Theme

### Theme Style

- **Mode**: briefing
- **Visual style**: swiss-minimal（与原 PPT 一致的简洁网格、清晰层级）
- **Theme**: Light theme
- **Tone**: professional, modern, tech, clean

### Color Scheme

| Role | HEX | Purpose |
| ---- | --- | ------- |
| **Background** | `#FFFFFF` | 页面背景，与原 PPT 一致 |
| **Secondary bg** | `#F5F7FA` | 卡片背景、区块底色 |
| **Primary** | `#195FEF` | 主色，标题装饰、重点强调、流程箭头 |
| **Accent** | `#ED7D31` | 强调色，ReviewerAgent 循环、警示标识 |
| **Secondary accent** | `#4472C4` | 次强调，Agent 标签颜色 |
| **Body text** | `#1A1A1A` | 正文文字 |
| **Secondary text** | `#555555` | 说明文字、Agent 名称 |
| **Tertiary text** | `#777777` | 辅助信息、步骤编号 |
| **Border/divider** | `#E0E0E0` | 卡片边框、分隔线 |
| **Success** | `#70AD47` | 正向指示 |
| **Warning** | `#ED7D31` | 提示/门控标识 |

### Gradient Scheme

```xml
<linearGradient id="titleGradient" x1="0%" y1="0%" x2="100%" y2="0%">
  <stop offset="0%" stop-color="#195FEF"/>
  <stop offset="100%" stop-color="#4472C4"/>
</linearGradient>
```

## IV. Typography System

### Font Plan

**Typography direction**: modern CJK sans + clean Latin sans，与原 PPT 的 MiSans 风格一致，但使用 PPT 安全字体

| Role | Chinese | English | Fallback tail |
| ---- | ------- | ------- | ------------- |
| **Title** | Microsoft YaHei | Calibri | sans-serif |
| **Body** | Microsoft YaHei | Calibri | sans-serif |
| **Emphasis** | SimHei | Calibri Bold | sans-serif |
| **Code** | — | Consolas, Courier New | monospace |

**Per-role font stacks**:

- Title: `"Microsoft YaHei", "PingFang SC", Calibri, sans-serif`
- Body: `"Microsoft YaHei", "PingFang SC", Calibri, sans-serif`
- Emphasis: `SimHei, "Microsoft YaHei", Calibri, sans-serif`
- Code: `Consolas, "Courier New", monospace`

## V. Layout

### Page 1: 整体流程概览

- **Header**：标题 + 副标题，居左或居中，蓝色主标题
- **Main flow**：8 个流程卡片，按 4+4 两行排列
  - 每卡片：圆角矩形，白色背景，左侧 4px 蓝色竖条，轻微阴影
  - 卡片内：步骤编号 + 流程名 + 负责 Agent
  - 卡片尺寸：约 230×110 px
- **Connector arrows**：卡片之间用蓝色箭头连接，第 6→5 用橙色虚线循环箭头
- **Bottom pipeline**：页面底部展示完整 Agent 流水线

### Page 2-3: 流程详解

- **Header**：页面标题
- **2×2 grid**：4 个详细卡片，每卡片包含：
  - 顶部：步骤编号 + 流程名 + 负责 Agent（带颜色标签）
  - 中部：输入 / 处理 / 输出 三行信息
  - 底部：协作价值一句话
- 卡片尺寸：约 520×250 px
- 卡片间间距：30px

### Page Rhythm

- `anchor` — 信息密度高但整齐

## VI. Icon

- **Library**: tabler-outline
- **Stroke width**: 1.5
- **Concepts needed**:
  - upload
  - file-text
  - search
  - sparkles
  - shield-check
  - brain
  - list-check
  - file-export
  - refresh
  - arrow-right

## VII. Visualization

- 无需复杂图表
- 核心可视化：流程卡片、连接箭头、Agent 流水线

## VIII. Image

- **Acquire Via**: none
- 无 AI 图片、无网络图片、无用户图片
- 纯 SVG 矢量图形，保证 PPTX 导出后仍为可编辑形状

## IX. Outline

### Page 1: 数据加工流程 × 多 Agent 协同

**Title**: 数据加工流程 × 多 Agent 协同
**Subtitle**: 基于 RAG + Skills + Rules + LLM 的测试用例生成平台

**Content blocks**:
1. 8 个流程卡片：源文档上传、测试大纲解析、RAG 知识检索、Skills 专业赋能、Rules 规则校验、LLM 智能生成、结构化输出、Excel 标准导出
2. ReviewerAgent 循环门控标注
3. 底部 Agent 流水线

### Page 2: 前半段：输入解析与知识增强

**Title**: 数据加工前半段：输入解析与知识增强

**Content blocks**:
1. 源文档上传（ParserAgent）
2. 测试大纲解析（ParserAgent）
3. RAG 知识检索（RetrieverAgent）
4. Skills 专业赋能（GeneratorAgent）

### Page 3: 后半段：生成、校验与交付

**Title**: 数据加工后半段：生成、校验与交付

**Content blocks**:
1. Rules 规则校验（ReviewerAgent）
2. LLM 智能生成（GeneratorAgent）
3. 结构化输出（FormatterAgent）
4. Excel 标准导出（FormatterAgent）

## X. Speaker Notes

- 三页分别用于概览、前半段详解、后半段详解
- 强调多 Agent 协同和 ReviewerAgent 循环门控

## XI. Tech Constraints

- SVG viewBox: 0 0 1280 720
- 所有文字使用 PPT 安全字体
- 导出为原生 PPTX，保留可编辑文本框和矢量形状
- 与原 PPT 视觉风格保持一致
