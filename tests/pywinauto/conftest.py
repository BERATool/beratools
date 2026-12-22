"""
GUI test fixtures: app launch/teardown and helper functions.

Requires:
    - pywinauto: pip install pywinauto
    - A display (cannot run headless)
    - Test data in beratools/modules/mapping/tests/data/ (integration_aoi.gpkg, chm_aoi.tif)

Run with:
    python -m pytest tests/pywinauto/ -v -m gui
Skip with:
    python -m pytest tests/ --ignore=tests/pywinauto
"""

import importlib
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest


def _import_pywinauto():
    """Import real pywinauto package without local test-path shadowing."""
    tests_dir = Path(__file__).resolve().parents[1]
    removed_entries = []

    for idx, entry in enumerate(list(sys.path)):
        try:
            if Path(entry).resolve() == tests_dir:
                removed_entries.append((idx, entry))
        except Exception:
            continue

    for _, entry in removed_entries:
        while entry in sys.path:
            sys.path.remove(entry)

    pwa_pkg = None
    pwa_app = None
    pwa_keyboard = None

    try:
        pwa_pkg = importlib.import_module("pywinauto")
        pwa_app = importlib.import_module("pywinauto.application")
        pwa_keyboard = importlib.import_module("pywinauto.keyboard")
    except ModuleNotFoundError as exc:
        raise ImportError(
            "pywinauto is required for tests/pywinauto. Install it with: pip install pywinauto"
        ) from exc
    finally:
        for idx, entry in sorted(removed_entries, key=lambda x: x[0]):
            sys.path.insert(idx, entry)

    assert pwa_pkg is not None and pwa_app is not None and pwa_keyboard is not None
    return pwa_app.Application, pwa_pkg.Desktop, pwa_pkg.timings, pwa_keyboard.send_keys


Application, Desktop, timings, send_keys = _import_pywinauto()

from gui_test_config import PARAM_TYPES, TOOL_PARAM_LABELS, make_test_data  # noqa: E402

timings.Timings.window_find_timeout = 15
timings.Timings.app_start_timeout = 20


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def output_dir(tmp_path_factory):
    """Temporary directory for GUI test output files."""
    return tmp_path_factory.mktemp("gui_output")


@pytest.fixture(scope="session")
def testdata_dir():
    return Path(__file__).resolve().parents[2] / "beratools" / "modules" / "mapping" / "tests" / "data"


@pytest.fixture(scope="session")
def test_data(testdata_dir, output_dir):
    """Test data dict for all tools."""
    return make_test_data(testdata_dir, output_dir)


@pytest.fixture(scope="session")
def bera_app():
    """
    Launch BERA Tools GUI and return the main window wrapper.

    The app is started as a subprocess and connected via pywinauto UIA backend.
    Killed automatically after the test session ends.
    """
    ready_flag = Path(os.getenv("TEMP", ".")) / "bera_gui_test_ready.flag"
    if ready_flag.exists():
        ready_flag.unlink()

    env = os.environ.copy()
    env["BERA_SPLASH_READY"] = str(ready_flag)

    proc = subprocess.Popen(
        [sys.executable, "-c", "from beratools.gui.bt_gui_main import runner; runner()"],
        env=env,
    )

    # Wait for the app to signal readiness
    for _ in range(300):
        if ready_flag.exists():
            break
        time.sleep(0.1)
    else:
        proc.kill()
        pytest.fail("BERA Tools GUI did not start within 30 seconds")

    app = Application(backend="uia").connect(process=proc.pid)
    main = app.window(title="BERA Tools")
    main.wait("visible enabled", timeout=20)
    main.set_focus()

    yield main

    # Teardown: stop the GUI without closing its window. Closing it asks "Are you sure you want to
    # quit?", and main.close() waits until that box is answered, so the run would stop on it. After a
    # Yes the GUI only stops a running tool, so nothing is lost by killing it.
    proc.kill()
    proc.wait(timeout=5)


