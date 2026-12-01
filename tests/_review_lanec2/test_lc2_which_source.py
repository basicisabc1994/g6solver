"""Control: says which source tree the run imported (the base runner must import the release's)."""


def test_report_which_g6_is_imported(capsys):
    import g6

    with capsys.disabled():
        print("\n[lc2] g6 imported from", g6.__file__)
