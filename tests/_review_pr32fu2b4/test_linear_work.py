"""Count component-parser input, rather than relying on wall-clock ratios."""
from g6.harness import investigator as inv


def measured(monkeypatch, root, n):
    original = inv._path_components
    work = [0, 0]
    text = 'C:/' + 'a /z/../../' * n + 'a /project'
    def counted(value, **kwargs):
        work[0] += len(value)
        for parts, start, end in original(value, **kwargs):
            work[1] += 1
            yield parts, start, end
    with monkeypatch.context() as patch:
        patch.setattr(inv, '_path_components', counted)
        result = inv._public_text(text, (root,), scrub=False)
    return result, work, len(text)


def test_space_root_parent_cycles_have_linear_component_work(monkeypatch):
    small, a, na = measured(monkeypatch, 'C:/a /project', 100)
    large, b, nb = measured(monkeypatch, 'C:/a /project', 200)
    assert small == large == '[LOCAL PATH]'
    assert nb < 2.01 * na
    assert b[0] <= 2.1 * a[0] and b[1] <= 2.1 * a[1], (a, b, na, nb)


def test_control_space_free_root_has_linear_component_work(monkeypatch):
    _, a, _ = measured(monkeypatch, 'C:/plain/project', 100)
    _, b, _ = measured(monkeypatch, 'C:/plain/project', 200)
    assert b[0] <= 2.1 * a[0] and b[1] <= 2.1 * a[1], (a, b)
