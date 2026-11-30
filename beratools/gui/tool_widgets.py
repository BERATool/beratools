"""
Copyright (C) 2025 Applied Geospatial Research Group.

This script is licensed under the GNU General Public License v3.0.
See <https://gnu.org/licenses/gpl-3.0> for full license details.

Author: Richard Zeng

Description:
    This script is part of the BERA Tools.
    Webpage: https://github.com/BERATool/beratools

    The purpose of this script is to provide all kinds of widgets for tool parameters.
"""

import json
import sys
from collections import OrderedDict
from datetime import datetime
from pathlib import Path

import pyogrio
from numpy import ndarray
from PyQt5 import QtCore, QtWidgets

from beratools.gui.geometry_types import (
    format_expected_families,
    get_allowed_geometry_families,
    is_geometry_compatible,
    parse_subtype_tokens,
)

BT_LABEL_MIN_WIDTH = 130
BT_WIDGET_MIN_HEIGHT = 36
BT_NUMERIC_BOX_WIDTH = 160


class ToolWidgets(QtWidgets.QWidget):
    """ToolWidgets class for creating widgets for tool parameters."""

    signal_save_tool_params = QtCore.pyqtSignal(object)

    def __init__(self, tool_name, tool_args, show_advanced, bt_data_obj=None, parent=None):
        super(ToolWidgets, self).__init__(parent)

        self.tool_name = tool_name
        self.show_advanced = show_advanced
        self.current_tool_api = ""
        self.bt_data = bt_data_obj
        self.widget_list = []
        self.ui_widget_list = []
        self.widgets_by_variable = {}
        self.argument_errors = []
        self._depends_on_specs = {}
        self._inline_controllers = {}
        self.setWindowTitle("Tool widgets")

        self.create_widgets(tool_args)
        layout = QtWidgets.QVBoxLayout()
        layout.setAlignment(QtCore.Qt.AlignTop)
        layout.setSpacing(8)

        for item in self.ui_widget_list:
            item_layout = self._get_widget_layout(item)
            if item_layout is not None:
                m = item_layout.contentsMargins()
                item_layout.setContentsMargins(m.left(), 0, m.right(), 0)
            layout.addWidget(item)

        self.save_button = QtWidgets.QPushButton("Save Parameters")
        self.save_button.clicked.connect(self.save_tool_parameters)
        self.save_button.setFixedSize(200, 50)
        layout.addSpacing(20)
        self.setLayout(layout)

    def get_widgets_arguments(self):
        """
        Return the tool arguments, or None if any are missing.

        The reasons for a None result are left in ``self.argument_errors`` so that the main window
        can show them in its output panel.
        """
        args = {}
        self.argument_errors = []
        for widget in self.widget_list:
            if getattr(widget, "missing_input_error", ""):
                self.argument_errors.append(f"[Missing input]: {widget.name}: {widget.missing_input_error}")
                continue
            v = widget.get_value()
            # get_value() returns {variable: ""} for an empty field, which is truthy
            if v and (widget.optional or not self._is_empty_value(widget, v.get(widget.variable))):
                args.update(v)
            else:
                self.argument_errors.append(f"[Missing argument]: {widget.name} not specified.")

        if self.argument_errors:
            args = None

        return args

    def get_widgets_values(self):
        """Return the current values, including empty ones, without checking for missing arguments."""
        values = {}
        for widget in self.widget_list:
            value = widget.get_value() if widget else None
            if isinstance(value, dict):
                values.update(value)
        return values

    def connect_value_changed(self, callback):
        """Call callback whenever any parameter value changes."""
        for widget in self.widget_list:
            if isinstance(widget, BooleanInput):
                widget.checkbox.stateChanged.connect(callback)
            elif isinstance(widget, OptionsInput):
                widget.combobox.currentIndexChanged.connect(callback)
            elif isinstance(widget, NumericInput) and widget.data_input is not None:
                widget.data_input.valueChanged.connect(callback)
            elif isinstance(widget, TextInput):
                widget.line_edit.textChanged.connect(callback)
            elif isinstance(widget, FieldSelector):
                widget.combobox.currentTextChanged.connect(callback)
            elif isinstance(widget, FileSelector):
                widget.in_file.textChanged.connect(callback)
                widget.layer_combo.currentTextChanged.connect(callback)
            elif isinstance(widget, MultiFileSelector):
                widget.files_changed.connect(callback)

    def create_widgets(self, tool_args):
        valid_types = {"number", "file", "files", "list", "text", "directory"}
        for p in tool_args:
            # Validate parameter type is not a subtype value
            sub_type = p.get("type", None)
            if sub_type and sub_type not in valid_types:
                print(f"Invalid sub type '{sub_type}' for '{p.get('label', '')}'. ")
                continue

            json_str = json.dumps(p, sort_keys=True, indent=2, separators=(",", ": "))
            pt = p["parameter_type"]
            widget = None

            if pt == "Text":
                widget = FieldSelector(json_str) if p.get("field_of") else TextInput(json_str)
            elif "ExistingFile" in pt or "NewFile" in pt or "Directory" in pt:
                widget = FileSelector(json_str, None, bt_data_obj=self.bt_data)
            elif "FileList" in pt:
                widget = MultiFileSelector(json_str, None, bt_data_obj=self.bt_data)
            elif "Boolean" in pt:
                widget = BooleanInput(json_str)
            elif "OptionList" in pt:
                option_list = p["parameter_type"].get("OptionList", [])
                # Check if OptionList contains only boolean values (handle both string and bool types)
                is_bool_list = (
                    option_list == ["True", "False"]
                    or option_list == ["true", "false"]
                    or option_list == [True, False]
                    or option_list == [False, True]
                )
                if is_bool_list:
                    widget = BooleanInput(json_str)
                else:
                    widget = OptionsInput(json_str)
            elif "float" in pt or "int" in pt:
                widget = NumericInput(json_str)
            else:
                msg_box = QtWidgets.QMessageBox()
                msg_box.setIcon(QtWidgets.QMessageBox.Warning)
                msg_box.setText("Unsupported parameter type: {}.".format(pt))
                msg_box.exec()

            param_value = None
            if "saved_value" in p.keys():
                param_value = p["saved_value"]
            if param_value is None:
                param_value = p["default_value"]
            if param_value == "":
                param_value = p["default_value"]
            if param_value is not None:
                if type(widget) is OptionsInput:
                    widget.set_value(param_value)
                elif widget:
                    widget.set_value(param_value)
            else:
                print("No default value found: {}".format(p["name"]))

            # hide optional widgets
            if widget:
                # parent now so showing a dependent widget doesn't open it as its own window
                widget.setParent(self)
                widget.setMinimumHeight(BT_WIDGET_MIN_HEIGHT)
                self._set_widget_tooltip(widget)
                widget.depends_on = p.get("depends_on")
                widget.unit = p.get("unit", "")
                self.widgets_by_variable[widget.variable] = widget

                if widget.optional and widget.label:
                    widget.label.setStyleSheet(
                        "QtWidgets.QLabel { background-color : transparent; color : blue; }"
                    )

                if not self.show_advanced and widget.optional:
                    widget.hide()

            self.widget_list.append(widget)

        self._bind_field_selectors()
        self._configure_widget_dependencies()

    def _bind_field_selectors(self):
        for widget in self.widget_list:
            if not isinstance(widget, FieldSelector):
                continue
            source = self.widgets_by_variable.get(widget.field_of)
            if isinstance(source, FileSelector):
                widget.bind_source(source)
            else:
                print(f"[Warning] Field list for '{widget.variable}' needs file input '{widget.field_of}'.")

    @classmethod
    def _is_empty_value(cls, widget, value):
        # an output with a layer but no path encodes as "|layer", so check the path itself
        if isinstance(widget, FileSelector):
            return not cls._extract_file_selector_path(value)
        return value is None or value == "" or value == []

    @staticmethod
    def _extract_file_selector_path(value):
        if isinstance(value, dict):
            return value.get("path", "")
        if isinstance(value, str) and "|" in value:
            return value.rsplit("|", 1)[0]
        if isinstance(value, str):
            return value
        return ""

    def update_widgets(self, values_dict):
        for key, value in values_dict.items():
            for item in self.widget_list:
                if key == item.variable:
                    item.set_value(value)

    def save_tool_parameters(self):
        params = {}
        for item in self.widget_list:
            if item.variable:
                params[item.variable] = item.get_value()

        self.signal_save_tool_params.emit(params)

    def load_default_args(self):
        for item in self.widget_list:
            item.set_default_value()

    def _set_widget_tooltip(self, widget):
        description = getattr(widget, "description", "")
        if description:
            widget.setToolTip(description)

    def _configure_widget_dependencies(self):
        self.ui_widget_list = [widget for widget in self.widget_list if widget]
        self._depends_on_specs = {}
        self._inline_controllers = {}

        for widget in self.widget_list:
            if not widget:
                continue

            depends_on = getattr(widget, "depends_on", None)
            if not isinstance(depends_on, dict):
                continue

            mode = depends_on.get("mode", "hide")
            controller_vars = []
            if "conditions" in depends_on:
                for condition in depends_on.get("conditions", []):
                    variable = condition.get("variable")
                    if variable:
                        controller_vars.append(variable)
            else:
                controller_var = depends_on.get("variable")
                if controller_var:
                    controller_vars.append(controller_var)

            if not controller_vars or widget.variable in controller_vars:
                print(f"[Warning] Invalid depends_on for '{widget.variable}'. Widget will remain visible.")
                continue

            controller_widgets = []
            missing_vars = []
            for controller_var in controller_vars:
                controller_widget = self.widgets_by_variable.get(controller_var)
                if controller_widget is None:
                    missing_vars.append(controller_var)
                else:
                    controller_widgets.append(controller_widget)

            if missing_vars:
                print(
                    f"[Warning] Missing depends_on controller(s) {missing_vars} for '{widget.variable}'. "
                    "Widget will remain visible."
                )
                continue

            if mode == "inline":
                if "conditions" in depends_on or len(controller_vars) != 1:
                    print(
                        f"[Warning] Inline depends_on for '{widget.variable}' requires exactly one "
                        "controller variable. Widget remains separate."
                    )
                elif controller_vars[0] in self._inline_controllers:
                    print(
                        f"[Warning] Multiple inline dependents for '{controller_vars[0]}' are not supported. "
                        f"'{widget.variable}' remains separate."
                    )
                elif self._attach_inline_widget(controller_widgets[0], widget):
                    self._inline_controllers[controller_vars[0]] = widget.variable
                    if widget in self.ui_widget_list:
                        self.ui_widget_list.remove(widget)
            self._depends_on_specs[widget.variable] = depends_on
            for controller_widget in controller_widgets:
                self._connect_widget_change_signal(controller_widget, self._update_dependency_states)

        self._align_all_labels()
        self._update_dependency_states()

    def _align_all_labels(self):
        """
        Set every widget's label (QLabel or QCheckBox) to the same fixed width
        so that all input controls start at the same horizontal position.
        Inline widgets are skipped — their label is hidden and alignment is
        governed by the controller checkbox they are embedded in.
        """
        inlined_vars = set(self._inline_controllers.values())
        anchor_width = BT_LABEL_MIN_WIDTH
        checkbox_indicator_overhead = 0

        # First pass: measure natural widths of all labels (skip inlined widgets)
        for widget in self.widget_list:
            if not widget or widget.variable in inlined_vars:
                continue
            label = getattr(widget, "label", None)
            if label is None:
                continue

            if isinstance(widget, BooleanInput):
                text_width = widget.checkbox.fontMetrics().horizontalAdvance(widget.checkbox.text())
                if not checkbox_indicator_overhead:
                    style = widget.checkbox.style()
                    opt = QtWidgets.QStyleOptionButton()
                    opt.initFrom(widget.checkbox)
                    checkbox_indicator_overhead = style.pixelMetric(
                        QtWidgets.QStyle.PM_IndicatorWidth, opt, widget.checkbox
                    ) + style.pixelMetric(QtWidgets.QStyle.PM_CheckBoxLabelSpacing, opt, widget.checkbox)
                anchor_width = max(anchor_width, text_width + checkbox_indicator_overhead + 8)
            elif isinstance(label, QtWidgets.QLabel):
                anchor_width = max(anchor_width, label.sizeHint().width())

        # Second pass: apply the uniform width (skip inlined widgets)
        for widget in self.widget_list:
            if not widget or widget.variable in inlined_vars:
                continue
            label = getattr(widget, "label", None)
            if label is None:
                continue
            label.setMinimumWidth(anchor_width)
            label.setMaximumWidth(anchor_width)

    def _attach_inline_widget(self, controller_widget, dependent_widget):
        controller_layout = self._get_widget_layout(controller_widget)
        if controller_layout is None:
            return False

        dependent_widget.set_inline_mode(getattr(dependent_widget, "unit", ""))
        controller_layout.setAlignment(QtCore.Qt.AlignVCenter)
        # Remove trailing stretch so the inline widget can expand to fill available space
        insert_index = controller_layout.count()
        if insert_index > 0:
            last_item = controller_layout.itemAt(insert_index - 1)
            if last_item and last_item.spacerItem() is not None:
                controller_layout.removeItem(last_item)
                insert_index -= 1
        controller_layout.insertWidget(insert_index, dependent_widget, 1)
        return True

    @staticmethod
    def _get_widget_layout(widget):
        layout_obj = getattr(widget, "layout", None)
        if isinstance(layout_obj, QtWidgets.QLayout):
            return layout_obj
        if callable(layout_obj):
            return layout_obj()
        return None

    @staticmethod
    def _connect_widget_change_signal(widget, callback):
        if getattr(widget, "_depends_on_signal_connected", False):
            return

        if isinstance(widget, BooleanInput):
            widget.checkbox.stateChanged.connect(callback)
            widget._depends_on_signal_connected = True
            return

        if isinstance(widget, OptionsInput):
            widget.combobox.currentIndexChanged.connect(callback)
            widget._depends_on_signal_connected = True
            return

        if isinstance(widget, NumericInput):
            if widget.data_input is not None:
                widget.data_input.valueChanged.connect(callback)
                widget._depends_on_signal_connected = True
                return

        if isinstance(widget, TextInput):
            widget.line_edit.textChanged.connect(callback)
            widget._depends_on_signal_connected = True
            return

        if isinstance(widget, FieldSelector):
            widget.combobox.currentTextChanged.connect(callback)
            widget._depends_on_signal_connected = True
            return

        if isinstance(widget, FileSelector):
            widget.in_file.textChanged.connect(callback)
            widget._depends_on_signal_connected = True
            return

        if isinstance(widget, MultiFileSelector):
            widget.files_changed.connect(callback)
            widget._depends_on_signal_connected = True

    def _get_widget_value(self, variable):
        widget = self.widgets_by_variable.get(variable)
        if widget is None:
            return None
        value_dict = widget.get_value()
        if isinstance(value_dict, dict):
            return value_dict.get(variable)
        return value_dict

    @staticmethod
    def _value_matches_condition(current_value, expected_value):
        if isinstance(expected_value, bool) and isinstance(current_value, str):
            return (current_value.lower() in ("true", "1", "yes", "on")) == expected_value
        return current_value == expected_value

    def _resolve_depends_on(self, widget, depends_on):
        if "conditions" in depends_on:
            logic = depends_on.get("logic", "or").lower()
            conditions = depends_on.get("conditions", [])
            results = []
            for condition in conditions:
                variable = condition.get("variable")
                expected = condition.get("condition")
                current = self._get_widget_value(variable)
                results.append(self._value_matches_condition(current, expected))
            if logic == "and":
                return all(results)
            return any(results)

        variable = depends_on.get("variable")
        expected = depends_on.get("condition")
        current = self._get_widget_value(variable)
        return self._value_matches_condition(current, expected)

    def _update_dependency_states(self, *_):
        visibility_changed = False
        for variable, depends_on in self._depends_on_specs.items():
            widget = self.widgets_by_variable.get(variable)
            if widget is None:
                continue

            is_active = self._resolve_depends_on(widget, depends_on)
            mode = depends_on.get("mode", "hide")
            if mode == "inline":
                widget.setEnabled(is_active)
            else:
                was_visible = widget.isVisible()
                if not self.show_advanced and widget.optional:
                    widget.setVisible(False)
                else:
                    widget.setVisible(is_active)
                if was_visible != widget.isVisible():
                    visibility_changed = True

        if visibility_changed:
            current_layout = self.layout()
            if current_layout is not None:
                current_layout.invalidate()
                current_layout.activate()
            self.updateGeometry()
            self.update()


