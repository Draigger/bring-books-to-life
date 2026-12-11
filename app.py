"""Streamlit chat UI for AskYourBooks.

Run:  streamlit run app.py
Needs GROQ_API_KEY in the environment / .env (free Groq key).
Colors and type live in .streamlit/config.toml; the CSS below only shapes the chat
into paper notes laid on the desk.
"""
import os

import streamlit as st
from groq import RateLimitError

from agent import BookChat  # also loads a local .env, if there is one
from loaders import SUPPORTED_TYPES, UnreadableSource, extract_text
from personas import PERSONAS, DEFAULT

st.set_page_config(page_title="AskYourBooks", page_icon=":material/search:", layout="centered")

# Each message sits in a container keyed "note-<role>-<n>", so these rules target
# Streamlit's stable .st-key-* classes rather than its internal markup.
st.html("""
<style>
h1 { font-style: italic; letter-spacing: -0.01em; line-height: 1.05; }

[class*="st-key-note-"] [data-testid="stChatMessage"] {
  padding: 1.1rem 1.4rem 0.6rem;
  border-radius: 2px;
  color: #23211C;
  line-height: 1.6;
  box-shadow: 0 1px 0 #10231A, 0 10px 18px -10px #0B1A13;
}
[class*="st-key-note-"] [data-testid="stChatMessageContent"],
[class*="st-key-note-"] [data-testid="stChatMessageContent"] p { color: inherit; }
[class*="st-key-note-"] [data-testid^="stChatMessageAvatar"] { display: none; }

/* Holmes answers on notepaper; your questions are handed over on manila slips. */
[class*="st-key-note-assistant"] { padding-right: 10%; }
[class*="st-key-note-user"] { padding-left: 22%; }
[class*="st-key-note-assistant"] [data-testid="stChatMessage"] { background: #E6E1D3; }
[class*="st-key-note-user"] [data-testid="stChatMessage"] { background: #C9B88C; font-style: italic; }

@media (max-width: 640px) {
  [class*="st-key-note-assistant"] { padding-right: 0; }
  [class*="st-key-note-user"] { padding-left: 12%; }
}
</style>
""")

# On Streamlit Cloud the key comes from the app's Secrets; locally, from .env.
if not os.getenv("GROQ_API_KEY"):
    try:
        os.environ["GROQ_API_KEY"] = st.secrets["GROQ_API_KEY"]
    except Exception:  # no secrets file, or no such key in it
        st.error(
            "**GROQ_API_KEY is not set.** On Streamlit Cloud: Manage app → ⋮ → Settings → "
            "Secrets, add `GROQ_API_KEY = \"gsk_...\"` as the first line (not under a "
            "`[section]`), then save. Locally: put it in `.env`."
        )
        st.stop()

ss = st.session_state


def start_chat(persona_key: str, source_name: str | None = None, source_text: str | None = None):
    """(Re)start the conversation, grounded in an uploaded source or the built-in book."""
    label = source_name or "the built-in book"
    with st.spinner(f"Reading {label}… (large files can take a minute)"):
        ss.chat = BookChat(persona_key, source_text=source_text)
    ss.history = []
    ss.persona_key, ss.source_name, ss.source_text = persona_key, source_name, source_text


def take_opener():
    """A suggested question was clicked: send it, and clear the pick for next time."""
    ss.pending = ss.opener
    ss.opener = None


with st.sidebar:
    st.markdown("**AskYourBooks**")
    st.caption("Speak your story with your character persona.")

    key = st.selectbox("Character", list(PERSONAS), format_func=lambda k: PERSONAS[k].name,
                       index=list(PERSONAS).index(DEFAULT))
    name = PERSONAS[key].name
    uploaded = st.file_uploader(
        f"Give {name} a document to examine",
        type=SUPPORTED_TYPES,
        help=f"A .txt, .pdf or .docx file. {name} answers from it and keeps their own voice.",
    )

    # A new file loads as soon as it is uploaded: no extra button press needed.
    if uploaded is not None and ss.get("file_id") != uploaded.file_id:
        ss.file_id, ss.upload_error = uploaded.file_id, None
        try:
            text = extract_text(uploaded.name, uploaded.getvalue())
        except UnreadableSource as e:
            ss.upload_error = str(e)
        except Exception:
            ss.upload_error = "Couldn't read that file. It may be damaged or not a real PDF/Word file."
        else:
            start_chat(key, uploaded.name, text)
    elif uploaded is None and ss.get("file_id"):
        # The file was removed: go back to the built-in book.
        ss.file_id, ss.upload_error = None, None
        start_chat(key)

    if "chat" not in ss or ss.persona_key != key:
        start_chat(key, ss.get("source_name"), ss.get("source_text"))

    if uploaded is not None and ss.get("upload_error"):
        st.error(ss.upload_error)

    if ss.source_name:
        st.caption(f":material/description: Working from **{ss.source_name}** "
                    f"({len(ss.source_text):,} characters)")
    else:
        st.caption(f":material/menu_book: Working from the built-in book, "
                    f"*{PERSONAS[key].source_file}*")

    if st.button("Start a new conversation"):
        start_chat(key, ss.source_name, ss.source_text)

persona = PERSONAS[ss.persona_key]  # looked up fresh; ss.chat may predate a code change
st.title(persona.name)
if persona.epithet:
    st.caption(persona.epithet)


def note(role: str, i: int):
    """A container for one message, styled as a paper note on the desk."""
    return st.container(key=f"note-{role}-{i}")


for i, (role, text) in enumerate(ss.history):
    with note(role, i):
        st.chat_message(role).write(text)

# Before the first message: an invitation, plus opening questions when the
# built-in book is in use (they're written to be answerable from it).
intro = st.empty()
if not ss.history:
    with intro.container():
        if ss.source_name:
            st.markdown(f"*{persona.name} has read {ss.source_name}. "
                        "Ask what you want to know of it.*")
        else:
            st.markdown("*Ask a question below, or begin with one of these.*")
            if persona.openers:
                st.pills("Opening questions", persona.openers, key="opener",
                         on_change=take_opener, label_visibility="collapsed")

prompt = st.chat_input(f"Say something to {persona.name}…") or ss.pop("pending", None)
if prompt:
    intro.empty()
    ss.history.append(("user", prompt))
    with note("user", len(ss.history) - 1):
        st.chat_message("user").write(prompt)
    with note("assistant", len(ss.history)):
        with st.chat_message("assistant"):
            with st.spinner(f"{persona.name} is thinking…"):
                try:
                    reply = ss.chat.say(prompt)
                except RateLimitError:
                    reply = None
                    st.warning("The free Groq quota for this app is used up for now. "
                               "Please try again in a few minutes.")
            if reply is not None:
                st.write(reply)
    if reply is not None:
        ss.history.append(("assistant", reply))
