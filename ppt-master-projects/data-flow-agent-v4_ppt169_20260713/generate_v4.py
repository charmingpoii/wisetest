import os

project_path = r"D:\CC\CC-TEST\ppt-master-projects\data-flow-agent-v4_ppt169_20260713"
svg_output_dir = os.path.join(project_path, "svg_output")
os.makedirs(svg_output_dir, exist_ok=True)

# Colors
bg = "#FFFFFF"
secondary_bg = "#F5F7FA"
primary = "#195FEF"
accent = "#ED7D31"
secondary_accent = "#4472C4"
body_text = "#1A1A1A"
secondary_text = "#555555"
tertiary_text = "#777777"
border = "#E0E0E0"
module_label = "#64748B"
success = "#70AD47"
warning = "#ED7D31"

W, H = 1280, 720

agent_colors = {
    "PlannerAgent": "#06B6D4",
    "RetrieverAgent": "#6366F1",
    "GeneratorAgent": success,
    "ReviewerAgent": warning,
}

# 9 processes overview
cards_p1 = [
    ("01", "源文档上传", "输入处理", False),
    ("02", "测试大纲解析", "输入处理", False),
    ("03", "生成策略规划", "PlannerAgent", True),
    ("04", "RAG 知识检索", "RetrieverAgent", True),
    ("05", "Skills 专业赋能", "GeneratorAgent", True),
    ("06", "LLM 智能生成", "GeneratorAgent", True),
    ("07", "Rules 规则校验", "ReviewerAgent", True),
    ("08", "结构化输出", "输出处理", False),
    ("09", "Excel 标准导出", "输出处理", False),
]

# Detailed data with business-friendly process descriptions
details = [
    {
        "num": "01", "title": "源文档上传", "role": "输入处理", "is_agent": False,
        "input": "用户上传测试需求文档",
        "process": "系统自动接收并登记文件，安排后续处理任务",
        "output": "文档进入系统等待解析",
        "value": "让各种格式的需求文档都能统一进入平台"
    },
    {
        "num": "02", "title": "测试大纲解析", "role": "输入处理", "is_agent": False,
        "input": "上一步上传的需求文档",
        "process": "自动识别文档内容，把测试需求整理成标准清单",
        "output": "结构化的测试场景列表",
        "value": "让机器能读懂人写的需求，为后续 AI 处理做准备"
    },
    {
        "num": "03", "title": "生成策略规划", "role": "PlannerAgent", "is_agent": True,
        "input": "整理好的测试场景",
        "process": "AI 规划每个场景要写几条用例、重点覆盖哪些方面、优先级如何",
        "output": "每个场景的生成计划",
        "value": "先定策略再生成，避免用例数量和质量失控"
    },
    {
        "num": "04", "title": "RAG 知识检索", "role": "RetrieverAgent", "is_agent": True,
        "input": "需要补充业务知识的场景",
        "process": "从知识库中查找相关业务文档和规则，给 AI 做参考",
        "output": "每个场景对应的业务背景资料",
        "value": "让 AI 生成用例时有据可依，减少凭空编造"
    },
    {
        "num": "05", "title": "Skills 专业赋能", "role": "GeneratorAgent", "is_agent": True,
        "input": "用户选中的测试专家经验模板",
        "process": "把专家总结的测试方法和规范告诉 AI，让 AI 按专业方式思考",
        "output": "带有专家经验的生成指引",
        "value": "把资深测试人员的经验沉淀下来，复用到每次生成"
    },
    {
        "num": "06", "title": "LLM 智能生成", "role": "GeneratorAgent", "is_agent": True,
        "input": "场景、计划、业务知识、专家经验、规则约束",
        "process": "AI 综合所有信息，自动写出一条条测试用例",
        "output": "初版测试用例集合",
        "value": "替代人工逐条编写，大幅提升用例产出效率"
    },
    {
        "num": "07", "title": "Rules 规则校验", "role": "ReviewerAgent", "is_agent": True,
        "input": "AI 生成的测试用例",
        "process": "自动检查用例是否合规、是否完整，发现问题让 AI 重新修改",
        "output": "通过质检的用例 + 修改建议",
        "value": "像测试评审人一样把关，保证用例质量"
    },
    {
        "num": "08", "title": "结构化输出", "role": "输出处理", "is_agent": False,
        "input": "通过校验的测试用例",
        "process": "去除重复、整理格式、存入系统，并标记可信度",
        "output": "规范的用例数据",
        "value": "让生成的结果变成可管理、可追溯的资产"
    },
    {
        "num": "09", "title": "Excel 标准导出", "role": "输出处理", "is_agent": False,
        "input": "整理好的规范用例",
        "process": "按企业统一格式导出成 Excel 表格",
        "output": "可直接使用的测试用例文件",
        "value": "对接现有测试工作流程，直接交付给测试团队"
    },
]


