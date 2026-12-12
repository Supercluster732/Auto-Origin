import pytest

from auto_origin.cleaning import CHANNELS, CleaningEditor, apply_cleaning
from auto_origin.electrical import load_electrical
from auto_origin.marked_dat import FLAGS, marked_plan, save_marked_dat


def test_marked_copy_roundtrip_and_restore(tmp_path):
    source = tmp_path / "raw.dat"
    source.write_text(
        "[Header]\n备注,原始测试\n[Data]\nTemperature (K),Field (Oe),"
        "Resistance Ch1 (Ohms),Resistance Ch2 (Ohms),Time Stamp (s),Comment\n"
        "2,90000,1.23456789012345,0.2,1000,\n,,,,1001\n"
        "2,0,2,0.3,1002,\n2,-90000,3,0.4,1003,\n",
        encoding="utf-8",
    )
    original = source.read_bytes()
    data = load_electrical([source])
    editor = CleaningEditor(data)
    editor.mark(0, [0], [CHANNELS[1]], '跳点, "确认"')
    editor.mark(0, [2], [CHANNELS[0]], "坏点")
    target = tmp_path / "copy.dat"
    save_marked_dat(data, editor.plan(), 0, target)
    assert source.read_bytes() == original
    assert "备注,原始测试" in target.read_text(encoding="utf-8-sig")
    moved = tmp_path / "renamed.dat"
    target.rename(moved)
    loaded = load_electrical([moved, source])
    plan = marked_plan(loaded)
    assert plan.excluded == editor.plan().excluded
    assert [row[:len(data[0].headers)] for row in loaded[0].rows] == data[0].rows
    masked = apply_cleaning(loaded, plan)
    assert masked[0].rows[0][2] == "1.23456789012345"
    assert masked[0].rows[0][3] == ""
    assert masked[1].rows == data[0].rows
    # Restore every point, save again, and ensure old flags do not reappear.
    restored = CleaningEditor(loaded, plan)
    restored.replace({})
    target2 = tmp_path / "restored.dat"
    save_marked_dat(loaded, restored.plan(), 0, target2)
    again = load_electrical([target2])
    assert not marked_plan(again).excluded
    assert all(again[0].headers.count(flag) == 1 for flag in FLAGS)
    with pytest.raises(ValueError, match="覆盖"):
        save_marked_dat(data, editor.plan(), 0, source)
    with pytest.raises(FileExistsError):
        save_marked_dat(data, editor.plan(), 0, moved)


@pytest.mark.parametrize("flags", ["2,0", "1,", "yes,0"])
def test_invalid_flags_are_rejected(tmp_path, flags):
    path = tmp_path / "invalid.dat"
    path.write_text(
        "Temperature (K),Field (Oe),Resistance Ch1 (Ohms),Resistance Ch2 (Ohms),"
        "Exclude_Ch1,Exclude_Ch2\n2,0,1,2," + flags,
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="必须为 0 或 1"):
        load_electrical([path])


@pytest.mark.parametrize("channel", [1, 2])
def test_single_channel_file_with_its_own_exclusion_flag(tmp_path, channel):
    path = tmp_path / "single.dat"
    path.write_text(
        f"Temperature (K),Field (Oe),Resistance Ch{channel} (Ohms),Exclude_Ch{channel}\n"
        "2,1000,0.25,1\n2,0,0.3,0\n",
        encoding="utf-8",
    )
    assert marked_plan(load_electrical([path])).excluded == {(0, 0, CHANNELS[channel - 1]): ""}
