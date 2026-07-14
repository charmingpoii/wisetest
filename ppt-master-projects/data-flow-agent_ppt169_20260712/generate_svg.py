import os

project_path = r"D:\CC\CC-TEST\ppt-master-projects\data-flow-agent_ppt169_20260712"
svg_output_dir = os.path.join(project_path, "svg_output")
os.makedirs(svg_output_dir, exist_ok=True)

svg_path = os.path.join(svg_output_dir, "01_data_flow.svg")

# Data for 8 cards
cards = [
    ("01", "源文档上传", "ParserAgent", "输入准备"),
    ("02", "测试大纲解析", "ParserAgent", "结构化转换"),
    ("03", "RAG 知识检索", "RetrieverAgent", "按需检索"),
    ("04", "Skills 专业赋能", "GeneratorAgent", "提示增强"),
    ("05", "Rules 规则校验", "ReviewerAgent", "硬规则门控"),
    ("06", "LLM 智能生成", "GeneratorAgent", "创造性生成"),
    ("07", "结构化输出", "FormatterAgent", "清洗/去重/落地"),
    ("08", "Excel 标准导出", "FormatterAgent", "标准交付"),
]

# Agent colors (for bottom pipeline)
agent_colors = {
    "ParserAgent": "#3B82F6",
    "PlannerAgent": "#06B6D4",
    "RetrieverAgent": "#6366F1",
    "GeneratorAgent": "#10B981",
    "ReviewerAgent": "#F59E0B",
    "FormatterAgent": "#8B5CF6",
}

# Layout constants
W, H = 1280, 720
card_w, card_h = 230, 130
x_gap, y_gap = 24, 36
start_x = (W - (4 * card_w + 3 * x_gap)) / 2  # center horizontally
start_y = 155
row2_y = start_y + card_h + y_gap

# Colors
bg = "#0B1120"
secondary_bg = "#151F32"
border = "#1E293B"
primary = "#3B82F6"
accent = "#06B6D4"
body_text = "#E2E8F0"
secondary_text = "#94A3B8"
tertiary_text = "#64748B"
warning = "#F59E0B"

svg = f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <radialGradient id="bgGlow" cx="85%" cy="12%" r="55%">
      <stop offset="0%" stop-color="{primary}" stop-opacity="0.14"/>
      <stop offset="60%" stop-color="{primary}" stop-opacity="0.04"/>
      <stop offset="100%" stop-color="{primary}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="titleGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{primary}"/>
      <stop offset="100%" stop-color="{accent}"/>
    </linearGradient>
    <linearGradient id="cardTop" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{primary}" stop-opacity="0.9"/>
      <stop offset="100%" stop-color="{accent}" stop-opacity="0.9"/>
    </linearGradient>
    <filter id="glow" x="-50%" y="-50%" width="200%" height="200%">
      <feGaussianBlur stdDeviation="2.5" result="coloredBlur"/>
      <feMerge>
        <feMergeNode in="coloredBlur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
    <marker id="arrowHead" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto" markerUnits="strokeWidth">
      <path d="M0,0 L10,5 L0,10 Z" fill="{accent}"/>
    </marker>
    <marker id="arrowHeadWarn" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto" markerUnits="strokeWidth">
      <path d="M0,0 L10,5 L0,10 Z" fill="{warning}"/>
    </marker>
    <pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse">
      <path d="M 40 0 L 0 0 0 40" fill="none" stroke="{border}" stroke-width="0.5" stroke-opacity="0.4"/>
    </pattern>
  </defs>

  <rect width="{W}" height="{H}" fill="{bg}"/>
  <rect width="{W}" height="{H}" fill="url(#grid)"/>
  <rect width="{W}" height="{H}" fill="url(#bgGlow)"/>

  <text x="{W/2}" y="62" text-anchor="middle" font-family="Microsoft YaHei, PingFang SC, Arial, sans-serif" font-size="38" font-weight="bold" fill="url(#titleGrad)">数据加工流程 × 多 Agent 协同</text>
  <text x="{W/2}" y="98" text-anchor="middle" font-family="Microsoft YaHei, PingFang SC, Arial, sans-serif" font-size="16" fill="{secondary_text}">基于 RAG + Skills + Rules + LLM 的测试用例生成平台</text>

  <line x1="540" y1="112" x2="740" y2="112" stroke="{primary}" stroke-width="1.5" stroke-opacity="0.5"/>
