import time

import pytest

from core.title_dedup import near_duplicates, similarity, title_words

# Titles as Hacker News returned them: (id, title, points).
LARAVEL = [
    (1, "Laravel Rust", 50),
    (2, "Laravel Rust", 80),
    (3, "Laravel Rust", 10),
    (4, "Laravel Rust", 30),
    (5, "Introducing Laravel Rust", 20),
    (6, "Laravel Rust: 18× the throughput of Laravel PHP", 25),
    (7, "Laravel, reimagined in Rust: The fastest full-stack framework in the world", 15),
]


def _dropped(items, threshold=0.8):
    return set(near_duplicates(items, threshold))


def test_the_same_story_posted_again_counts_once_and_the_best_copy_stays():
    assert _dropped(LARAVEL) == {1, 3, 4}  # 2 has the most points


def test_each_repeat_points_to_the_copy_that_stays():
    assert near_duplicates(LARAVEL, 0.8) == {1: 2, 3: 2, 4: 2}


def test_a_different_story_about_the_same_project_is_kept():
    kept = {i for i, _, _ in LARAVEL} - _dropped(LARAVEL)
    assert kept == {2, 5, 6, 7}


def test_titles_that_differ_by_case_punctuation_and_a_prefix_are_the_same():
    items = [
        (1, "Java and JavaScript are similar, actually", 10),
        (2, "Java and JavaScript Are Similar", 40),
        (3, "Show HN: Offline Python desktop tools for PII scrubbing and DNS MX", 5),
        (4, "Offline python desktop tools for PII scrubbing and DNS MX!", 9),
    ]
    assert _dropped(items) == {1, 3}


def test_a_chain_of_similar_titles_is_one_group():
    items = [
        (1, "How I Made a 3D Game in 1KB of JavaScript: Skydreams [video]", 30),
        (2, "Frank Force – How I Made a 3D Game in 1KB of JavaScript: Skydreams [video]", 20),
        (3, "How I made a 3D game in 1KB of JavaScript [video]", 10),
    ]
    assert similarity(title_words(items[1][1]), title_words(items[2][1])) < 0.8  # 2 and 3 alone
    assert _dropped(items) == {2, 3}  # but both are close to 1


def test_a_title_with_extra_words_is_another_story():
    items = [
        (1, "Offline Python desktop tools for PII scrubbing and DNS MX", 1),
        (2, "Offline Python Desktop Utilities for Local PII Scrubbing, DNS MX and SEO Audits", 1),
        (3, "TypeScript 7.1 RC", 1),
        (4, "TypeScript, C# and Turbo Pascal with Anders Hejlsberg", 1),
    ]
    assert _dropped(items) == set()


def test_plus_and_hash_are_part_of_the_word():
    items = [(1, "Why C++ is great", 1), (2, "Why C is great", 1), (3, "Why C# is great", 1)]
    assert _dropped(items, 0.7) == set()


def test_a_tie_keeps_the_first_one_listed():
    items = [(7, "TypeScript 7.1 RC", 5), (3, "TypeScript 7.1 RC", 5)]
    assert _dropped(items) == {3}


def test_threshold_zero_turns_it_off_and_one_needs_the_same_words():
    assert _dropped(LARAVEL, 0) == set()
    assert _dropped(LARAVEL, 1.0) == {1, 3, 4}
    close = [(1, "Java and JavaScript are similar, actually", 1), (2, "Java and JavaScript Are Similar", 2)]
    assert _dropped(close, 1.0) == set()


def test_titles_with_no_words_are_never_duplicates():
    assert _dropped([(1, "", 1), (2, "", 2), (3, "!!!", 3), (4, "???", 4)]) == set()


def test_fewer_than_two_items():
    assert _dropped([]) == set() and _dropped([(1, "x", 1)]) == set()


@pytest.mark.parametrize("prefix", ["Show HN:", "show hn -", "Ask HN: ", "Launch HN –"])
def test_the_hacker_news_prefix_is_ignored(prefix):
    assert title_words(f"{prefix} Skeg database") == title_words("Skeg database")


def test_a_thousand_different_titles_are_compared_quickly():
    items = [(i, f"story number {i} about topic {i * 7} and thing {i * 13}", i) for i in range(1000)]
    started = time.perf_counter()
    assert _dropped(items) == set()
    assert time.perf_counter() - started < 5
