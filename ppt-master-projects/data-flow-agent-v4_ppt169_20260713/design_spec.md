# data-flow-agent-v3 - Design Spec

> 数据加工流程 × 多 Agent 协同 — 9 流程版（Parser/Formatter 作为输入/输出处理模块，不作为 Agent）

## I. Project Information

| Item | Value |
| ---- | ----- |
| **Project Name** | data-flow-agent-v3 |
| **Canvas Format** | ppt169 (16:9, 1280×720) |
| **Page Count** | 4 |
| **Design Style** | 与 v2 / 原 PPT 一致的简洁商务科技风 |
| **Target Audience** | 技术团队、项目汇报、测试平台相关干系人 |
| **Use Case** | 展示 9 步数据加工流程与 4 个核心 Agent 的协同关系 |
| **Content Strategy** | 严格遵循源材料，第一页总览，后三页每页 3 个流程详细展开 |
| **Created Date** | 2026-07-13 |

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
- **Visual style**: swiss-minimal
- **Theme**: Light theme
- **Tone**: professional, modern, tech, clean

### Color Scheme

| Role | HEX | Purpose |
| ---- | --- | ------- |
| **Background** | `#FFFFFF` | 页面背景 |
| **Secondary bg** | `#F5F7FA` | 卡片背景、流水线底栏 |
| **Primary** | `#195FEF` | 主色，标题、箭头、模块标签 |
| **Accent** | `#ED7D31` | 强调色，ReviewerAgent 循环 |
| **Secondary accent** | `#4472C4` | 次强调 |
| **Body text** | `#1A1A1A` | 正文文字 |
| **Secondary text** | `#555555` | 说明文字 |
| **Tertiary text** | `#777777` | 辅助信息、步骤编号 |
| **Border/divider** | `#E0E0E0` | 卡片边框 |
| **Module label** | `#64748B` | 非 Agent 模块标签底色/文字 |
| **Agent label** | varied | Agent 彩色标签 |
| **Success** | `#70AD47` | 正向指示 |
| **Warning** | `#ED7D31` | 提示/门控标识 |

### Gradient Scheme

```xml
<linearGradient id="titleGrad" x1="0%" y1="0%" x2="100%" y2="0%">
  <stop offset="0%" stop-color="#195FEF"/>
  <stop offset="100%" stop-color="#4472C4"/>
</linearGradient>
```

## IV. Typography System

### Font Plan

- Title: `"Microsoft YaHei", "PingFang SC", Calibri, sans-serif`
- Body: `"Microsoft YaHei", "PingFang SC", Calibri, sans-serif`
- Code/Agent: `Consolas, "Courier New", monospace`
- Module: `"Microsoft YaHei", "PingFang SC", Calibri, sans-serif`

## V. Layout

### Page 1: 9 流程总览

- 标题 + 副标题
- 9 个流程卡片：3 行 × 3 列，或 5+4 两行
- 卡片区分：
  - 输入/输出处理模块：灰色左侧竖条 + 灰色标签
  - Agent：彩色左侧竖条 + 彩色标签
- 卡片间箭头连接
- 底部流水线

### Page 2-4: 流程详解

- 每页 3 个详细卡片
- 每个卡片包含：步骤编号、流程名、负责模块/Agent、输入、处理、输出、协作价值

## VI. Icon

- Library: tabler-outline
- Stroke width: 1.5

## VII. Visualization

- 流程图、连接箭头、循环标注

## VIII. Image

- none

## IX. Outline

### Page 1: 数据加工流程 × 多 Agent 协同

总览 9 个流程 + 底部流水线

### Page 2: 输入解析与策略规划

01 源文档上传、02 测试大纲解析、03 生成策略规划

### Page 3: 知识增强与智能生成

04 RAG 知识检索、05 Skills 专业赋能、06 LLM 智能生成

### Page 4: 校验与交付

07 Rules 规则校验、08 结构化输出、09 Excel 标准导出

## X. Speaker Notes

4 页分别对应总览、前半段输入、中段生成、后半段交付

## XI. Tech Constraints

- SVG viewBox: 0 0 1280 720
- PPT 安全字体
- 原生 PPTX 导出，可编辑
