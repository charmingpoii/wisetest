"""Document preview service: convert uploaded files to browser-previewable formats."""
import json
import os
import re
import zipfile
from datetime import timedelta
from pathlib import Path
from typing import Optional

from app.core.config import settings
from app.core.time import utc_now
from jose import JWTError, jwt


PREVIEW_TOKEN_PURPOSE = "document-preview"
PREVIEW_ARTIFACT_TOKEN_PURPOSE = "document-preview-artifact"


def create_preview_token(
    document_id: int,
    user_id: int,
    purpose: str = PREVIEW_TOKEN_PURPOSE,
) -> tuple[str, object]:
    expires_at = utc_now() + timedelta(minutes=settings.PREVIEW_TOKEN_EXPIRE_MINUTES)
    token = jwt.encode(
        {
            "document_id": document_id,
            "user_id": user_id,
            "purpose": purpose,
            "exp": expires_at,
        },
        settings.SECRET_KEY,
        algorithm="HS256",
    )
    return token, expires_at


def validate_preview_token(
    token: str,
    document_id: int,
    user_id: int,
    purpose: str = PREVIEW_TOKEN_PURPOSE,
) -> bool:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])
    except JWTError:
        return False
    return (
        payload.get("purpose") == purpose
        and int(payload.get("document_id", -1)) == document_id
        and int(payload.get("user_id", -1)) == user_id
    )


def _get_absolute_path(file_path: str) -> str:
    """Resolve a possibly relative upload path to an absolute path."""
    if os.path.isabs(file_path) and os.path.exists(file_path):
        return file_path
    return os.path.join(settings.UPLOAD_DIR, os.path.basename(file_path))


def _docx_to_html(file_path: str) -> str:
    """Convert a DOCX file to a simple HTML preview."""
    from docx import Document
    from docx.enum.text import WD_PARAGRAPH_ALIGNMENT

    doc = Document(file_path)
    parts = [
        '<div style="font-family: \"Microsoft YaHei\", Arial, sans-serif; line-height: 1.6; color: #1e293b;">',
    ]

    # Paragraphs
    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        style_name = para.style.name if para.style else "Normal"
        alignment = ""
        if para.alignment == WD_PARAGRAPH_ALIGNMENT.CENTER:
            alignment = ' style="text-align: center;"'
        elif para.alignment == WD_PARAGRAPH_ALIGNMENT.RIGHT:
            alignment = ' style="text-align: right;"'

        if style_name.startswith("Heading"):
            level = style_name.replace("Heading", "").strip()
            try:
                level = int(level)
            except ValueError:
                level = 1
            parts.append(f'<h{level}{alignment}>{_escape_html(text)}</h{level}>')
        else:
            # Handle runs for bold/italic
            inner = ""
            for run in para.runs:
                chunk = _escape_html(run.text)
                if run.bold and run.italic:
                    chunk = f"<strong><em>{chunk}</em></strong>"
                elif run.bold:
                    chunk = f"<strong>{chunk}</strong>"
                elif run.italic:
                    chunk = f"<em>{chunk}</em>"
                inner += chunk
            if not inner:
                inner = _escape_html(text)
            parts.append(f'<p{alignment}>' + inner + '</p>')

    # Tables
    for table in doc.tables:
        parts.append('<table style="border-collapse: collapse; width: 100%; margin: 16px 0;">')
        for row in table.rows:
            parts.append('<tr>')
            for cell in row.cells:
                text = "<br>".join(_escape_html(p.text) for p in cell.paragraphs if p.text.strip())
                parts.append(
                    f'<td style="border: 1px solid #cbd5e1; padding: 8px;">{text}</td>'
                )
            parts.append('</tr>')
        parts.append('</table>')

    parts.append('</div>')
    return "\n".join(parts)


def _xlsx_to_html(file_path: str) -> str:
    """Convert an Excel workbook to HTML tables (one per sheet)."""
    from openpyxl import load_workbook

    wb = load_workbook(file_path, data_only=True)
    parts = [
        '<div style="font-family: \"Microsoft YaHei\", Arial, sans-serif; color: #1e293b;">',
    ]

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        parts.append(f'<h3 style="margin: 16px 0 8px;">{_escape_html(sheet_name)}</h3>')
        parts.append('<table style="border-collapse: collapse; width: 100%; margin-bottom: 24px;">')
        for row in ws.iter_rows(values_only=True):
            parts.append('<tr>')
            for value in row:
                text = _escape_html(str(value) if value is not None else "")
                parts.append(f'<td style="border: 1px solid #cbd5e1; padding: 6px;">{text}</td>')
            parts.append('</tr>')
        parts.append('</table>')

    parts.append('</div>')
    return "\n".join(parts)


