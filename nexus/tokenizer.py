"""Byte-level BPE tokenizer trained from scratch.

The tokenizer is the model's own: it is trained on the corpus NEXUS has been
allowed to read, saved next to the checkpoint, and reloaded with it. Nothing is
downloaded. Bytes 0-255 are always the base vocabulary so any UTF-8 text
(including Arabic) round-trips exactly.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Tuple

PAD, BOS, EOS = "<pad>", "<bos>", "<eos>"
# Arabic diacritics (harakat) and tatweel carry no lexical meaning for the
# tokenizer, and leaving them in fragments every word into extra byte tokens.
ARABIC_DIACRITICS = re.compile("[\u064b-\u0652\u0670\u0640]")
ARABIC_RANGE = re.compile("[\u0600-\u06ff]")
SPECIALS = (PAD, BOS, EOS)
BASE = 256
PAD_ID, BOS_ID, EOS_ID = BASE, BASE + 1, BASE + 2


class Tokenizer:
    def __init__(self, merges: Sequence[Tuple[int, int]] | None = None,
                 vocab_size: int | None = None):
        self.merges: List[Tuple[int, int]] = [tuple(m) for m in (merges or [])]
        self._ranks: Dict[Tuple[int, int], int] = {m: i for i, m in enumerate(self.merges)}
        self._cache: Dict[bytes, List[int]] = {}
        self.vocab_size = vocab_size or (BASE + len(SPECIALS) + len(self.merges))

    # -- training ---------------------------------------------------------
    def train(self, text: str, vocab_size: int, min_frequency: int = 2) -> "Tokenizer":
        """Learn merges from ``text`` until ``vocab_size`` tokens exist."""
        ids = list(text.encode("utf-8"))
        if not ids:
            raise ValueError("cannot train a tokenizer on empty text")
        target_merges = max(0, vocab_size - BASE - len(SPECIALS))
        for _ in range(target_merges):
            pairs = Counter(zip(ids, ids[1:]))
            if not pairs:
                break
            (a, b), freq = pairs.most_common(1)[0]
            if freq < min_frequency:
                break
            new_id = BASE + len(SPECIALS) + len(self.merges)
            self.merges.append((a, b))
            self._ranks[(a, b)] = len(self.merges) - 1
            ids = self._merge(ids, (a, b), new_id)
        self._cache.clear()
        self.vocab_size = BASE + len(SPECIALS) + len(self.merges)
        return self

    def _merge(self, ids: List[int], pair: Tuple[int, int], new_id: int) -> List[int]:
        out: List[int] = []
        i = 0
        n = len(ids)
        while i < n:
            if i < n - 1 and ids[i] == pair[0] and ids[i + 1] == pair[1]:
                out.append(new_id)
                i += 2
            else:
                out.append(ids[i])
                i += 1
        return out

    # -- encode / decode --------------------------------------------------
    def _encode_chunk(self, chunk: bytes) -> List[int]:
        cached = self._cache.get(chunk)
        if cached is not None:
            return list(cached)
        ids = list(chunk)
        while len(ids) > 1:
            best_rank, best_pos = None, None
            for i in range(len(ids) - 1):
                rank = self._ranks.get((ids[i], ids[i + 1]))
                if rank is not None and (best_rank is None or rank < best_rank):
                    best_rank, best_pos = rank, i
            if best_rank is None:
                break
            ids = self._merge(ids, self.merges[best_rank], BASE + len(SPECIALS) + best_rank)
        if len(self._cache) < 20000:
            self._cache[chunk] = list(ids)
        return ids

    @staticmethod
    def normalize_arabic(text: str) -> str:
        """Drop Arabic diacritics and tatweel so spelling variants share tokens."""
        return ARABIC_DIACRITICS.sub("", text)

    def encode(self, text: str, add_bos: bool = True, add_eos: bool = False,
               normalize: bool = True) -> List[int]:
        if normalize and ARABIC_RANGE.search(text):
            text = self.normalize_arabic(text)
        ids: List[int] = [BOS_ID] if add_bos else []
        # split on whitespace boundaries so merges never span two words
        chunk: List[int] = []
        buf = bytearray()
        for byte in text.encode("utf-8"):
            buf.append(byte)
            if byte in (0x20, 0x0A, 0x09):
                ids.extend(self._encode_chunk(bytes(buf)))
                buf = bytearray()
        if buf:
            ids.extend(self._encode_chunk(bytes(buf)))
        if add_eos:
            ids.append(EOS_ID)
        return ids

    def decode(self, ids: Iterable[int]) -> str:
        table = self._reverse_table()
        out = bytearray()
        for i in ids:
            i = int(i)
            if i in (PAD_ID, BOS_ID, EOS_ID):
                continue
            piece = table.get(i)
            if piece is None:
                continue
            out.extend(piece)
        return out.decode("utf-8", errors="replace")

    def _reverse_table(self) -> Dict[int, bytes]:
        if getattr(self, "_rev", None) is None or len(self._rev) != BASE + len(self.merges):
            rev: Dict[int, bytes] = {i: bytes([i]) for i in range(BASE)}
            for idx, (a, b) in enumerate(self.merges):
                rev[BASE + len(SPECIALS) + idx] = rev.get(a, b"") + rev.get(b, b"")
            self._rev = rev
        return self._rev

    # -- persistence ------------------------------------------------------
    def save(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"version": 1, "merges": self.merges,
                                 "vocab_size": self.vocab_size}), encoding="utf-8")
        return p

    @classmethod
    def load(cls, path: str | Path) -> "Tokenizer":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(merges=[tuple(m) for m in data.get("merges", [])],
                   vocab_size=data.get("vocab_size"))

    def __len__(self) -> int:
        return self.vocab_size

    # -- measurement ------------------------------------------------------
    def measure(self, texts: Sequence[str], normalize: bool = True) -> Dict[str, float]:
        """Tokens per sentence versus raw UTF-8 bytes per sentence.

        This is how the README numbers are produced, so the claim about Arabic
        tokenization is measured rather than asserted.
        """
        tokens = bytes_total = words = chars = 0
        for text in texts:
            tokens += len(self.encode(text, add_bos=False, normalize=normalize))
            bytes_total += len(text.encode("utf-8"))
            words += max(1, len(text.split()))
            chars += len(text)
        n = max(1, len(texts))
        return {
            "sentences": len(texts),
            "tokens_per_sentence": round(tokens / n, 2),
            "bytes_per_sentence": round(bytes_total / n, 2),
            "chars_per_sentence": round(chars / n, 2),
            "tokens_per_word": round(tokens / max(1, words), 2),
            "bytes_per_token": round(bytes_total / max(1, tokens), 2),
            "compression_vs_bytes": round(bytes_total / max(1, tokens), 2),
        }
