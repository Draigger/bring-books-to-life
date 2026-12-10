"""Offline tests — no LLM/API key needed (embeddings run locally).

Validates the RAG layer (chunking + retrieval) and the tool, so we know the
grounding works before spending Groq calls on the full agent.
Run: python test_offline.py   (first run downloads the small embedding model)
"""
import io

from docx import Document

from loaders import UnreadableSource, extract_text
from personas import PERSONAS, DEFAULT
from rag import build_retriever, retriever_from_text
from tools import make_search_tool


def check(name, cond):
    print(f"  {'✅' if cond else '❌'} {name}")
    assert cond, f"FAILED: {name}"


def _make_pdf(text: str) -> bytes:
    """A minimal one-page PDF with real (selectable) text, built by hand."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _make_docx(paragraphs: list[str]) -> bytes:
    doc = Document()
    for p in paragraphs:
        doc.add_paragraph(p)
    table = doc.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text, table.rows[0].cells[1].text = "Ship", "Nautilus"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_loaders():
    print("\nUpload loaders — .txt / .pdf / .docx")
    check(".txt is decoded", extract_text("a.txt", "Café Baker Street".encode()) == "Café Baker Street")

    pdf_text = extract_text("book.pdf", _make_pdf("Captain Nemo commands the submarine."))
    check(".pdf text is extracted", "Captain Nemo" in pdf_text)

    docx_text = extract_text("book.docx", _make_docx(["Captain Nemo dives deep.", "The sea is vast."]))
    check(".docx paragraphs are extracted", "Captain Nemo dives deep." in docx_text and "The sea is vast." in docx_text)
    check(".docx tables are extracted", "Nautilus" in docx_text)

    hits = retriever_from_text(docx_text + "\n\n" + pdf_text, k=2).invoke("submarine captain")
    check("uploaded text is searchable", any("Nemo" in d.page_content for d in hits))

    for name, data in [("old.doc", b"\xd0\xcf\x11\xe0"), ("blank.pdf", _make_pdf(""))]:
        try:
            extract_text(name, data)
            rejected = False
        except UnreadableSource:
            rejected = True
        check(f"{name} is rejected with a clear message", rejected)


def main():
    print("Offline tests — RAG & tool (downloading embed model on first run)…")
    persona = PERSONAS[DEFAULT]

    retriever = build_retriever(persona.source_path, k=3)

    watson = retriever.invoke("Who is Doctor Watson?")
    check("retrieval returns passages", len(watson) > 0)
    check("Watson query surfaces Watson", any("Watson" in d.page_content for d in watson))

    moriarty = retriever.invoke("Who is the great villain?")
    check("Moriarty query surfaces Moriarty", any("Moriarty" in d.page_content for d in moriarty))

    method = retriever.invoke("how do you solve cases")
    check("method query surfaces deduction", any("deduc" in d.page_content.lower() for d in method))

    tool = make_search_tool(retriever)
    out = tool.invoke("Baker Street")
    check("search_book tool returns text", isinstance(out, str) and len(out) > 0)
    check("Baker Street search finds the address", "221B" in out or "Baker Street" in out)

    test_loaders()

    print("\n✅ All offline tests passed.")


if __name__ == "__main__":
    main()
