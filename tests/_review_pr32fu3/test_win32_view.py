"""Ask the same Windows lexical API used by repo_tests; no file is looked up."""
import ctypes
import os
import pytest


def normal(value):
    buffer = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetFullPathNameW(value.replace('/', '\\'), len(buffer), buffer, None)
    assert 0 < size < len(buffer)
    return buffer.value.replace('\\', '/')


@pytest.mark.skipif(os.name != 'nt', reason='Win32 component rewriting')
@pytest.mark.parametrize('text,expected', [
    ('C:/Review./Person Name/project/module.py', 'C:/Review/Person Name/project/module.py'),
    ('C:/Review /Person Name/project/module.py', 'C:/Review /Person Name/project/module.py'),
    ('C:/Review/unused/.. /Person Name/project/module.py', 'C:/Review/unused/.. /Person Name/project/module.py'),
    ('C:/Review/Person Name/project.', 'C:/Review/Person Name/project'),
    ('C:/Review/Person Name/project ', 'C:/Review/Person Name/project'),
])
def test_control_actual_windows_lexical_view(text, expected):
    assert normal(text) == expected
