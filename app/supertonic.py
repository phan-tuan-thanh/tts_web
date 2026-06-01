"""
Port pipeline inference Supertonic-3 (4 model ONNX) sang dùng nội bộ trong app.

Nguồn tham chiếu: https://github.com/supertone-inc/supertonic (py/helper.py).
Giữ trung thành thuật toán gốc: tokenize unicode (NFKD + wrap <lang>),
duration predictor -> tổng giây, text encoder, solver flow-matching (vector_estimator
lặp total_step), vocoder -> waveform 44.1kHz float32.
"""
import os
import re
import json
import logging
from unicodedata import normalize
from typing import Optional

import numpy as np
import onnxruntime as ort

logger = logging.getLogger("tts_supertonic")

# Danh sách ngôn ngữ Supertonic-3 hỗ trợ (khớp reference).
AVAILABLE_LANGS = [
    "en", "ko", "ja", "ar", "bg", "cs", "da", "de", "el", "es", "et", "fi",
    "fr", "hi", "hr", "hu", "id", "it", "lt", "lv", "nl", "pl", "pt", "ro",
    "ru", "sk", "sl", "sv", "tr", "uk", "vi", "na",
]


def length_to_mask(lengths: np.ndarray, max_len: Optional[int] = None) -> np.ndarray:
    """Chuyển độ dài -> mask nhị phân (B, 1, max_len)."""
    max_len = max_len or lengths.max()
    ids = np.arange(0, max_len)
    mask = (ids < np.expand_dims(lengths, axis=1)).astype(np.float32)
    return mask.reshape(-1, 1, max_len)


def get_latent_mask(
    wav_lengths: np.ndarray, base_chunk_size: int, chunk_compress_factor: int
) -> np.ndarray:
    latent_size = base_chunk_size * chunk_compress_factor
    latent_lengths = (wav_lengths + latent_size - 1) // latent_size
    return length_to_mask(latent_lengths)


class UnicodeProcessor:
    """Tokenize text thành chuỗi index unicode (giữ nguyên logic tiền xử lý của reference)."""

    _EMOJI_PATTERN = re.compile(
        "[\U0001f600-\U0001f64f"
        "\U0001f300-\U0001f5ff"
        "\U0001f680-\U0001f6ff"
        "\U0001f700-\U0001f77f"
        "\U0001f780-\U0001f7ff"
        "\U0001f800-\U0001f8ff"
        "\U0001f900-\U0001f9ff"
        "\U0001fa00-\U0001fa6f"
        "\U0001fa70-\U0001faff"
        "☀-⛿"
        "✀-➿"
        "\U0001f1e6-\U0001f1ff]+",
        flags=re.UNICODE,
    )
    _REPLACEMENTS = {
        "–": "-", "‑": "-", "—": "-", "_": " ",
        "“": '"', "”": '"', "‘": "'", "’": "'",
        "´": "'", "`": "'", "[": " ", "]": " ", "|": " ", "/": " ",
        "#": " ", "→": " ", "←": " ",
    }
    _EXPR_REPLACEMENTS = {"@": " at ", "e.g.,": "for example, ", "i.e.,": "that is, "}

    def __init__(self, unicode_indexer_path: str):
        with open(unicode_indexer_path, "r", encoding="utf-8") as f:
            self.indexer = json.load(f)

    def _preprocess_text(self, text: str, lang: str) -> str:
        text = normalize("NFKD", text)
        text = self._EMOJI_PATTERN.sub("", text)
        for k, v in self._REPLACEMENTS.items():
            text = text.replace(k, v)
        text = re.sub(r"[♥☆♡©\\]", "", text)
        for k, v in self._EXPR_REPLACEMENTS.items():
            text = text.replace(k, v)
        text = re.sub(r" ,", ",", text)
        text = re.sub(r" \.", ".", text)
        text = re.sub(r" !", "!", text)
        text = re.sub(r" \?", "?", text)
        text = re.sub(r" ;", ";", text)
        text = re.sub(r" :", ":", text)
        text = re.sub(r" '", "'", text)
        while '""' in text:
            text = text.replace('""', '"')
        while "''" in text:
            text = text.replace("''", "'")
        while "``" in text:
            text = text.replace("``", "`")
        text = re.sub(r"\s+", " ", text).strip()
        if not re.search(r"[.!?;:,'\"')\]}…。」』】〉》›»]$", text):
            text += "."
        if lang not in AVAILABLE_LANGS:
            raise ValueError(f"Ngôn ngữ không hợp lệ: {lang}")
        return f"<{lang}>" + text + f"</{lang}>"

    def __call__(self, text: str, lang: str) -> tuple[np.ndarray, np.ndarray]:
        """Trả về (text_ids [1, T] int64, text_mask [1, 1, T] float32) cho 1 câu."""
        processed = self._preprocess_text(text, lang)
        # ord() ép về uint16 đúng như reference (Vietnamese nằm trong BMP nên an toàn).
        unicode_vals = np.array([ord(c) for c in processed], dtype=np.uint16)
        ids = np.array([self.indexer[v] for v in unicode_vals], dtype=np.int64)
        text_ids = ids.reshape(1, -1)
        text_mask = length_to_mask(np.array([len(processed)], dtype=np.int64))
        return text_ids, text_mask