def get_layers(gpkg_file):
    # a form reads the same GeoPackage several times while loading; reuse it until the file changes
    try:
        stat = Path(gpkg_file).stat()
        stamp = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        stamp = None
    cached = _layers_cache.get(str(gpkg_file))
    if stamp is not None and cached is not None and cached[0] == stamp:
        return OrderedDict(cached[1])

    layers = _read_layers(gpkg_file)
    if stamp is not None:
        _layers_cache[str(gpkg_file)] = (stamp, OrderedDict(layers))
    return layers


_layers_cache = {}


def file_type_filter(file_type):
    """Return the file dialog name filter for a parameter subtype such as "raster" or "lidar"."""
    if file_type == "raster":
        return """Tiff raster files (*.tif *.tiff);;
                                Other raster files (*.dep *.bil *.flt *.sdat *.asc *grd *.img *.vrt *.adf)"""
    if file_type == "lidar":
        return "LiDAR files (*.las *.zlidar *.laz *.zip)"
    if file_type == "vector":
        return """GeoPackage (*.gpkg);;
                                     Shapefiles (*.shp)"""
    if file_type == "text":
        return "Text files (*.txt);; all files (*.*)"
    if file_type == "csv":
        return "CSV files (*.csv);; all files (*.*)"
    if file_type == "dat":
        return "Binary data files (*.dat);; all files (*.*)"
    if file_type == "html":
        return "HTML files (*.html)"
    if file_type == "json":
        return "JSON files (*.json)"
    return "All files (*.*)"


