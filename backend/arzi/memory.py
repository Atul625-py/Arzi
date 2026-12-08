"""Example memory: labelled complaints that vote on new ones (k nearest neighbours).

This is how Arzi learns from people without retraining any model: every reviewer decision or
officer re-route is added here at once, so the next similar complaint gets a better vote. The same
examples are shown to the LLM as worked examples."""
from __future__ import annotations

import numpy as np


class ExampleMemory:
    def __init__(self, embedder):
        self.embedder = embedder
        self.items: list[dict] = []
        self.mat = None

    def load(self, examples: list[dict]) -> None:
        self.items = list(examples)
        self.mat = self.embedder.embed([e['text'] for e in self.items]) if self.items else None

    def add(self, example: dict, vector=None) -> None:
        v = self.embedder.embed([example['text']]) if vector is None else np.asarray(vector, dtype=np.float32).reshape(1, -1)
        self.items.append(example)
        self.mat = v if self.mat is None else np.vstack([self.mat, v])

    def remove(self, ids: set) -> int:
        """(v0.5) Drop retired examples from memory; returns how many went."""
        keep = [i for i, e in enumerate(self.items) if e.get('id') not in ids]
        gone = len(self.items) - len(keep)
        if gone:
            self.items = [self.items[i] for i in keep]
            self.mat = self.mat[keep] if keep else None
        return gone

    def near(self, vector, min_sim: float) -> list[tuple[float, dict]]:
        """Examples at least this similar to a vector, most similar first."""
        if self.mat is None or not len(self.items):
            return []
        sims = self.mat @ np.asarray(vector, dtype=self.mat.dtype)
        return sorted(((float(sims[i]), self.items[i]) for i in np.where(sims >= min_sim)[0]), key=lambda t: -t[0])

    def size(self) -> dict:
        learned = sum(1 for e in self.items if e.get('source') in ('review', 'reroute'))
        return {'examples': len(self.items), 'learned': learned,
                'vectors_mb': round((self.mat.nbytes if self.mat is not None else 0) / 1e6, 2)}

    def neighbours(self, text: str, k: int = 10, min_sim: float = 0.15) -> list[tuple[float, dict]]:
        if self.mat is None or not len(self.items):
            return []
        q = self.embedder.embed([text])[0]
        sims = self.mat @ q
        idx = np.argsort(-sims)[:k]
        return [(float(sims[i]), self.items[i]) for i in idx if sims[i] >= min_sim]

    def vote(self, text: str, k: int = 7, min_sim: float = 0.15, power: float = 4.0) -> dict:
        nbrs = self.neighbours(text, k, min_sim)
        if not nbrs:
            return {'top': None, 'shares': {}, 'office_votes': {}, 'n': 0, 'best_sim': 0.0, 'neighbours': []}
        cat_w: dict[str, float] = {}
        off_w: dict[str, float] = {}
        for s, e in nbrs:
            w = max(s, 0.0) ** power * (1.5 if e.get('source') in ('review', 'reroute') else 1.0)
            cat_w[e['category']] = cat_w.get(e['category'], 0.0) + w
            if e.get('office_id'):
                off_w[e['office_id']] = off_w.get(e['office_id'], 0.0) + w
        tot = sum(cat_w.values()) or 1.0
        shares = {c: w / tot for c, w in cat_w.items()}
        otot = sum(off_w.values()) or 1.0
        return {'top': max(shares, key=shares.get), 'shares': shares,
                'office_votes': {o: w / otot for o, w in off_w.items()}, 'n': len(nbrs), 'best_sim': nbrs[0][0],
                'neighbours': [{'sim': round(s, 3), 'category': e['category'], 'subcategory': e.get('subcategory'),
                                'office_id': e.get('office_id'), 'source': e.get('source'), 'text': e['text'][:140]}
                               for s, e in nbrs[:5]]}

    def few_shot(self, text: str, k: int = 4) -> list[dict]:
        """Most similar reviewer-confirmed examples, for the extraction prompt."""
        return [e for s, e in self.neighbours(text, k=20, min_sim=0.2) if e.get('source') in ('review', 'reroute')][:k]