def _xmind_to_html(file_path: str) -> str:
    """Convert an XMind file to a nested HTML outline."""
    parts = [
        '<div style="font-family: \"Microsoft YaHei\", Arial, sans-serif; color: #1e293b;">',
    ]

    def build_html(node: dict, level: int = 0) -> str:
        title = node.get("title", "")
        if not title:
            return ""
        margin = level * 24
        children = node.get("children", {}).get("attached", [])
        children_html = ""
        if children:
            children_html = "\n".join(build_html(child, level + 1) for child in children)
        return (
            f'<div style="margin-left: {margin}px; margin-top: 8px;">'
            f'<div style="padding: 6px 10px; background: #f1f5f9; border-radius: 6px; display: inline-block; min-width: 120px;">'
            f'{_escape_html(title)}</div>'
            f'{children_html}'
            f'</div>'
        )

    with zipfile.ZipFile(file_path, "r") as zf:
        if "content.json" in zf.namelist():
            data = json.loads(zf.read("content.json"))
            sheets = data if isinstance(data, list) else [data]
            for sheet in sheets:
                root = sheet.get("rootTopic", {})
                if root:
                    parts.append(build_html(root))
        elif "content.xml" in zf.namelist():
            import xml.etree.ElementTree as ET

            root = ET.fromstring(zf.read("content.xml"))

            def tag_name(element) -> str:
                return element.tag.rsplit("}", 1)[-1]

            def child_topics(element):
                topics = []
                for child in element:
                    if tag_name(child) == "topic":
                        topics.append(child)
                    else:
                        topics.extend(child_topics(child))
                return topics

            def xml_topic_to_dict(topic):
                title = next((child.text or "" for child in topic if tag_name(child) == "title"), "")
                direct_topics = []
                for child in topic:
                    if tag_name(child) != "title":
                        direct_topics.extend(child_topics(child))
                return {
                    "title": title,
                    "children": {"attached": [xml_topic_to_dict(child) for child in direct_topics]},
                }

            for sheet in (element for element in root.iter() if tag_name(element) == "sheet"):
                topic = next((element for element in sheet if tag_name(element) == "topic"), None)
                if topic is not None:
                    parts.append(build_html(xml_topic_to_dict(topic)))
        else:
            parts.append("<p>暂不支持该 XMind 版本的预览</p>")

    parts.append('</div>')
    return "\n".join(parts)


def _read_text(file_path: str) -> str:
    """Read raw text from a file."""
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def _escape_html(text: str) -> str:
    """Escape HTML special characters."""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def build_preview(document, file_path: Optional[str] = None) -> dict:
    """Build a preview payload for a Document object.

    Returns a dict with keys:
        preview_type: "pdf" | "html" | "text" | "markdown" | "unsupported"
        url?: str
        html?: str
        content?: str
        message?: str
    """
    file_path = file_path or _get_absolute_path(document.file_path or "")
    original_suffix = Path(document.original_name or document.filename or "").suffix.lower()
    file_type = original_suffix or (document.file_type or "").lower()

    if not os.path.exists(file_path):
        return {
            "preview_type": "unsupported",
            "message": "源文件不存在或已丢失",
        }

    # File download/view endpoint (guaranteed to be proxied via /api)
    file_url = f"/api/documents/{document.id}/preview/file"

    # PDF: serve via dedicated file endpoint
    if file_type == ".pdf":
        return {
            "preview_type": "pdf",
            "url": file_url,
        }

    if file_type in {".png", ".jpg", ".jpeg", ".gif", ".webp"}:
        return {
            "preview_type": "image",
            "url": file_url,
        }

    if file_type in {".mp3", ".wav", ".m4a"}:
        return {"preview_type": "audio", "url": file_url}

    if file_type in {".mp4", ".webm", ".mov"}:
        return {"preview_type": "video", "url": file_url}

    # DOCX
    if file_type == ".docx":
        return {
            "preview_type": "docx",
            "url": file_url,
            "status": document.preview_status,
            "artifact_url": (
                f"/api/documents/{document.id}/preview/artifact"
                if document.preview_status == "completed" and document.preview_storage_key
                else None
            ),
        }

    # XMind
    if file_type == ".xmind":
        try:
            return {
                "preview_type": "html",
                "html": _xmind_to_html(file_path),
            }
        except Exception as e:
            return {
                "preview_type": "unsupported",
                "message": f"XMind 预览失败: {e}",
                "url": file_url,
            }

    # Excel
    if file_type == ".xlsx":
        try:
            return {
                "preview_type": "html",
                "html": _xlsx_to_html(file_path),
            }
        except Exception as e:
            return {
                "preview_type": "unsupported",
                "message": f"Excel 预览失败: {e}",
                "url": file_url,
            }

    # Markdown
    if file_type in (".md", ".markdown"):
        return {
            "preview_type": "markdown",
            "content": _read_text(file_path),
        }

    # Plain text
    if file_type == ".txt":
        return {
            "preview_type": "text",
            "content": _read_text(file_path),
        }

    if file_type in {".doc", ".xls"}:
        if document.preview_status == "completed" and document.preview_storage_key:
            return {
                "preview_type": "converted_pdf",
                "status": "completed",
                "artifact_url": f"/api/documents/{document.id}/preview/artifact",
            }
        return {
            "preview_type": "conversion",
            "status": document.preview_status,
            "message": document.preview_error or "Office 预览文件正在生成",
        }

    # Anything else
    return {
        "preview_type": "unsupported",
        "message": f"暂不支持 {file_type} 格式的在线预览，可下载后查看",
        "url": file_url,
    }
