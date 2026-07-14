import os

project_path = r"D:\CC\CC-TEST\ppt-master-projects\data-flow-agent-v3_ppt169_20260713"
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

# 9 processes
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

# Detailed data
details = [
    {
        "num": "01", "title": "源文档上传", "role": "输入处理", "is_agent": False,
        "input": "用户上传 XMind / Word / Excel / Markdown / 文本",
        "process": "创建 TestCaseOutline + GenerationRun，返回 run_id 异步执行",
        "output": "原始文档进入 sources/，生成任务启动",
        "value": "为后续环节提供统一输入入口，屏蔽文件格式差异"
    },
    {
        "num": "02", "title": "测试大纲解析", "role": "输入处理", "is_agent": False,
        "input": "上一步的源文档",
        "process": "parse_outline() 按格式分发：XMind 树节点 / MD 标题 / DOCX 段落 / Excel 行",
        "output": "state.scenes 结构化场景列表",
        "value": "把非结构化输入转为统一格式，是链路的入口闸机"
    },
    {
        "num": "03", "title": "生成策略规划", "role": "PlannerAgent", "is_agent": True,
        "input": "state.scenes 结构化场景",
        "process": "结构化 LLM 调用 ScenePlanOutput：决定用例数、覆盖维度、优先级、是否检索",
        "output": "state.plan 每个场景的执行计划",
        "value": "决定测什么、测多少、怎么测，为后续 Agent 提供策略依据"
    },
    {
        "num": "04", "title": "RAG 知识检索", "role": "RetrieverAgent", "is_agent": True,
        "input": "PlannerAgent 标记 need_retrieval 的场景",
        "process": "rag_service + retrieval/registry 支持 dense / hybrid 策略，ChromaDB + Ollama embedding",
        "output": "state.knowledge 每个场景的业务上下文",
        "value": "为生成环节补充业务知识，避免凭记忆瞎编"
    },
    {
        "num": "05", "title": "Skills 专业赋能", "role": "GeneratorAgent", "is_agent": True,
        "input": "用户选中的 Skill 集合",
        "process": "_load_skills_content() 把 test-case-generator / reviewer / optimizer / outline-parser 追加到 system prompt",
        "output": "带领域专家经验的生成上下文",
        "value": "把可配置、可版本化的专家经验注入 LLM"
    },
    {
        "num": "06", "title": "LLM 智能生成", "role": "GeneratorAgent", "is_agent": True,
        "input": "scenes + plan + knowledge + reviews + Skills + Rules",
        "process": "按场景并行调用 LLM，async Semaphore 控制并发；rag_service.llm_gen + structured LLM",
        "output": "state.cases 每个场景的测试用例列表",
        "value": "按上游策略和知识上下文创造性生成用例"
    },
    {
        "num": "07", "title": "Rules 规则校验", "role": "ReviewerAgent", "is_agent": True,
        "input": "GeneratorAgent 生成的测试用例",
        "process": "先执行用户自定义 Rules 硬规则校验，再调 LLM 深度评审",
        "output": "ReviewReport（passed + suggestions）",
        "value": "质量门控，未通过场景反馈 GeneratorAgent 重试"
    },
    {
        "num": "08", "title": "结构化输出", "role": "输出处理", "is_agent": False,
        "input": "所有 scene 生成的 cases",
        "process": "全局去重、清洗校验、写入 test_cases 表、更新大纲状态、计算 grounding score",
        "output": "final_cases + 更新后的大纲状态",
        "value": "把多 Agent 中间产物变成可沉淀、可审计的最终数据"
    },
    {
        "num": "09", "title": "Excel 标准导出", "role": "输出处理", "is_agent": False,
        "input": "final_cases",
        "process": "按企业 Excel 规范导出：需求编号、用例标题、前置条件、步骤、预期结果、优先级等",
        "output": "excel_path，前端轮询下载",
        "value": "最终交付物，凝聚全部 Agent 与处理模块的协作成果"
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

# Arrows: right arrows within rows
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

# Reviewer loop: from card 06 (row1 col2) back to card 07 (row2 col0)?
# Actually loop is Generator 06 -> Reviewer 07, so between row1 col2 and row2 col0? No, 06 is row1 col2, 07 is row2 col0.
# The loop should be shown as a curved path below row1 going from 06 to 07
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
def wrap_text(text, max_chars=48):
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
            ("协作价值：", d["value"]),
        ]
        ly = y + 62
        for label, content in lines:
            svg += f"""  <text x="{x+22}" y="{ly}" font-family="Microsoft YaHei, PingFang SC, Calibri, sans-serif" font-size="12" font-weight="bold" fill="{color}">{label}</text>
"""
            wrapped = wrap_text(content, 40)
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

print("All 4 SVGs generated for v3.")