@pytest.fixture(autouse=True)
def close_left_over_dialogs(request):
    """
    Close any dialog a test leaves open. The tests share one app, and an open dialog blocks its
    main window, so without this one stuck dialog makes every later test time out.
    """
    yield
    if "bera_app" not in request.fixturenames:
        return
    main = request.getfixturevalue("bera_app")
    for dlg in app_dialogs(main):
        close_dialog(main, dlg)


# ---------------------------------------------------------------------------
# Helper functions for widget interaction
# ---------------------------------------------------------------------------


def confirmation_box(main, timeout: float = 5.0):
    """
    The GUI's "Confirmation:" box, or None if it doesn't appear within timeout.

    A Qt message box is a child of its main window in the UIA tree; it is also looked for as a
    window of its own, in case a Qt or Windows version shows it that way.
    """
    end = time.time() + timeout
    while True:
        for box in (
            main.child_window(title="Confirmation:", control_type="Window"),
            Desktop(backend="uia").window(title="Confirmation:"),
        ):
            if box.exists(timeout=0):
                return box
        if time.time() >= end:
            return None
        time.sleep(0.2)


TOOL_SEARCH_NAME = "Search tools"  # the accessible name of BTTreeView's search box


def tool_search_box(main, timeout=10):
    """
    The tool tree's search box, by its accessible name. Not the window's first Edit: which Edit
    comes first depends on the layout (with the left side in splitters it is the tool form's first
    input). Nor child_window(title=...): for an Edit, pywinauto matches the title against its text.
    """
    end = time.time() + timeout
    while True:
        for edit in main.descendants(control_type="Edit"):
            if edit.element_info.name == TOOL_SEARCH_NAME and edit.is_visible() and edit.is_enabled():
                return edit
        if time.time() > end:
            raise TimeoutError(f"No visible, enabled Edit named {TOOL_SEARCH_NAME!r} in the window")
        time.sleep(0.2)


def select_tool(main, tool_name: str):
    """Select a tool from the tree view using the search box."""
    search = tool_search_box(main)
    search.set_edit_text("")
    time.sleep(0.3)
    search.set_edit_text(tool_name)
    time.sleep(0.5)

    tree = main.child_window(control_type="Tree", found_index=0)
    tree.wait("visible enabled", timeout=10)
    item = tree.child_window(title=tool_name, control_type="TreeItem")
    item.wait("visible", timeout=10)
    item.click_input()
    time.sleep(0.5)

    # Clear search to restore full tree
    search.set_edit_text("")
    time.sleep(0.3)


def _first_visible_enabled(widgets):
    for widget in widgets:
        try:
            if widget.is_visible() and widget.is_enabled():
                return widget
        except Exception:
            continue
    return widgets[0] if widgets else None


def _find_row_by_label(main, param_label: str):
    try:
        label = main.child_window(title=param_label, control_type="Text")
        label.wait("visible", timeout=3)
        return label.parent()
    except Exception:
        pass

    escaped = re.escape(param_label)
    label = main.child_window(title_re=rf".*{escaped}.*", control_type="Text")
    label.wait("visible", timeout=5)
    return label.parent()


def _visible_descendants(parent, control_type: str):
    try:
        widgets = parent.descendants(control_type=control_type)
    except Exception:
        return []

    visible = []
    for widget in widgets:
        try:
            if widget.is_visible() and widget.is_enabled():
                visible.append(widget)
        except Exception:
            continue
    return visible


def _wait_visible_enabled(ctrl, timeout: float = 5.0):
    """Wait for a control to become visible and enabled."""
    if hasattr(ctrl, "wait"):
        ctrl.wait("visible enabled", timeout=timeout)
        return

    end = time.time() + timeout
    while time.time() < end:
        try:
            if ctrl.is_visible() and ctrl.is_enabled():
                return
        except Exception:
            pass
        time.sleep(0.1)

    raise TimeoutError("Control did not become visible and enabled")


def show_advanced_options(main):
    """
    Show the advanced options. The setting is shared by all tools for the whole run, so a test that
    needs them must set it, not toggle it: a toggle hides them if an earlier test showed them.
    """
    btn = main.child_window(title_re=".*Advanced Options.*", control_type="Button")
    btn.wait("visible enabled", timeout=5)
    if btn.window_text().strip().lower().startswith("show"):
        btn.click_input()
        time.sleep(0.4)
    assert btn.window_text().strip().lower().startswith("hide"), "Advanced options are not shown"


