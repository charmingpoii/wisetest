import os

project_path = r"D:\CC\CC-TEST\ppt-master-projects\data-flow-agent-v2_ppt169_20260712"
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
success = "#70AD47"
warning = "#ED7D31"

agent_colors = {
    "ParserAgent": primary,
    "PlannerAgent": "#06B6D4",
    "RetrieverAgent": "#6366F1",
    "GeneratorAgent": success,
    "ReviewerAgent": warning,
    "FormatterAgent": secondary_accent,
}

W, H = 1280, 720

# Page 1 data
cards_p1 = [
    ("01", "源文档上传", "ParserAgent", "输入准备"),
    ("02", "测试大纲解析", "ParserAgent", "结构化转换"),
    ("03", "RAG 知识检索", "RetrieverAgent", "按需检索"),
    ("04", "Skills 专业赋能", "GeneratorAgent", "提示增强"),
    ("05", "Rules 规则校验", "ReviewerAgent", "硬规则门控"),
    ("06", "LLM 智能生成", "GeneratorAgent", "创造性生成"),
    ("07", "结构化输出", "FormatterAgent", "清洗/去重/落地"),
    ("08", "Excel 标准导出", "FormatterAgent", "标准交付"),
]

# Detailed data for pages 2-3
details_p2 = [
    {
        "num": "01",
        "title": "源文档上传",
        "agent": "ParserAgent",
        "input": "用户上传 XMind / Word / Excel / Markdown / 文本",
        "process": "创建 TestCaseOutline + GenerationRun，返回 run_id 异步执行",
        "output": "原始文档进入 sources/，生成任务启动",
        "value": "为后续 Agent 提供统一输入入口，屏蔽格式差异"
    },
    {
        "num": "02",
        "title": "测试大纲解析",
        "agent": "ParserAgent",
        "input": "上一步的源文档",
        "process": "parse_outline() 按格式分发：XMind 树节点 / MD 标题 / DOCX 段落 / Excel 行",
        "output": "state.scenes 结构化场景列表",
        "value": "把非结构化文档转为统一格式，是整条链路的入口闸机"
    },
    {
        "num": "03",
        "title": "RAG 知识检索",
        "agent": "RetrieverAgent",
        "input": "PlannerAgent 标记 need_retrieval 的场景",
        "process": "rag_service + retrieval/registry 支持 dense / hybrid 策略，ChromaDB + Ollama embedding",
        "output": "state.knowledge 每个场景的业务上下文",
        "value": "为生成环节补充业务知识，避免凭记忆瞎编"
    },
    {
        "num": "04",
        "title": "Skills 专业赋能",
        "agent": "GeneratorAgent",
        "input": "用户选中的 Skill 集合",
        "process": "_load_skills_content() 把 test-case-generator / reviewer / optimizer / outline-parser 追加到 system prompt",
        "output": "带领域专家经验的生成上下文",
        "value": "把可配置、可版本化的专家经验注入 LLM 生成过程"
    },
]