def _read_layers(gpkg_file):
    try:
        # Get the list of layers and their geometry types from the GeoPackage file
        layers_info = pyogrio.list_layers(gpkg_file)

        # Check if layers_info is in the expected format
        if isinstance(layers_info, ndarray) and all(
            isinstance(layer, ndarray) and len(layer) >= 2 for layer in layers_info
        ):
            # Create a dictionary where the key is the layer name
            # and the value is the geometry type
            layers_dict = OrderedDict((layer[0], layer[1]) for layer in layers_info)
            return layers_dict
        else:
            # If the format is not correct, raise an exception with a detailed message
            raise ValueError("Expected a list of lists or tuples with layer name and geometry type.")

    except Exception as e:
        print(f"Error retrieving layers from GeoPackage '{gpkg_file}': {e}")
        raise


class FileSelector(QtWidgets.QWidget):
    """FileSelector class for creating file selection widgets."""

    VECTOR_FORMATS = {"gpkg": ["vector"], "shp": ["vector"]}
    NO_COMPATIBLE_LAYER_TEXT = "(No compatible layers)"

    @staticmethod
    def has_vector_subtype(param_type):
        if isinstance(param_type, dict):
            for v in param_type.values():
                tokens = parse_subtype_tokens(v)
                if "vector" in tokens:
                    return True
        return False

    def __init__(self, json_str, parent=None, bt_data_obj=None):
        super(FileSelector, self).__init__(parent)
        self.bt_data = bt_data_obj
        self.selected_layer = ""
        # values set in code (building the form, loading history) don't pop up tooltips
        self._loading = True
        self.parse_params(json_str)
        self.initialize_values()
        self.setup_ui()
        self._loading = False

    def parse_params(self, json_str):
        params = json.loads(json_str)
        self.name = params["name"]
        self.description = params["description"]
        self.variable = params["variable"]
        self.gpkg_layers = None
        self.output = params["output"]
        self.parameter_type = params["parameter_type"]

        self.is_directory = False
        if isinstance(self.parameter_type, dict):
            self.is_directory = "Directory" in self.parameter_type
        # an input file parameter that also takes a folder (of such files)
        self.allow_directory = (
            bool(params.get("allow_directory")) and not self.is_directory and not self.output
        )

        self.file_type = ""
        if "ExistingFile" in self.parameter_type:
            self.file_type = params["parameter_type"]["ExistingFile"]
        elif "NewFile" in self.parameter_type:
            self.file_type = params["parameter_type"]["NewFile"]

        if isinstance(self.file_type, str):
            self.file_type = [self.file_type]
        elif not isinstance(self.file_type, list):
            self.file_type = list(self.file_type)
        self.file_type = parse_subtype_tokens(self.file_type)
        self.allowed_geometry_families = get_allowed_geometry_families(self.file_type)

        self.optional = params["optional"]
        self.default_value = params["default_value"]
        self.saved_value = params.get("saved_value", None)
        self.is_vector = self.has_vector_subtype(self.parameter_type)
        self.input_geometry_error = ""
        self.missing_input_error = ""
        self.filtered_gpkg_layers = OrderedDict()

    def initialize_values(self):
        # Use dict for vector values
        if self.is_vector:
            val = self.saved_value if self.saved_value is not None else self.default_value
            # Handle case where saved_value is already a dict (from previous saves)
            if isinstance(val, dict):
                self.value = val
            elif val and isinstance(val, str) and "|" in val:
                path, layer = val.rsplit("|", 1)
                self.value = {"path": path, "layer": layer}
            else:
                self.value = {"path": val if val else "", "layer": ""}
        else:
            self.value = self.saved_value if self.saved_value is not None else self.default_value

    def setup_ui(self):
        self.layout = QtWidgets.QHBoxLayout()
        self.label = QtWidgets.QLabel(self.name)
        self.label.setMinimumWidth(200)
        if self.is_vector:
            self.in_file = QtWidgets.QLineEdit(self.value["path"])
        else:
            self.in_file = QtWidgets.QLineEdit(self.value)
        self.btn_select = QtWidgets.QPushButton("...")
        self.btn_select.clicked.connect(self.select_file)
        self.btn_select_folder = None
        if self.allow_directory:
            self.btn_select_folder = QtWidgets.QPushButton("Folder...")
            self.btn_select_folder.setToolTip("Select a folder instead of a file")
            self.btn_select_folder.clicked.connect(self.select_input_folder)
        self.layer_combo = QtWidgets.QComboBox()
        self.layer_combo.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToContents)
        self.layer_combo.setSizePolicy(QtWidgets.QSizePolicy.Maximum, QtWidgets.QSizePolicy.Fixed)
        self.layer_combo.setVisible(False)
        self.layer_combo.currentTextChanged.connect(self.set_layer)
        self.label.setToolTip(self.description)
        self.in_file.setToolTip(self.description)
        self.btn_select.setToolTip(self.description)
        self.layer_combo.setToolTip(self.description)
        self.layout.addWidget(self.label)
        self.layout.addWidget(self.in_file, 1)
        self.layout.addWidget(self.layer_combo, 0)
        self.layout.addWidget(self.btn_select)
        if self.btn_select_folder is not None:
            self.layout.addWidget(self.btn_select_folder)
        self.setLayout(self.layout)
        # Populate combo box if vector and file exists
        if self.is_vector and self.value["path"] and Path(self.value["path"]).exists():
            try:
                requested_layer = self.value.get("layer", "")
                layers_dict = get_layers(self.value["path"])
                self.layer_combo.blockSignals(True)
                self.layer_combo.clear()
                for layer_name, geometry_type in layers_dict.items():
                    self.layer_combo.addItem(f"{layer_name} ({geometry_type})")
                self.layer_combo.setVisible(True)
                index = self._find_layer_index_by_name(requested_layer)
                if index >= 0:
                    self.layer_combo.setCurrentIndex(index)
                self.layer_combo.blockSignals(False)
                # a saved layer that's gone is kept, not swapped for the first one
                if index >= 0 or not requested_layer:
                    self.set_layer(self.layer_combo.currentText())
            except Exception:
                self.layer_combo.blockSignals(False)
                self.layer_combo.clear()
                self.layer_combo.setVisible(False)
        self.in_file.textChanged.connect(self.file_name_edited)
        self.update_combo_visibility()

    def set_inline_mode(self, unit=""):
        self.label.setVisible(False)
        self.layout.setContentsMargins(0, 0, 0, 0)

    def _reset_layer_state(self, clear_cache=False, visible=False, editable=False):
        self.layer_combo.clear()
        self.layer_combo.setEditable(editable)
        self.layer_combo.setVisible(visible)
        self.layer_combo.setStyleSheet("")
        self.layer_combo.setToolTip("Select layer")
        self.layer_combo.setMinimumWidth(0)
        self.layer_combo.setMaximumWidth(16777215)
        self.layer_combo.view().setMinimumWidth(0)
        if not self._loading:
            QtWidgets.QToolTip.hideText()
        if clear_cache:
            self.gpkg_layers = None
            self.filtered_gpkg_layers = OrderedDict()

    def _refresh_layer_combo_popup_width(self):
        max_text_width = 0
        metrics = self.layer_combo.fontMetrics()
        for index in range(self.layer_combo.count()):
            item_text = self.layer_combo.itemText(index)
            max_text_width = max(max_text_width, metrics.horizontalAdvance(item_text))
        if self.layer_combo.isEditable():
            max_text_width = max(max_text_width, metrics.horizontalAdvance(self.layer_combo.currentText()))
        widget_padding = 36
        frame_and_scroll_padding = 48
        combo_width = max(90, max_text_width + widget_padding)
        popup_width = max(0, max_text_width + frame_and_scroll_padding)
        self.layer_combo.setFixedWidth(combo_width)
        self.layer_combo.view().setMinimumWidth(popup_width)

    def _set_input_geometry_warning(self, message):
        self.input_geometry_error = message
        self.in_file.setStyleSheet("QLineEdit { background-color: #f8d7da; }")
        self.in_file.setToolTip(message)

    def _clear_input_geometry_warning(self):
        self.input_geometry_error = ""
        self.in_file.setStyleSheet("")
        self.in_file.setToolTip(self.description)

    @staticmethod
    def _missing_gpkg_layer(path, layer):
        try:
            return layer not in {str(k) for k in get_layers(path).keys()}
        except Exception:
            return True

    def _update_missing_input_warning(self):
        """Flag an input path or layer that doesn't exist, keeping it so it can be seen and fixed."""
        path = self.value.get("path", "") if self.is_vector else self.value
        layer = self.value.get("layer", "") if self.is_vector else ""
        was_missing = bool(self.missing_input_error)
        if path and isinstance(path, str) and not self.output:
            if not Path(path).exists():
                kind = "Folder" if self.is_directory else "File"
                self.missing_input_error = f"{kind} not found: {path}"
            elif layer and path.lower().endswith(".gpkg") and self._missing_gpkg_layer(path, layer):
                self.missing_input_error = f"Layer '{layer}' not found in: {path}"
                self.layer_combo.setStyleSheet("QComboBox { background-color: #f8d7da; }")
                self.layer_combo.setToolTip(self.missing_input_error)
            else:
                self.missing_input_error = ""
            if self.missing_input_error:
                self.in_file.setStyleSheet("QLineEdit { background-color: #f8d7da; }")
                self.in_file.setToolTip(self.missing_input_error)
                return

        self.missing_input_error = ""
        if was_missing:
            if not self.output:
                self.layer_combo.setStyleSheet("")
                self.layer_combo.setToolTip("Select layer")
            if self.input_geometry_error:
                self.in_file.setToolTip(self.input_geometry_error)
            else:
                self.in_file.setStyleSheet("")
                self.in_file.setToolTip(path or self.description)

    def _set_no_compatible_layer_placeholder(self):
        self.layer_combo.clear()
        self.layer_combo.setEditable(False)
        self.layer_combo.setVisible(True)
        self.layer_combo.addItem(self.NO_COMPATIBLE_LAYER_TEXT)
        self._refresh_layer_combo_popup_width()
        model_item = self.layer_combo.model().item(0)
        if model_item is not None:
            model_item.setEnabled(False)

    def _validate_shp_input_geometry(self, path):
        if self.output or not self.allowed_geometry_families:
            self._clear_input_geometry_warning()
            return

        file_path = Path(path)
        if not file_path.exists():
            self._clear_input_geometry_warning()
            return

        try:
            info = pyogrio.read_info(str(file_path))
            geometry_type = info.get("geometry_type")
        except Exception as exc:
            self._set_input_geometry_warning(f"Could not read shapefile geometry type: {exc}")
            return

        if is_geometry_compatible(geometry_type, self.allowed_geometry_families):
            self._clear_input_geometry_warning()
            return

        expected = format_expected_families(self.allowed_geometry_families)
        detected = geometry_type if geometry_type else "Unknown"
        self._set_input_geometry_warning(f"Geometry mismatch: expected {expected}, found {detected}")

    def _set_default_output_layer(self):
        default_name = self._unique_layer_name("Result_layer")
        self.layer_combo.addItem(default_name)

    @staticmethod
    def _layer_name_from_combo_text(combo_text):
        if not combo_text or combo_text == FileSelector.NO_COMPATIBLE_LAYER_TEXT:
            return ""
        if " (" in combo_text:
            return combo_text.split(" (", 1)[0]
        return combo_text

    def _find_layer_index_by_name(self, layer_name):
        target = (layer_name or "").strip()
        if not target:
            return -1

        for index in range(self.layer_combo.count()):
            if self._layer_name_from_combo_text(self.layer_combo.itemText(index)) == target:
                return index

        return -1

    def _on_vector_path_changed(self, path, is_output, selected_layer=""):
        is_gpkg = bool(path) and path.lower().endswith(".gpkg")
        if not is_gpkg:
            self._reset_layer_state(clear_cache=True, visible=False, editable=False)
            is_shp = bool(path) and path.lower().endswith(".shp")
            if self.is_vector and not is_output and is_shp:
                self._validate_shp_input_geometry(path)
            else:
                self._clear_input_geometry_warning()
            return

        if Path(path).exists():
            self.load_gpkg_layers(path, add_default=is_output and not selected_layer)
            if selected_layer:
                if is_output and self.layer_combo.isEditable():
                    self.layer_combo.setCurrentText(selected_layer)
                else:
                    index = self._find_layer_index_by_name(selected_layer)
                    if index < 0 and not is_output and self._loading:
                        # keep a saved layer that's gone so it is flagged instead of silently replaced
                        if self.layer_combo.itemText(0) == self.NO_COMPATIBLE_LAYER_TEXT:
                            self.layer_combo.clear()
                        self.layer_combo.insertItem(0, selected_layer)
                        index = 0
                    self.layer_combo.setCurrentIndex(index)
            self.layer_combo.adjustSize()
            self._update_layer_overwrite_warning()
            if self.is_vector and not is_output:
                if self.layer_combo.currentText() == self.NO_COMPATIBLE_LAYER_TEXT:
                    expected = format_expected_families(self.allowed_geometry_families)
                    self._set_input_geometry_warning(
                        f"No compatible layers found in GeoPackage (expected {expected})"
                    )
                else:
                    self._clear_input_geometry_warning()
            return

        self._reset_layer_state(clear_cache=True, visible=bool(is_output), editable=bool(is_output))
        if is_output:
            self._set_default_output_layer()
            if selected_layer:
                self.layer_combo.setCurrentText(selected_layer)
            self.layer_combo.adjustSize()
            self._update_layer_overwrite_warning()
        else:
            self._clear_input_geometry_warning()

    def update_gpkg_combo(self, path, is_output, selected_layer):
        """Handle combo population and layer selection for vector paths."""
        self._on_vector_path_changed(path, is_output, selected_layer)

    def update_combo_visibility(self):
        # Support both string and dict for self.value
        if self.is_vector:
            path = self.value.get("path", "")
            layer = self.value.get("layer", "")
            self._on_vector_path_changed(path, self.output, layer)
        else:
            if isinstance(self.value, str) and self.value.lower().endswith(".gpkg"):
                selected_layer = getattr(self, "selected_layer", "")
                self._on_vector_path_changed(self.value, self.output, selected_layer)
            else:
                self._reset_layer_state(clear_cache=True, visible=False, editable=False)
        self._update_missing_input_warning()
        self.adjustSize()
        if self.parentWidget():
            if self.parentWidget().layout() is not None:
                self.parentWidget().layout().invalidate()
            self.parentWidget().adjustSize()
            self.parentWidget().update()

    def get_file_filters(self):
        """Return file type filter string based on self.file_type and current value."""

        def get_first_type(type_val):
            if isinstance(type_val, list):
                return type_val[0]
            return type_val

        file_types = file_type_filter(get_first_type(self.file_type))

        # Check for GeoPackage/Shapefile first in filter order by current value
        if isinstance(self.value, str) and self.value.lower().endswith(".gpkg"):
            file_types = """GeoPackage (*.gpkg);;
                               Shapefiles (*.shp);;
                               All files (*.*)"""
        elif isinstance(self.value, str) and self.value.lower().endswith(".shp"):
            file_types = """Shapefiles (*.shp);;
                               GeoPackage (*.gpkg);;
                               All files (*.*)"""
        return file_types

    def setup_file_dialog(self, file_types):
        """Initialize and configure QFileDialog."""
        dialog = QtWidgets.QFileDialog(self)
        dialog.setViewMode(QtWidgets.QFileDialog.Detail)
        # Handle both string and dict values (for vector files)
        path_value = self.value.get("path", "") if isinstance(self.value, dict) else self.value
        start_dir, start_dir_source = self._resolve_dialog_start_directory(path_value)
        if start_dir:
            dialog.setDirectory(str(start_dir))
        if path_value and start_dir_source == "path_value":
            dialog.selectFile(Path(path_value).name)
        dialog.setNameFilter(file_types)
        if "ExistingFile" in self.parameter_type:
            dialog.setFileMode(QtWidgets.QFileDialog.ExistingFiles)
        else:
            dialog.setFileMode(QtWidgets.QFileDialog.AnyFile)
        return dialog

    def _resolve_dialog_start_directory(self, path_value):
        if self.bt_data:
            last_browse_dir = self.bt_data.get_last_browse_dir()
            if last_browse_dir:
                browse_dir = Path(last_browse_dir).expanduser()
                if browse_dir.exists() and browse_dir.is_dir():
                    return browse_dir, "last_browse"

        if path_value:
            current_path = Path(path_value).expanduser()
            if current_path.exists():
                if current_path.is_dir():
                    return current_path, "path_value"
                return current_path.parent, "path_value"

            parent_dir = current_path.parent
            if parent_dir.exists() and parent_dir.is_dir():
                return parent_dir, "path_value"

        return Path.home(), "home"

    def _save_last_browse_dir(self, selected_path):
        if not self.bt_data:
            return

        selected = Path(selected_path).expanduser()
        browse_dir = selected if selected.is_dir() else selected.parent
        if browse_dir.exists() and browse_dir.is_dir():
            self.bt_data.set_last_browse_dir(str(browse_dir))

    def process_selected_file(self, result, dialog):
        """Handle file name modification, extension adding, and GeoPackage logic."""
        base_name = str(Path(result).with_suffix(""))
        selected_ext = Path(result).suffix
        selected_filter = dialog.selectedNameFilter()
        if selected_filter:
            filter_parts = selected_filter.split("(*")
            if len(filter_parts) > 1:
                extensions_str = filter_parts[1].replace(")", "")
                extensions = extensions_str.split(" ")
                if extensions:
                    preferred_ext = extensions[0].strip()
                    if not preferred_ext.startswith("."):
                        preferred_ext = "." + preferred_ext
                    if not selected_ext:
                        result = f"{base_name}{preferred_ext}"
        elif not selected_ext:
            result = f"{base_name}.txt"
        self.set_value(result)
        return result

    def handle_gpkg_selection(self, result):
        """GeoPackage-specific logic after file selection."""
        selected_layer = (
            self.value.get("layer", "") if self.is_vector else getattr(self, "selected_layer", "")
        )
        self._on_vector_path_changed(result, self.output, selected_layer)
        self.update_combo_visibility()

    def select_file(self):
        def get_first_type(type_val):
            if isinstance(type_val, list):
                return type_val[0]
            return type_val

        try:
            if self.is_directory:
                start_dir, _ = self._resolve_dialog_start_directory(self.in_file.text())
                folder = QtWidgets.QFileDialog.getExistingDirectory(
                    self,
                    "Select Folder",
                    str(start_dir)
                )
                if folder:
                    self.set_value(folder)
                    self._save_last_browse_dir(folder)
                return
            file_types = self.get_file_filters()
            dialog = self.setup_file_dialog(file_types)
            file_names = None
            if dialog.exec_():
                file_names = dialog.selectedFiles()
            if not file_names:
                return
            result = file_names[0]
            result = self.process_selected_file(result, dialog)
            self._save_last_browse_dir(result)
            self.handle_gpkg_selection(result)
        except Exception as e:
            print(e)
            print("[Error] Could not find the selected file.")
    def select_input_folder(self):
        """Pick a folder for a file parameter that also takes one (allow_directory)."""
        start_dir, _ = self._resolve_dialog_start_directory(self.in_file.text())
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, "Select Folder", str(start_dir))
        if folder:
            self.set_value(folder)
            self._save_last_browse_dir(folder)

    def select_directory(self):
        if self.is_directory:
            start_dir, _ = self._resolve_dialog_start_directory(self.in_file.text())
            folder = QtWidgets.QFileDialog.getExistingDirectory(
                self,
                "Select Folder",
                str(start_dir)
            )
            if folder:
                self.set_value(folder)
                self._save_last_browse_dir(folder)
            return

    def _unique_layer_name(self, base_name):
        """Return a layer name that does not conflict with existing layers in self.gpkg_layers."""
        if not self.gpkg_layers:
            return base_name
        existing = {str(k) for k in self.gpkg_layers.keys()}
        if base_name not in existing:
            return base_name
        counter = 1
        while f"{base_name}_{counter}" in existing:
            counter += 1
        return f"{base_name}_{counter}"

    def _update_layer_overwrite_warning(self):
        """Update combo style based on whether the current layer exists (A: visual warning)."""
        if not self.output or not self.gpkg_layers:
            self.layer_combo.setStyleSheet("")
            self.layer_combo.setToolTip("Select layer")
            return
        current = self.layer_combo.currentText()
        if "(" in current:
            current = current.split(" (")[0]
        existing = {str(k) for k in self.gpkg_layers.keys()}
        if current in existing:
            warning = f"Warning: layer '{current}' already exists and will be overwritten"
            self.layer_combo.setStyleSheet("QComboBox { background-color: #fff3cd; min-height: 1.4em; }")
            self.layer_combo.setToolTip(warning)
            if not self._loading:
                pos = self.layer_combo.mapToGlobal(self.layer_combo.rect().bottomLeft())
                QtWidgets.QToolTip.showText(pos, warning, self.layer_combo, self.layer_combo.rect(), 5000)
        else:
            self.layer_combo.setStyleSheet("")
            self.layer_combo.setToolTip("New layer will be created")
            if not self._loading:
                QtWidgets.QToolTip.hideText()

    def load_gpkg_layers(self, gpkg_file, add_default=True):
        """Load layers from a GeoPackage and populate the combo box using get_layers."""
        try:
            self.gpkg_layers = get_layers(gpkg_file)
            if not self.gpkg_layers:
                raise ValueError("No layers found in the GeoPackage.")

            self.layer_combo.clear()

            # Output: add unique default layer name to avoid overwriting existing layers
            if self.output:
                if add_default:
                    default_name = self._unique_layer_name("Result_layer")
                    self.layer_combo.addItem(default_name)
                self.layer_combo.setEditable(True)

            layers_for_combo = self.gpkg_layers
            if not self.output and self.allowed_geometry_families:
                self.filtered_gpkg_layers = OrderedDict(
                    (layer_name, geometry_type)
                    for layer_name, geometry_type in self.gpkg_layers.items()
                    if is_geometry_compatible(geometry_type, self.allowed_geometry_families)
                )
                layers_for_combo = self.filtered_gpkg_layers
            else:
                self.filtered_gpkg_layers = self.gpkg_layers

            if not self.output and not layers_for_combo and self.allowed_geometry_families:
                self._set_no_compatible_layer_placeholder()
            else:
                for layer_name, geometry_type in layers_for_combo.items():
                    self.layer_combo.addItem(f"{layer_name} ({geometry_type})")
                self._refresh_layer_combo_popup_width()

            if self.selected_layer:
                index = self.layer_combo.findText(self.selected_layer)
                if index >= 0:
                    self.layer_combo.setCurrentIndex(index)

            self.layer_combo.setToolTip("Select layer")
            self.layer_combo.setVisible(True)
            self._update_layer_overwrite_warning()

        except Exception as e:
            self.gpkg_layers = None
            print(f"[Error] Could not load layers from GeoPackage: {gpkg_file}\nDetails: {e}")

    def file_name_edited(self):
        new_value = self.in_file.text()
        if self.is_vector:
            self.value["path"] = new_value
        else:
            self.value = new_value
        # Step 2: Check if the new value ends with a supported vector extension
        ext = Path(new_value).suffix.lower().replace(".", "")
        if self.is_vector and ext in self.VECTOR_FORMATS:
            selected_layer = self.value.get("layer", "")
            self._on_vector_path_changed(new_value, self.output, selected_layer)
        else:
            self._reset_layer_state(clear_cache=True, visible=False, editable=False)
        self.update_combo_visibility()

    def set_value(self, value):
        loading, self._loading = self._loading, True
        try:
            self._set_value(value)
        finally:
            self._loading = loading

    def _set_value(self, value):
        if self.is_directory or (self.allow_directory and isinstance(value, str) and value
                                 and Path(value).is_dir()):
            self.value = value
            self.in_file.setText(value)
            self.in_file.setToolTip(value)
            self._update_missing_input_warning()
            return
        # Accept both string and dict for compatibility
        if self.is_vector:
            if isinstance(value, dict):
                self.value = value
            elif isinstance(value, str):
                if "|" in value:
                    path, layer = value.rsplit("|", 1)
                    self.value = {"path": path, "layer": layer}
                else:
                    self.value = {"path": value, "layer": ""}
            # Output: clear if parent folder does not exist (a missing input is kept and flagged)
            if self.value["path"] and self.output and not Path(self.value["path"]).parent.exists():
                self.value = {"path": "", "layer": ""}
            self.in_file.setText(self.value["path"])
            self.in_file.setToolTip(self.value["path"])
        else:
            try:  # load saved or default filepath like values
                base_name = str(Path(value).with_suffix(""))
                ext = Path(value).suffix
                if not ext:
                    if not value.endswith("."):
                        if not value.endswith(".gpkg") and not value.endswith(".shp"):
                            value = f"{base_name}.txt"
                elif value.endswith("."):
                    value = base_name
                # Output: clear if parent folder does not exist (a missing input is kept and flagged)
                if value and self.output and not Path(value).parent.exists():
                    value = ""
                self.value = value
                self.in_file.setText(self.value)
                self.in_file.setToolTip(self.value)
            except Exception:
                # do nothing if first time initialize the tool with no previous values
                self.value = ""
                self.in_file.setText(self.value)
                self.in_file.setToolTip(self.value)
        self.update_combo_visibility()

    def set_layer(self, layer):
        # For vector, update dict
        if self.is_vector:
            if layer == self.NO_COMPATIBLE_LAYER_TEXT:
                self.value["layer"] = ""
                return
            # Remove geometry type if present
            if "(" in layer:
                layer = layer.split(" (")[0]
            self.value["layer"] = layer
        else:
            self.selected_layer = layer
        self._update_layer_overwrite_warning()
        if not self.output:
            self._update_missing_input_warning()

    def get_value(self):
        #Return the folder directly:
        if self.is_directory:
            return {self.variable: self.value}
        # For vector, encode from dict for compatibility
        if self.is_vector:
            path = self.value.get("path", "")
            layer = self.value.get("layer", "")
            if self.input_geometry_error and not self.output:
                return {self.variable: ""}
            # If no layer selected but combo has items, use first layer
            if not layer and self.layer_combo.count() > 0:
                first_layer = self.layer_combo.itemText(0)
                if first_layer == self.NO_COMPATIBLE_LAYER_TEXT:
                    return {self.variable: ""}
                # Remove geometry type if present
                if "(" in first_layer:
                    first_layer = first_layer.split(" (")[0]
                self.value["layer"] = first_layer
                layer = first_layer
            if self.output:
                # Output: always encode path|layer
                encoded_value = f"{path}|{layer}" if layer else path
            else:
                # Input: if path is empty, return empty
                if not path:
                    return {self.variable: ""}
                encoded_value = f"{path}|{layer}" if layer else path
            return {self.variable: encoded_value}
        else:
            return {self.variable: self.value}

    def set_default_value(self):
        default_value = self.default_value if self.default_value is not None else ""
        self.set_value(default_value)


