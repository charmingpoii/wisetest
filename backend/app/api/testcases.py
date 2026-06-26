import json
import os
from datetime import datetime
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query, BackgroundTasks, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.dependencies import get_current_user, check_permission
from app.core.config import settings
from app.db.models import User, TestCaseOutline, TestCase
from app.services.testcase_service import parse_outline, generate_test_cases_for_outline, read_excel_preview
from app.services.audit_service import log_audit
from app.schemas.testcase import TestCaseOutlineOut, TestCaseOut
from app.schemas.testcase import TestCaseList

router = APIRouter(prefix="/testcases", tags=["测试用例管理"])


def _save_upload_file(upload_file) -> tuple:
    """Save uploaded file and return (filename, file_path, file_type)."""
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    ext = os.path.splitext(upload_file.filename)[1].lower()
    if ext not in [".xmind", ".md", ".xlsx", ".xls"]:
        raise ValueError(f"不支持的文件格式: {ext}，仅支持 xmind、md、xlsx、xls")

    filename = f"outline_{upload_file.filename}"
    file_path = os.path.join(settings.UPLOAD_DIR, filename)

    with open(file_path, "wb") as f:
        f.write(upload_file.file.read())

    return filename, file_path, ext


@router.post("/outlines/create")
async def create_outline(
    request: Request,
    background_tasks: BackgroundTasks,
    title: str = Form(...),
    file: UploadFile = File(None),
    supplement: str = Form(None),
    category_ids: str = Form(None),
    rule_template_id: int = Form(None),
    skill_ids: str = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:create"))
):
    """创建测试用例大纲并触发异步生成 Excel。
    支持三种模式：
    - 仅文件：只传 file
    - 仅文字：只传 supplement（title 必填）
    - 混合：同时传 file 和 supplement
    """
    if not file and not supplement:
        raise HTTPException(status_code=400, detail="请上传文件或输入补充文字，至少提供一种输入")

    # 解析 category_ids
    parsed_category_ids = None
    if category_ids:
        try:
            parsed_category_ids = json.loads(category_ids)
            if not isinstance(parsed_category_ids, list):
                parsed_category_ids = None
        except json.JSONDecodeError:
            pass

    # 解析 skill_ids
    parsed_skill_ids = None
    if skill_ids:
        try:
            parsed_skill_ids = json.loads(skill_ids)
            if not isinstance(parsed_skill_ids, list):
                parsed_skill_ids = None
        except json.JSONDecodeError:
            pass

    # 确定使用的规则模板：传入优先级 > 用户默认 > None（系统默认）
    effective_template_id = rule_template_id
    if effective_template_id is None and current_user.default_rule_template_id:
        effective_template_id = current_user.default_rule_template_id

    file_path = None
    file_name = None
    file_type = None
    content = ""

    if file:
        print(f"[CREATE] received file: filename={file.filename}, size={file.size}, content_type={file.content_type}")
        try:
            file_name, file_path, file_type = _save_upload_file(file)
        except ValueError as e:
            print(f"[CREATE] save failed: {e}")
            raise HTTPException(status_code=400, detail=str(e))
        import os
        actual_size = os.path.getsize(file_path) if os.path.exists(file_path) else 0
        print(f"[CREATE] saved to {file_path}, actual_size={actual_size}")

    try:
        scenes, content = parse_outline(file_path, file_type, supplement_text=supplement)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"大纲解析失败: {str(e)}")

    outline = TestCaseOutline(
        title=title,
        file_name=file_name,
        file_path=file_path,
        content=content,
        supplement=supplement,
        status="pending",
        total_scenes=len(scenes),
        generated_count=0,
        category_ids=parsed_category_ids,
        use_rag=bool(parsed_category_ids),
        rule_template_id=effective_template_id,
        skill_ids=parsed_skill_ids,
        scenes=[s if isinstance(s, dict) else {"scene": str(s)} for s in scenes],
        created_by=current_user.id,
    )
    db.add(outline)
    db.commit()
    db.refresh(outline)

    # 提前提取标量值，避免闭包中访问已 detached 的 ORM 对象
    outline_id_for_task = outline.id

    def _generate():
        from app.db.session import SessionLocal
        from sqlalchemy import update
        new_db = SessionLocal()
        try:
            generate_test_cases_for_outline(
                outline_id_for_task, scenes, new_db,
                category_ids=parsed_category_ids,
                rule_template_id=effective_template_id,
                skill_ids=parsed_skill_ids,
            )
        except Exception as e:
            print(f"[CREATE] background task failed: {e}")
            try:
                new_db.execute(
                    update(TestCaseOutline)
                    .where(TestCaseOutline.id == outline_id_for_task)
                    .values(status="failed", error_message=f"生成失败: {str(e)}")
                )
                new_db.commit()
            except Exception as inner:
                print(f"[CREATE] failed to update error status: {inner}")
        finally:
            new_db.close()

    background_tasks.add_task(_generate)

    log_audit(
        db, current_user, "create", "testcase",
        resource_id=outline.id,
        resource_name=outline.title,
        detail={
            "input_mode": "file_only" if file and not supplement else ("text_only" if not file and supplement else "mixed"),
            "file_name": file_name,
            "category_ids": parsed_category_ids,
            "rule_template_id": effective_template_id,
            "skill_ids": parsed_skill_ids,
        },
        request=request,
    )

    return {
        "code": 200,
        "message": "创建成功，正在生成测试用例 Excel",
        "data": TestCaseOutlineOut.model_validate(outline).model_dump(),
    }


