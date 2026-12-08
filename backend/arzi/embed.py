"""Embeddings with a disk cache, so re-running evaluations costs no API credits.

Providers: 'openai' (paid, best), 'e5' (multilingual-e5 on a laptop, free; needs sentence-transformers),
'hash' (built in, no download; character n-grams over romanized text, the last-resort fallback)."""
from __future__ import annotations

import hashlib
import sqlite3
import threading
import zlib

import numpy as np

from .config import Settings
from .text import romanize, tokenize


def _normalize(m: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(m, axis=1, keepdims=True)
    n[n == 0] = 1.0
    return (m / n).astype(np.float32)


class HashEmbedder:
    """Last-resort offline embedder. Character n-grams over romanized text, plus bilingual concept
    features from the keyword lists, so that पानी, paani and water share a feature. Because the concepts
    come from the same lists as the rules extractor, offline kNN is not a fully independent signal;
    use the 'e5' provider on laptops for that."""
    name = 'hash'
    model = 'char-ngram-concepts-v2'
    dim = 4096
    # Never cached: the vectors depend on the keyword lists, which officers may edit, and a cache keyed by
    # text would keep serving vectors from the old lists (this skewed the dev numbers until v0.4.1).
    # Computing them takes microseconds, so there is nothing to save.
    cacheable = False

    def __init__(self, lexicon=None):
        self.lex = lexicon

    def _concepts(self, text: str) -> dict[str, float]:
        if self.lex is None:
            return {}
        from .text import find_phrase
        toks = tokenize(text)
        out: dict[str, float] = {}
        for cid, cat in self.lex.categories.items():
            for phrase, w in cat.keywords:
                if find_phrase(toks, phrase):
                    out['c:' + cid] = out.get('c:' + cid, 0.0) + 2.0 * w
            for sub in cat.subcategories:
                if any(find_phrase(toks, ph) for ph in sub.phrases):
                    out[f's:{cid}.{sub.id}'] = 1.5
        return out

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for r, text in enumerate(texts):
            words = [t.folded for t in tokenize(romanize(text).lower())]
            feats: dict[int, float] = {}
            for name, w in self._concepts(text).items():
                h = zlib.crc32(name.encode()) % self.dim
                feats[h] = feats.get(h, 0.0) + w
            for w in words:
                hw = zlib.crc32(('w:' + w).encode()) % self.dim
                feats[hw] = feats.get(hw, 0.0) + 1.0
                padded = f'<{w}>'
                for n in (3, 4):
                    for i in range(len(padded) - n + 1):
                        h = zlib.crc32(padded[i:i + n].encode()) % self.dim
                        feats[h] = feats.get(h, 0.0) + 0.5
            for h, v in feats.items():
                out[r, h] = np.log1p(v)
        return _normalize(out)


class OpenAIEmbedder:
    """OpenAI embeddings, or Gemini's through its OpenAI-compatible endpoint (name 'gemini', batches of 100)."""
    name = 'openai'

    def __init__(self, client, model: str, name: str = 'openai'):
        self.client, self.model, self.name = client, model, name
        self.batch = 100 if name == 'gemini' else 128

    def embed(self, texts: list[str]) -> np.ndarray:
        vecs = []
        for i in range(0, len(texts), self.batch):
            chunk = texts[i:i + self.batch]
            resp = self.client.embeddings.create(model=self.model, input=chunk)
            data = list(resp.data)
            if len(data) != len(chunk) or any(getattr(d, 'embedding', None) is None for d in data):
                raise RuntimeError(f'{self.name} embeddings: sent {len(chunk)} texts, got {len(data)} usable vectors back')
            # OpenAI numbers every vector (index 0..n-1). Gemini's OpenAI-compatible endpoint leaves index empty on
            # some (found on the first live run, 8 Dec 2026) and returns them in the order sent, so sort only when
            # every vector is numbered.
            if all(isinstance(getattr(d, 'index', None), int) for d in data):
                data.sort(key=lambda d: d.index)
            vecs.extend(d.embedding for d in data)
        return _normalize(np.array(vecs, dtype=np.float32))


class E5Embedder:
    name = 'e5'
    model = 'intfloat/multilingual-e5-base'

    def __init__(self):
        from sentence_transformers import SentenceTransformer  # optional dependency
        self._m = SentenceTransformer(self.model)

    def embed(self, texts: list[str]) -> np.ndarray:
        return _normalize(np.asarray(self._m.encode([f'query: {t}' for t in texts], normalize_embeddings=True)))


class CachedEmbedder:
    """Wraps a provider with a SQLite cache keyed by provider, model and text. Providers whose vectors
    depend on anything but the model and the text (the hash embedder) set cacheable = False and are
    passed straight through."""

    def __init__(self, inner, cache_dir):
        self.inner = inner
        self.name = inner.name
        self.cached = getattr(inner, 'cacheable', True)
        self._db = None
        self._lock = threading.Lock()
        if self.cached:
            cache_dir.mkdir(parents=True, exist_ok=True)
            self._db = sqlite3.connect(str(cache_dir / 'embeddings.sqlite'), check_same_thread=False)
            self._db.execute('CREATE TABLE IF NOT EXISTS emb (k TEXT PRIMARY KEY, v BLOB)')

    def _key(self, t: str) -> str:
        return hashlib.sha1(f'{self.inner.name}|{getattr(self.inner, "model", "")}|{t}'.encode()).hexdigest()

    def embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 1), dtype=np.float32)
        if not self.cached:
            return self.inner.embed(texts).astype(np.float32)
        keys = [self._key(t) for t in texts]
        with self._lock:
            found = {}
            for i in range(0, len(keys), 500):
                chunk = keys[i:i + 500]
                q = f"SELECT k, v FROM emb WHERE k IN ({','.join('?' * len(chunk))})"
                found.update({k: np.frombuffer(v, dtype=np.float32) for k, v in self._db.execute(q, chunk)})
        todo = [i for i, k in enumerate(keys) if k not in found]
        if todo:
            new = self.inner.embed([texts[i] for i in todo])
            with self._lock:
                self._db.executemany('INSERT OR REPLACE INTO emb VALUES (?, ?)',
                                     [(keys[i], new[j].tobytes()) for j, i in enumerate(todo)])
                self._db.commit()
            for j, i in enumerate(todo):
                found[keys[i]] = new[j]
        return np.vstack([found[k] for k in keys]).astype(np.float32)

    def embed_one(self, text: str) -> np.ndarray:
        return self.embed([text])[0]


def make_embedder(settings: Settings, openai_client=None) -> CachedEmbedder:
    p = settings.embed_provider
    inner = None
    if p in ('auto', 'openai', 'gemini') and openai_client is not None:
        inner = OpenAIEmbedder(openai_client, settings.embed_model, settings.ai_provider)
    elif p in ('auto', 'e5'):
        try:
            inner = E5Embedder()
        except Exception:
            if p == 'e5':
                raise
    if inner is None:
        from .lexicon import get_lexicon
        inner = HashEmbedder(get_lexicon())
    return CachedEmbedder(inner, settings.cache_dir)
