"""Kiểm tra nhanh helper RAG (không cần DB)."""
import pytest

from backend.api import rag_chat as rc


def test_is_vague_short_and_broad():
    assert rc._is_vague("tình hình thế nào")
    assert rc._is_vague("sao rồi")
    assert not rc._is_vague("trong 7 ngày qua bài tiêu cực nào từ vnexpress")


def test_interest_intent_requires_rate_in_doc():
    from backend.services.rag_retrieval import document_mentions_interest_rate, fold, interest_rate_query_intent

    fq = fold("Tôi muốn xem lãi suất ngân hàng")
    assert interest_rate_query_intent(fq)
    assert document_mentions_interest_rate(
        fold("Theo biểu lãi suất ngân hàng tại GPBank năm 2026")
    )
    assert not document_mentions_interest_rate(
        fold("Ưu đãi vé xem phim khi dùng app ngân hàng ABC khuyến mãi")
    )


def test_dedupe_keeps_higher_score():
    from backend.services.rag_retrieval import dedupe_by_url

    evs = [
        rc.RagEvidence(type="article", title="A", snippet="x", score=0.5, ref_id=1, source_url="https://ex.com/a"),
        rc.RagEvidence(type="article", title="A2", snippet="y", score=0.9, ref_id=1, source_url="https://ex.com/a"),
    ]
    out, n = dedupe_by_url(evs)
    assert n == 1
    assert len(out) == 1
    assert out[0].score == 0.9


def test_diversify_mixes_types():
    evs = [
        rc.RagEvidence(type="article", title="A", snippet="x", score=0.9, ref_id=1),
        rc.RagEvidence(type="article", title="B", snippet="y", score=0.8, ref_id=1),
        rc.RagEvidence(type="social_post", title="C", snippet="z", score=0.7, ref_id=1),
    ]
    out = rc._diversify_evidences(evs, 3)
    types = [e.type for e in out]
    assert "article" in types and "social_post" in types