@router.get("/outlines")
def get_outlines(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("testcase:view"))
):
    """获取测试大纲列表。"""
    total = db.query(TestCaseOutline).count()
    items = (
        db.query(TestCaseOutline)
        .order_by(TestCaseOutline.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return {
        "code": 200,
        "data": {
            "total": total,
            "items": [TestCaseOutlineOut.model_validate(o).model_dump() for o in items],
        },
    }


@router.get("/outlines/{outline_id}")
def get_outline_detail(
    outline_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("testcase:view"))
):
    """获取大纲详情。"""
    outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == outline_id).first()
    if not outline:
        raise HTTPException(status_code=404, detail="大纲不存在")
    return {"code": 200, "data": TestCaseOutlineOut.model_validate(outline).model_dump()}


@router.delete("/outlines/{outline_id}")
def delete_outline(
    request: Request,
    outline_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:delete"))
):
    """删除大纲及关联文件。"""
    outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == outline_id).first()
    if not outline:
        raise HTTPException(status_code=404, detail="大纲不存在")

    title = outline.title
    # 删除原始大纲文件
    if outline.file_path and os.path.exists(outline.file_path):
        try:
            os.remove(outline.file_path)
        except Exception:
            pass

    # 删除生成的 Excel 文件
    if outline.result_file_path and os.path.exists(outline.result_file_path):
        try:
            os.remove(outline.result_file_path)
        except Exception:
            pass

    db.delete(outline)
    db.commit()

    log_audit(
        db, current_user, "delete", "testcase",
        resource_id=outline_id,
        resource_name=title,
        request=request,
    )

    return {"code": 200, "message": "删除成功"}


