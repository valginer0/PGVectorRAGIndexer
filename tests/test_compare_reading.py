from scripts.compare_reading import reads_worse, real_word_counts


def test_lost_words_count_and_noise_does_not():
    old = {"a": {"invoice": 2, "total": 1, "xqz": 5}, "b": {"invoice": 1}}
    new = {"a": {"total": 1, "wvk": 9}, "b": {"invoice": 1}}
    assert real_word_counts(old, new) == {"a": (3, 1), "b": (1, 1)}


def test_a_file_missing_from_the_new_reading_loses_everything_known():
    assert real_word_counts({"a": {"rent": 1}, "b": {"rent": 1}}, {"b": {"rent": 1}})["a"] == (1, 0)


def test_a_single_file_that_loses_all_its_text_is_worse():
    known = real_word_counts({"a": {"invoice": 1, "payment": 1}}, {"a": {}})["a"]
    assert reads_worse(known, 2, 0)
    assert not reads_worse((100, 96), 120, 100)
