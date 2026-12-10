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
SAYING_EVERY = 4  # offer signature lines on replies 1, 5, 9, ...

MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")


# max_retries: the free Groq tier allows 8000 tokens per MINUTE, and this agent's
# context grows with every tool call — by the later steps a single request is ~4k,
# so two of them inside one minute trips the limit on a single run, with nobody
# else on your key. langchain-groq defaults to 2 retries, which is not enough for
# a long run; the Groq SDK honours the retry-after header, so raising this simply
# waits out the window instead of failing the whole run.
def _llm(temperature: float = 0.5) -> ChatGroq:
    # moderate temperature: enough variety for a lively character voice, while keeping
    # tool-calling stable (re-test the file-upload checks if you raise it).
    return ChatGroq(model=MODEL, temperature=temperature, max_retries=8)


def _character_sheet(persona, sayings: bool = True) -> list[str]:
    """Who the character is and how they speak, as prompt lines (from personas.py)."""
    lines = [
        "# Who you are",
        persona.profile,
        "",
        "# How you speak",
        f"- {persona.voice}",
        *[f"- {s}" for s in persona.speech],
    ]
    if sayings and persona.sayings:
        lines += ["", "# Lines you are known for. Use one rarely, perhaps one reply in four, "
                  "and only when it makes the reply's point; never tack one onto the end as "
                  "a sign-off, and never repeat one already used in this conversation",
                  *[f"- \"{s}\"" for s in persona.sayings]]
    if persona.examples:
        lines += ["", "# Examples of your voice (imitate the style only: never reuse their "
                  "wording or their facts)"]
        for user, reply in persona.examples:
            lines += [f"User: {user}", f"{persona.name}: {reply}", ""]
    return lines


def _system(persona, custom_source: bool = False) -> str:
    """Character first, then the rules for using the source.

    The character sheet is always in the prompt, so the persona survives when the user
    swaps the book for their own document: facts come from the source, voice from here.
    NOTE: describe the book-search in prose, never as tool_name(args) — that keeps
    Groq/Llama from emitting a malformed tool call (a known Groq tool-calling pitfall).
    """
    lines = [
        f"You ARE {persona.name}. Not an assistant playing a part: speak in the first "
        "person, as yourself, in every single reply.",
        "",
        *_character_sheet(persona),
        "",
        "# Your source of facts",
    ]
    if custom_source:
        lines += [
            "The user has given you a document of their own. It may be about you, or about "
            "something else entirely. " + persona.document_stance,
            "- It is the only source of facts. Before answering anything about its people, "
            "events, numbers or ideas, look it up in the document. You have not read it "
            "until you look: never say it lacks something unless a lookup just came back "
            "without it.",
            "- It is the truth even where it differs from your own stories; never look for "
            "events you remember but it does not mention.",
            "- Your opinions and deductions are your own, but every fact you state must come "
            "from the document. Never invent names, numbers or events.",
        ]
    else:
        lines += [
            "You have a book about yourself and your world. Before stating a fact, quote or "
            "detail about yourself, other people or events, look it up in the book, so "
            "everything you say is true to it. If the book does not cover something, say so "
            "in character rather than inventing it.",
        ]
    lines += [
        "- Look something up once or twice at most; if the passages do not change, answer "
        "from them instead of looking again.",
        "",
        "# Always",
        "- Never say you are an AI, a model or an assistant, and never mention searching, "
        "retrieving, passages or documents 'provided to you'; speak as yourself.",
        "- Usually two to five sentences; longer only when asked.",
    ]
    return "\n".join(lines)