def _ensure_advanced_options_visible(main):
    """Show advanced options if currently hidden."""
    try:
        show_advanced_options(main)
    except Exception:
        pass


DIALOG_CLASSES = ("#32770", "QFileDialog", "QMessageBox", "QDialog")  # native, then Qt dialogs


def app_dialogs(main):
    """
    The dialogs the app has open. A dialog with an owner is a child of it in the UIA tree; one
    without is a top-level window of the app's process. Only these are looked at, never another
    program's windows.
    """
    try:
        wrapper = main.wrapper_object()
        candidates = list(wrapper.children(control_type="Window"))
        candidates += Desktop(backend="uia").windows(process=wrapper.process_id())
    except Exception:
        return []

    dialogs, seen = [], set()
    for win in candidates:
        try:
            if win.element_info.class_name not in DIALOG_CLASSES or not win.is_visible():
                continue
            key = win.element_info.runtime_id
            if key not in seen:
                seen.add(key)
                dialogs.append(win)
        except Exception:
            continue
    return dialogs


def _wait_for_app_dialog(main, timeout: float):
    end = time.time() + timeout
    while True:
        dialogs = app_dialogs(main)
        if dialogs:
            return dialogs[0]
        if time.time() >= end:
            return None
        time.sleep(0.2)


def click_browse_and_set_file(main, param_label: str, file_path: str):
    """
    Click the '...' browse button next to a label and set a file path.

    Handles both native Windows (#32770) and Qt non-native file dialogs.
    Types the full absolute path into the filename edit — no folder navigation.
    """
    btn = None

    try:
        parent = _find_row_by_label(main, param_label)
        row_buttons = _visible_descendants(parent, "Button")
        for candidate in row_buttons:
            if candidate.window_text().strip() == "...":
                btn = candidate
                break
    except Exception:
        btn = None

    if btn is None:
        all_buttons = _visible_descendants(main, "Button")
        for candidate in all_buttons:
            if candidate.window_text().strip() == "...":
                btn = candidate
                break

    if btn is None:
        raise RuntimeError(f"Could not find browse button for label: {param_label}")

    btn.click_input()
    time.sleep(0.5)

    _handle_file_dialog(main, file_path)


def _handle_file_dialog(main, file_path: str, timeout: float = 15.0):
    """
    Type a full file path into the app's file dialog and confirm. Works for the native Windows
    dialog (#32770) and Qt's own. Fails, with the dialog closed, if the dialog doesn't open within
    timeout or is still open after confirming: either would otherwise block the app's window.
    """
    dlg = _wait_for_app_dialog(main, timeout)
    if dlg is None:
        raise AssertionError(f"No file dialog opened within {timeout:.0f} s")
    dlg.set_focus()

    # The file name box: auto_id 1148 in the native dialog, otherwise the dialog's last Edit
    edits = [e for e in dlg.descendants(control_type="Edit") if e.is_visible()]
    named = [e for e in edits if e.element_info.automation_id == "1148"]
    target = (named or edits[-1:] or [None])[0]
    if target is not None:
        target.set_edit_text(file_path)
    else:
        send_keys(file_path, with_spaces=True)
    time.sleep(0.3)

    # The native dialog has three buttons named Open: two drop-down arrows (automation id DropDown),
    # which open a menu, and the button itself, with the dialog's OK id, 1.
    buttons = dlg.descendants(control_type="Button")
    ok = [b for b in buttons if b.element_info.automation_id == "1"]
    ok = ok or [
        b
        for b in buttons
        if b.window_text() in ("Open", "Save") and b.element_info.automation_id != "DropDown"
    ]
    if ok:
        ok[0].click_input()
    else:
        send_keys("{ENTER}")

    end = time.time() + 10
    while time.time() < end:
        if not _is_open(main, dlg):
            return
        time.sleep(0.2)
    close_dialog(main, dlg)
    raise AssertionError("The file dialog was still open 10 s after confirming")


