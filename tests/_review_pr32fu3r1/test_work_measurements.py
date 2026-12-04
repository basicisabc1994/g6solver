"""Record actual parser work and residual character reads, not only input sizes."""
from g6.harness import investigator as inv


def test_control_parent_cycle_component_work(monkeypatch):
    original = inv._path_components
    counts = []
    for n in (100, 200):
        reads = [0, 0]
        def counted(value, **kwargs):
            reads[0] += len(value)
            for item in original(value, **kwargs):
                reads[1] += 1
                yield item
        text = 'C:/' + 'a /z/../../' * n + 'a /project'
        with monkeypatch.context() as patch:
            patch.setattr(inv, '_path_components', counted)
            assert inv._public_text(text, ('C:/a /project',), scrub=False) == '[LOCAL PATH]'
        counts.append(reads.copy())
        print('parent cycles', n, len(text), *reads)
    assert all(b <= 2.1 * a for a, b in zip(*counts))


def test_control_residual_character_reads_are_linear():
    class Counted(str):
        reads = 0
        def __getitem__(self, key):
            if isinstance(key, slice):
                start, stop, step = key.indices(len(self))
                self.reads += len(range(start, stop, step))
            else:
                self.reads += 1
            return super().__getitem__(key)
    for unit in ('/', '%2f', 'file:', 'a:', '/unrelated/x ', '/unrelated ',
                 'file:' + '/' * 100 + 'localhost/' + '[LOCAL PATH] '):
        counts = []
        for n in (10_000, 20_000):
            text = Counted(unit * n)
            inv._rooted_path_view(text, {('review', 'person name')})
            counts.append(text.reads)
        print('residual reads', repr(unit[:30]), counts)
        assert counts[1] <= 2.01 * counts[0], (unit, counts)
