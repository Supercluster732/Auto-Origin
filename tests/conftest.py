import pytest


@pytest.fixture
def magnetic_dir(tmp_path):
    """Build minimal parser inputs in the test's private temporary directory."""
    root = tmp_path / "magnetic"
    root.mkdir()
    header = "[Data]\nTemperature (K),Magnetic Field (Oe),Moment (emu)\n"
    (root / "M-H-2K.dat").write_text(header + "2,-1,-1\n2,0,0\n2,1,1\n")
    (root / "mt").mkdir()
    for protocol in ("FC", "ZFC"):
        path = root / "mt" / f"{protocol}-500Oe.dat"
        path.write_text(header + "2,499,-0.002\n10,500,0\n100,501,\n300,500,0.001\n")
    return root