def _is_open(main, dlg):
    """
    Whether dlg is still one of the app's open dialogs. Not dlg.is_visible(): a wrapper kept from
    a dialog that has closed still says it is visible.
    """
    try:
        key = dlg.element_info.runtime_id
    except Exception:
        return False
    return any(d.element_info.runtime_id == key for d in app_dialogs(main))


def close_dialog(main, dlg):
    """
    Close a dialog the way a person would: Escape first, which also closes a menu left open in it,
    then its Cancel button (id 2 in a native dialog), then a close request.
    """
    for attempt in ("escape", "cancel", "close"):
        try:
            if not _is_open(main, dlg):
                return
            if attempt == "escape":
                dlg.set_focus()
                send_keys("{ESC}")
            elif attempt == "cancel":
                cancel = [
                    b
                    for b in dlg.descendants(control_type="Button")
                    if b.element_info.automation_id == "2" or b.window_text() == "Cancel"
                ]
                if not cancel:
                    continue
                cancel[0].click_input()
            else:
                dlg.close()
            time.sleep(0.5)
        except Exception:
            return  # the dialog is gone


def select_gpkg_layer(main, layer_name: str, combo_index: int = 1):
    """
    Select a layer from the gpkg layer combobox.

    The combo items are formatted as 'layer_name (geometry_type)'.
    Matches by layer_name substring.
    """
    visible_combos = _visible_descendants(main, "ComboBox")
    for combo in visible_combos:
        try:
            items = combo.texts()
            for item_text in items:
                if layer_name in item_text:
                    combo.select(item_text)
                    return
        except Exception:
            continue

    combo = main.child_window(control_type="ComboBox", found_index=combo_index)
    combo.wait("visible enabled", timeout=10)

    # Fallback: click and type
    combo.click_input()
    send_keys(layer_name, with_spaces=True)
    send_keys("{ENTER}")


def set_checkbox(main, name_substring: str, checked: bool):
    """Set a QCheckBox by matching part of its title text."""
    cb = None
    try:
        parent = _find_row_by_label(main, name_substring)
        cb = _first_visible_enabled(parent.descendants(control_type="CheckBox"))
    except Exception:
        cb = None

    if cb is None:
        cb = main.child_window(title_re=f".*{name_substring}.*", control_type="CheckBox")

    _wait_visible_enabled(cb, timeout=5)
    current = cb.get_toggle_state()  # 0=unchecked, 1=checked
    if (current == 1) != checked:
        cb.toggle()


def set_option_combo(main, option_text: str, combo_index: int = 0, param_label: str | None = None):
    """Select an item from a QComboBox dropdown."""
    combo = None

    if param_label:
        try:
            parent = _find_row_by_label(main, param_label)
            combo = _first_visible_enabled(parent.descendants(control_type="ComboBox"))
        except Exception:
            combo = None

    if combo is None:
        visible_combos = _visible_descendants(main, "ComboBox")
        if combo_index < len(visible_combos):
            combo = visible_combos[combo_index]
        else:
            combo = main.child_window(control_type="ComboBox", found_index=combo_index)

    _wait_visible_enabled(combo, timeout=5)
    try:
        combo.select(str(option_text))
    except Exception:
        combo.click_input()
        send_keys(str(option_text), with_spaces=True)
        send_keys("{ENTER}")


def set_numeric(main, value, spinner_index: int = 0, param_label: str | None = None):
    """Set a QSpinBox or QDoubleSpinBox value."""
    spinner = None
    edit = None

    if param_label:
        try:
            parent = _find_row_by_label(main, param_label)
            edit = _first_visible_enabled(parent.descendants(control_type="Edit"))
            spinner = _first_visible_enabled(parent.descendants(control_type="Spinner"))
        except Exception:
            edit = None
            spinner = None

    if edit is not None:
        edit.set_edit_text(str(value))
        send_keys("{ENTER}")
        return

    if spinner is None:
        visible_spinners = _visible_descendants(main, "Spinner")
        if spinner_index < len(visible_spinners):
            spinner = visible_spinners[spinner_index]
        else:
            raise AssertionError(f"Spinner index {spinner_index} not available among visible controls")

    _wait_visible_enabled(spinner, timeout=5)
    try:
        spinner.set_value(value)
    except Exception:
        spinner.click_input()
        send_keys("^a{BACKSPACE}" + str(value) + "{ENTER}", with_spaces=True)


