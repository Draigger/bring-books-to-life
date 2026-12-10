"""Streamlit chat UI for Bring Books to Life.

Run:  streamlit run app.py
Needs GROQ_API_KEY in the environment / .env (free Groq key).
"""
import os

import streamlit as st

from agent import BookChat  # also loads a local .env, if there is one
from personas import PERSONAS, DEFAULT

st.set_page_config(page_title="Bring Books to Life", page_icon="🎭", layout="centered")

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
st.title("🎭 Bring Books to Life")
st.caption("Chat with a character from a book. They stay in character, answer from the text, and remember you.")

with st.sidebar:
    key = st.selectbox("Character", list(PERSONAS), format_func=lambda k: PERSONAS[k].name,
                       index=list(PERSONAS).index(DEFAULT))
    uploaded = st.file_uploader("Ground this character in your own source (.txt) — keeps their persona", type=["txt"])
    if st.button("Start / reset conversation", type="primary"):
        src = uploaded.read().decode("utf-8", "ignore") if uploaded else None
        st.session_state.chat = BookChat(key, source_text=src)
        st.session_state.history = []

if "chat" not in st.session_state:
    st.session_state.chat = BookChat(DEFAULT)
    st.session_state.history = []

for role, text in st.session_state.history:
    st.chat_message(role).write(text)

if prompt := st.chat_input(f"Say something to {st.session_state.chat.persona.name}…"):
    st.session_state.history.append(("user", prompt))
    st.chat_message("user").write(prompt)
    with st.chat_message("assistant"):
        with st.spinner("thinking in character…"):
            reply = st.session_state.chat.say(prompt)
        st.write(reply)
    st.session_state.history.append(("assistant", reply))
