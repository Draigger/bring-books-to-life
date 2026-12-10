"""Streamlit chat UI for AskYourBooks.

Run:  streamlit run app.py
Needs GROQ_API_KEY in the environment / .env (free Groq key).
"""
import os

import streamlit as st
from groq import RateLimitError

from agent import BookChat  # also loads a local .env, if there is one
from loaders import SUPPORTED_TYPES, UnreadableSource, extract_text
from personas import PERSONAS, DEFAULT

st.set_page_config(page_title="AskYourBooks", page_icon="🎭", layout="centered")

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
st.title("🎭 AskYourBooks")
st.markdown("#### *Speak Your Story with your character Persona*")
st.caption("Chat with a character from a book. They stay in character, answer from the text, and remember you.")

ss = st.session_state


def start_chat(persona_key: str, source_name: str | None = None, source_text: str | None = None):
    """(Re)start the conversation, grounded in an uploaded source or the built-in book."""
    label = source_name or "the built-in book"
    with st.spinner(f"Reading {label}… (large files can take a minute)"):
        ss.chat = BookChat(persona_key, source_text=source_text)
    ss.history = []
    ss.persona_key, ss.source_name, ss.source_text = persona_key, source_name, source_text


with st.sidebar:
    key = st.selectbox("Character", list(PERSONAS), format_func=lambda k: PERSONAS[k].name,
                       index=list(PERSONAS).index(DEFAULT))
    uploaded = st.file_uploader(
        "Ground this character in your own source (.txt, .pdf, .docx) — keeps their persona",
        type=SUPPORTED_TYPES,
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
        st.success(f"📖 Using **{ss.source_name}** ({len(ss.source_text):,} characters)")
    else:
        st.info(f"📖 Using the built-in book: {PERSONAS[key].source_file}")

    if st.button("Reset conversation"):
        start_chat(key, ss.source_name, ss.source_text)

for role, text in ss.history:
    st.chat_message(role).write(text)

if prompt := st.chat_input(f"Say something to {ss.chat.persona.name}…"):
    ss.history.append(("user", prompt))
    st.chat_message("user").write(prompt)
    with st.chat_message("assistant"):
        with st.spinner("thinking in character…"):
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