def svg_header():
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="titleGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{primary}"/>
      <stop offset="100%" stop-color="{secondary_accent}"/>
    </linearGradient>
    <filter id="cardShadow" x="-20%" y="-20%" width="140%" height="140%">
      <feDropShadow dx="0" dy="2" stdDeviation="4" flood-color="#000000" flood-opacity="0.08"/>
    </filter>
    <marker id="arrowHead" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto" markerUnits="strokeWidth">
      <path d="M0,0 L10,5 L0,10 Z" fill="{primary}"/>
    </marker>
    <marker id="arrowHeadWarn" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto" markerUnits="strokeWidth">
      <path d="M0,0 L10,5 L0,10 Z" fill="{warning}"/>
    </marker>
  </defs>
  <rect width="{W}" height="{H}" fill="{bg}"/>
"""


def svg_footer():
    return "</svg>"


def add_title(svg, title, subtitle=None):
    svg += f"""  <text x="80" y="65" font-family="Microsoft YaHei, PingFang SC, Calibri, sans-serif" font-size="32" font-weight="bold" fill="url(#titleGrad)">{title}</text>
"""
    if subtitle:
        svg += f"""  <text x="80" y="95" font-family="Microsoft YaHei, PingFang SC, Calibri, sans-serif" font-size="14" fill="{secondary_text}">{subtitle}</text>
"""
    svg += f"""  <line x1="80" y1="108" x2="200" y2="108" stroke="{primary}" stroke-width="3"/>
"""
    return svg


# ============== PAGE 1: Overview ==============
svg1 = svg_header()
svg1 = add_title(svg1, "数据加工流程 × 多 Agent 协同", "基于 RAG + Skills + Rules + LLM 的测试用例生成平台")

# 3x3 grid of cards
card_w, card_h = 320, 92
x_gap, y_gap = 24, 22
start_x = (W - (3 * card_w + 2 * x_gap)) / 2
start_y = 145

for i, (num, title, role, is_agent) in enumerate(cards_p1):
    row = i // 3
    col = i % 3
    x = start_x + col * (card_w + x_gap)
    y = start_y + row * (card_h + y_gap)
    color = agent_colors.get(role, primary) if is_agent else module_label

    svg1 += f"""  <rect x="{x+1}" y="{y+2}" width="{card_w}" height="{card_h}" rx="8" fill="{bg}" filter="url(#cardShadow)"/>
  <rect x="{x}" y="{y}" width="{card_w}" height="{card_h}" rx="8" fill="{bg}" stroke="{border}" stroke-width="1"/>
  <rect x="{x}" y="{y}" width="5" height="{card_h}" rx="8" fill="{color}"/>
  <text x="{x+18}" y="{y+26}" font-family="Consolas, Courier New, monospace" font-size="11" font-weight="bold" fill="{tertiary_text}">STEP {num}</text>
  <text x="{x+18}" y="{y+52}" font-family="Microsoft YaHei, PingFang SC, Calibri, sans-serif" font-size="17" font-weight="bold" fill="{body_text}">{title}</text>
  <text x="{x+18}" y="{y+76}" font-family="{'Consolas, Courier New, monospace' if is_agent else 'Microsoft YaHei, PingFang SC, Calibri, sans-serif'}" font-size="12" font-weight="bold" fill="{color}">{role}{' Agent' if is_agent else ' 模块'}</text>