class SupertonicTTS:
    """Bọc 4 ONNX session + tokenizer + voice styles, expose synthesize() trả waveform float32."""

    ONNX_FILES = ("duration_predictor", "text_encoder", "vector_estimator", "vocoder")

    def __init__(self, onnx_dir: str, voice_dir: str, opts: ort.SessionOptions, providers: list[str]):
        self.onnx_dir = onnx_dir
        self.voice_dir = voice_dir

        with open(os.path.join(onnx_dir, "tts.json"), "r", encoding="utf-8") as f:
            cfgs = json.load(f)
        self.sample_rate = cfgs["ae"]["sample_rate"]                       # 44100
        self.base_chunk_size = cfgs["ae"]["base_chunk_size"]              # 512
        self.chunk_compress_factor = cfgs["ttl"]["chunk_compress_factor"]  # 6
        self.ldim = cfgs["ttl"]["latent_dim"]                             # 24

        self.dp_ort = ort.InferenceSession(
            os.path.join(onnx_dir, "duration_predictor.onnx"), sess_options=opts, providers=providers)
        self.text_enc_ort = ort.InferenceSession(
            os.path.join(onnx_dir, "text_encoder.onnx"), sess_options=opts, providers=providers)
        self.vector_est_ort = ort.InferenceSession(
            os.path.join(onnx_dir, "vector_estimator.onnx"), sess_options=opts, providers=providers)
        self.vocoder_ort = ort.InferenceSession(
            os.path.join(onnx_dir, "vocoder.onnx"), sess_options=opts, providers=providers)

        self.processor = UnicodeProcessor(os.path.join(onnx_dir, "unicode_indexer.json"))
        self._style_cache: dict[str, tuple[np.ndarray, np.ndarray]] = {}

    @staticmethod
    def required_files_exist(onnx_dir: str) -> bool:
        if not os.path.isdir(onnx_dir):
            return False
        needed = [f"{n}.onnx" for n in SupertonicTTS.ONNX_FILES]
        needed += ["tts.json", "unicode_indexer.json"]
        return all(os.path.exists(os.path.join(onnx_dir, n)) for n in needed)

    def has_voice(self, voice_id: str) -> bool:
        """Kiểm tra voice style có tồn tại không (để validate sớm, tránh lỗi giữa chừng)."""
        return os.path.exists(os.path.join(self.voice_dir, f"{voice_id}.json"))

    def _load_style(self, voice_id: str) -> tuple[np.ndarray, np.ndarray]:
        """Nạp (style_ttl [1,50,256], style_dp [1,8,16]) cho voice_id, có cache."""
        if voice_id in self._style_cache:
            return self._style_cache[voice_id]
        path = os.path.join(self.voice_dir, f"{voice_id}.json")
        if not os.path.exists(path):
            raise FileNotFoundError(f"Không tìm thấy voice style '{voice_id}' tại {path}")
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        ttl = np.array(data["style_ttl"]["data"], dtype=np.float32)
        dp = np.array(data["style_dp"]["data"], dtype=np.float32)
        self._style_cache[voice_id] = (ttl, dp)
        return ttl, dp

    def _sample_noisy_latent(self, duration: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        bsz = len(duration)
        wav_len_max = duration.max() * self.sample_rate
        wav_lengths = (duration * self.sample_rate).astype(np.int64)
        chunk_size = self.base_chunk_size * self.chunk_compress_factor
        latent_len = int((wav_len_max + chunk_size - 1) / chunk_size)
        latent_dim = self.ldim * self.chunk_compress_factor
        noisy_latent = np.random.randn(bsz, latent_dim, latent_len).astype(np.float32)
        latent_mask = get_latent_mask(wav_lengths, self.base_chunk_size, self.chunk_compress_factor)
        return noisy_latent * latent_mask, latent_mask

    def synthesize(
        self, text: str, lang: str, voice_id: str, speed: float, total_step: int
    ) -> np.ndarray:
        """Tổng hợp 1 câu/chunk -> waveform mono float32 (N,) ở self.sample_rate."""
        style_ttl, style_dp = self._load_style(voice_id)
        text_ids, text_mask = self.processor(text, lang)

        dur, *_ = self.dp_ort.run(
            None, {"text_ids": text_ids, "style_dp": style_dp, "text_mask": text_mask})
        dur = dur / speed  # speed cao -> thời lượng ngắn hơn

        text_emb, *_ = self.text_enc_ort.run(
            None, {"text_ids": text_ids, "style_ttl": style_ttl, "text_mask": text_mask})

        xt, latent_mask = self._sample_noisy_latent(dur)
        total_step_np = np.array([total_step], dtype=np.float32)
        for step in range(total_step):
            current_step = np.array([step], dtype=np.float32)
            xt, *_ = self.vector_est_ort.run(
                None,
                {
                    "noisy_latent": xt,
                    "text_emb": text_emb,
                    "style_ttl": style_ttl,
                    "text_mask": text_mask,
                    "latent_mask": latent_mask,
                    "current_step": current_step,
                    "total_step": total_step_np,
                },
            )

        wav, *_ = self.vocoder_ort.run(None, {"latent": xt})
        return np.asarray(wav, dtype=np.float32).reshape(-1)
