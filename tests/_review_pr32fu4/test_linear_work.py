from g6.harness import investigator as inv


def comparisons(monkeypatch, depth, *, wide_root):
    original = inv._path_components
    visited = [0]

    class CountedParts(list):
        def __getitem__(self, key):
            result = super().__getitem__(key)
            if isinstance(key, slice):
                visited[0] += len(result)
            return result

    def components(*args, **kwargs):
        for parts, start, end in original(*args, **kwargs):
            yield CountedParts(parts), start, end

    root = 'C:/' + ('a/' * depth if wide_root else '') + 'x'
    text = 'C:/' + ('a/' * depth if wide_root else '') + 'x/../' * depth + 'x'
    with monkeypatch.context() as patch:
        patch.setattr(inv, '_path_components', components)
        assert inv._public_text(text, (root,), scrub=False).startswith('[LOCAL PATH]')
    return visited[0], len(root) + len(text)


def test_parent_runs_do_not_repeat_full_root_prefix_comparisons(monkeypatch):
    small, small_chars = comparisons(monkeypatch, 1000, wide_root=True)
    large, large_chars = comparisons(monkeypatch, 2000, wide_root=True)
    assert large_chars < 2.01 * small_chars
    assert large <= 2.1 * small, (small, large, small_chars, large_chars)


def test_control_parent_runs_with_shallow_root_have_linear_work(monkeypatch):
    small, _ = comparisons(monkeypatch, 1000, wide_root=False)
    large, _ = comparisons(monkeypatch, 2000, wide_root=False)
    assert large <= 2.1 * small
