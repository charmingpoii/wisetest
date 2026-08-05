from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.dependencies import get_current_user, check_permission
from app.core.config import settings
from app.db.models import User
from app.schemas.rag import SearchRequest, ChatRequest, ChatResponse
from app.services.rag_service import rag_service
from app.db.models import ChatHistory

router = APIRouter(prefix="/rag", tags=["智能测试"])


@router.post("/search")
def search_knowledge(
    req: SearchRequest,
    _: User = Depends(check_permission("knowledge:view"))
):
    try:
        if req.strategy:
            result = rag_service.search_with_strategy(
                query=req.query,
                strategy_name=req.strategy,
                top_k=req.top_k,
                filter_metadata=req.filter_metadata
            )
        else:
            result = rag_service.search(
                query=req.query,
                top_k=req.top_k,
                filter_metadata=req.filter_metadata
            )
        return {"code": 200, "data": result.model_dump()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"检索失败: {str(e)}")


@router.post("/chat")
def chat(
    req: ChatRequest,
    current_user: User = Depends(check_permission("knowledge:chat")),
    db: Session = Depends(get_db)
):
    try:
        # Fetch conversation history for this session before calling LLM
        history = []
        if req.session_id:
            history_items = (
                db.query(ChatHistory)
                .filter(ChatHistory.user_id == current_user.id)
                .filter(ChatHistory.session_id == req.session_id)
                .order_by(ChatHistory.created_at.desc())
                .limit(settings.LLM_MAX_HISTORY_TURNS)
                .all()
            )
            # Reverse to chronological order so the LLM sees the conversation flow correctly
            history_items = list(reversed(history_items))
            history = [
                {"question": h.question, "answer": h.answer}
                for h in history_items
            ]

        result = rag_service.chat(
            message=req.message, session_id=req.session_id, history=history
        )

        # Save to history
        history = ChatHistory(
            user_id=current_user.id,
            session_id=result.session_id,
            question=req.message,
            answer=result.answer,
            sources=[s.model_dump() for s in result.sources] if result.sources else None,
            model=result.model,
        )
        db.add(history)
        db.commit()
        db.refresh(history)

        response = result.model_dump()
        response["chat_history_id"] = history.id
        return {"code": 200, "data": response}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"对话失败: {str(e)}")


@router.get("/chat/history")
def get_chat_history(
    session_id: Optional[str] = None,
    limit: int = 50,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(ChatHistory).filter(ChatHistory.user_id == current_user.id)
    if session_id:
        query = query.filter(ChatHistory.session_id == session_id)
    items = query.order_by(ChatHistory.created_at.desc()).limit(limit).all()
    return {"code": 200, "data": [{
        "id": h.id,
        "chat_history_id": h.id,
        "session_id": h.session_id,
        "question": h.question,
        "answer": h.answer,
        "sources": h.sources,
        "created_at": h.created_at.isoformat() if h.created_at else None,
    } for h in items]}


@router.delete("/chat/history/{session_id}")
def delete_chat_history(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """删除当前用户指定 session_id 下的全部对话记录。"""
    result = (
        db.query(ChatHistory)
        .filter(ChatHistory.user_id == current_user.id)
        .filter(ChatHistory.session_id == session_id)
        .delete(synchronize_session=False)
    )
    db.commit()
    return {
        "code": 200,
        "message": "删除成功",
        "data": {"deleted_count": result}
    }