class MultiFileSelector(QtWidgets.QWidget):
    """Widget for an input that takes several existing files; its value is a list of paths."""

    files_changed = QtCore.pyqtSignal()
    VISIBLE_ROWS = 4

    def __init__(self, json_str, parent=None, bt_data_obj=None):
        super(MultiFileSelector, self).__init__(parent)
        params = json.loads(json_str)
        self.bt_data = bt_data_obj
        self.name = params["name"]
        self.description = params["description"]
        self.variable = params["variable"]
        self.parameter_type = params["parameter_type"]
        self.optional = params["optional"]
        self.default_value = self._as_list(params["default_value"])
        file_type = parse_subtype_tokens(self.parameter_type.get("FileList", []))
        self.file_type = file_type[0] if file_type else ""
        self.missing_input_error = ""

        self.label = QtWidgets.QLabel(self.name)
        self.label.setMinimumWidth(200)
        self.label.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop)
        self.file_list = QtWidgets.QListWidget()
        self.file_list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        row_height = self.file_list.fontMetrics().height() + 4
        self.file_list.setMaximumHeight(row_height * self.VISIBLE_ROWS + 2 * self.file_list.frameWidth())
        self.btn_add = QtWidgets.QPushButton("Add...")
        self.btn_add.clicked.connect(self.select_files)
        self.btn_remove = QtWidgets.QPushButton("Remove")
        self.btn_remove.clicked.connect(self.remove_selected)
        self.btn_clear = QtWidgets.QPushButton("Clear")
        self.btn_clear.clicked.connect(self.clear)
        for w in (self.label, self.file_list, self.btn_add):
            w.setToolTip(self.description)
        self.btn_remove.setToolTip("Remove the selected files from the list")
        self.btn_clear.setToolTip("Remove all files from the list")

        buttons = QtWidgets.QVBoxLayout()
        buttons.setAlignment(QtCore.Qt.AlignTop)
        for btn in (self.btn_add, self.btn_remove, self.btn_clear):
            buttons.addWidget(btn)
        self.layout = QtWidgets.QHBoxLayout()
        self.layout.addWidget(self.label)
        self.layout.addWidget(self.file_list, 1)
        self.layout.addLayout(buttons)
        self.setLayout(self.layout)

        saved = params.get("saved_value")
        self.set_value(saved if saved not in (None, "", []) else self.default_value)

    @staticmethod
    def _as_list(value):
        """Return value as a list of paths; a single path string becomes a one-item list."""
        if value is None or value == "":
            return []
        if isinstance(value, str):
            return [value]
        return [str(v) for v in value if v]

    @property
    def value(self):
        return [self.file_list.item(i).text() for i in range(self.file_list.count())]

    def set_inline_mode(self, unit=""):
        self.label.setVisible(False)
        self.layout.setContentsMargins(0, 0, 0, 0)

    def add_files(self, paths):
        existing = set(self.value)
        added = False
        for path in self._as_list(paths):
            if path not in existing:
                self.file_list.addItem(path)
                existing.add(path)
                added = True
        if added:
            self._value_changed()

    def remove_selected(self):
        rows = sorted((self.file_list.row(item) for item in self.file_list.selectedItems()), reverse=True)
        for row in rows:
            self.file_list.takeItem(row)
        if rows:
            self._value_changed()

    def clear(self):
        if self.file_list.count():
            self.file_list.clear()
            self._value_changed()

    def _value_changed(self):
        self._update_missing_input_warning()
        self.files_changed.emit()

    def _update_missing_input_warning(self):
        missing = [p for p in self.value if not Path(p).is_file()]
        self.missing_input_error = f"file not found: {', '.join(missing)}" if missing else ""
        for i in range(self.file_list.count()):
            item = self.file_list.item(i)
            if item.text() in missing:
                item.setForeground(QtCore.Qt.red)
                item.setToolTip("File not found")
            else:
                item.setData(QtCore.Qt.ForegroundRole, None)  # back to the palette's text colour
                item.setToolTip(item.text())

    def _start_directory(self):
        if self.bt_data:
            last_browse_dir = self.bt_data.get_last_browse_dir()
            if last_browse_dir and Path(last_browse_dir).expanduser().is_dir():
                return Path(last_browse_dir).expanduser()
        for path in reversed(self.value):
            parent = Path(path).expanduser().parent
            if parent.is_dir():
                return parent
        return Path.home()

    def select_files(self):
        file_names, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self, "Select Files", str(self._start_directory()), file_type_filter(self.file_type)
        )
        if not file_names:
            return
        self.add_files(file_names)
        if self.bt_data:
            self.bt_data.set_last_browse_dir(str(Path(file_names[-1]).parent))

    def set_value(self, value):
        self.file_list.clear()
        self.add_files(value)
        self._update_missing_input_warning()

    def set_default_value(self):
        self.set_value(self.default_value)
        self.files_changed.emit()

    def get_value(self):
        return {self.variable: self.value}


