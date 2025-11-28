import torch
from typing import List, Dict, Any
from FlagEmbedding import BGEM3FlagModel

def load_embedding_model():
    """
    Loads your BGE embedding wrapper - BGEM3FlagModel is project-specific.
    If you don't have BGEM3FlagModel available, replace this with your embedding loader.
    """
    print("   ⏳ Loading BGE-M3 model (this may take a moment)...")
    return BGEM3FlagModel('BAAI/bge-m3', use_fp16=False)

def retrieve_relevant_chunk(model: BGEM3FlagModel, chunks: List[Dict[str, Any]], query: str) -> str:
    """
    Encode the query and chunks, compute cosine similarity and return the most relevant chunk text.
    Expects model.encode(list_of_texts) -> {'dense_vecs': <list_or_array_shape_(n,d)>}
    """
    chunk_texts = [str(c.get("text", "")) for c in chunks]
    # Embed query and documents
    q_enc = model.encode([query])['dense_vecs']  # expect shape (1, d) or list
    docs_enc = model.encode(chunk_texts)['dense_vecs']  # expect shape (n, d)

    # Convert to torch tensors
    q = torch.tensor(q_enc, dtype=torch.float32).squeeze()      # (d,)
    docs = torch.tensor(docs_enc, dtype=torch.float32)         # (n, d)

    # Normalize and compute cosine similarity
    q_norm = q / (q.norm(dim=-1, keepdim=True) + 1e-8)
    docs_norm = docs / (docs.norm(dim=1, keepdim=True) + 1e-8)
    sims = torch.matmul(docs_norm, q_norm.unsqueeze(-1)).squeeze()  # (n,)

    best_idx = int(torch.argmax(sims).item())
    print(f"   🔎 BGE-M3 Found relevant section: {chunk_texts[best_idx][:80]}...")
    return chunk_texts[best_idx]
