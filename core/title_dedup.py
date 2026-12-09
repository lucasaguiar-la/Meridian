"""Near-identical titles, so one story posted several times counts once.

Hacker News in particular gets the same story submitted again and again under
different URLs ("Laravel Rust" posted five times), and each copy would count as
an independent signal in the ranking. Two titles are taken as the same story
when their sets of words overlap enough (Jaccard similarity, the shared words
over all the words of both), after lowercasing, dropping punctuation and a
leading "Show HN:". The comparison is by sets of words, so word order, case and
punctuation don't matter, but a title with extra words stays a different story.

Pure functions: no DB, no clock.
"""
import re
from typing import Hashable, Sequence

_PREFIX = re.compile(r"^\s*(?:show|ask|tell|launch)\s+hn\s*[:\-–—]\s*", re.IGNORECASE)
_WORD = re.compile(r"[\w+#]+")  # `+` and `#` stay in the word: c++, c#


def title_words(title: str) -> frozenset[str]:
    return frozenset(_WORD.findall(_PREFIX.sub("", title.lower())))


def similarity(a: frozenset[str], b: frozenset[str]) -> float:
    """Shared words over all words (0-1); two empty titles are not similar."""
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def near_duplicates(
    items: Sequence[tuple[Hashable, str, float]], threshold: float
) -> dict[Hashable, Hashable]:
    """{dropped id: the id that stays} for `items`, a list of (id, title, value) of one source.

    Titles whose similarity reaches `threshold` form a group (chains count: A~B and
    B~C make one group), and the item with the highest `value` stays, the earliest
    in `items` on a tie. A `threshold` of 0 (or less) drops nothing.
    """
    if threshold <= 0 or len(items) < 2:
        return {}
    words = [title_words(title) for _, title, _ in items]
    parent = list(range(len(items)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            small, big = sorted((len(words[i]), len(words[j])))
            # Jaccard can't exceed small/big: skip pairs of very different length.
            if small == 0 or small / big < threshold:
                continue
            if similarity(words[i], words[j]) >= threshold:
                parent[find(j)] = find(i)

    best: dict[int, int] = {}
    for i, (_, _, value) in enumerate(items):
        root = find(i)
        if root not in best or value > items[best[root]][2]:
            best[root] = i
    keep = set(best.values())
    return {items[i][0]: items[best[find(i)]][0] for i in range(len(items)) if i not in keep}