"""

# Arrows within rows
for row in range(3):
    y = start_y + row * (card_h + y_gap) + card_h / 2
    for col in range(2):
        x1 = start_x + col * (card_w + x_gap) + card_w
        x2 = start_x + (col + 1) * (card_w + x_gap)
        svg1 += f"""  <line x1="{x1+3}" y1="{y}" x2="{x2-8}" y2="{y}" stroke="{primary}" stroke-width="2" marker-end="url(#arrowHead)"/>
"""

# Down arrows between rows
for col in range(3):
    x = start_x + col * (card_w + x_gap) + card_w / 2
    y1 = start_y + card_h
    y2 = start_y + card_h + y_gap
    svg1 += f"""  <line x1="{x}" y1="{y1+4}" x2="{x}" y2="{y2-8}" stroke="{primary}" stroke-width="2" marker-end="url(#arrowHead)"/>
"""

# Reviewer loop
x_start = start_x + 2 * (card_w + x_gap) + card_w / 2
y_start = start_y + 1 * (card_h + y_gap) + card_h + 6
x_end = start_x + 0 * (card_w + x_gap) + card_w / 2
svg1 += f"""  <path d="M {x_start} {y_start} L {x_start} {y_start+12} L {x_end} {y_start+12} L {x_end} {y_start}" fill="none" stroke="{warning}" stroke-width="2" stroke-dasharray="5,3" marker-end="url(#arrowHeadWarn)"/>
"""
loop_label_x = (x_start + x_end) / 2
loop_label_y = y_start + 22
svg1 += f"""  <rect x="{loop_label_x-92}" y="{loop_label_y-10}" width="184" height="20" rx="10" fill="{warning}" fill-opacity="0.1" stroke="{warning}" stroke-width="1" stroke-opacity="0.7"/>
  <text x="{loop_label_x}" y="{loop_label_y+4}" text-anchor="middle" font-family="Microsoft YaHei, PingFang SC, Calibri, sans-serif" font-size="10" font-weight="bold" fill="{warning}">ReviewerAgent · 最多 2 轮循环</text>
"""

# Bottom pipeline
pipeline_y = 655
pipeline_segments = [
    ("输入处理", module_label),
    (" → ", tertiary_text),
    ("PlannerAgent", agent_colors["PlannerAgent"]),
    (" → ", tertiary_text),
    ("RetrieverAgent", agent_colors["RetrieverAgent"]),
    (" → ", tertiary_text),
    ("GeneratorAgent", agent_colors["GeneratorAgent"]),
    (" ↔ ", tertiary_text),
    ("ReviewerAgent", agent_colors["ReviewerAgent"]),
    (" → ", tertiary_text),
    ("输出处理", module_label),
]
svg1 += f"""  <rect x="{W/2 - 385}" y="{pipeline_y - 24}" width="770" height="40" rx="20" fill="{secondary_bg}" stroke="{border}" stroke-width="1"/>
"""
current_x = W / 2 - 368
for text, color in pipeline_segments:
    svg1 += f"""  <text x="{current_x}" y="{pipeline_y}" font-family="Consolas, Courier New, monospace" font-size="13" font-weight="bold" fill="{color}">{text}</text>