class OptionsInput(QtWidgets.QWidget):
    """OptionsInput class for creating option selection widgets."""

    def __init__(self, json_str, parent=None):
        super(OptionsInput, self).__init__(parent)

        # first make sure that the json data has the correct fields
        params = json.loads(json_str)
        self.name = params["name"]
        self.description = params["description"]
        self.variable = params["variable"]
        self.parameter_type = params["parameter_type"]
        self.optional = params["optional"]
        self.data_type = params["data_type"]

        self.default_value = str(params["default_value"])
        self.value = self.default_value
        if "saved_value" in params.keys():
            self.value = params["saved_value"]

        self.label = QtWidgets.QLabel(self.name)
        self.label.setMinimumWidth(BT_LABEL_MIN_WIDTH)
        self.combobox = QtWidgets.QComboBox()
        self.combobox.currentIndexChanged.connect(self.selection_change)
        self.label.setToolTip(self.description)
        self.combobox.setToolTip(self.description)

        i = 1
        default_index = -1
        self.option_list = params["parameter_type"]["OptionList"]
        if self.option_list:
            # convert to strings
            self.option_list = [str(item) for item in self.option_list]
        # a saved value from an older tool version may no longer be an option
        if str(self.value) not in self.option_list:
            self.value = self.default_value

        values = ()
        for v in self.option_list:
            values += (v,)
            if v == str(self.value):
                default_index = i - 1
            i = i + 1

        self.combobox.addItems(self.option_list)
        self.combobox.setCurrentIndex(default_index)

        self.combobox.setFixedWidth(BT_NUMERIC_BOX_WIDTH)
        self.layout = QtWidgets.QHBoxLayout()
        self.layout.setAlignment(QtCore.Qt.AlignLeft)
        self.layout.addWidget(self.label)
        self.layout.addWidget(self.combobox)
        self.setLayout(self.layout)

    def set_inline_mode(self, unit=""):
        self.label.setVisible(False)
        self.label.setMinimumWidth(0)
        self.label.setMaximumWidth(0)
        self.layout.setContentsMargins(0, 0, 0, 0)

    def selection_change(self, i):
        self.value = self.option_list[i]

    def set_value(self, value):
        if str(value) not in self.option_list:
            return
        self.value = value
        for v in self.option_list:
            if value == v:
                self.combobox.setCurrentIndex(self.option_list.index(v))

    def set_default_value(self):
        self.value = self.default_value
        for v in self.option_list:
            if self.value == v:
                self.combobox.setCurrentIndex(self.option_list.index(v))

    def get_value(self):
        return {self.variable: self.value}


