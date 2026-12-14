"""The log display's column vocabulary."""

from not1mm.logwindow import LogWindow


def test_the_third_multiplier_mark_follows_the_second():
    """M1, M2 and M3 are adjacent in the shared column map.

    The M3 column was inserted after M2; a real display reorder that follows
    the contest's LogInfo is still to come.
    """
    order = list(LogWindow.columns.values())
    assert order.index("M3") == order.index("M2") + 1
