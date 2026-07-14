"""Pydantic schemas for structured wiki generation."""
from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field


class WikiConclusion(BaseModel):
    """A distilled core conclusion with supporting evidence."""
    conclusion: str = Field(description="核心结论，一句话概括")
    evidence: List[str] = Field(default_factory=list, description="支撑该结论的关键证据")


class WikiChallenge(BaseModel):
    """Challenge analysis for a single conclusion."""
    conclusion: str = Field(description="被质疑的结论")
    assumptions: List[str] = Field(default_factory=list, description="结论依赖的前提假设")
    limitations: List[str] = Field(default_factory=list, description="前提不成立或换场景时的局限性")
    data_reliability: str = Field(default="", description="数据来源可靠性评估")
    counter_examples: List[str] = Field(default_factory=list, description="未提及的反例或边界条件")


class WikiCrossReference(BaseModel):
    """Cross-domain associations for a source."""
    domain: str = Field(description="关联领域，如技术/商业/管理/科学")
    similar_phenomena: List[str] = Field(default_factory=list, description="该领域的类似现象")
    transferable_scenarios: List[str] = Field(default_factory=list, description="可迁移的应用场景")
    new_concepts: List[str] = Field(default_factory=list, description="需要创建或更新的新概念")


class WikiCompilationOutput(BaseModel):
    """Structured output of the three-step wiki compilation."""
    title: str = Field(description="来源文章标题")
    source_url_or_path: str = Field(default="", description="来源 URL 或文件路径")
    core_conclusions: List[WikiConclusion] = Field(default_factory=list, description="浓缩后的核心结论")
    challenges: List[WikiChallenge] = Field(default_factory=list, description="对每条核心结论的质疑分析")
    cross_references: List[WikiCrossReference] = Field(default_factory=list, description="跨领域对标分析")
    mentioned_entities: List[str] = Field(default_factory=list, description="文中提到的重要实体（人/公司/产品/工具）")
    mentioned_concepts: List[str] = Field(default_factory=list, description="文中提到的重要概念（原理/方法论/术语）")
    tags: List[str] = Field(default_factory=list, description="标签，最多 5 个，简洁中文")


class WikiEntity(BaseModel):
    """A single extracted entity."""
    name: str = Field(description="实体名称")
    entity_type: str = Field(description="实体类型：人/公司/产品/工具/组织")
    one_liner: str = Field(description="一句话描述")
    key_facts: List[str] = Field(default_factory=list, description="关键事实")


class WikiConcept(BaseModel):
    """A single extracted concept."""
    name: str = Field(description="概念名称")
    definition: str = Field(description="一句话定义")
    key_data_points: List[str] = Field(default_factory=list, description="关键数据点")
    core_principle: str = Field(default="", description="核心原理")
    application_scenarios: List[str] = Field(default_factory=list, description="应用场景")
    limitations: List[str] = Field(default_factory=list, description="前提与局限性")


class WikiEntityConceptExtraction(BaseModel):
    """Extracted entities and concepts from a source page."""
    entities: List[WikiEntity] = Field(default_factory=list, description="重要实体")
    concepts: List[WikiConcept] = Field(default_factory=list, description="重要概念")


class WikiPageOut(BaseModel):
    """API output schema for a wiki page."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    slug: str
    type: str
    path: str
    content: Optional[str] = None
    tags: List[str] = Field(default_factory=list)
    sources: List = Field(default_factory=list)
    frontmatter: dict = Field(default_factory=dict)
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class WikiPageList(BaseModel):
    total: int
    items: List[WikiPageOut]


class WikiLinkOut(BaseModel):
    id: int
    source_id: int
    target_id: Optional[int] = None
    target_title: str
    target_slug: Optional[str] = None
    target_type: Optional[str] = None
