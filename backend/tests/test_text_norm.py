from app.utils.text_norm import (
    extract_hanzi,
    is_hanzi,
    normalize_input,
    normalize_text,
    split_poem_content,
)


def test_normalize_input_basic():
    normalized, match = normalize_input("  明月几时有, 把酒问青天! ")
    assert match == "明月几时有把酒问青天"
    assert normalized == "明月几时有，把酒问青天！"


def test_normalize_input_fullwidth_and_whitespace():
    _, match = normalize_input("床前 明月光　疑是地上霜")
    assert match == "床前明月光疑是地上霜"
    _, match = normalize_input("床前\t明月光\n疑是地上霜")
    assert match == "床前明月光疑是地上霜"


def test_normalize_input_does_not_convert_hanzi():
    _, match = normalize_input("牀前明月光")
    assert match == "牀前明月光"  # 繁体原样保留，不做繁简转换


def test_normalize_input_drops_non_hanzi_from_match_text():
    _, match = normalize_input("ABC明月123几时")
    assert match == "明月几时"
    assert extract_hanzi("！？……“明月”") == "明月"


def test_normalize_text_keep_newlines():
    result = normalize_text("明月几时有,把酒问青天。\n\n不知天上宫阙\n", keep_newlines=True)
    assert result == "明月几时有，把酒问青天。\n不知天上宫阙"


def test_is_hanzi():
    assert is_hanzi("月")
    assert not is_hanzi("，")
    assert not is_hanzi("a")
    assert not is_hanzi("1")


def test_split_poem_content():
    content = "明月几时有，把酒问青天。\n不知天上宫阙，今夕是何年。"
    lines = split_poem_content(content)
    assert [line["original_text"] for line in lines] == [
        "明月几时有，", "把酒问青天。", "不知天上宫阙，", "今夕是何年。",
    ]
    assert [line["match_text"] for line in lines] == [
        "明月几时有", "把酒问青天", "不知天上宫阙", "今夕是何年",
    ]
    assert lines[0]["normalized_text"] == "明月几时有，"


def test_split_poem_content_no_punctuation():
    lines = split_poem_content("床前明月光疑是地上霜")
    assert len(lines) == 1
    assert lines[0]["match_text"] == "床前明月光疑是地上霜"
    assert lines[0]["original_text"] == "床前明月光疑是地上霜"


def test_split_poem_content_skips_punctuation_only():
    assert split_poem_content("……！！") == []
    assert split_poem_content("") == []
    lines = split_poem_content("明月，AB！")
    assert [line["match_text"] for line in lines] == ["明月"]
