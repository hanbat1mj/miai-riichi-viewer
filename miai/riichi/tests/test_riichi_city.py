from miai.riichi.riichi_city import parse_id


def test_log_id_with_and_without_seat():
    assert parse_id("abcdefghij0123456789@3") == ("abcdefghij0123456789", 3)
    assert parse_id("  0123456789abcdefghij ") == ("0123456789abcdefghij", None)


def test_other_text_is_not_a_log_id():
    for text in ("abcdefghij0123456789@4", "abcdefghij012345678", "https://tenhou.net/0/?log=2019050417gm-0029-0000-4f2a8622",
                 "ABCDEFGHIJ0123456789", "zzcdefghij0123456789"):
        assert parse_id(text) is None
