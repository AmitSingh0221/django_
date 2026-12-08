import os
import re
from typing import Any, Dict, List, TypedDict
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_ollama import ChatOllama
from langgraph.graph import END, StateGraph
from documents.models import KnowledgeDocument
from documents.services import get_document_chunks, get_vector_store

SUMMARY_PATTERN = re.compile(
    r"\b(summarize|summary|overview|tl;?dr|key points|what is this document about|main topics)\b",
    re.IGNORECASE,
)


class CopilotState(TypedDict, total=False):
    question: str
    user_id: int | None
    document_id: int | None
    is_summary: bool
    target_source: str | None
    route: str
    context: str
    sources: List[Dict[str, Any]]
    kb_grade: str
    web_context: str
    web_grade: str
    answer: str


def get_llm():
    return ChatOllama(
        model=os.getenv("OLLAMA_CHAT_MODEL", "llama3.2:3b"),
        base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
        temperature=0.1,
    )


def _is_summary_request(question: str) -> bool:
    return bool(SUMMARY_PATTERN.search(question))


def _resolve_target_document(
    user_id: int | None, document_id: int | None
) -> KnowledgeDocument | None:
    qs = KnowledgeDocument.objects.filter(status="indexed")
    if user_id is not None:
        qs = qs.filter(owner_id=user_id)
    if document_id is not None:
        return qs.filter(id=document_id).first()
    return qs.order_by("-created_at").first()


def _build_chroma_filter(
    user_id: int | None,
    document_id: int | None = None,
    source_name: str | None = None,
) -> Dict[str, Any] | None:
    filters: List[Dict[str, Any]] = []
    if user_id is not None:
        filters.append({"owner_id": user_id})
    if document_id is not None:
        filters.append({"document_id": document_id})
    elif source_name:
        filters.append({"source": source_name})

    if not filters:
        return None
    if len(filters) == 1:
        return filters[0]
    return {"$and": filters}


def router_node(state: CopilotState):
    q = state["question"]
    if _is_summary_request(q):
        return {"route": "rag", "is_summary": True}

    prompt = (
        "Classify this user question. Return exactly RAG if it asks about company/internal "
        "knowledge, policies, IT procedures, or uploaded documents. Return exactly DIRECT "
        "for greetings, general conversation, or unrelated general questions.\n"
        f"Question: {q}"
    )
    result = get_llm().invoke(prompt).content.strip().upper()
    route = "rag" if "RAG" in result else "direct"
    return {"route": route, "is_summary": False}


def retrieve_node(state: CopilotState):
    q = state["question"]
    user_id = state.get("user_id")
    document_id = state.get("document_id")
    is_summary = bool(state.get("is_summary"))

    target_doc = _resolve_target_document(user_id=user_id, document_id=document_id)
    resolved_doc_id = target_doc.id if target_doc else document_id
    resolved_source = target_doc.original_name if target_doc else None

    if is_summary and (resolved_doc_id is not None or resolved_source):
        chunks = get_document_chunks(
            document_id=resolved_doc_id,
            source_name=resolved_source,
            owner_id=user_id,
            limit=20,
        )
        if chunks:
            context_parts = [doc.page_content for doc in chunks]
            sources = [
                {
                    "source": doc.metadata.get("source", resolved_source or "unknown"),
                    "chunk": doc.metadata.get("chunk"),
                    "distance": None,
                }
                for doc in chunks
            ]
            return {
                "context": "\n\n".join(context_parts),
                "sources": sources,
                "target_source": resolved_source,
            }

    where_filter = _build_chroma_filter(
        user_id=user_id,
        document_id=resolved_doc_id,
        source_name=resolved_source,
    )
    store = get_vector_store()
    search_kwargs: Dict[str, Any] = {"k": 6 if is_summary else 5}
    if where_filter:
        search_kwargs["filter"] = where_filter

    try:
        docs = store.similarity_search_with_score(q, **search_kwargs)
    except TypeError:
        # Fallback if a custom wrapper uses where instead of filter
        search_kwargs.pop("filter", None)
        if where_filter:
            search_kwargs["where"] = where_filter
        docs = store.similarity_search_with_score(q, **search_kwargs)

    context_parts, sources = [], []
    for doc, score in docs:
        context_parts.append(doc.page_content)
        sources.append(
            {
                "source": doc.metadata.get("source", "unknown"),
                "chunk": doc.metadata.get("chunk"),
                "distance": float(score),
            }
        )
    return {
        "context": "\n\n".join(context_parts),
        "sources": sources,
        "target_source": resolved_source,
    }


def grade_kb_node(state: CopilotState):
    if not state.get("context", "").strip():
        return {"kb_grade": "weak"}
    prompt = (
        "Decide whether the context contains enough relevant evidence to answer the question. "
        "Reply only GOOD or WEAK.\n"
        f"Question: {state['question']}\nContext: {state['context'][:7000]}"
    )
    grade = get_llm().invoke(prompt).content.strip().upper()
    return {"kb_grade": "good" if "GOOD" in grade else "weak"}


