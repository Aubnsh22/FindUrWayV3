"""Small-corpus BM25 retrieval without an external search server."""
import math
import re
from collections import Counter

STOPWORDS = {"a", "an", "and", "the", "with", "for", "in", "to", "of", "on", "i", "am", "have", "experience", "work", "looking", "at", "as", "my"}


def tokenize(text: str) -> list[str]:
    return [word for word in re.findall(r"[a-z0-9+#.]+", text.lower()) if word not in STOPWORDS and len(word) > 1]


def bm25_scores(query: str, documents: list[str], k1: float = 1.5, b: float = 0.75) -> list[float]:
    if not documents:
        return []
    tokens = [tokenize(doc) for doc in documents]
    lengths = [len(t) for t in tokens]
    avg_length = sum(lengths) / len(tokens) or 1
    frequencies = [Counter(t) for t in tokens]
    document_frequency = Counter(word for t in tokens for word in set(t))
    scores = []
    for tf, length in zip(frequencies, lengths):
        score = 0.0
        for word in set(tokenize(query)):
            count = tf[word]
            if count:
                idf = math.log(1 + (len(tokens) - document_frequency[word] + 0.5) / (document_frequency[word] + 0.5))
                score += idf * count * (k1 + 1) / (count + k1 * (1 - b + b * length / avg_length))
        scores.append(score)
    maximum = max(scores) or 1
    return [score / maximum for score in scores]