"""
    current_x += len(text) * 8.5

svg1 += f"""  <text x="{W - 50}" y="{H - 18}" text-anchor="end" font-family="Consolas, Courier New, monospace" font-size="10" fill="{tertiary_text}">WiseTest · AI 测试平台</text>
"""
svg1 += svg_footer()


# ============== DETAIL PAGES ==============
def wrap_text(text, max_chars=42):
    if len(text) <= max_chars:
        return [text]
    lines = []
    while text:
        if len(text) <= max_chars:
            lines.append(text)
            break
        idx = text.rfind(' ', 0, max_chars)
        if idx == -1:
            idx = max_chars
        lines.append(text[:idx])
        text = text[idx:].lstrip()
    return lines


def make_detail_page(page_num, page_title, page_details):
    svg = svg_header()
    svg = add_title(svg, page_title)

    card_w, card_h = 360, 220
    x_gap, y_gap = 28, 24
    start_x = (W - (3 * card_w + 2 * x_gap)) / 2
    start_y = 145

    for i, d in enumerate(page_details):
        col = i % 3
        x = start_x + col * (card_w + x_gap)
        y = start_y
        color = agent_colors.get(d["role"], primary) if d["is_agent"] else module_label

        svg += f"""  <rect x="{x+1}" y="{y+2}" width="{card_w}" height="{card_h}" rx="10" fill="{bg}" filter="url(#cardShadow)"/>
  <rect x="{x}" y="{y}" width="{card_w}" height="{card_h}" rx="10" fill="{bg}" stroke="{border}" stroke-width="1"/>
  <rect x="{x}" y="{y}" width="6" height="{card_h}" rx="10" fill="{color}"/>
"""

        # Step badge
        svg += f"""  <rect x="{x+22}" y="{y+16}" width="46" height="20" rx="10" fill="{color}" fill-opacity="0.12"/>
  <text x="{x+45}" y="{y+30}" text-anchor="middle" font-family="Consolas, Courier New, monospace" font-size="11" font-weight="bold" fill="{color}">STEP {d['num']}</text>
"""
        # Title
        svg += f"""  <text x="{x+82}" y="{y+32}" font-family="Microsoft YaHei, PingFang SC, Calibri, sans-serif" font-size="18" font-weight="bold" fill="{body_text}">{d['title']}</text>
"""
        # Role badge
        badge_w = 110 if d["is_agent"] else 90
        badge_x = x + card_w - badge_w - 16
        svg += f"""  <rect x="{badge_x}" y="{y+16}" width="{badge_w}" height="22" rx="11" fill="{color}" fill-opacity="0.1" stroke="{color}" stroke-width="1" stroke-opacity="0.5"/>
  <text x="{badge_x + badge_w/2}" y="{y+31}" text-anchor="middle" font-family="{'Consolas, Courier New, monospace' if d['is_agent'] else 'Microsoft YaHei, PingFang SC, Calibri, sans-serif'}" font-size="11" font-weight="bold" fill="{color}">{d['role']}{' Agent' if d['is_agent'] else ' 模块'}</text>
"""

        # Content
        lines = [
            ("输入：", d["input"]),
            ("处理：", d["process"]),
            ("输出：", d["output"]),
            ("价值：", d["value"]),
        ]
        ly = y + 62
        for label, content in lines:
            svg += f"""  <text x="{x+22}" y="{ly}" font-family="Microsoft YaHei, PingFang SC, Calibri, sans-serif" font-size="12" font-weight="bold" fill="{color}">{label}</text>
"""
            wrapped = wrap_text(content, 38)
            for j, wline in enumerate(wrapped):
                svg += f"""  <text x="{x+70}" y="{ly + j*18}" font-family="Microsoft YaHei, PingFang SC, Calibri, sans-serif" font-size="12" fill="{body_text}">{wline}</text>
"""
            ly += 18 * len(wrapped) + 6

    svg += f"""  <text x="{W - 50}" y="{H - 18}" text-anchor="end" font-family="Consolas, Courier New, monospace" font-size="10" fill="{tertiary_text}">WiseTest · AI 测试平台 · 第 {page_num} 页</text>
"""
    svg += svg_footer()
    return svg


svg2 = make_detail_page(2, "输入解析与策略规划", details[0:3])
svg3 = make_detail_page(3, "知识增强与智能生成", details[3:6])
svg4 = make_detail_page(4, "校验与交付", details[6:9])

# Save all
for name, svg in [("01_overview.svg", svg1), ("02_detail_input.svg", svg2), ("03_detail_generate.svg", svg3), ("04_detail_output.svg", svg4)]:
    path = os.path.join(svg_output_dir, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"Saved: {name} ({len(svg)} chars)")

print("All 4 SVGs generated for v4.")