"""

# Add cards and arrows
for i, (num, title, agent, action) in enumerate(cards):
    row = i // 4
    col = i % 4
    x = start_x + col * (card_w + x_gap)
    y = start_y if row == 0 else row2_y

    svg += f"""  <rect x="{x+2}" y="{y+2}" width="{card_w}" height="{card_h}" rx="10" fill="{bg}" fill-opacity="0.6"/>
  <rect x="{x}" y="{y}" width="{card_w}" height="{card_h}" rx="10" fill="{secondary_bg}" stroke="{border}" stroke-width="1.2"/>
  <rect x="{x}" y="{y}" width="{card_w}" height="5" rx="10" fill="url(#cardTop)"/>
  <rect x="{x}" y="{y+5}" width="{card_w}" height="5" fill="url(#cardTop)" fill-opacity="0.3"/>
  <text x="{x+18}" y="{y+32}" font-family="Consolas, Courier New, monospace" font-size="13" font-weight="bold" fill="{accent}">STEP {num}</text>
  <text x="{x+18}" y="{y+62}" font-family="Microsoft YaHei, PingFang SC, Arial, sans-serif" font-size="19" font-weight="bold" fill="{body_text}">{title}</text>
  <text x="{x+18}" y="{y+88}" font-family="Consolas, Courier New, monospace" font-size="12" font-weight="bold" fill="{agent_colors.get(agent, primary)}">{agent}</text>
  <text x="{x+18}" y="{y+110}" font-family="Microsoft YaHei, PingFang SC, Arial, sans-serif" font-size="12" fill="{tertiary_text}">{action}</text>
"""

# Arrows
for col in range(3):
    x1 = start_x + col * (card_w + x_gap) + card_w
    y1 = start_y + card_h / 2
    x2 = start_x + (col + 1) * (card_w + x_gap)
    svg += f"""  <line x1="{x1+4}" y1="{y1}" x2="{x2-8}" y2="{y1}" stroke="{accent}" stroke-width="2" marker-end="url(#arrowHead)" filter="url(#glow)"/>
"""

# Down arrow from card 4 to card 5
x1 = start_x + 3 * (card_w + x_gap) + card_w / 2
y1 = start_y + card_h
x2 = start_x + 3 * (card_w + x_gap) + card_w / 2
y2 = row2_y
svg += f"""  <line x1="{x1}" y1="{y1+6}" x2="{x2}" y2="{y2-10}" stroke="{accent}" stroke-width="2" marker-end="url(#arrowHead)" filter="url(#glow)"/>
"""

# Row 2 right arrows
for col in range(3):
    x1 = start_x + col * (card_w + x_gap) + card_w
    y1 = row2_y + card_h / 2
    x2 = start_x + (col + 1) * (card_w + x_gap)
    svg += f"""  <line x1="{x1+4}" y1="{y1}" x2="{x2-8}" y2="{y1}" stroke="{accent}" stroke-width="2" marker-end="url(#arrowHead)" filter="url(#glow)"/>
"""

# Reviewer loop
x_start = start_x + 1 * (card_w + x_gap) + card_w / 2
y_start = row2_y + card_h + 12
x_end = start_x + 0 * (card_w + x_gap) + card_w / 2
svg += f"""  <path d="M {x_start} {y_start} L {x_start} {y_start+18} L {x_end} {y_start+18} L {x_end} {y_start}" fill="none" stroke="{warning}" stroke-width="2" stroke-dasharray="6,4" marker-end="url(#arrowHeadWarn)" filter="url(#glow)"/>
"""

loop_label_x = (start_x + 0.5 * (card_w + x_gap) + card_w/2 + start_x + 1 * (card_w + x_gap) + card_w/2) / 2
loop_label_y = y_start + 30
svg += f"""  <rect x="{loop_label_x-92}" y="{loop_label_y-12}" width="184" height="22" rx="11" fill="{warning}" fill-opacity="0.12" stroke="{warning}" stroke-width="1" stroke-opacity="0.6"/>
  <text x="{loop_label_x}" y="{loop_label_y+4}" text-anchor="middle" font-family="Microsoft YaHei, PingFang SC, Arial, sans-serif" font-size="11" font-weight="bold" fill="{warning}">ReviewerAgent · 最多 2 轮循环</text>
"""

# Bottom pipeline
pipeline_y = 635
segments = [
    ("ParserAgent", agent_colors["ParserAgent"]),
    (" → ", tertiary_text),
    ("PlannerAgent", agent_colors["PlannerAgent"]),
    (" → ", tertiary_text),
    ("RetrieverAgent", agent_colors["RetrieverAgent"]),
    (" → ", tertiary_text),
    ("GeneratorAgent", agent_colors["GeneratorAgent"]),
    (" ↔ ", tertiary_text),
    ("ReviewerAgent", agent_colors["ReviewerAgent"]),
    (" → ", tertiary_text),
    ("FormatterAgent", agent_colors["FormatterAgent"]),
]

svg += f"""  <rect x="{W/2 - 400}" y="{pipeline_y - 28}" width="800" height="46" rx="23" fill="{secondary_bg}" stroke="{border}" stroke-width="1"/>
"""

current_x = W / 2 - 380
for text, color in segments:
    svg += f"""  <text x="{current_x}" y="{pipeline_y}" font-family="Consolas, Courier New, monospace" font-size="15" font-weight="bold" fill="{color}">{text}</text>
"""
    current_x += len(text) * 9.5

svg += f"""  <text x="{W - 40}" y="{H - 18}" text-anchor="end" font-family="Consolas, Courier New, monospace" font-size="10" fill="{tertiary_text}">WiseTest · AI 测试平台</text>
"""

svg += "</svg>"

with open(svg_path, "w", encoding="utf-8") as f:
    f.write(svg)

print(f"SVG saved: {svg_path}")
print(f"Size: {len(svg)} chars")
