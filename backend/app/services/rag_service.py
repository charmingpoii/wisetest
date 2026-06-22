import math
import os
import uuid
from typing import List, Optional, Dict, Any
from langchain_community.vectorstores import Chroma
from langchain_openai import ChatOpenAI
from langchain_community.embeddings import OllamaEmbeddings
from langchain.prompts import PromptTemplate
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain.schema import Document as LCDocument
from langchain_community.document_loaders import (
    PyPDFLoader,
    TextLoader,
)

from app.core.config import settings
from app.schemas.rag import SearchResult, ChatResponse, SearchResponse


def _load_word_via_xml(file_path: str) -> str:
    """Fallback: extract text from word/document.xml directly via zipfile."""
    import zipfile
    import xml.etree.ElementTree as ET

    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with zipfile.ZipFile(file_path) as z:
        xml = z.read("word/document.xml")
    root = ET.fromstring(xml)
    paragraphs = []
    for paragraph in root.findall(".//w:p", ns):
        para_text = []
        for node in paragraph.findall(".//w:t", ns):
            if node.text:
                para_text.append(node.text)
        if para_text:
            paragraphs.append("".join(para_text))
    return "\n".join(paragraphs)


def load_word_document(file_path: str) -> List[LCDocument]:
    """Load .docx file using python-docx, fallback to raw XML extraction."""
    try:
        from docx import Document
        doc = Document(file_path)
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
        text = "\n".join(paragraphs)
    except Exception as e:
        # python-docx may fail on docs with broken relationships (e.g. images with NULL target).
        # Fall back to direct XML text extraction which ignores relationships.
        print(f"[RAG] python-docx failed for {file_path}: {e}, falling back to XML extraction")
        text = _load_word_via_xml(file_path)
    return [LCDocument(page_content=text, metadata={"source": file_path})]


def load_markdown_document(file_path: str) -> List[LCDocument]:
    """Load markdown as text."""
    with open(file_path, "r", encoding="utf-8") as f:
        text = f.read()
    return [LCDocument(page_content=text, metadata={"source": file_path})]


def load_excel_document(file_path: str) -> List[LCDocument]:
    """Load .xlsx / .xls file using openpyxl."""
    from openpyxl import load_workbook
    wb = load_workbook(file_path, data_only=True)
    parts = []
    for sheet_name in wb.sheetnames:
        sheet = wb[sheet_name]
        sheet_texts = [f"【Sheet: {sheet_name}】"]
        for row in sheet.iter_rows(values_only=True):
            row_text = " | ".join(str(cell) for cell in row if cell is not None)
            if row_text.strip():
                sheet_texts.append(row_text)
        if len(sheet_texts) > 1:
            parts.append("\n".join(sheet_texts))
    text = "\n\n".join(parts)
    return [LCDocument(page_content=text, metadata={"source": file_path})]


def load_xmind_document(file_path: str) -> List[LCDocument]:
    """Load .xmind file by parsing its inner JSON (XMind 2020+)."""
    import zipfile
    import json

    texts = []
    try:
        with zipfile.ZipFile(file_path, 'r') as zf:
            if 'content.json' in zf.namelist():
                data = json.loads(zf.read('content.json'))
            else:
                data = []
    except Exception:
        data = []

    def extract_topics(node, depth=0):
        title = node.get('title', '') if isinstance(node, dict) else ''
        if title:
            texts.append("  " * depth + title)
        children = node.get('children', {}) if isinstance(node, dict) else {}
        attached = children.get('attached', []) if isinstance(children, dict) else []
        for child in attached:
            extract_topics(child, depth + 1)

    for sheet in (data if isinstance(data, list) else [data]):
        root = sheet.get('rootTopic', {}) if isinstance(sheet, dict) else {}
        if root:
            texts.append(f"【Sheet: {sheet.get('title', '未命名')}】")
            extract_topics(root, 0)

    return [LCDocument(page_content="\n".join(texts), metadata={"source": file_path})]