class TextInput(QtWidgets.QWidget):
    """TextInput class for creating free text widgets, such as field names."""

    def __init__(self, json_str, parent=None):
        super(TextInput, self).__init__(parent)
        params = json.loads(json_str)
        self.name = params["name"]
        self.description = params["description"]
        self.variable = params["variable"]
        self.parameter_type = params["parameter_type"]
        self.optional = params["optional"]
        self.default_value = "" if params["default_value"] is None else str(params["default_value"])
        self.value = self.default_value
        if params.get("saved_value") is not None:
            self.value = str(params["saved_value"])

        self.label = QtWidgets.QLabel(self.name)
        self.label.setMinimumWidth(BT_LABEL_MIN_WIDTH)
        self.line_edit = QtWidgets.QLineEdit(self.value)
        self.line_edit.textChanged.connect(self.update_value)
        self.label.setToolTip(self.description)
        self.line_edit.setToolTip(self.description)

        self.layout = QtWidgets.QHBoxLayout()
        self.layout.addWidget(self.label)
        self.layout.addWidget(self.line_edit, 1)
        self.setLayout(self.layout)

    def set_inline_mode(self, unit=""):
        self.label.setVisible(False)
        self.label.setMinimumWidth(0)
        self.label.setMaximumWidth(0)
        self.layout.setContentsMargins(0, 0, 0, 0)

    def update_value(self, text):
        self.value = text

    def set_value(self, value):
        self.line_edit.setText("" if value is None else str(value))

    def set_default_value(self):
        self.line_edit.setText(self.default_value)

    def get_value(self):
        return {self.variable: self.value.strip()}


