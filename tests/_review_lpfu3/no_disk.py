"""Exclude filesystem fixtures after their sandbox denial; do not replace them."""
def pytest_collection_modifyitems(config, items):
    selected, excluded = [], []
    for item in items:
        (excluded if {'tmp_path', 'tmpdir'} & set(item.fixturenames) else selected).append(item)
    if excluded:
        config.hook.pytest_deselected(items=excluded)
        items[:] = selected
