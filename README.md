# Bring Books to Life 🎭

Chat with a character from a book. They stay **in character**, answer **grounded in the text**,
and **remember** your conversation.

Built with **LangGraph** and **Groq**. Retrieval runs entirely on your machine: embeddings are
computed locally with fastembed and searched with FAISS, so the only API key you need is a
free Groq key. Ships with a Sherlock Holmes source; upload any `.txt` to ground the character
in a different text.

## Features

- **Agentic RAG**: the agent *decides when* to search the book through a retrieval tool,
  instead of running a fixed retrieve-then-answer pipeline. Small talk and memory questions
  skip the search; factual questions trigger it.
- **Grounded answers**: replies are based on retrieved passages. If the source doesn't
  cover something, the character says so in character instead of inventing it.
- **Conversation memory**: a LangGraph checkpointer keeps one thread per session, so the
  character remembers earlier turns.
- **Local, free embeddings**: `BAAI/bge-small-en-v1.5` (ONNX, via fastembed). No embedding
  API, and it works offline after a one-time model download.
- **Bring your own source**: upload a `.txt` in the UI, or add a new character in
  `personas.py`.

## How it works

```
your message ──► LangGraph agent (Groq LLM, in-character system prompt)
                     │
                     ├─ needs a fact? ──► search_book tool ──► FAISS top-4 passages
                     │                                          ▲
                     │                  book.txt ─► 500-char chunks ─► local embeddings
                     ▼
                 in-character reply  ◄── memory (checkpointer, thread per session)
```

## Getting started

**Requirements:** Python 3.12 and a free Groq API key from https://console.groq.com/keys

```bash
git clone https://github.com/Draigger/bring-books-to-life.git
cd bring-books-to-life

python -m venv .venv
source .venv/bin/activate        # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

cp .env.example .env             # Windows: copy .env.example .env
# then set GROQ_API_KEY in .env
```

## Usage

```bash
streamlit run app.py             # web chat UI at http://localhost:8501
python run.py sherlock -v        # terminal chat; -v shows when the character searches the book
python run.py --demo             # scripted 4-turn conversation (retrieval + memory)
python test_offline.py           # retrieval tests, no API key needed
```

## Configuration

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `GROQ_API_KEY` | yes | | Your Groq API key |
| `GROQ_MODEL` | no | `openai/gpt-oss-120b` | Groq model. `openai/gpt-oss-20b` is lighter and faster |

## Deploying to Streamlit Community Cloud

1. Push this repo to GitHub.
2. At https://share.streamlit.io, create an app from the repo with main file `app.py`.
3. Under **Advanced settings**, choose Python **3.12** and add the secret:
   ```toml
   GROQ_API_KEY = "gsk_..."
   ```
4. Deploy. The first build takes a few minutes.

## Adding a character

1. Put the source text in `sources/`, e.g. `sources/elizabeth-bennet.txt`.
2. Add a `Persona` to `PERSONAS` in `personas.py` with a name, the file name, and a short
   description of how the character speaks.
3. Pick the character from the sidebar, or run `python run.py <key>`.

## Project structure

| File | Role |
|------|------|
| `app.py` | Streamlit chat UI, with a source uploader |
| `agent.py` | LangGraph ReAct agent on Groq, with memory (`BookChat`) |
| `rag.py` | Chunking, local embeddings, FAISS retriever |
| `tools.py` | The `search_book` tool the agent calls |
| `personas.py` | Character definitions: name, source, voice |
| `run.py` | Command-line interface (interactive and `--demo`) |
| `test_offline.py` | Offline retrieval and tool tests |
| `sources/` | Source texts |

## Limitations

- **Memory resets on restart**: conversations are kept in process memory only.
- **Groq free-tier limits**: the free tier allows about 8,000 tokens per minute, so heavy
  use slows replies (the client retries automatically).
- **Short default source**: the bundled Sherlock Holmes file is a short character profile.
  Use a full public-domain text, e.g. from Project Gutenberg, for richer answers.

## Tech stack

LangGraph · LangChain · Groq · fastembed · FAISS · Streamlit · Python 3.12
