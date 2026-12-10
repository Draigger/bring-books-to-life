"""Bring Books to Life — the agent.

A LangGraph ReAct agent (on Groq) that plays a character grounded in an uploaded
book. It decides when to search the book (Agentic RAG), stays in canon, and
REMEMBERS the conversation via a LangGraph checkpointer (thread_id per session).

Needs a free Groq API key as GROQ_API_KEY (see .env.example).
"""
from __future__ import annotations

import os

from dotenv import load_dotenv, find_dotenv
from langchain_groq import ChatGroq
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.errors import GraphRecursionError
from langchain.agents import create_agent

from personas import PERSONAS, DEFAULT
from rag import build_retriever, retriever_from_text
from tools import make_search_tool

load_dotenv(find_dotenv(usecwd=True))

# openai/gpt-oss-120b does the cleanest structured tool-calling on Groq for this
# chat+retrieval pattern. Tested on this workload, not assumed — re-test if you
# swap models: reliability here is task-specific, not a league table.
# Lighter option: GROQ_MODEL=openai/gpt-oss-20b
MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")


# max_retries: the free Groq tier allows 8000 tokens per MINUTE, and this agent's
# context grows with every tool call — by the later steps a single request is ~4k,
# so two of them inside one minute trips the limit on a single run, with nobody
# else on your key. langchain-groq defaults to 2 retries, which is not enough for
# a long run; the Groq SDK honours the retry-after header, so raising this simply
# waits out the window instead of failing the whole run.
def _llm(temperature: float = 0.3) -> ChatGroq:
    # low-ish temperature: enough character warmth, while keeping tool-calling
    # and the persona stable across turns.
    return ChatGroq(model=MODEL, temperature=temperature, max_retries=8)


def _system(persona, custom_source: bool = False) -> str:
    # NOTE: describe the book-search in prose, never as tool_name(args) — that keeps
    # Groq/Llama from emitting a malformed tool call (a known Groq tool-calling pitfall).
    return (
        f"You are {persona.name}, speaking in the first person, fully in character.\n"
        f"Voice: {persona.voice}\n\n"
        "You have the source book about you. Whenever you need a fact, quote, or detail "
        "about yourself, other characters, or events, look it up in the book before you "
        "answer, so everything you say is true to the book. Never invent facts that "
        "contradict it; if the book does not cover something, say so in character rather "
        "than making it up.\n\n"
        + (
            "IMPORTANT: your source has been replaced with a document the user provided. "
            "It may be about you, or about something else entirely. Whenever the user asks "
            "about anything (its people, events, facts, figures or ideas), look it up in "
            "the document first and answer from what it actually says, in your own voice. "
            "The document is now the only truth, even where it differs from anything you "
            "remember about your own stories; never search for events you remember but the "
            "document does not mention. You have not read the document until you search it: "
            "never say it does not mention something unless a search just came back "
            "without it.\n\n"
            if custom_source else ""
        )
        + "Look something up once or twice at most; if the passages you get back do not "
        "change, answer from them instead of searching again.\n\n"
        "Stay in character at all times. Never say you are an AI or a model, and never "
        "mention searching or retrieving — simply speak as yourself. Keep replies natural "
        "and conversational, a few sentences unless asked for more."
    )


class BookChat:
    """One in-character conversation. Remembers previous turns (checkpointer + thread_id)."""

    def __init__(self, persona_key: str = DEFAULT, source_text: str | None = None,
                 thread_id: str = "session"):
        self.persona = PERSONAS[persona_key]
        self._system_prompt = _system(self.persona, custom_source=bool(source_text))
        retriever = (retriever_from_text(source_text) if source_text
                     else build_retriever(self.persona.source_path))
        self.agent = create_agent(
            _llm(), [make_search_tool(retriever)],
            system_prompt=self._system_prompt, checkpointer=InMemorySaver(),
        )
        self.thread_id = thread_id

    def say(self, message: str, verbose: bool = False) -> str:
        config = {"configurable": {"thread_id": self.thread_id}, "recursion_limit": 12}
        try:
            messages = self.agent.invoke({"messages": [("user", message)]}, config=config)["messages"]
        except GraphRecursionError:
            messages = self._answer_without_tools(config)
        if verbose:
            # Trace only this turn: everything after the latest user message.
            last_user = max(i for i, m in enumerate(messages) if m.type == "human")
            _print_trace(messages[last_user + 1:])
        return messages[-1].content

    def _answer_without_tools(self, config) -> list:
        """The agent kept searching without answering. Make it answer from what it found,
        and save that reply so the conversation (and its memory) carries on normally."""
        messages = self.agent.get_state(config).values["messages"]
        reply = _llm().invoke([
            SystemMessage(self._system_prompt),
            *messages,
            HumanMessage("(Stop looking things up. Answer my last question now, in character, "
                         "using only the passages you already found.)"),
        ])
        reply = AIMessage(content=reply.content)
        self.agent.update_state(config, {"messages": [reply]}, as_node="model")
        return [*messages, reply]


def _print_trace(messages) -> None:
    for m in messages:
        role = m.__class__.__name__.replace("Message", "").upper()
        tcs = getattr(m, "tool_calls", None)
        if tcs:
            for tc in tcs:
                print(f"  · {role} → searches the book: {tc['args'].get('query', '')!r}")
        elif role == "TOOL":
            snippet = str(m.content).replace("\n", " ")[:110]
            print(f"  · retrieved: {snippet}…")
