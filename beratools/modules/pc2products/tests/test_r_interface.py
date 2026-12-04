"""How the R tools find an R installed with CRAN's Windows installer."""

from pathlib import Path

from beratools.modules.pc2products import r_interface


def _r(root, version):
    home = Path(root) / f"R-{version}"
    (home / "bin").mkdir(parents=True)
    (home / "bin" / "R.exe").touch()
    return home


def test_windows_r_homes_finds_program_files_user_folder_and_registry(tmp_path, monkeypatch):
    program_files = tmp_path / "Program Files"
    local_app_data = tmp_path / "Local"
    elsewhere = tmp_path / "D" / "R"
    for_all = _r(program_files / "R", "4.5.3")
    for_user = _r(local_app_data / "Programs" / "R", "4.5.10")
    registered = _r(elsewhere, "4.4.1")
    (program_files / "R" / "R-4.6.0").mkdir()  # no bin/R.exe: left out
    monkeypatch.setenv("ProgramFiles", str(program_files))
    monkeypatch.setenv("LOCALAPPDATA", str(local_app_data))
    # registered twice (HKLM and HKCU), and one also found in Program Files
    monkeypatch.setattr(
        r_interface, "_registry_r_homes", lambda: [str(registered), str(registered), str(for_all)]
    )

    homes = r_interface.windows_r_homes()

    # newest first, by number: 4.5.10 after 4.5.3
    assert [h.name for h in homes] == ["R-4.5.10", "R-4.5.3", "R-4.4.1"]
    assert homes[0] == for_user


def test_windows_r_homes_is_empty_without_r(tmp_path, monkeypatch):
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "Program Files"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.setattr(r_interface, "_registry_r_homes", lambda: [])
    assert r_interface.windows_r_homes() == []


def test_registry_r_homes_returns_paths():
    """On Windows reads the registry; elsewhere there is none. Either way, a list of strings."""
    homes = r_interface._registry_r_homes()
    assert isinstance(homes, list)
    assert all(isinstance(home, str) for home in homes)