details_p3 = [
    {
        "num": "05",
        "title": "Rules 规则校验",
        "agent": "ReviewerAgent",
        "input": "GeneratorAgent 生成的测试用例",
        "process": "先执行硬规则校验（重复标题、空步骤、模糊预期、数量偏差、非法优先级），再调 LLM 深度评审",
        "output": "ReviewReport（passed + suggestions）",
        "value": "质量门控，未通过场景反馈给 GeneratorAgent 重试"
    },
    {
        "num": "06",
        "title": "LLM 智能生成",
        "agent": "GeneratorAgent",
        "input": "state.scenes + plan + knowledge + reviews",
        "process": "按场景并行生成，async Semaphore 控制并发；rag_service.llm_gen + structured LLM",
        "output": "state.cases 每个场景的测试用例列表",
        "value": "按上游 Agent 的作战计划创造性生成用例"
    },
    {
        "num": "07",
        "title": "结构化输出",
        "agent": "FormatterAgent",
        "input": "所有 scene 生成的 cases",
        "process": "全局去重、清洗校验、写入 test_cases 表、更新大纲状态、计算 grounding score",
        "output": "final_cases + 更新后的大纲状态",
        "value": "把多 Agent 中间产物变成可沉淀、可审计的最终数据"
    },
    {
        "num": "08",
        "title": "Excel 标准导出",
        "agent": "FormatterAgent",
        "input": "final_cases",
        "process": "按企业 Excel 规范导出：需求编号、用例标题、前置条件、测试步骤、预期结果、优先级等",
        "output": "excel_path，前端轮询下载",
        "value": "最终交付物，凝聚全部 6 个 Agent 的协作成果"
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
    svg += f"""  <text x="80" y="70" font-family="Microsoft YaHei, PingFang SC, Calibri, sans-serif" font-size="34" font-weight="bold" fill="url(#titleGrad)">{title}</text>
"""
    if subtitle:
        svg += f"""  <text x="80" y="102" font-family="Microsoft YaHei, PingFang SC, Calibri, sans-serif" font-size="15" fill="{secondary_text}">{subtitle}</text>
"""
    # Decorative line
    svg += f"""  <line x1="80" y1="118" x2="220" y2="118" stroke="{primary}" stroke-width="3"/>
"""
    return svg


# ============== PAGE 1 ==============
svg1 = svg_header()
svg1 = add_title(svg1, "数据加工流程 × 多 Agent 协同", "基于 RAG + Skills + Rules + LLM 的测试用例生成平台")

# Layout for 8 cards
card_w, card_h = 230, 108
x_gap, y_gap = 24, 28
start_x = (W - (4 * card_w + 3 * x_gap)) / 2
start_y = 165
row2_y = start_y + card_h + y_gap

for i, (num, title, agent, action) in enumerate(cards_p1):
    row = i // 4
    col = i % 4
    x = start_x + col * (card_w + x_gap)
    y = start_y if row == 0 else row2_y
    agent_color = agent_colors.get(agent, primary)

    # Card shadow
    svg1 += f"""  <rect x="{x+1}" y="{y+2}" width="{card_w}" height="{card_h}" rx="8" fill="{bg}" filter="url(#cardShadow)"/>
"""
    # Card bg
    svg1 += f"""  <rect x="{x}" y="{y}" width="{card_w}" height="{card_h}" rx="8" fill="{bg}" stroke="{border}" stroke-width="1"/>
"""
    # Left accent bar
    svg1 += f"""  <rect x="{x}" y="{y}" width="5" height="{card_h}" rx="8" fill="{agent_color}"/>
"""
    # Step number
    svg1 += f"""  <text x="{x+18}" y="{y+28}" font-family="Consolas, Courier New, monospace" font-size="12" font-weight="bold" fill="{tertiary_text}">STEP {num}</text>
"""
    # Title
    svg1 += f"""  <text x="{x+18}" y="{y+56}" font-family="Microsoft YaHei, PingFang SC, Calibri, sans-serif" font-size="18" font-weight="bold" fill="{body_text}">{title}</text>
"""
    # Agent
    svg1 += f"""  <text x="{x+18}" y="{y+80}" font-family="Consolas, Courier New, monospace" font-size="12" font-weight="bold" fill="{agent_color}">{agent}</text>
"""
    # Action
    svg1 += f"""  <text x="{x+18}" y="{y+98}" font-family="Microsoft YaHei, PingFang SC, Calibri, sans-serif" font-size="11" fill="{tertiary_text}">{action}</text>
"""

# Arrows row 1
for col in range(3):
    x1 = start_x + col * (card_w + x_gap) + card_w
    y1 = start_y + card_h / 2
    x2 = start_x + (col + 1) * (card_w + x_gap)
    svg1 += f"""  <line x1="{x1+4}" y1="{y1}" x2="{x2-8}" y2="{y1}" stroke="{primary}" stroke-width="2" marker-end="url(#arrowHead)"/>
"""

# Down arrow
x1 = start_x + 3 * (card_w + x_gap) + card_w / 2
y1 = start_y + card_h
x2 = start_x + 3 * (card_w + x_gap) + card_w / 2
y2 = row2_y
svg1 += f"""  <line x1="{x1}" y1="{y1+6}" x2="{x2}" y2="{y2-10}" stroke="{primary}" stroke-width="2" marker-end="url(#arrowHead)"/>
"""

# Arrows row 2
for col in range(3):
    x1 = start_x + col * (card_w + x_gap) + card_w
    y1 = row2_y + card_h / 2
    x2 = start_x + (col + 1) * (card_w + x_gap)
    svg1 += f"""  <line x1="{x1+4}" y1="{y1}" x2="{x2-8}" y2="{y1}" stroke="{primary}" stroke-width="2" marker-end="url(#arrowHead)"/>
"""

# Reviewer loop
x_start = start_x + 1 * (card_w + x_gap) + card_w / 2
y_start = row2_y + card_h + 10
x_end = start_x + 0 * (card_w + x_gap) + card_w / 2
svg1 += f"""  <path d="M {x_start} {y_start} L {x_start} {y_start+16} L {x_end} {y_start+16} L {x_end} {y_start}" fill="none" stroke="{warning}" stroke-width="2" stroke-dasharray="5,3" marker-end="url(#arrowHeadWarn)"/>
"""
loop_label_x = (x_start + x_end) / 2
loop_label_y = y_start + 24
svg1 += f"""  <rect x="{loop_label_x-95}" y="{loop_label_y-11}" width="190" height="22" rx="11" fill="{warning}" fill-opacity="0.1" stroke="{warning}" stroke-width="1" stroke-opacity="0.7"/>
  <text x="{loop_label_x}" y="{loop_label_y+4}" text-anchor="middle" font-family="Microsoft YaHei, PingFang SC, Calibri, sans-serif" font-size="11" font-weight="bold" fill="{warning}">ReviewerAgent · 最多 2 轮循环</text>
"""

# Bottom pipeline
pipeline_y = 655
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
svg1 += f"""  <rect x="{W/2 - 395}" y="{pipeline_y - 26}" width="790" height="42" rx="21" fill="{secondary_bg}" stroke="{border}" stroke-width="1"/>
"""
current_x = W / 2 - 378
for text, color in segments:
    svg1 += f"""  <text x="{current_x}" y="{pipeline_y}" font-family="Consolas, Courier New, monospace" font-size="14" font-weight="bold" fill="{color}">{text}</text>
"""
    current_x += len(text) * 9

# Footer
svg1 += f"""  <text x="{W - 50}" y="{H - 22}" text-anchor="end" font-family="Consolas, Courier New, monospace" font-size="10" fill="{tertiary_text}">WiseTest · AI 测试平台</text>
"""
svg1 += svg_footer()

# ============== PAGE 2 & 3 ==============
def make_detail_page(page_num, page_title, details):
    svg = svg_header()
    svg = add_title(svg, page_title)

    card_w, card_h = 540, 240
    x_gap, y_gap = 40, 24
    start_x = (W - (2 * card_w + x_gap)) / 2
    start_y = 150

    for i, d in enumerate(details):
        row = i // 2
        col = i % 2
        x = start_x + col * (card_w + x_gap)
        y = start_y + row * (card_h + y_gap)
        agent_color = agent_colors.get(d["agent"], primary)

        # Card shadow
        svg += f"""  <rect x="{x+1}" y="{y+2}" width="{card_w}" height="{card_h}" rx="10" fill="{bg}" filter="url(#cardShadow)"/>
"""
        # Card bg
        svg += f"""  <rect x="{x}" y="{y}" width="{card_w}" height="{card_h}" rx="10" fill="{bg}" stroke="{border}" stroke-width="1"/>
"""
        # Top accent bar
        svg += f"""  <rect x="{x}" y="{y}" width="6" height="{card_h}" rx="10" fill="{agent_color}"/>
"""
        # Step number badge
        svg += f"""  <rect x="{x+22}" y="{y+18}" width="44" height="20" rx="10" fill="{agent_color}" fill-opacity="0.12"/>
  <text x="{x+44}" y="{y+32}" text-anchor="middle" font-family="Consolas, Courier New, monospace" font-size="11" font-weight="bold" fill="{agent_color}">STEP {d['num']}</text>
"""
        # Title
        svg += f"""  <text x="{x+78}" y="{y+34}" font-family="Microsoft YaHei, PingFang SC, Calibri, sans-serif" font-size="20" font-weight="bold" fill="{body_text}">{d['title']}</text>
"""
        # Agent badge
        svg += f"""  <rect x="{x+card_w-110}" y="{y+18}" width="92" height="22" rx="11" fill="{agent_color}" fill-opacity="0.1" stroke="{agent_color}" stroke-width="1" stroke-opacity="0.5"/>
  <text x="{x+card_w-64}" y="{y+33}" text-anchor="middle" font-family="Consolas, Courier New, monospace" font-size="11" font-weight="bold" fill="{agent_color}">{d['agent']}</text>
"""
        # Content lines
        lines = [
            ("输入：", d["input"]),
            ("处理：", d["process"]),
            ("输出：", d["output"]),
            ("协作价值：", d["value"]),
        ]
        ly = y + 68
        for label, content in lines:
            svg += f"""  <text x="{x+22}" y="{ly}" font-family="Microsoft YaHei, PingFang SC, Calibri, sans-serif" font-size="13" font-weight="bold" fill="{agent_color}">{label}</text>
"""
            # Wrap content text roughly
            max_chars = 46
            words = content
            line_start = x + 70
            if len(words) <= max_chars:
                svg += f"""  <text x="{line_start}" y="{ly}" font-family="Microsoft YaHei, PingFang SC, Calibri, sans-serif" font-size="13" fill="{body_text}">{words}</text>
"""
            else:
                # Simple wrap at max_chars
                wrapped = []
                while words:
                    if len(words) <= max_chars:
                        wrapped.append(words)
                        break
                    # Find break point
                    idx = words.rfind(' ', 0, max_chars)
                    if idx == -1:
                        idx = max_chars
                    wrapped.append(words[:idx])
                    words = words[idx:].lstrip()
                for j, wline in enumerate(wrapped):
                    svg += f"""  <text x="{line_start}" y="{ly + j*20}" font-family="Microsoft YaHei, PingFang SC, Calibri, sans-serif" font-size="13" fill="{body_text}">{wline}</text>
"""
            ly += 42 if len(content) <= max_chars else 20 * (len([c for c in [content[i:i+max_chars] for i in range(0, len(content), max_chars)]]) - 1) + 42

    # Footer
    svg += f"""  <text x="{W - 50}" y="{H - 22}" text-anchor="end" font-family="Consolas, Courier New, monospace" font-size="10" fill="{tertiary_text}">WiseTest · AI 测试平台 · 第 {page_num} 页</text>
"""
    svg += svg_footer()
    return svg


svg2 = make_detail_page(2, "数据加工前半段：输入解析与知识增强", details_p2)
svg3 = make_detail_page(3, "数据加工后半段：生成、校验与交付", details_p3)

# Save all
for name, svg in [("01_overview.svg", svg1), ("02_detail_front.svg", svg2), ("03_detail_back.svg", svg3)]:
    path = os.path.join(svg_output_dir, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"Saved: {path} ({len(svg)} chars)")

print("All 3 SVGs generated.")