@router.post("/outlines/{outline_id}/regenerate")
def regenerate_outline(
    request: Request,
    outline_id: int,
    background_tasks: BackgroundTasks,
    rule_template_id: int = Form(None),
    skill_ids: str = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:create"))
):
    """重新生成测试用例 Excel。可临时切换规则模板。"""
    outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == outline_id).first()
    if not outline:
        raise HTTPException(status_code=404, detail="大纲不存在")

    # 文件模式下检查原始文件是否存在；纯文字模式无需检查
    if outline.file_path and not os.path.exists(outline.file_path):
        raise HTTPException(status_code=400, detail="原始文件不存在，无法重新生成")

    # 删除旧的生成结果
    if outline.result_file_path and os.path.exists(outline.result_file_path):
        try:
            os.remove(outline.result_file_path)
        except Exception:
            pass

    # 如果传了新的模板 ID，更新 outline 记录
    effective_template_id = rule_template_id or outline.rule_template_id
    if rule_template_id is not None:
        outline.rule_template_id = rule_template_id

    # 解析并更新 skill_ids
    parsed_skill_ids = outline.skill_ids
    if skill_ids is not None:
        try:
            parsed_skill_ids = json.loads(skill_ids)
            if not isinstance(parsed_skill_ids, list):
                parsed_skill_ids = []
            outline.skill_ids = parsed_skill_ids
        except json.JSONDecodeError:
            parsed_skill_ids = outline.skill_ids

    ext = os.path.splitext(outline.file_name)[1].lower() if outline.file_name else None

    # 仅文字模式下，如果 supplement 为空，尝试回退到 content
    supplement_text = outline.supplement or outline.content
    print(f"[REGENERATE] outline_id={outline_id}, file_path={outline.file_path}, "
          f"supplement={'有值' if outline.supplement else '空'}, content={'有值' if outline.content else '空'}, "
          f"最终使用={'有值' if supplement_text else '空'}, template_id={effective_template_id}")

    try:
        scenes, _ = parse_outline(outline.file_path, ext, supplement_text=supplement_text)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"大纲解析失败: {str(e)}")

    outline.total_scenes = len(scenes)
    outline.scenes = [s if isinstance(s, dict) else {"scene": str(s)} for s in scenes]
    outline.generated_count = 0
    outline.status = "generating"
    outline.error_message = None
    outline.result_file_path = None
    db.commit()

    # 提前提取标量值，避免闭包中访问已 detached 的 ORM 对象
    outline_id_for_task = outline.id
    outline_category_ids = outline.category_ids

    def _generate():
        from app.db.session import SessionLocal
        from sqlalchemy import update
        new_db = SessionLocal()
        try:
            generate_test_cases_for_outline(
                outline_id_for_task, scenes, new_db,
                category_ids=outline_category_ids,
                rule_template_id=effective_template_id,
                skill_ids=parsed_skill_ids,
            )
        except Exception as e:
            print(f"[REGENERATE] background task failed: {e}")
            try:
                new_db.execute(
                    update(TestCaseOutline)
                    .where(TestCaseOutline.id == outline_id_for_task)
                    .values(status="failed", error_message=f"生成失败: {str(e)}")
                )
                new_db.commit()
            except Exception as inner:
                print(f"[REGENERATE] failed to update error status: {inner}")
        finally:
            new_db.close()

    background_tasks.add_task(_generate)

    log_audit(
        db, current_user, "update", "testcase",
        resource_id=outline.id,
        resource_name=outline.title,
        detail={"operation": "regenerate", "rule_template_id": effective_template_id, "skill_ids": parsed_skill_ids},
        request=request,
    )

    return {"code": 200, "message": "正在重新生成测试用例 Excel"}


@router.get("/outlines/{outline_id}/preview")
def preview_outline(
    outline_id: int,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("testcase:view"))
):
    """预览生成的 Excel 内容（支持分页）。"""
    outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == outline_id).first()
    if not outline:
        raise HTTPException(status_code=404, detail="大纲不存在")

    if not outline.result_file_path or not os.path.exists(outline.result_file_path):
        raise HTTPException(status_code=400, detail="生成结果不存在，请等待生成完成或重新生成")

    try:
        rows, total = read_excel_preview(outline.result_file_path, limit=limit, offset=offset)
        return {"code": 200, "data": {"rows": rows, "total": total}}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"预览失败: {str(e)}")


@router.get("/outlines/{outline_id}/download")
def download_outline(
    outline_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("testcase:export"))
):
    """下载生成的 Excel 文件。"""
    outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == outline_id).first()
    if not outline:
        raise HTTPException(status_code=404, detail="大纲不存在")

    if not outline.result_file_path or not os.path.exists(outline.result_file_path):
        raise HTTPException(status_code=400, detail="生成结果不存在，请等待生成完成或重新生成")

    return FileResponse(
        outline.result_file_path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=f"{outline.title}_测试用例.xlsx",
    )


@router.get("/outlines/{outline_id}/scenes")
def get_outline_scenes(
    outline_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:view"))
):
    """获取大纲的测试点（scenes）列表。"""
    outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == outline_id).first()
    if not outline:
        raise HTTPException(status_code=404, detail="大纲不存在")
    scenes = outline.scenes or []
    return {
        "code": 200,
        "data": [
            {
                "index": i,
                "scene": s.get("scene", "") if isinstance(s, dict) else str(s),
                "requirement": s.get("requirement", "") if isinstance(s, dict) else "",
                "module": s.get("module", "") if isinstance(s, dict) else "",
                "iteration_version": s.get("iteration_version", "") if isinstance(s, dict) else "",
            }
            for i, s in enumerate(scenes)
        ],
    }


