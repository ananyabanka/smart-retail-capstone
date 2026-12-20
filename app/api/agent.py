"""
agent.py - the LangGraph shopping assistant.

Graph:
    START -> [agent] --(LLM asked for a tool?)-- yes -> [tools] -> back to [agent]
                     +-- no (final answer) ---------> END

The customer ID comes from the app, never from the LLM: the tools are built
around it in make_tools(), so a user can't ask for someone else's data.
"""

import json
import os
from functools import lru_cache
from typing import Annotated, TypedDict

from dotenv import load_dotenv
from langchain_core.messages import AnyMessage, SystemMessage
from langchain_core.tools import tool
from langgraph.errors import GraphRecursionError
from langgraph.graph import START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition

from app.api import tools as T

load_dotenv()

# Chat model served by Databricks (Playground -> Get code shows the exact name). No API key:
# it uses your own Databricks browser sign-in. Change it in .env with AGENT_CHAT_ENDPOINT.
MODEL_NAME = os.getenv("AGENT_CHAT_ENDPOINT", "databricks-gpt-oss-120b")

SYSTEM_PROMPT = """You are the shopping assistant for a Brazilian online store (Olist data).
- Use the tools to answer; never invent products, prices, ratings or stock numbers.
- Products have no names: describe them by category and product ID.
- All money amounts are in Brazilian reais: write them as R$ (never $ or USD).
- Categories are lowercase English words joined by underscores, e.g. health_beauty,
  bed_bath_table, sports_leisure. Search with one simple word like "health" or "sports".
- For returns, refunds, delivery, warranty or other shop-policy questions, call return_policy
  with the customer's question and answer only from what it returns. Mention the document it came from.
- my_orders gives a summary of the customer's orders (count, total spend, dates), not a list.
- You can only see the current customer's own data.
- Say which tool your answer came from.
- If the question is not about shopping, say you can't help with that."""


class State(TypedDict):
    # add_messages = append new messages to the list instead of replacing it
    messages: Annotated[list[AnyMessage], add_messages]


def make_tools(customer_id: str):
    @tool
    def search_products(category: str) -> list:
        """Find best-selling products in a category. Pass one simple word, e.g. 'health', 'sports', 'toys'."""
        return T.search_products(category)

    @tool
    def check_stock(product_id: str) -> list:
        """Check stock for one product ID: units on hand per warehouse, days of cover, low-stock flag."""
        return T.check_stock(product_id)

    @tool
    def my_orders() -> list:
        """Summary of the logged-in customer's orders: number of orders, total spend, first and last order dates."""
        return T.my_orders(customer_id)

    @tool
    def recommend() -> dict:
        """Recommend top-rated, in-stock products for the logged-in customer and show their customer segment."""
        return T.recommend(customer_id)

    @tool
    def return_policy(question: str) -> dict:
        """Answer questions about returns, refunds, delivery, warranty and other shop policies
        from the shop's FAQ documents. Pass the customer's question in full. Returns an answer and its sources."""
        return T.return_policy(question)

    return [search_products, check_stock, my_orders, recommend, return_policy]


@lru_cache(maxsize=1)
def _workspace():
    """Sign in to Databricks once (browser), then reuse the same sign-in."""
    from databricks.sdk import WorkspaceClient

    host = os.getenv("DATABRICKS_HOST") or f"https://{os.getenv('DATABRICKS_SERVER_HOSTNAME', '')}"
    if os.getenv("DATABRICKS_CLIENT_ID") and os.getenv("DATABRICKS_CLIENT_SECRET"):
        # Service principal (hosted app, e.g. Streamlit Community Cloud - no browser there)
        login = {"client_id": os.environ["DATABRICKS_CLIENT_ID"],
                 "client_secret": os.environ["DATABRICKS_CLIENT_SECRET"], "auth_type": "oauth-m2m"}
    elif os.getenv("DATABRICKS_TOKEN"):
        login = {"token": os.environ["DATABRICKS_TOKEN"]}
    else:
        login = {"auth_type": "external-browser"}
    try:
        # Older Databricks SDKs: give up after ~1 minute instead of retrying for 5-10 minutes
        return WorkspaceClient(host=host, retry_timeout_seconds=60, **login)
    except TypeError:
        # Newer SDKs don't accept that setting - use their default
        return WorkspaceClient(host=host, **login)


def _make_llm():
    """The chat model the agent thinks with. Imported here so the tests don't need it."""
    from databricks_langchain import ChatDatabricks

    return ChatDatabricks(model=MODEL_NAME, workspace_client=_workspace(), temperature=0)
    # Backup (Groq, only if IT allows api.groq.com) - swap the return line for:
    #   from langchain_groq import ChatGroq
    #   return ChatGroq(model="openai/gpt-oss-120b", temperature=0)


def _text(content) -> str:
    """Reasoning models (e.g. gpt-oss) can return [thinking part, text part]. Keep only the text."""
    if isinstance(content, list):
        return "".join(p.get("text", "") for p in content
                       if isinstance(p, dict) and p.get("type") == "text")
    return content or ""


def build_graph(customer_id: str, llm=None):
    tools = make_tools(customer_id)
    llm = (llm or _make_llm()).bind_tools(tools)

    def agent_node(state: State):
        messages = [SystemMessage(content=SYSTEM_PROMPT)] + state["messages"]
        return {"messages": [llm.invoke(messages)]}

    graph = StateGraph(State)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", ToolNode(tools))

    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", tools_condition)  # goes to "tools" or END
    graph.add_edge("tools", "agent")

    return graph.compile()


def faq_sources(messages) -> list[str]:
    """Collect the document sources from every return_policy tool result in the chat."""
    sources = []
    for m in messages:
        if m.type == "tool" and m.name == "return_policy":
            try:
                sources += json.loads(m.content).get("sources", [])
            except (TypeError, ValueError, AttributeError):
                pass  # not JSON (e.g. a tool error message) -> no sources
    return list(dict.fromkeys(sources))  # remove duplicates, keep the order


def ask(customer_id: str, question: str) -> dict:
    app_graph = build_graph(customer_id)
    try:
        result = app_graph.invoke(
            {"messages": [("user", question)]},
            config={"recursion_limit": 12},  # max steps, stops endless tool loops
        )
    except GraphRecursionError:
        return {
            "answer": "Sorry, that took too many steps. Please ask a simpler question.",
            "tools_used": [],
            "sources": [],
        }

    msgs = result["messages"]
    tools_used = [m.name for m in msgs if m.type == "tool"]
    return {"answer": _text(msgs[-1].content), "tools_used": tools_used, "sources": faq_sources(msgs)}


if __name__ == "__main__":
    # Prints the graph as Mermaid text - paste it into mermaid.live for a picture for your slides.
    class _NoModel:  # drawing the graph doesn't need the real model or a sign-in
        def bind_tools(self, tools):
            return self

    print(build_graph("a" * 32, llm=_NoModel()).get_graph().draw_mermaid())
