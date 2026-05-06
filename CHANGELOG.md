# Changelog

## [Unreleased]

### RAG Chat

- Truy xuất lexical: điểm heuristic BM25-like, gộp URL trùng, đa dạng loại nguồn; lọc theo ý định (vd lãi suất vs chỉ “ngân hàng”); `retrieval_summary` trên API.
- UI: panel nguồn luôn hiển thị, badge trạng thái grounded, skeleton khi chờ; copy user-facing tránh gọi là “semantic/embedding”.
- Stub feature flags roadmap: embedding index, SSE, tool HTTP (xem `backend/rag_roadmap_flags.py`).