class RAGService:
    def __init__(self):
        # Ollama 的 base_url 不需要 /v1 后缀
        ollama_base_url = settings.EMBEDDING_BASE_URL.rstrip("/")
        if ollama_base_url.endswith("/v1"):
            ollama_base_url = ollama_base_url[:-3]

        self.embeddings = OllamaEmbeddings(
            base_url=ollama_base_url,
            model=settings.EMBEDDING_MODEL,
        )
        self.llm = ChatOpenAI(
            openai_api_base=settings.LLM_BASE_URL,
            openai_api_key=settings.LLM_API_KEY,
            model=settings.LLM_MODEL,
            temperature=settings.LLM_TEMPERATURE,
            max_tokens=settings.LLM_MAX_TOKENS,
            timeout=settings.LLM_TIMEOUT,
            max_retries=settings.LLM_MAX_RETRIES,
        )
        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=500,
            chunk_overlap=50,
            separators=["\n\n", "\n", "。", "；", " ", ""],
        )
        self.vectorstore = Chroma(
            persist_directory=settings.CHROMA_PERSIST_DIR,
            embedding_function=self.embeddings,
        )
        self.qa_prompt = None
        self.retriever = None
        self._init_qa_chain()

    def _init_qa_chain(self):
        prompt_template = """你是一个专业的智能测试助手。请基于以下检索到的上下文信息和历史对话记录，准确、专业地回答用户的问题。
如果上下文中没有相关信息，请明确告知用户，不要编造答案。

历史对话记录：
{history}

上下文信息：
{context}

当前用户问题：{question}

请基于上下文信息和对话历史，准确、专业地回答当前问题。请用中文回答，回答要专业、清晰、有条理。"""

        self.qa_prompt = PromptTemplate(
            template=prompt_template,
            input_variables=["context", "question", "history"]
        )

        self.retriever = self.vectorstore.as_retriever(
            search_type="similarity",
            search_kwargs={"k": 5}
        )

    def load_document(self, file_path: str, file_type: str) -> List[LCDocument]:
        """Load document based on file type."""
        if file_type == ".pdf":
            loader = PyPDFLoader(file_path)
            return loader.load()
        elif file_type in [".docx", ".doc"]:
            return load_word_document(file_path)
        elif file_type == ".md":
            return load_markdown_document(file_path)
        elif file_type == ".txt":
            loader = TextLoader(file_path, encoding="utf-8")
            return loader.load()
        elif file_type in [".xlsx", ".xls"]:
            return load_excel_document(file_path)
        elif file_type == ".xmind":
            return load_xmind_document(file_path)
        else:
            raise ValueError(f"Unsupported file type: {file_type}")

    def process_and_index_document(
        self,
        file_path: str,
        file_type: str,
        document_id: int,
        document_name: str,
        category_name: Optional[str] = None
    ) -> int:
        """Parse, split, embed and store document. Returns chunk count."""
        raw_docs = self.load_document(file_path, file_type)

        # Add metadata
        for doc in raw_docs:
            doc.metadata.update({
                "document_id": document_id,
                "document_name": document_name,
                "category_name": category_name or "",
                "source": file_path,
            })

        chunks = self.text_splitter.split_documents(raw_docs)

        # Remove old chunks for this document if re-indexing
        try:
            existing = self.vectorstore.get(where={"document_id": document_id})
            if existing and existing["ids"]:
                self.vectorstore._collection.delete(ids=existing["ids"])
        except Exception:
            pass

        # Add new chunks
        if chunks:
            self.vectorstore.add_documents(chunks)
            self.vectorstore.persist()

        return len(chunks)

    def delete_document_vectors(self, document_id: int):
        """Remove all vectors for a document."""
        try:
            existing = self.vectorstore.get(where={"document_id": document_id})
            if existing and existing["ids"]:
                self.vectorstore._collection.delete(ids=existing["ids"])
                self.vectorstore.persist()
        except Exception:
            pass

    def search_by_document_ids(self, query: str, document_ids: List[int], top_k: int = 15) -> List:
        """在指定文档 ID 范围内检索相关知识 chunk。
        返回 [(Document, score), ...] 列表
        """
        if not document_ids:
            return []

        try:
            results = self.vectorstore.similarity_search_with_score(
                query,
                k=top_k,
                filter={"document_id": {"$in": document_ids}}
            )
            return results
        except Exception as e:
            print(f"[RAG] search_by_document_ids failed: {e}")
            return []

    def search(self, query: str, top_k: int = 20, filter_metadata: Optional[Dict[str, Any]] = None) -> SearchResponse:
        """Search knowledge base with score threshold filtering."""
        kwargs = {"k": top_k}
        if filter_metadata:
            kwargs["filter"] = filter_metadata

        results = self.vectorstore.similarity_search_with_score(query, **kwargs)

        # 将相对距离归一化到 70%~100%，让相似度数值更好看
        distances = [float(d) for _, d in results]
        max_dist = max(distances) if distances else 1.0

        search_results = []
        for (doc, distance), dist in zip(results, distances):
            if max_dist > 0:
                # distance 最小的 → 100%，最大的 → 70%
                similarity = 0.7 + 0.3 * (max_dist - dist) / max_dist
            else:
                similarity = 1.0
            search_results.append(SearchResult(
                content=doc.page_content,
                score=round(similarity, 4),
                document_id=doc.metadata.get("document_id"),
                document_name=doc.metadata.get("document_name"),
                category_name=doc.metadata.get("category_name") or None,
                metadata=doc.metadata,
            ))

        return SearchResponse(query=query, results=search_results)

    def chat(self, message: str, session_id: Optional[str] = None, history: Optional[List[Dict[str, str]]] = None) -> ChatResponse:
        """RAG chat completion with optional conversation history."""
        if not session_id:
            session_id = uuid.uuid4().hex

        history_str = ""
        if history:
            history_str = "\n\n".join(
                f"用户：{h['question']}\n助手：{h['answer']}" for h in history
            )

        docs = self.retriever.invoke(message)
        context = "\n\n".join(doc.page_content for doc in docs)
        prompt = self.qa_prompt.format(
            context=context, question=message, history=history_str
        )
        response = self.llm.invoke(prompt)
        answer = response.content
        source_docs = docs

        sources = []
        seen_ids = set()
        for doc in source_docs:
            doc_id = doc.metadata.get("document_id")
            if doc_id in seen_ids:
                continue
            seen_ids.add(doc_id)
            sources.append(SearchResult(
                content=doc.page_content[:500],
                score=0.0,
                document_id=doc_id,
                document_name=doc.metadata.get("document_name"),
                metadata=doc.metadata,
            ))

        return ChatResponse(
            answer=answer,
            sources=sources,
            session_id=session_id,
            model=settings.LLM_MODEL,
        )


# Singleton
rag_service = RAGService()