@router.get("/outlines/{outline_id}/test-cases")
def get_outline_test_cases(
    outline_id: int,
    scene_index: Optional[int] = Query(None),
    match_status: Optional[str] = Query(None),
    approval_status: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("testcase:view"))
):
    """获取大纲生成的测试用例列表，支持按场景、匹配状态、审批状态筛选。"""
    outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == outline_id).first()
    if not outline:
        raise HTTPException(status_code=404, detail="大纲不存在")

    query = db.query(TestCase).filter(TestCase.outline_id == outline_id)
    if scene_index is not None:
        query = query.filter(TestCase.scene_index == scene_index)
    if match_status:
        query = query.filter(TestCase.match_status == match_status)
    if approval_status:
        query = query.filter(TestCase.approval_status == approval_status)

    total = query.count()
    items = query.order_by(TestCase.scene_index.asc().nullslast(), TestCase.id.asc()).offset(skip).limit(limit).all()
    return {
        "code": 200,
        "data": TestCaseList(total=total, items=items).model_dump(),
    }


@router.post("/test-cases/{case_id}/match")
def match_test_case(
    request: Request,
    case_id: int,
    scene_index: int = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:update"))
):
    """将测试用例匹配到指定大纲测试点；scene_index=-1 表示取消匹配。"""
    case = db.query(TestCase).filter(TestCase.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="用例不存在")

    if scene_index == -1:
        case.scene_index = None
        case.match_status = "unmatched"
        case.matched_by = "manual"
    else:
        outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == case.outline_id).first()
        scenes = outline.scenes or [] if outline else []
        max_index = len(scenes) - 1
        if max_index >= 0 and not (0 <= scene_index <= max_index):
            raise HTTPException(status_code=400, detail=f"scene_index 必须在 0~{max_index} 之间")

        case.scene_index = scene_index
        case.match_status = "matched"
        case.matched_by = "manual"
    db.commit()

    log_audit(
        db, current_user, "update", "testcase",
        resource_id=case.id,
        resource_name=case.title,
        detail={"operation": "match", "scene_index": scene_index, "outline_id": case.outline_id},
        request=request,
    )
    return {"code": 200, "message": "匹配成功", "data": TestCaseOut.model_validate(case).model_dump()}


@router.post("/test-cases/{case_id}/approve")
def approve_test_case(
    request: Request,
    case_id: int,
    approval_status: str = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:update"))
):
    """审批单条测试用例。"""
    if approval_status not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="approval_status 只能是 approved 或 rejected")

    case = db.query(TestCase).filter(TestCase.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="用例不存在")

    case.approval_status = approval_status
    db.commit()

    log_audit(
        db, current_user, "update", "testcase",
        resource_id=case.id,
        resource_name=case.title,
        detail={"operation": "approve", "approval_status": approval_status, "outline_id": case.outline_id},
        request=request,
    )
    return {"code": 200, "message": "审批成功", "data": TestCaseOut.model_validate(case).model_dump()}


@router.post("/outlines/{outline_id}/batch-approve")
def batch_approve_test_cases(
    request: Request,
    outline_id: int,
    case_ids: str = Form(...),
    approval_status: str = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:update"))
):
    """批量审批测试用例。"""
    if approval_status not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="approval_status 只能是 approved 或 rejected")

    try:
        ids = json.loads(case_ids)
        if not isinstance(ids, list):
            raise ValueError
    except Exception:
        raise HTTPException(status_code=400, detail="case_ids 必须是 JSON 数组")

    updated = (
        db.query(TestCase)
        .filter(TestCase.outline_id == outline_id)
        .filter(TestCase.id.in_(ids))
        .update({"approval_status": approval_status}, synchronize_session=False)
    )
    db.commit()

    log_audit(
        db, current_user, "update", "testcase",
        resource_id=outline_id,
        resource_name="批量审批",
        detail={"operation": "batch_approve", "count": updated, "approval_status": approval_status},
        request=request,
    )
    return {"code": 200, "message": "批量审批成功", "data": {"updated_count": updated}}


@router.post("/outlines/{outline_id}/finish-review")
def finish_outline_review(
    request: Request,
    outline_id: int,
    approval_status: str = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:update"))
):
    """完成大纲审批。"""
    if approval_status not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="approval_status 只能是 approved 或 rejected")

    outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == outline_id).first()
    if not outline:
        raise HTTPException(status_code=404, detail="大纲不存在")

    outline.approval_status = approval_status
    outline.reviewed_by = current_user.id
    outline.reviewed_at = datetime.utcnow()
    db.commit()

    log_audit(
        db, current_user, "update", "testcase",
        resource_id=outline.id,
        resource_name=outline.title,
        detail={"operation": "finish_review", "approval_status": approval_status},
        request=request,
    )
    return {"code": 200, "message": "审批完成"}
