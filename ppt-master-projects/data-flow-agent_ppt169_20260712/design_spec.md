# data-flow-agent - Design Spec

> 数据加工流程 × 多 Agent 协同 — 单页信息图

## I. Project Information

| Item | Value |
| ---- | ----- |
| **Project Name** | data-flow-agent |
| **Canvas Format** | ppt169 (16:9, 1280×720) |
| **Page Count** | 1 |
| **Design Style** | dark-tech |
| **Target Audience** | 技术团队、项目汇报、测试平台相关干系人 |
| **Use Case** | 展示 8 步数据加工流程与 6 Agent 协同关系 |
| **Content Strategy** | 严格遵循源材料结构，8 个流程按原顺序呈现，突出 ReviewerAgent 循环门控 |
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
- **Visual style**: dark-tech
- **Theme**: Dark theme
- **Tone**: tech, professional, modern, innovative

### Color Scheme

| Role | HEX | Purpose |
| ---- | --- | ------- |
| **Background** | `#0B1120` | 页面背景 |
| **Secondary bg** | `#151F32` | 卡片背景 |
| **Primary** | `#3B82F6` | 主色，标题装饰，主节点 |
| **Accent** | `#06B6D4` | 强调色，数据高亮，流动光效 |
| **Secondary accent** | `#8B5CF6` | 次强调，ReviewerAgent 循环标识 |
| **Body text** | `#E2E8F0` | 正文文字 |
| **Secondary text** | `#94A3B8` | 说明文字，Agent 标签 |
| **Tertiary text** | `#64748B` | 辅助信息 |
| **Border/divider** | `#1E293B` | 卡片边框，分隔线 |
| **Success** | `#10B981` | 正向指示 |
| **Warning** | `#F59E0B` | 提示/门控标识 |

### Gradient Scheme

```xml
<linearGradient id="titleGradient" x1="0%" y1="0%" x2="100%" y2="100%">
  <stop offset="0%" stop-color="#3B82F6"/>
  <stop offset="100%" stop-color="#06B6D4"/>
</linearGradient>

<radialGradient id="bgDecor" cx="85%" cy="15%" r="50%">
  <stop offset="0%" stop-color="#3B82F6" stop-opacity="0.12"/>
  <stop offset="100%" stop-color="#3B82F6" stop-opacity="0"/>
</radialGradient>
```

## IV. Typography System

### Font Plan

**Typography direction**: modern CJK sans + monospace tech labels

| Role | Chinese | English | Fallback tail |
| ---- | ------- | ------- | ------------- |
| **Title** | Microsoft YaHei | Arial | sans-serif |
| **Body** | Microsoft YaHei | Arial | sans-serif |
| **Emphasis** | SimHei | Arial Black | sans-serif |
| **Code** | — | Consolas, Courier New | monospace |

**Per-role font stacks**:

- Title: `"Microsoft YaHei", "PingFang SC", Arial, sans-serif`
- Body: `"Microsoft YaHei", "PingFang SC", Arial, sans-serif`
- Emphasis: `SimHei, "Arial Black", sans-serif`
- Code: `Consolas, "Courier New", monospace`

## V. Layout

### Single Page Structure

- **Header**: 标题 + 副标题，居中对齐，位于页面上方 50px 内边距处
- **Main flow**: 8 个流程卡片，按 4+4 两行排列
  - 每卡片：圆角矩形，secondary bg，1px border
  - 卡片内：步骤编号 + 流程名（主标题）+ 负责 Agent（小字）+ 核心动作（更小字）
  - 卡片尺寸：约 230×140 px
  - 卡片间距：水平 20px，垂直 30px
- **Connector arrows**: 卡片之间用发光箭头连接，体现数据流向
  - 第 4→5 个卡片之间换行，用向下箭头
  - 第 6→5 个卡片之间用 ReviewerAgent 循环箭头（虚线 + 发光）
- **Bottom pipeline**: 页面底部展示完整 Agent 流水线，等宽字体，带颜色区分
- **Background**: 深色背景 + 右上角径向渐变光晕 + 微弱网格纹理

### Page Rhythm

- `anchor` — 信息密度高，但保持呼吸感
- 卡片对齐到隐式网格

## VI. Icon

- **Library**: `tabler-outline`
- **Stroke width**: 2
- **Concepts needed**:
  - upload (`upload`)
  - parse/transform (` Transform`) — 如果找不到则使用 `file-text`
  - search/knowledge (`search`)
  - skills (`sparkles`)
  - rules/shield (`shield-check`)
  - generate/brain (`brain`)
  - structure (`list-check`)
  - export/download (`file-export`)
  - loop/refresh (`refresh`)

## VII. Visualization

- 无需复杂图表
- 核心可视化：8 卡片流程图 + Agent 角色颜色编码 + 循环门控箭头

## VIII. Image

- **Acquire Via**: none
- 无 AI 图片、无网络图片、无用户图片
- 纯 SVG 矢量图形，保证 PPTX 导出后仍为可编辑形状

## IX. Outline

### Page 1: 数据加工流程 × 多 Agent 协同

**Title**: 数据加工流程 × 多 Agent 协同
**Subtitle**: 基于 RAG + Skills + Rules + LLM 的测试用例生成平台

**Content blocks**:
1. 8 个流程卡片（按源材料顺序）：
   - 步骤 1：源文档上传 — ParserAgent
   - 步骤 2：测试大纲解析 — ParserAgent
   - 步骤 3：RAG 知识检索 — RetrieverAgent
   - 步骤 4：Skills 专业赋能 — GeneratorAgent
   - 步骤 5：Rules 规则校验 — ReviewerAgent
   - 步骤 6：LLM 智能生成 — GeneratorAgent
   - 步骤 7：结构化输出 — FormatterAgent
   - 步骤 8：Excel 标准导出 — FormatterAgent
2. ReviewerAgent 循环门控标注："最多 2 轮生成-评审循环"
3. 底部 Agent 流水线：ParserAgent → PlannerAgent → RetrieverAgent → GeneratorAgent ↔ ReviewerAgent → FormatterAgent

## X. Speaker Notes

- 本页为信息架构图，用于向技术团队展示平台的数据加工流程
- 强调多 Agent 协同：每个 Agent 各司其职，通过共享 State 传递数据
- 突出 ReviewerAgent 的质量门控作用

## XI. Tech Constraints

- SVG viewBox: 0 0 1280 720
- 所有文字使用 PPT 安全字体（Microsoft YaHei / Arial / Consolas）
- 导出为原生 PPTX，保留可编辑文本框和矢量形状
- 不使用位图，确保缩放无损