class FieldSelector(QtWidgets.QWidget):
    """FieldSelector class for choosing a field of the vector layer picked in another parameter."""

    WARNING_STYLE = "QComboBox { background-color: #fff3cd; }"
    ERROR_STYLE = "QComboBox { background-color: #f8d7da; }"

    def __init__(self, json_str, parent=None):
        super(FieldSelector, self).__init__(parent)
        params = json.loads(json_str)
        self.name = params["name"]
        self.description = params["description"]
        self.variable = params["variable"]
        self.parameter_type = params["parameter_type"]
        self.optional = params["optional"]
        self.field_of = params["field_of"]
        self.field_check = params.get("field_check", "")
        self.default_value = "" if params["default_value"] is None else str(params["default_value"])
        self.value = self.default_value
        if params.get("saved_value") is not None:
            self.value = str(params["saved_value"])
        self.source = None
        self.fields = []
        self.missing_input_error = ""
        self._year_checks = {}

        self.label = QtWidgets.QLabel(self.name)
        self.label.setMinimumWidth(BT_LABEL_MIN_WIDTH)
        self.combobox = QtWidgets.QComboBox()
        self.combobox.setEditable(True)
        self.combobox.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
        self.combobox.setMinimumWidth(BT_NUMERIC_BOX_WIDTH)
        self.combobox.setEditText(self.value)
        self.combobox.currentTextChanged.connect(self.update_value)
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        self.status.setVisible(False)
        self.label.setToolTip(self.description)
        self.combobox.setToolTip(self.description)

        self.layout = QtWidgets.QHBoxLayout()
        self.layout.addWidget(self.label)
        self.layout.addWidget(self.combobox)
        self.layout.addWidget(self.status, 1)
        self.setLayout(self.layout)

    def set_inline_mode(self, unit=""):
        self.label.setVisible(False)
        self.label.setMinimumWidth(0)
        self.label.setMaximumWidth(0)
        self.layout.setContentsMargins(0, 0, 0, 0)

    def bind_source(self, source):
        """List the fields of the layer chosen in `source`, a FileSelector, and follow its changes."""
        self.source = source
        source.in_file.textChanged.connect(self.refresh_fields)
        source.layer_combo.currentTextChanged.connect(self.refresh_fields)
        self.refresh_fields()

    def _source_path_layer(self):
        if self.source is None:
            return "", None
        encoded = self.source.get_value().get(self.source.variable, "")
        if not isinstance(encoded, str) or not encoded:
            return "", None
        path, _, layer = encoded.partition("|")
        return path, layer or None

    def refresh_fields(self, *_):
        path, layer = self._source_path_layer()
        fields = []
        if path and Path(path).is_file():
            try:
                fields = [str(field) for field in pyogrio.read_info(path, layer=layer)["fields"]]
            except Exception as e:
                print(f"[Error] Could not read fields from {path}: {e}")
        self.fields = fields

        current = self.value
        self.combobox.blockSignals(True)
        self.combobox.clear()
        self.combobox.addItems(fields)
        index = self.combobox.findText(current)
        if index >= 0:
            self.combobox.setCurrentIndex(index)
        else:
            self.combobox.setEditText(current)
        self.combobox.blockSignals(False)
        self.check_field()

    def check_field(self):
        """Flag a field missing from the layer, or (for year fields) one without usable years."""
        error, warning = "", ""
        field = self.value.strip()
        if self.fields:
            if not field:
                if not self.optional:
                    error = "Select a field."
            elif field not in self.fields:
                error = f"Field '{field}' is not in the layer."
            elif self.field_check == "year":
                error, warning = self._check_year_field(field)
        self._show_status(error, warning)

    def _check_year_field(self, field):
        from beratools.utility.field_checks import check_year_values

        path, layer = self._source_path_layer()
        key = (path, layer, field)
        if key not in self._year_checks:
            try:
                table = pyogrio.read_dataframe(path, layer=layer, columns=[field], read_geometry=False)
                error, warning = check_year_values(table[field], datetime.now().year)
                error = f"Field '{field}' {error}." if error else ""
                warning = f"Field '{field}': {warning}." if warning else ""
            except Exception as e:
                error, warning = f"Could not read field '{field}': {e}", ""
            self._year_checks[key] = (error, warning)
        return self._year_checks[key]

    def _show_status(self, error, warning):
        self.missing_input_error = error
        message = error or warning
        self.combobox.setStyleSheet(self.ERROR_STYLE if error else self.WARNING_STYLE if warning else "")
        self.combobox.setToolTip(message or self.description)
        self.status.setText(message)
        self.status.setVisible(bool(message))

    def update_value(self, text):
        self.value = text
        self.check_field()

    def set_value(self, value):
        text = "" if value is None else str(value)
        index = self.combobox.findText(text)
        if index >= 0:
            self.combobox.setCurrentIndex(index)
        else:
            self.combobox.setEditText(text)
        self.update_value(text)

    def set_default_value(self):
        self.set_value(self.default_value)

    def get_value(self):
        return {self.variable: self.value.strip()}


