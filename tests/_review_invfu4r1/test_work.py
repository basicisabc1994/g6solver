"""Exercise the added comparison on long components and repeated exemptions."""
import pytest
from g6.harness import investigator as inv


@pytest.mark.parametrize('shape', ['long-component', 'many-exemptions', 'long-prefix'])
def test_new_component_comparison_reads_linear_text(shape):
    reads = []
    for size in (2000, 4000, 8000):
        class Counted(str):
            count = 0
            def __getitem__(self, item):
                result = super().__getitem__(item)
                type(self).count += len(result)
                return result
        text = {
            'long-component': '/Other/' + 'x' * size + 'file:[LOCAL PATH]',
            'many-exemptions': '/Other/Profile://localhost/[LOCAL PATH] ' * size,
            'long-prefix': '/Other/Profile:' + '/' * size + '[LOCAL PATH]',
        }[shape]
        value = Counted(text)
        assert not inv._rooted_path_view(value, {('review', 'profile')})
        reads.append(Counted.count)
        assert Counted.count <= 15 * len(value), (shape, len(value), Counted.count)
    assert reads[1] <= 2.01 * reads[0] and reads[2] <= 2.01 * reads[1]
    print(shape, 'character reads:', reads)
