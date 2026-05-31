import re
import unicodedata

# Dấu viết tắt phổ biến trong tiếng Việt
ABBREV_PATTERN = re.compile(
    r"\b(TP|Q|H|P|ThS|TS|GS|PGS|đ/c|v\.v|tr|đ)\.", re.IGNORECASE
)

def normalize_text(text: str) -> str:
    """Chuẩn hóa Unicode NFC và dọn dẹp khoảng trắng."""
    if not text:
        return ""
    # Chuẩn hóa về dạng Unicode NFC
    text = unicodedata.normalize('NFC', text)
    # Loại bỏ các khoảng trắng thừa
    text = re.sub(r'\s+', ' ', text).strip()
    return text

def regex_split_sentences(text: str) -> list[str]:
    """Fallback phân tách câu dựa trên regex bảo vệ dấu chấm viết tắt."""
    if not text:
        return []
    # Thay tạm dấu '.' trong từ viết tắt bằng placeholder (không phá case)
    protected = ABBREV_PATTERN.sub(r"\1<DOT>", text)
    # Tách ở . ? ! và dấu xuống dòng
    parts = re.split(r"(?<=[\.\?\!])\s+|\n+", protected)
    # Khôi phục placeholder
    return [p.replace("<DOT>", ".").strip() for p in parts if p.strip()]

def get_sentences(text: str) -> list[str]:
    """Phân tách câu tiếng Việt (ưu tiên dùng underthesea)."""
    try:
        from underthesea import sent_tokenize
        return sent_tokenize(text)
    except ImportError:
        return regex_split_sentences(text)

# Các liên từ và ký tự ngắt câu phụ dùng để chia câu quá dài
PUNCTUATIONS = [';', ':', ',']
CONJUNCTIONS = [' và ', ' hoặc ', ' nhưng ', ' mà ', ' nên ', ' vì ', ' tuy nhiên ', ' đồng thời ']

def chunk_long_sentence(sentence: str, max_len: int = 150) -> list[str]:
    """Cắt nhỏ các câu dài hơn max_len thành các chunk nhỏ hơn."""
    if len(sentence) <= max_len:
        return [sentence]
        
    # Thử cắt bằng punctuations (; : ,) theo thứ tự ưu tiên
    for p in PUNCTUATIONS:
        if p in sentence:
            parts = sentence.split(p)
            chunks = []
            current = ""
            for i, part in enumerate(parts):
                suffix = p if i < len(parts) - 1 else ""
                part_str = part.strip()
                if not part_str:
                    continue
                candidate = (current + " " if current else "") + part_str + suffix
                if len(candidate) <= max_len:
                    current = candidate
                else:
                    if current:
                        chunks.append(current)
                    sub_chunks = chunk_long_sentence(part_str + suffix, max_len)
                    if sub_chunks:
                        *middle, last = sub_chunks
                        chunks.extend(middle)
                        current = last
            if current:
                chunks.append(current)
            return chunks

    # Thử cắt bằng conjunctions (các liên từ)
    for conj in CONJUNCTIONS:
        pattern = re.compile(f"({re.escape(conj)})", re.IGNORECASE)
        parts = pattern.split(sentence)
        if len(parts) > 1:
            chunks = []
            current = ""
            i = 0
            while i < len(parts):
                part = parts[i].strip()
                if not part:
                    i += 1
                    continue
                # Nếu phần hiện tại là liên từ, gộp nó với phần tiếp theo
                if i + 1 < len(parts) and parts[i+1].lower() == conj.lower():
                    part += " " + parts[i+1].strip()
                    i += 1
                candidate = (current + " " if current else "") + part
                if len(candidate) <= max_len:
                    current = candidate
                else:
                    if current:
                        chunks.append(current)
                    sub_chunks = chunk_long_sentence(part, max_len)
                    if sub_chunks:
                        *middle, last = sub_chunks
                        chunks.extend(middle)
                        current = last
                i += 1
            if current:
                chunks.append(current)
            return chunks

    # Fallback cuối cùng: cắt ở khoảng trắng gần nhất, hard-split token quá dài
    words = sentence.split()
    chunks = []
    current = ""
    for word in words:
        # Hard-split nếu bản thân token đã dài hơn max_len
        while len(word) > max_len:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(word[:max_len])
            word = word[max_len:]
        candidate = (current + " " if current else "") + word
        if len(candidate) <= max_len:
            current = candidate
        else:
            if current:
                chunks.append(current)
            current = word
    if current:
        chunks.append(current)
    return chunks

def process_text_to_chunks(text: str, max_len: int = 150) -> list[str]:
    """Hàm main pipeline chuyển đổi text thô thành list các câu/chunk tối ưu cho mô hình TTS."""
    normalized = normalize_text(text)
    if not normalized:
        return []
    sentences = get_sentences(normalized)
    all_chunks = []
    for s in sentences:
        chunks = chunk_long_sentence(s, max_len)
        all_chunks.extend(chunks)
    return [c.strip() for c in all_chunks if c.strip()]