class NumericInput(QtWidgets.QWidget):
    """NumericInput class for creating numeric input widgets (int and float)."""

    def __init__(self, json_str, parent=None):
        super(NumericInput, self).__init__(parent)
        params = json.loads(json_str)
        self.name = params["name"]
        self.description = params["description"]
        self.variable = params["variable"]
        self.parameter_type = params["parameter_type"]
        self.optional = params["optional"]
        self.unit = params.get("unit", "")
        self.default_value = params["default_value"]
        self.value = self.default_value
        if "saved_value" in params.keys():
            self.value = params["saved_value"]
        self.label = QtWidgets.QLabel(self.name)
        self.label.setMinimumWidth(BT_LABEL_MIN_WIDTH)
        self.data_input = None
        self.unit_label = QtWidgets.QLabel(self.unit)
        subtypes = []
        if isinstance(self.parameter_type, list):
            subtypes = self.parameter_type
        elif isinstance(self.parameter_type, str):
            subtypes = [self.parameter_type]
        elif isinstance(self.parameter_type, dict):
            for v in self.parameter_type.values():
                if isinstance(v, list):
                    subtypes.extend(v)
                else:
                    subtypes.append(v)
        main_subtype = subtypes[0] if subtypes else None
        if main_subtype == "int":
            self.data_input = QtWidgets.QSpinBox()
            self.data_input.setRange(-2147483647, 2147483647)
        elif main_subtype == "float":
            self.data_input = QtWidgets.QDoubleSpinBox()
            self.data_input.setRange(-1e12, 1e12)
            self.data_input.setDecimals(2)
        else:
            if main_subtype is not None:
                raise ValueError(f"Unsupported parameter type: {main_subtype}")
        if self.data_input and main_subtype in ("int", "float"):
            try:
                if main_subtype == "int":
                    self.data_input.setValue(int(self.value))
                elif main_subtype == "float":
                    self.data_input.setValue(float(self.value))
            except (ValueError, TypeError):
                self.data_input.setValue(0)
            self.data_input.valueChanged.connect(self.update_value)
            self.data_input.setSizePolicy(QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Fixed)
            self.data_input.setFixedWidth(BT_NUMERIC_BOX_WIDTH)
        self.layout = QtWidgets.QHBoxLayout()
        self.layout.setAlignment(QtCore.Qt.AlignLeft)
        self.layout.addWidget(self.label)
        self.layout.addWidget(self.data_input)
        self.layout.addWidget(self.unit_label)
        self.label.setToolTip(self.description)
        self.data_input.setToolTip(self.description)
        self.unit_label.setToolTip(self.description)
        self.setLayout(self.layout)
        # after setLayout, so a parentless label isn't shown as its own window
        self.unit_label.setVisible(bool(self.unit))

    def set_inline_mode(self, unit=""):
        self.label.setVisible(False)
        self.label.setMinimumWidth(0)
        self.label.setMaximumWidth(0)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setAlignment(QtCore.Qt.AlignLeft)
        if unit:
            self.unit = unit
            self.unit_label.setText(unit)
            self.unit_label.setVisible(True)

    def update_value(self):
        if self.data_input is not None:
            self.value = self.data_input.value()

    def get_value(self):
        v = self.value
        if v is not None:
            if "int" in self.parameter_type:
                value = int(self.value)
            elif "float" in self.parameter_type:
                value = float(self.value)
            else:
                value = self.value
            return {self.variable: value}
        else:
            if not self.optional:
                msg_box = QtWidgets.QMessageBox()
                msg_box.setIcon(QtWidgets.QMessageBox.Warning)
                msg_box.setText("Unknown non-optional parameter {}.".format(self.variable))
                msg_box.exec()
        return None

    def set_value(self, value):
        if self.data_input:
            self.data_input.setValue(value)
            self.update_value()

    def set_default_value(self):
        if self.data_input:
            self.data_input.setValue(self.default_value)
            self.update_value()


class BooleanInput(QtWidgets.QWidget):
    """BooleanInput class for creating boolean checkbox widgets."""

    def __init__(self, json_str, parent=None):
        super(BooleanInput, self).__init__(parent)
        params = json.loads(json_str)
        self.name = params["name"]
        self.description = params["description"]
        self.variable = params["variable"]
        self.parameter_type = params["parameter_type"]
        self.optional = params["optional"]
        self.default_value = params["default_value"]
        # Detect if this is pure Boolean or OptionList boolean
        self._detect_boolean_source(params)
        self.value = self._convert_to_bool(self.default_value)
        if "saved_value" in params.keys():
            self.value = self._convert_to_bool(params["saved_value"])
        self.checkbox = QtWidgets.QCheckBox(self.name)
        self.checkbox.setChecked(self.value)
        self.checkbox.setToolTip(self.description)
        self.checkbox.stateChanged.connect(self.update_value)
        self.label = self.checkbox  # Reference checkbox as label for styling
        self.layout = QtWidgets.QHBoxLayout()
        self.layout.addWidget(self.checkbox)
        self.layout.addStretch()
        self.setLayout(self.layout)

    def set_inline_mode(self, unit=""):
        return

    def _detect_boolean_source(self, params):
        """Determine if this is pure Boolean or OptionList boolean."""
        pt = params["parameter_type"]

        if isinstance(pt, str) and pt == "Boolean":
            self.is_option_list = False
        elif isinstance(pt, dict) and "OptionList" in pt:
            option_list = pt["OptionList"]
            # Check if it's a boolean list (handle both string and bool types)
            is_bool_list = (
                option_list == ["True", "False"]
                or option_list == ["true", "false"]
                or option_list == [True, False]
                or option_list == [False, True]
            )
            if is_bool_list:
                self.is_option_list = True
            else:
                raise ValueError("OptionList is not boolean, use OptionsInput instead")
        else:
            raise ValueError(f"Unsupported parameter type for BooleanInput: {pt}")

    def _convert_to_bool(self, value):
        """Convert various value types to boolean."""
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.lower() in ("true", "1", "yes", "on")
        if isinstance(value, (int, float)):
            return bool(value)
        return False

    def update_value(self):
        self.value = self.checkbox.isChecked()

    def set_value(self, value):
        """Set checkbox state from various value types."""
        self.value = self._convert_to_bool(value)
        self.checkbox.setChecked(self.value)

    def get_value(self):
        return {self.variable: self.checkbox.isChecked()}

    def set_default_value(self):
        self.value = self._convert_to_bool(self.default_value)
        self.checkbox.setChecked(self.value)


class DoubleSlider(QtWidgets.QSlider):
    """DoubleSlider class for creating double slider widgets."""

    # create our signal that we can connect to if necessary
    doubleValueChanged = QtCore.pyqtSignal(float)

    def __init__(self, decimals=3, *args, **kargs):
        super(DoubleSlider, self).__init__(QtCore.Qt.Horizontal)
        self._multi = 10**decimals

        self.opt = QtWidgets.QStyleOptionSlider()
        self.initStyleOption(self.opt)

        self.valueChanged.connect(self.emit_double_value_changed)

    def emit_double_value_changed(self):
        value = float(super(DoubleSlider, self).value()) / self._multi
        self.doubleValueChanged.emit(value)

    def value(self):
        return float(super(DoubleSlider, self).value()) / self._multi

    def setMinimum(self, value):
        return super(DoubleSlider, self).setMinimum(value * self._multi)

    def setMaximum(self, value):
        return super(DoubleSlider, self).setMaximum(value * self._multi)

    def setSingleStep(self, value):
        return super(DoubleSlider, self).setSingleStep(value * self._multi)

    def singleStep(self):
        return float(super(DoubleSlider, self).singleStep()) / self._multi

    def setValue(self, value):
        super(DoubleSlider, self).setValue(int(value * self._multi))

    def sliderChange(self, change):
        if change == QtWidgets.QAbstractSlider.SliderValueChange:
            sr = self.style().subControlRect(
                QtWidgets.QStyle.CC_Slider, self.opt, QtWidgets.QStyle.SC_SliderHandle
            )
            bottom_right_corner = sr.bottomLeft()
            QtWidgets.QToolTip.showText(
                self.mapToGlobal(QtCore.QPoint(bottom_right_corner.x(), bottom_right_corner.y())),
                str(self.value()),
                self,
            )


if __name__ == "__main__":
    from bt_data import BTData

    bt = BTData()

    app = QtWidgets.QApplication(sys.argv)
    dlg = ToolWidgets(
        "Raster Line Attributes",
        bt.get_bera_tool_args("Raster Line Attributes"),
        bt.show_advanced,
    )
    dlg.show()
    sys.exit(app.exec_())

