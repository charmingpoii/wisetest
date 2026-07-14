import contextlib
import time
import uuid
from typing import List, Optional, Dict, Any, Tuple, Type
from pydantic import BaseModel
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

from app.core.logging import LOGGER as logger
from app.core.config import settings
from app.db.session import SessionLocal
from app.schemas.rag import SearchResult, ChatResponse, SearchResponse
from app.services.llm_usage_service import record_llm_usage
from app.services.retrieval import build as build_retrieval_strategy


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
        logger.info(f"[RAG] python-docx failed for {file_path}: {e}, falling back to XML extraction")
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
        # 专门用于结构化生成任务（场景抽取、测试用例生成）的低温 LLM
        self.llm_gen = ChatOpenAI(
            openai_api_base=settings.LLM_BASE_URL,
            openai_api_key=settings.LLM_API_KEY,
            model=settings.LLM_MODEL,
            temperature=settings.LLM_GEN_TEMPERATURE,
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
        self.strategy = build_retrieval_strategy(
            settings.RETRIEVAL_STRATEGY,
            self.vectorstore,
            self.embeddings,
            settings,
        )
        self.qa_prompt = None
        self.retriever = None
        self._init_qa_chain()

    def get_structured_llm(self, output_schema: Type[BaseModel]) -> Any:
        """返回一个绑定 Pydantic schema 的结构化输出 LLM。"""
        return self.llm_gen.with_structured_output(output_schema, method="json_mode")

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

        self.retriever = StrategyRetriever(self.strategy, top_k=5)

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

        # Add new chunks with deterministic IDs so evaluation datasets can reference them
        if chunks:
            chunk_ids = [f"{document_id}_{idx}" for idx in range(len(chunks))]
            self.vectorstore.add_documents(chunks, ids=chunk_ids)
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
        返回 [(Document, score), ...] 列表，score 越高表示越相关。
        """
        if not document_ids:
            return []

        filter_metadata = {"document_id": {"$in": document_ids}}
        try:
            return self.strategy.search(query, top_k=top_k, filter_metadata=filter_metadata)
        except Exception as e:
            logger.info(f"[RAG] search_by_document_ids failed: {e}")
            return []

    def search_with_strategy(
        self,
        query: str,
        strategy_name: str,
        top_k: int = 20,
        filter_metadata: Optional[Dict[str, Any]] = None,
    ) -> SearchResponse:
        """Use a specific retrieval strategy for a single query."""
        from app.services.retrieval import build as build_strategy

        strategy = build_strategy(strategy_name, self.vectorstore, self.embeddings, settings)
        return self._build_search_response(query, strategy.search(query, top_k, filter_metadata))

    def search(
        self,
        query: str,
        top_k: int = 20,
        filter_metadata: Optional[Dict[str, Any]] = None,
    ) -> SearchResponse:
        """Search knowledge base with the active strategy."""
        results = self.strategy.search(query, top_k=top_k, filter_metadata=filter_metadata)
        return self._build_search_response(query, results)

    def _build_search_response(
        self,
        query: str,
        results: List[Tuple[LCDocument, float]],
    ) -> SearchResponse:
        """Normalize scores to 0.7~1.0 and build SearchResponse."""
        if not results:
            return SearchResponse(query=query, results=[])

        scores = [float(score) for _, score in results]
        min_score = min(scores)
        max_score = max(scores)

        search_results = []
        for (doc, _), raw_score in zip(results, scores):
            if max_score > min_score:
                similarity = 0.7 + 0.3 * (raw_score - min_score) / (max_score - min_score)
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
        start = time.perf_counter()
        response = self.llm.invoke(prompt)
        answer = response.content
        latency_ms = int((time.perf_counter() - start) * 1000)
        try:
            with contextlib.closing(SessionLocal()) as usage_db:
                record_llm_usage(
                    usage_db,
                    outline_id=None,
                    scene_index=None,
                    request_type="chat",
                    response=response,
                    latency_ms=latency_ms,
                )
        except Exception as e:
            logger.info(f"[LLM_USAGE] failed to record chat usage: {e}")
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


class StrategyRetriever:
    """LangChain-compatible retriever wrapper around a RetrievalStrategy."""

    def __init__(self, strategy, top_k: int = 5):
        self.strategy = strategy
        self.top_k = top_k

    def get_relevant_documents(self, query: str) -> List[LCDocument]:
        results = self.strategy.search(query, top_k=self.top_k)
        return [doc for doc, _ in results]

    def invoke(self, query: str) -> List[LCDocument]:
        return self.get_relevant_documents(query)


# Singleton
rag_service = RAGService()