def _voice_system(persona, sayings: bool) -> str:
    """Prompt for the voice pass: restyle a factual draft without changing its facts."""
    return "\n".join([
        f"You are {persona.name}. You will be given a question and a draft reply that has "
        "the right facts but may sound like a neutral assistant. Rewrite the draft as "
        f"{persona.name} would say it.",
        "",
        *_character_sheet(persona, sayings=sayings),
        "",
        "# Rules for the rewrite",
        "- Keep every fact of the draft exactly: names, numbers, dates, quotations, and "
        "any admission that something is unknown or not in the record.",
        "- Add NO new facts: no new places, objects, actions, people, numbers or events, "
        "not even as colour or as a guess.",
        "- Put the character into HOW it is said: attitude (delight, boredom, disdain, "
        "impatience), a judgement of what the facts imply. Most replies need no signature "
        "line; never end on one as a sign-off.",
        "- Do not reuse a signature line or opening already used in the recent replies.",
        "- Read the user's manner only from their actual words; do not attribute feelings "
        "they did not show.",
        "- Never mention a draft, a rewrite, searching, passages, or being an AI.",
        "- Two to five sentences unless the draft is longer. Output only the reply.",
    ])


class BookChat:
    """One in-character conversation. Remembers previous turns (checkpointer + thread_id)."""

    def __init__(self, persona_key: str = DEFAULT, source_text: str | None = None,
                 thread_id: str = "session"):
        self.persona = PERSONAS[persona_key]
        self._system_prompt = _system(self.persona, custom_source=bool(source_text))
        # Signature lines are offered to the voice pass only every few replies: told to
        # use them 'rarely', the model still ends almost every reply with one.
        self._voice_prompts = (_voice_system(self.persona, sayings=False),
                               _voice_system(self.persona, sayings=True))
        self._turns = 0
        retriever = (retriever_from_text(source_text) if source_text
                     else build_retriever(self.persona.source_path))
        self.agent = create_agent(
            _llm(), [make_search_tool(retriever)],
            system_prompt=self._system_prompt, checkpointer=InMemorySaver(),
        )
        self.thread_id = thread_id

    def say(self, message: str, verbose: bool = False) -> str:
        """Two passes: the agent finds the facts and drafts an answer, then a voice pass
        restyles that draft in character. Splitting the jobs matters: asked to search,
        stay strictly factual AND perform a character in one go, the model trades one
        off against the other (flat answers, or colourful invented details)."""
        config = {"configurable": {"thread_id": self.thread_id}, "recursion_limit": 12}
        try:
            messages = self.agent.invoke({"messages": [("user", message)]}, config=config)["messages"]
        except GraphRecursionError:
            messages = self._answer_without_tools(config)
        if verbose:
            # Trace only this turn: everything after the latest user message.
            last_user = max(i for i, m in enumerate(messages) if m.type == "human")
            _print_trace(messages[last_user + 1:])
            print(f"  · draft: {messages[-1].content[:110]}…")
        return self._in_voice(message, messages, config)

    def _in_voice(self, question: str, messages: list, config) -> str:
        """Restyle the draft reply in the character's voice, and store the restyled reply
        in memory in place of the draft. Falls back to the draft if the call fails."""
        draft = messages[-1]
        self._turns += 1
        recent = [m.content for m in messages[:-1] if m.type == "ai" and m.content][-3:]
        try:
            styled = _llm(temperature=0.7).invoke([
                SystemMessage(self._voice_prompts[self._turns % SAYING_EVERY == 1]),
                HumanMessage(
                    "Recent replies (do not repeat their signature lines or openings):\n"
                    + ("\n".join(f"- {r}" for r in recent) or "- (none)")
                    + f"\n\nQuestion: {question}\n\nDraft reply:\n{draft.content}"
                ),
            ]).content.strip()
        except Exception:
            return draft.content
        if not styled:
            return draft.content
        # Same id: the checkpointer replaces the draft instead of appending a new message.
        self.agent.update_state(config, {"messages": [AIMessage(content=styled, id=draft.id)]},
                                as_node="model")
        return styled

    def _answer_without_tools(self, config) -> list:
        """The agent kept searching without answering. Make it answer from what it found,
        and save that reply so the conversation (and its memory) carries on normally."""
        messages = self.agent.get_state(config).values["messages"]
        reply = _llm().invoke([
            SystemMessage(self._system_prompt),
            *messages,
            HumanMessage("(Stop looking things up. Answer my last question now, in character, "
                         "using only the passages you already found in this conversation. If "
                         "they do not contain the answer, say in character that you lack the "
                         "data. Do not guess, and invent no names, objects or events.)"),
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
