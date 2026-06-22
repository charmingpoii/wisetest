import json
import os
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query, BackgroundTasks, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.dependencies import get_current_user, check_permission
from app.core.config import settings
from app.db.models import User, TestCaseOutline
from app.services.testcase_service import parse_outline, generate_test_cases_for_outline, read_excel_preview
from app.services.audit_service import log_audit
from app.schemas.testcase import TestCaseOutlineOut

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
    outline.generated_count = 0
    outline.status = "generating"
    outline.error_message = None
    outline.result_file_path = None
    db.commit()

    # 提前提取标量值，避免闭包中访问已 detached 的 ORM 对象
    outline_id_for_task = outline.id

    def _generate():
        from app.db.session import SessionLocal
        from sqlalchemy import update
        new_db = SessionLocal()
        try:
            generate_test_cases_for_outline(
                outline_id_for_task, scenes, new_db,
                category_ids=outline.category_ids,
                rule_template_id=effective_template_id,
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
        detail={"operation": "regenerate", "rule_template_id": effective_template_id},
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
