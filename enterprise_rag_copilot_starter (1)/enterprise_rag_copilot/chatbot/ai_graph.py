from typing import TypedDict, List, Dict, Any
from langgraph.graph import StateGraph, END
from langchain_ollama import ChatOllama
from langchain_core.messages import HumanMessage, SystemMessage
from documents.services import get_vector_store
import os

class CopilotState(TypedDict, total=False):
    question: str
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

def router_node(state: CopilotState):
    q = state["question"]
    prompt = (
        "Classify this user question. Return exactly RAG if it asks about company/internal "
        "knowledge, policies, IT procedures, or uploaded documents. Return exactly DIRECT "
        "for greetings, general conversation, or unrelated general questions.\n"
        f"Question: {q}"
    )
    result = get_llm().invoke(prompt).content.strip().upper()
    route = "rag" if "RAG" in result else "direct"
    return {"route": route}

def retrieve_node(state: CopilotState):
    docs = get_vector_store().similarity_search_with_score(state["question"], k=5)
    context_parts, sources = [], []
    for doc, score in docs:
        context_parts.append(doc.page_content)
        sources.append({"source": doc.metadata.get("source", "unknown"),
                        "chunk": doc.metadata.get("chunk"), "distance": float(score)})
    return {"context": "\n\n".join(context_parts), "sources": sources}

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
    api_key = os.getenv("TAVILY_API_KEY", "").strip()
    if not api_key:
        return {"web_context": "", "web_grade": "weak"}
    try:
        from langchain_community.tools.tavily_search import TavilySearchResults
        tool = TavilySearchResults(max_results=4, tavily_api_key=api_key)
        results = tool.invoke({"query": state["question"]})
        formatted = "\n".join(
            f"URL: {item.get('url','')}\nContent: {item.get('content','')}"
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
    prompt = (
        "You are an enterprise IT support assistant. Answer using ONLY the supplied internal "
        "context. If the context does not support a detail, say so. Be clear and actionable.\n"
        f"Question: {state['question']}\nInternal context:\n{state['context']}"
    )
    answer = get_llm().invoke(prompt).content
    return {"answer": answer}

def generate_web_node(state: CopilotState):
    prompt = (
        "You are an IT support assistant. Answer using the web evidence below. "
        "Distinguish external information from company policy. Do not invent facts. "
        "Mention that internal documentation did not provide a sufficient answer.\n"
        f"Question: {state['question']}\nWeb evidence:\n{state.get('web_context','')}"
    )
    return {"answer": get_llm().invoke(prompt).content}

def direct_node(state: CopilotState):
    return {"answer": get_llm().invoke(state["question"]).content, "sources": []}

def fallback_node(state: CopilotState):
    return {"answer": (
        "I could not find sufficient evidence in the internal knowledge base, and no usable "
        "web evidence was available. Please contact your IT administrator or provide the "
        "relevant policy/document."
    )}

def after_route(state):
    return state["route"]

def after_kb_grade(state):
    return "generate_kb" if state["kb_grade"] == "good" else "web_search"

def after_web_grade(state):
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
    graph.add_conditional_edges("router", after_route, {
        "rag": "retrieve", "direct": "direct"
    })
    graph.add_edge("retrieve", "grade_kb")
    graph.add_conditional_edges("grade_kb", after_kb_grade, {
        "generate_kb": "generate_kb", "web_search": "web_search"
    })
    graph.add_edge("web_search", "grade_web")
    graph.add_conditional_edges("grade_web", after_web_grade, {
        "generate_web": "generate_web", "fallback": "fallback"
    })
    for node in ["generate_kb", "generate_web", "direct", "fallback"]:
        graph.add_edge(node, END)
    return graph.compile()

def ask_copilot(question: str):
    result = build_graph().invoke({"question": question})
    return {"answer": result.get("answer", ""), "sources": result.get("sources", []),
            "route": result.get("route", "unknown")}
