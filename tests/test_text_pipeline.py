import pytest
import unicodedata
from app.text_pipeline import normalize_text, regex_split_sentences, chunk_long_sentence, process_text_to_chunks

def test_normalize_text():
    # Test NFD to NFC
    nfd_text = unicodedata.normalize('NFD', "Tiếng Việt")
    assert normalize_text(nfd_text) == "Tiếng Việt"
    # Test space trimming
    assert normalize_text("  Chào   bạn,   tôi   là   Agent.  ") == "Chào bạn, tôi là Agent."

def test_regex_split_sentences():
    # Fallback regex bảo vệ viết tắt nhưng KHÔNG tách được câu ngay sau "v.v."
    # (giới hạn đã biết; production dùng underthesea cho độ chính xác cao hơn).
    text = "Tôi sống ở TP. HCM. Nơi đây rất nhộn nhịp, năng động, v.v. Bạn có thích nơi này không?"
    sentences = regex_split_sentences(text)
    assert len(sentences) == 2
    assert sentences[0] == "Tôi sống ở TP. HCM."
    assert "v.v." in sentences[1]

def test_underthesea_split():
    pytest.importorskip("underthesea")
    from app.text_pipeline import get_sentences
    text = "Tôi sống ở TP. HCM. Nơi đây rất nhộn nhịp, v.v. Bạn có thích không?"
    sentences = get_sentences(text)
    assert len(sentences) >= 2

def test_chunk_long_sentence():
    # Test cutting long sentences by punctuation
    long_sentence = "Đây là một câu rất dài; nó chứa dấu chấm phẩy để ngắt ý: phần tiếp theo giải thích thêm, và phần cuối cùng kết thúc câu này."
    # Let's set a small max_len to force chunking
    chunks = chunk_long_sentence(long_sentence, max_len=40)
    for c in chunks:
        assert len(c) <= 40
    
    # Test cutting by conjunction
    long_sentence_conj = "Hôm nay tôi muốn ăn cơm gà hoặc tôi muốn ăn bún chả nhưng tôi chưa biết chọn món nào nên tôi vẫn đang suy nghĩ."
    chunks_conj = chunk_long_sentence(long_sentence_conj, max_len=50)
    for c in chunks_conj:
        assert len(c) <= 50

def test_process_text_to_chunks():
    text = "Xin chào! Đây là dự án TTS Supertonic. Chúng tôi đang kiểm thử hệ thống tách câu và chunking text tự động để đảm bảo chất lượng âm thanh sinh ra không bị ngắt quãng giữa chừng khi câu quá dài."
    chunks = process_text_to_chunks(text, max_len=50)
    assert len(chunks) > 0
    for c in chunks:
        assert len(c) <= 50
        assert c.strip() != ""

def test_chunk_long_token():
    # Test fallback with a token longer than max_len
    long_sentence = "MộtTừSiêuDàiKhôngKhoảngTrắngVượtQuáGiớiHạn"
    # len is 42
    chunks = chunk_long_sentence(long_sentence, max_len=10)
    assert len(chunks) > 0
    for c in chunks:
        assert len(c) <= 10
    # verify it splits correctly: 10, 10, 10, 10, 2
    assert chunks == ['MộtTừSiêuD', 'àiKhôngKho', 'ảngTrắngVư', 'ợtQuáGiớiH', 'ạn']
