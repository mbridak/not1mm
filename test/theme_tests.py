"""Semantic spot colors and the status labels painted from them."""

from not1mm.lib import theme


def test_dark_spot_colors_use_mocha_text_and_latte_accents():
    colors = theme.get_spot_colors(True)
    assert colors.text.name() == "#eaffea"
    assert colors.worked.name() == "#9ca0b0"
    assert colors.marked.name() == "#df8e1d"
    assert colors.mult1.name() == "#40a02b"
    assert colors.mult2.name() == "#fe640b"
    assert colors.mult3.name() == "#ea76cb"
    assert colors.alert.name() == "#f38ba8"


def test_light_spot_colors_use_latte():
    colors = theme.get_spot_colors(False)
    assert colors.text.name() == "#000000"
    assert colors.worked.name() == "#9ca0b0"
    assert colors.marked.name() == "#df8e1d"
    assert colors.mult1.name() == "#40a02b"
    assert colors.mult2.name() == "#fe640b"
    assert colors.mult3.name() == "#ea76cb"
    assert colors.alert.name() == "#d20f39"


def test_a_plain_spot_has_no_status():
    colors = theme.get_spot_colors(True)
    assert theme.spot_status({}, colors) == ("", colors.text)


def test_marked_wins_over_everything_else():
    colors = theme.get_spot_colors(True)
    spot = {"IsMarked": 1, "IsInvalid": 1, "IsDupe": 1}
    assert theme.spot_status(spot, colors) == ("Marked", colors.marked)


def test_invalid_wins_over_dupe():
    colors = theme.get_spot_colors(True)
    spot = {"IsInvalid": 1, "IsDupe": 1}
    assert theme.spot_status(spot, colors) == ("Invalid", colors.worked)


def test_dupe_uses_the_worked_color():
    colors = theme.get_spot_colors(True)
    assert theme.spot_status({"IsDupe": 1}, colors) == ("Dupe", colors.worked)


def test_one_two_and_three_new_multipliers():
    colors = theme.get_spot_colors(False)
    one = {"IsMultiplier1": 1, "Multiplier1": "5"}
    assert theme.spot_status(one, colors) == ("New Mult: 5", colors.mult1)

    two = {
        "IsMultiplier1": 1,
        "Multiplier1": "5",
        "IsMultiplier2": 1,
        "Multiplier2": "DL",
    }
    assert theme.spot_status(two, colors) == ("Double Mult: 5, DL", colors.mult2)

    three = {
        "IsMultiplier1": 1,
        "Multiplier1": "5",
        "IsMultiplier2": 1,
        "Multiplier2": "DL",
        "IsMultiplier3": 1,
        "Multiplier3": "EU",
    }
    assert theme.spot_status(three, colors) == ("Triple Mult: 5, DL, EU", colors.mult3)


def test_an_empty_multiplier_slot_is_ignored():
    colors = theme.get_spot_colors(True)
    spot = {
        "IsMultiplier1": 1,
        "Multiplier1": "",
        "IsMultiplier2": 1,
        "Multiplier2": "DL",
    }
    assert theme.spot_status(spot, colors) == ("New Mult: DL", colors.mult1)
