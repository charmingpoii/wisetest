from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.dependencies import check_permission
from app.db.models import User
from app.schemas.wiki import WikiPageOut, WikiPageList, WikiLinkOut
from app.services.wiki_service import (
    list_wiki_pages,
    get_wiki_page_by_slug,
    refresh_wiki_page,
    health_check_wiki,
)

router = APIRouter(prefix="/wiki", tags=["Wiki 知识库"])


@router.get("/pages")
def get_wiki_pages(
    page_type: Optional[str] = Query(None, description="按类型过滤：source/entity/concept/comparison/index/log"),
    keyword: Optional[str] = Query(None, description="标题关键词"),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("document:view")),
):
    """获取 Wiki 页面列表。"""
    items, total = list_wiki_pages(
        db, page_type=page_type, keyword=keyword, skip=skip, limit=limit
    )
    return {
        "code": 200,
        "data": WikiPageList(
            total=total,
            items=[WikiPageOut.model_validate(item).model_dump() for item in items],
        ).model_dump(),
    }


@router.get("/pages/{slug}")
def get_wiki_page_detail(
    slug: str,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("document:view")),
):
    """获取单个 Wiki 页面详情。"""
    page = get_wiki_page_by_slug(db, slug)
    if not page:
        raise HTTPException(status_code=404, detail="Wiki 页面不存在")
    return {"code": 200, "data": WikiPageOut.model_validate(page).model_dump()}


@router.post("/pages/{slug}/refresh")
def refresh_wiki_page_api(
    slug: str,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("document:update")),
):
    """重新编译 source 类型的 Wiki 页面。"""
    success, new_slug = refresh_wiki_page(db, slug)
    if not success:
        raise HTTPException(status_code=400, detail="仅支持 source 类型页面或源文件已丢失")
    return {"code": 200, "message": "Wiki 页面重新编译已启动", "data": {"slug": new_slug}}


@router.get("/graph")
def get_wiki_graph(
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("document:view")),
):
    """获取 Wiki 页面链接图数据（节点 + 边）。"""
    from app.db.models import WikiPage, WikiLink

    pages = db.query(WikiPage).all()
    links = db.query(WikiLink).all()

    nodes = []
    node_map = {}
    for page in pages:
        node = {
            "id": page.id,
            "slug": page.slug,
            "title": page.title,
            "type": page.type,
        }
        nodes.append(node)
        node_map[page.id] = node

    edges = []
    for link in links:
        if link.source_id in node_map:
            edges.append({
                "source": link.source_id,
                "target": link.target_id,
                "target_title": link.target_title,
            })

    return {
        "code": 200,
        "data": {"nodes": nodes, "edges": edges},
    }


@router.get("/health")
def get_wiki_health(
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("document:view")),
):
    """Wiki 知识库健康检查（一致性、完整性、孤岛、跨目录）。"""
    report = health_check_wiki(db)
    return {"code": 200, "data": report}
