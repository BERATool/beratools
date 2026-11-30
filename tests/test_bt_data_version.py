"""The version the GUI shows: beratools.__version__, with the git revision in a source checkout."""

from packaging.version import Version

import beratools
from beratools.gui import bt_data


def _no_git(monkeypatch, checkout):
    monkeypatch.delenv("BERATOOLS_APP_VERSION", raising=False)
    monkeypatch.setattr(bt_data, "_is_git_checkout", lambda repo_root: checkout)
    monkeypatch.setattr(bt_data, "_run_git_command", lambda *args, **kwargs: None)


def test_version_is_a_valid_release_number():
    # one place sets it (see pyproject.toml); the packages, the About box and requires_frame read it
    version = Version(beratools.__version__)
    assert not (version.is_devrelease or version.is_postrelease or version.local)


def test_installed_copy_shows_the_version(monkeypatch):
    # the Windows installer's copy and a wheel have no .git beside them
    _no_git(monkeypatch, checkout=False)
    monkeypatch.setattr(beratools, "__version__", "7.6.5")

    info = bt_data.get_app_version_info()

    assert info == {"version": "7.6.5", "short_version": "7.6.5", "git_revision": None, "is_release": True}


def test_source_checkout_adds_the_git_revision(monkeypatch):
    # the code in a checkout may be ahead of the version it says
    _no_git(monkeypatch, checkout=True)
    monkeypatch.setattr(bt_data, "_run_git_command", lambda *args, **kwargs: "ABC1234")
    monkeypatch.setattr(beratools, "__version__", "7.6.5")

    info = bt_data.get_app_version_info()

    assert info == {
        "version": "7.6.5+gabc1234",
        "short_version": "7.6.5",
        "git_revision": "abc1234",
        "is_release": False,
    }


def test_source_checkout_without_git_shows_the_version(monkeypatch):
    # .git is there but git itself isn't installed or fails
    _no_git(monkeypatch, checkout=True)
    monkeypatch.setattr(beratools, "__version__", "7.6.5")

    info = bt_data.get_app_version_info()

    assert info["version"] == "7.6.5"
    assert info["git_revision"] is None
    assert info["is_release"] is False


def test_runtime_override_wins(monkeypatch):
    monkeypatch.setenv("BERATOOLS_APP_VERSION", "3.4.5")
    monkeypatch.setattr(bt_data, "_is_git_checkout", lambda repo_root: True)
    monkeypatch.setattr(bt_data, "_run_git_command", lambda *args, **kwargs: "abc1234")

    info = bt_data.get_app_version_info()

    assert info["version"] == "3.4.5"
    assert info["short_version"] == "3.4.5"


def test_global_docs_url_is_the_frame_site():
    # The frame's public docs site
    assert bt_data.get_global_docs_url() == "https://beratool.github.io/beratools/"


def test_run_git_command_uses_no_console_flag_on_windows(monkeypatch):
    captured = {}

    class _Completed:
        stdout = "abc123\n"

    def _fake_run(*args, **kwargs):
        captured.update(kwargs)
        return _Completed()

    monkeypatch.setattr(bt_data.os, "name", "nt")
    monkeypatch.setattr(bt_data.subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    monkeypatch.setattr(bt_data.subprocess, "run", _fake_run)

    value = bt_data._run_git_command(["git", "rev-parse", "--short", "HEAD"], cwd=".")

    assert value == "abc123"
    assert captured["creationflags"] == 0x08000000
