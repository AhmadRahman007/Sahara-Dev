"""
chat_ui.py — Streamlit chat UI for Income Tax Ordinance 2001 RAG

Run:
  pip install streamlit
  streamlit run chat_ui.py
"""

import streamlit as st
from rag_agent import retrieve, call_ollama, get_collection, get_embed_model, DEFAULT_TOP_K

# ─── PAGE CONFIG ───────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="Sahara Tax AI",
    page_icon="⚖️",
    layout="centered",
)

st.title("⚖️ Sahara Tax AI")
st.caption("Income Tax Ordinance 2001 — Ask anything")

# ─── INIT MODELS ONCE ─────────────────────────────────────────────────────────

@st.cache_resource(show_spinner="Loading...")
def init():
    get_embed_model()
    get_collection()

init()

# ─── SESSION STATE ─────────────────────────────────────────────────────────────

if "messages" not in st.session_state:
    st.session_state.messages = []

# ─── RENDER HISTORY ────────────────────────────────────────────────────────────

for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        if msg["role"] == "assistant" and "sections" in msg:
            with st.expander("📄 Retrieved sections"):
                st.markdown(msg["sections"])
        st.markdown(msg["content"])

# ─── INPUT ─────────────────────────────────────────────────────────────────────

if prompt := st.chat_input("Ask a question about the Income Tax Ordinance..."):

    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):

        # 1. Retrieve
        with st.spinner("Retrieving..."):
            chunks = retrieve(prompt, DEFAULT_TOP_K)

        # 2. Show retrieved sections
        sections_md = ""
        for c in chunks:
            sections_md += f"**`{c['section_id']}`** — {c['section_title']}\n\n"
            sections_md += f"> {c['text']}\n\n"

        with st.expander("📄 Retrieved sections", expanded=True):
            st.markdown(sections_md)

        # 3. Build prompt and generate
        context = "\n\n".join([
            f"[{c['section_id']}] {c['section_title']}\n{c['text']}"
            for c in chunks
        ])

        full_prompt = f"Context:\n{context}\n\nQuestion:\n{prompt}"

        with st.spinner("Generating answer..."):
            answer = call_ollama(full_prompt)

        st.markdown(answer)

    st.session_state.messages.append({
        "role": "assistant",
        "content": answer,
        "sections": sections_md,
    })