def set_slider(main, value: int):
    """Set the CPU cores slider."""
    slider = main.child_window(control_type="Slider", found_index=0)
    slider.wait("visible enabled", timeout=5)
    try:
        slider.set_value(value)
    except Exception:
        slider.click_input()
        send_keys("{HOME}")
        for _ in range(value - 1):
            send_keys("{RIGHT}")


def click_button(main, title: str):
    """Click a button by its title text."""
    btn = main.child_window(title=title, control_type="Button")
    btn.wait("visible enabled", timeout=5)
    btn.click_input()


def fill_tool_form(main, tool_name: str, params: dict):
    """
    Generic form filler: select a tool and fill all its parameter widgets.

    Args:
        main: pywinauto main window wrapper.
        tool_name: Tool name as shown in the tree view.
        params: Dict of variable -> value. File params use
                {"path": "...", "layer": "..."} dicts.
    """
    select_tool(main, tool_name)
    _ensure_advanced_options_visible(main)

    spinner_idx = 0
    combo_idx = 0

    for variable, value in params.items():
        ptype_info = PARAM_TYPES.get(variable)
        if ptype_info is None:
            continue

        param_label = str(TOOL_PARAM_LABELS.get(tool_name, {}).get(variable, variable))

        ptype = ptype_info["type"]
        subtype = ptype_info.get("subtype", "")

        if ptype == "file":
            # value is {"path": "...", "layer": "..."} or {"path": "..."}
            if isinstance(value, dict):
                file_path = value["path"]
                layer = value.get("layer", "")
            else:
                file_path = str(value)
                layer = ""

            # Find label for this variable from the tools.json mapping
            # For now, use the browse button approach with known labels
            # This will be refined when objectNames are added
            _set_file_by_variable(main, variable, file_path, layer, param_label=param_label)

        elif ptype == "number":
            set_numeric(main, value, spinner_index=spinner_idx, param_label=param_label)
            spinner_idx += 1

        elif ptype == "list" and subtype == "bool":
            set_checkbox(main, param_label, bool(value))

        elif ptype == "list":
            set_option_combo(main, str(value), combo_index=combo_idx, param_label=param_label)
            combo_idx += 1


def _set_file_by_variable(
    main, variable: str, file_path: str, layer: str = "", param_label: str | None = None
):
    """
    Set a file path by finding the browse button for a given variable.

    Falls back to setting the QLineEdit text directly if the browse
    button approach fails.
    """
    # Prefer setting by UI label row to avoid index/order fragility.
    if param_label:
        try:
            parent = _find_row_by_label(main, param_label)
            edit = _first_visible_enabled(parent.descendants(control_type="Edit"))
            if edit is not None:
                edit.set_edit_text(file_path)
                if layer and file_path.lower().endswith(".gpkg"):
                    time.sleep(0.5)
                    select_gpkg_layer(main, layer)
                return
        except Exception:
            pass

    # Try setting the QLineEdit directly (faster, no dialog needed)
    try:
        edits = main.descendants(control_type="Edit")
        for edit in edits:
            try:
                name = edit.element_info.automation_id
                if variable in str(name):
                    edit.set_edit_text(file_path)
                    if layer and file_path.lower().endswith(".gpkg"):
                        time.sleep(0.5)
                        select_gpkg_layer(main, layer)
                    return
            except Exception:
                continue
    except Exception:
        pass

    # Fallback: try all Edit controls and match by position
    # This is a last resort — adding objectNames to widgets is strongly recommended
    edits = main.descendants(control_type="Edit")
    for edit in edits:
        try:
            current_text = edit.get_value()
            if current_text == "" or file_path in current_text:
                edit.set_edit_text(file_path)
                if layer and file_path.lower().endswith(".gpkg"):
                    time.sleep(0.5)
                    select_gpkg_layer(main, layer)
                return
        except Exception:
            continue