def web_search_node(state: CopilotState):
    if state.get("is_summary"):
        return {"web_context": "", "web_grade": "weak"}

    api_key = os.getenv("TAVILY_API_KEY", "").strip()
    if not api_key:
        return {"web_context": "", "web_grade": "weak"}
    try:
        from langchain_community.tools.tavily_search import TavilySearchResults

        tool = TavilySearchResults(max_results=4, tavily_api_key=api_key)
        results = tool.invoke({"query": state["question"]})
        formatted = "\n".join(
            f"URL: {item.get('url', '')}\nContent: {item.get('content', '')}"
            for item in results
        )
        return {"web_context": formatted, "web_grade": "good" if formatted else "weak"}
    except Exception:
        return {"web_context": "", "web_grade": "weak"}


def grade_web_node(state: CopilotState):
    context = state.get("web_context", "")
    if not context.strip():
        return {"web_grade": "weak"}
    prompt = (
        "Does this web evidence provide relevant information to answer the question? "
        "Reply only GOOD or WEAK.\n"
        f"Question: {state['question']}\nEvidence: {context[:7000]}"
    )
    grade = get_llm().invoke(prompt).content.strip().upper()
    return {"web_grade": "good" if "GOOD" in grade else "weak"}


def generate_kb_node(state: CopilotState):
    doc_label = state.get("target_source") or "the retrieved internal documents"
    if state.get("is_summary"):
        system_msg = (
            f"You are a clear, thorough document assistant. Summarize {doc_label} using ONLY "
            "the provided context. Structure the summary with a brief overview and bulleted "
            "key topics/takeaways. Do not invent facts outside the context."
        )
    else:
        system_msg = (
            "You are an enterprise IT support assistant. Answer using ONLY the supplied internal "
            "context. If the context does not support a detail, say so. Be clear and actionable."
        )

    messages = [
        SystemMessage(content=system_msg),
        HumanMessage(
            content=(
                f"Question: {state['question']}\n\n"
                f"Internal context ({doc_label}):\n{state['context'][:12000]}"
            )
        ),
    ]
    answer = get_llm().invoke(messages).content
    return {"answer": answer}


def generate_web_node(state: CopilotState):
    prompt = (
        "You are an IT support assistant. Answer using the web evidence below. "
        "Distinguish external information from company policy. Do not invent facts. "
        "Mention that internal documentation did not provide a sufficient answer.\n"
        f"Question: {state['question']}\nWeb evidence:\n{state.get('web_context', '')}"
    )
    return {"answer": get_llm().invoke(prompt).content}


def direct_node(state: CopilotState):
    return {"answer": get_llm().invoke(state["question"]).content, "sources": []}


def fallback_node(state: CopilotState):
    return {
        "answer": (
            "I could not find sufficient evidence in the internal knowledge base, and no usable "
            "web evidence was available. Please contact your IT administrator or provide the "
            "relevant policy/document."
        )
    }


def after_route(state: CopilotState):
    return state["route"]


def after_kb_grade(state: CopilotState):
    return "generate_kb" if state["kb_grade"] == "good" else "web_search"


def after_web_grade(state: CopilotState):
    return "generate_web" if state["web_grade"] == "good" else "fallback"


def build_graph():
    graph = StateGraph(CopilotState)
    graph.add_node("router", router_node)
    graph.add_node("retrieve", retrieve_node)
    graph.add_node("grade_kb", grade_kb_node)
    graph.add_node("web_search", web_search_node)
    graph.add_node("grade_web", grade_web_node)
    graph.add_node("generate_kb", generate_kb_node)
    graph.add_node("generate_web", generate_web_node)
    graph.add_node("direct", direct_node)
    graph.add_node("fallback", fallback_node)

    graph.set_entry_point("router")
    graph.add_conditional_edges(
        "router",
        after_route,
        {"rag": "retrieve", "direct": "direct"},
    )
    graph.add_edge("retrieve", "grade_kb")
    graph.add_conditional_edges(
        "grade_kb",
        after_kb_grade,
        {"generate_kb": "generate_kb", "web_search": "web_search"},
    )
    graph.add_edge("web_search", "grade_web")
    graph.add_conditional_edges(
        "grade_web",
        after_web_grade,
        {"generate_web": "generate_web", "fallback": "fallback"},
    )
    for node in ["generate_kb", "generate_web", "direct", "fallback"]:
        graph.add_edge(node, END)
    return graph.compile()


def ask_copilot(
    question: str,
    user_id: int | None = None,
    document_id: int | None = None,
):
    result = build_graph().invoke(
        {
            "question": question,
            "user_id": user_id,
            "document_id": document_id,
        }
    )
    return {
        "answer": result.get("answer", ""),
        "sources": result.get("sources", []),
        "route": result.get("route", "unknown"),
    }