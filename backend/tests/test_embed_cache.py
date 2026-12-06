"""The embedding cache must never serve vectors that no longer match the code and the keyword lists."""
import numpy as np

from arzi.embed import CachedEmbedder, HashEmbedder
from arzi.lexicon import get_lexicon


def test_hash_vectors_are_never_cached(tmp_path):
    """Hash vectors depend on the keyword lists; a text-keyed cache kept old vectors after the lists
    changed, which skewed the development numbers until v0.4.1."""
    emb = CachedEmbedder(HashEmbedder(get_lexicon()), tmp_path / 'cache')
    a = emb.embed(['paani nahi aa raha', 'street light kharab'])
    b = emb.embed(['paani nahi aa raha', 'street light kharab'])
    assert not emb.cached and emb._db is None
    assert not (tmp_path / 'cache' / 'embeddings.sqlite').exists()
    assert a.shape == (2, HashEmbedder.dim) and np.allclose(a, b)


class _Counting:
    name, model = 'paid', 'model-1'

    def __init__(self):
        self.calls = 0

    def embed(self, texts):
        self.calls += len(texts)
        return np.ones((len(texts), 4), dtype=np.float32) / 2


def test_paid_embedders_are_cached_by_model_and_text(tmp_path):
    inner = _Counting()
    emb = CachedEmbedder(inner, tmp_path / 'cache')
    emb.embed(['one', 'two'])
    emb.embed(['two', 'three'])
    assert emb.cached and inner.calls == 3          # 'two' came from the cache
    inner.model = 'model-2'                          # a new model must not reuse the old vectors
    emb.embed(['one'])
    assert inner.calls == 4
