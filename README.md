# AskYourBooks 🎭

**_Speak Your Story with your character Persona_**

Chat with a character from a book. They stay **in character**, answer **grounded in the text**,
and **remember** your conversation.

Built with **LangGraph** and **Groq**. Retrieval runs entirely on your machine: embeddings are
computed locally with fastembed and searched with FAISS, so the only API key you need is a
free Groq key. Ships with a Sherlock Holmes source; upload a `.txt`, `.pdf` or `.docx` to
ground the character in a different text.

## Features

- **Agentic RAG**: the agent *decides when* to search the book through a retrieval tool,
  instead of running a fixed retrieve-then-answer pipeline. Small talk and memory questions
  skip the search; factual questions trigger it.
- **Grounded answers**: replies are based on retrieved passages. If the source doesn't
  cover something, the character says so in character instead of inventing it.
- **A character, not an assistant**: each persona has a character sheet (profile, speech
  habits, signature lines, sample exchanges) that is always in the prompt, so the voice holds
  even when you upload your own document. A second "voice pass" restyles each factual draft
  in character without adding facts.
- **Conversation memory**: a LangGraph checkpointer keeps one thread per session, so the
  character remembers earlier turns.
- **Local, free embeddings**: `BAAI/bge-small-en-v1.5` (ONNX, via fastembed). No embedding
  API, and it works offline after a one-time model download.
- **Bring your own source**: upload a `.txt`, `.pdf` or `.docx` in the UI; it loads right away
  and the sidebar shows which source is active. The uploaded text
  becomes the character's only source of truth, even where it differs from the original
  stories. Or add a new character in `personas.py`.

## How it works

```
your message ──► LangGraph agent (Groq LLM, in-character system prompt)
                     │
                     ├─ needs a fact? ──► search_book tool ──► FAISS top-4 passages
                     │                                          ▲
                     │                  book.txt ─► 500-char chunks ─► local embeddings
                     ▼
                 factual draft ──► voice pass (character sheet, no new facts)
                     ▼
                 in-character reply  ◄── memory (checkpointer, thread per session)
```

## Tech stack

LangGraph · LangChain · Groq · fastembed · FAISS · Streamlit · pypdf · python-docx · Python 3.12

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
python test_offline.py           # retrieval and file-loader tests, no API key needed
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
2. Add a `Persona` to `PERSONAS` in `personas.py`: a name, the file name, a one-line voice,
   and a character sheet (`profile`, `speech` habits, `sayings`, sample `examples`, and a
   `document_stance` for uploaded documents). The Sherlock entry is a full example.
3. Pick the character from the sidebar, or run `python run.py <key>`.

## Project structure

| File | Role |
|------|------|
| `app.py` | Streamlit chat UI, with a source uploader |
| `loaders.py` | Extracts text from uploaded `.txt`, `.pdf` and `.docx` files |
| `agent.py` | LangGraph ReAct agent on Groq, with memory (`BookChat`) |
| `rag.py` | Chunking, local embeddings, FAISS retriever |
| `tools.py` | The `search_book` tool the agent calls |
| `personas.py` | Character definitions: name, source, voice |
| `run.py` | Command-line interface (interactive and `--demo`) |
| `test_offline.py` | Offline retrieval, tool and file-loader tests |
| `sources/` | Source texts |

## Limitations

- **Memory resets on restart**: conversations are kept in process memory only.
- **Upload formats**: legacy Word `.doc` files aren't supported; re-save them as `.docx`.
  Scanned PDFs (images only) contain no text to read and are rejected with a message.
- **Groq free-tier limits**: about 8,000 tokens per minute and 200,000 per day per model.
  Each message uses two model calls (answer + voice pass). When the daily quota runs out the
  app shows a "try again later" notice; `GROQ_MODEL=openai/gpt-oss-20b` has its own quota.
- **Short default source**: the bundled Sherlock Holmes file is a short character profile.
  Use a full public-domain text, e.g. from Project Gutenberg, for richer answers.


