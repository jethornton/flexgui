import os, sys, importlib, gc, re
from functools import partial
from collections import deque

from PyQt6.QtCore import QTimer, QPoint, QSize
from PyQt6.QtWidgets import QWidget, QFrame, QLineEdit
from PyQt6.QtWidgets import QSlider, QMenu, QRadioButton
from PyQt6.QtWidgets import QAbstractButton, QPushButton, QCheckBox
from PyQt6.QtWidgets import QLabel, QLCDNumber, QListView
from PyQt6.QtWidgets import QAbstractSpinBox, QDoubleSpinBox, QSpinBox
from PyQt6.QtWidgets import QProgressBar, QButtonGroup
from PyQt6.QtWidgets import QTabWidget, QVBoxLayout
from PyQt6.QtWidgets import QSizePolicy

from PyQt6.QtGui import QAction, QFont, QColor
from PyQt6.sip import isdeleted  # Import the sip module

import linuxcnc as emc
import hal
import hal_glib

import traceback

from libflexgui.led import Indicator
from libflexgui.led import LEDTextLabel
from libflexgui.led import IndicatorLabel
from libflexgui.led import IndicatorButton
from libflexgui.led import LEDButton

from libflexgui import actions
from libflexgui import commands
from libflexgui import dialogs
from libflexgui import utilities
from libflexgui import probe

AXES = ['x', 'y', 'z', 'a', 'b', 'c', 'u', 'v', 'w']

# 1. Resolve the active hal constants for the installed LinuxCNC version
if hasattr(hal, 'Type'):
	# LinuxCNC 2.10+ (avoids touching deprecated HAL_* attributes)
	ACTIVE_TYPES = {
		'BOOL': hal.Type.BOOL,
		'REAL': hal.Type.REAL,
		'SINT': hal.Type.SINT,
		'UINT': hal.Type.UINT,
	}
	ACTIVE_DIRS = {
		'IN': hal.Dir.IN,
		'OUT': hal.Dir.OUT,
		'IO': hal.Dir.IO,
	}
else:
	# LinuxCNC 2.9 and earlier
	ACTIVE_TYPES = {
		'BOOL': hal.HAL_BIT,
		'REAL': hal.HAL_FLOAT,
		'SINT': hal.HAL_S32,
		'UINT': hal.HAL_U32,
	}
	ACTIVE_DIRS = {
		'IN': hal.HAL_IN,
		'OUT': hal.HAL_OUT,
		'IO': hal.HAL_IO,
	}

# 2. Map any string (2.9, 2.10, or shorthand) to the active hal constant
# this is only used for dynamic property hal types
TYPE_ALIASES = {
	'HAL_BIT': ACTIVE_TYPES['BOOL'],
	'BIT': ACTIVE_TYPES['BOOL'],
	'HAL_BOOL': ACTIVE_TYPES['BOOL'],
	'BOOL': ACTIVE_TYPES['BOOL'],
	'HAL_FLOAT': ACTIVE_TYPES['REAL'],
	'FLOAT': ACTIVE_TYPES['REAL'],
	'HAL_REAL': ACTIVE_TYPES['REAL'],
	'REAL': ACTIVE_TYPES['REAL'],
	'HAL_S32': ACTIVE_TYPES['SINT'],
	'S32': ACTIVE_TYPES['SINT'],
	'HAL_S64': ACTIVE_TYPES['SINT'],
	'S64': ACTIVE_TYPES['SINT'],
	'HAL_SINT': ACTIVE_TYPES['SINT'],
	'SINT': ACTIVE_TYPES['SINT'],
	'HAL_U32': ACTIVE_TYPES['UINT'],
	'U32': ACTIVE_TYPES['UINT'],
	'HAL_U64': ACTIVE_TYPES['UINT'],
	'U64': ACTIVE_TYPES['UINT'],
	'HAL_UINT': ACTIVE_TYPES['UINT'],
	'UINT': ACTIVE_TYPES['UINT'],
}

MAX_PIN_LEN = 33 # 41 max HAL_NAME_LEN minus 8 chars for 'flexhal.'
INVALID_HAL_CHAR_RE = re.compile(r'[^a-zA-Z0-9\-_.]')

TASK_MODES = {1: 'MANUAL', 2: 'AUTO', 3: 'MDI'}

def set_screen(parent):
	position = parent.settings.value('gui/window_position', type=QPoint)
	size = parent.settings.value('gui/window_size', type=QSize)
	state = parent.settings.value('gui/window_state', 'normal', type=str)

	horz_policy = parent.sizePolicy().horizontalPolicy()
	vert_policy = parent.sizePolicy().verticalPolicy()

	is_horz_fixed = horz_policy == QSizePolicy.Policy.Fixed
	is_vert_fixed = vert_policy == QSizePolicy.Policy.Fixed

	# 1. Restore saved size for any axis that is NOT Fixed in Qt Designer
	if size is not None and size.isValid():
		target_w = parent.width() if is_horz_fixed else size.width()
		target_h = parent.height() if is_vert_fixed else size.height()
		parent.resize(target_w, target_h)

	# 2. Enforce Fixed size on the Linux window manager if set in Qt Designer
	if is_horz_fixed and is_vert_fixed:
		parent.setFixedSize(parent.size())
	elif is_horz_fixed:
		parent.setFixedWidth(parent.width())
	elif is_vert_fixed:
		parent.setFixedHeight(parent.height())

	# 3. Restore exact screen position
	if position is not None and not position.isNull():
		parent.move(position)

def setup_vars(parent):
	parent.program_units = False
	parent.g_codes = () # G Codes tuple
	parent.m_codes = () # M Codes tuple
	parent.homed = () # Homed Status tuple
	parent.program_paused = False
	parent.motion_line = -1
	parent.plot_units = False
	parent.probing = False
	parent.loaded_file = None # the G code file that is loaded by the user or ini
	parent.current_tool_info = () # tool table
	parent.tool_in_spindle = None

	parent.number_le = []
	parent.nccode_le = []
	parent.keyboard_le = []
	parent.nc_viewer = []
	#parent.led_pin_names = []

	# put any variables in here that might be called during startup
	parent.selected_style = '''
		border-style: inset;
		border-width: 2px;
		border-radius: 1px;
		border-color: gray;
		border-style: solid;'''
	parent.deselected_style = 'border-color: transparent;'
	parent.program_units = False
	parent.plot_units = False

	parent.file_changed = False

	parent.state_estop_names = {}
	parent.state_estop_reset_names = {}
	parent.state_on_names = {}

	parent.power_controls = [] # enabled when estop is closed
	parent.run_controls = [] # enabled when homed, manual, file loaded
	parent.step_controls = [] # enabled when homed, manual, file loaded
	parent.pause_controls = [] # enabled when program is running
	parent.resume_controls = [] # enabled when program is paused
	parent.file_open_controls = [] # disable when a program or mdi is running
	parent.file_save_controls = [] # disable if no file or program or mdi is running
	parent.file_edit_controls = [] # disable if no file or program or mdi is running
	parent.spindle_controls = [] # enabled when power on and in manual
	parent.mdi_controls = [] # enabled when power on, homed and in manual
	parent.probe_enable = [] # enabled when power on, homed and in manual
	parent.probe_controls = [] # enabled when probe enable  and in manual
	parent.jog_controls = [] # enabled when power on and in manual
	parent.coolant_controls = [] # enabled when power is on
	parent.tool_table_controls = [] # disable when a program or mdi is running
	parent.ladder_editor_control = [] # disable when a program or mdi is running
	parent.tool_change_controls = [] # enabled when power is on and in manual
	parent.tool_touchoff_controls = [] # enabled when tool is loaded and power is on and in manual
	parent.axis_touchoff_controls = [] # enabled when power on, homed, in manual
	parent.coordinate_system_controls = [] # enabled when power on and in manual
	parent.hal_controls = [] # enabled when estop on
	parent.on_controls = [] # enabled when power on
	parent.homed_controls = [] # enabled when power on, homed
	parent.home_controls = [] # disable when power is off
	parent.unhome_controls = [] # disable when power is off

def find_widget_layout(layout, target_widget):
	for i in range(layout.count()):
		item = layout.itemAt(i)
		if item.widget() == target_widget:
			return layout
		elif item.layout() is not None:
			# Recursively search in nested layouts
			nested_index = find_widget_layout(item.layout(), target_widget)
			if nested_index is not None:
				return item.layout()
	return None

def set_hal_enables(parent, child):
	obj_name = child.objectName()
	always_on = child.property('always_on')
	state_on = child.property('state_on')
	all_homed = child.property('all_homed')

	always_on = bool(child.property('always_on'))
	state_on = bool(child.property('state_on'))
	all_homed = bool(child.property('all_homed'))

	if sum([always_on, state_on, all_homed]) > 1:
		title = 'Configuration Error'
		msg = (f'The HAL Object "{obj_name}" has multiple conflicting state '
		'enables set.')
		info = 'The control will be disabled'
		dialogs.error_msg_ok(parent, title, msg, info)
		child.setEnabled(False)
		text_widgets = ['QPushButton', 'QCheckBox', 'QRadioButton', 'QLabel',
		'LEDButton', 'IndicatorButton', 'IndicatorLabel']
		widget_type = type(child).__name__
		if widget_type in text_widgets:
			child.setText('Error!')
		return

	if always_on:
		return

	special_buttons = ['probing_enable_pb', 'tool_changed_pb']
	# all HAL objects are disabled when state estop unless always_on is true
	if state_on and not all_homed:
		parent.on_controls.append(obj_name)
	elif all_homed:
		parent.homed_controls.append(obj_name)
	elif obj_name not in special_buttons: # enable/disable with estop
			parent.hal_controls.append(obj_name)

def resolve_hal_type(raw_type):
	if raw_type is None:
		return None
	return TYPE_ALIASES.get(str(raw_type).strip().upper())

def _format_invalid_chars(pin_name):
	bad_chars = []
	for ch in INVALID_HAL_CHAR_RE.findall(pin_name):
		label = 'space' if ch == ' ' else repr(ch)
		if label not in bad_chars:
			bad_chars.append(label)
	return ', '.join(bad_chars)

def _pin_exists(halcomp, pin_name):
	try:
		_ = halcomp[pin_name]
		return True
	except AttributeError:
		return False

def validate_pin_name(parent, child):
	pin_name = child.property('pin_name')
	widget_type = type(child).__name__
	obj_name = child.objectName()

	msg = None

	# Step 1: Check for missing Dynamic Property pin_name
	if pin_name is None:
		msg = (
			f'The {widget_type} "{obj_name}" Dynamic Property "pin_name" is missing. '
			'The HAL pin can not be created.'
		)
	# Step 2: Check for non-string property
	elif not isinstance(pin_name, str):
		msg = (
			f'The {widget_type} "{obj_name}" Dynamic Property pin_name must be a '
			f'String (got {type(pin_name).__name__}). The HAL pin can not be created.'
		)
	# Step 3: Check for blank or whitespace-only string
	elif pin_name.strip() == '':
		msg = (
			f'The {widget_type} "{obj_name}" Dynamic Property pin_name is blank. '
			'The HAL pin can not be created.'
		)
	# Step 4: Check for any white space character in pin_name
	elif any(c.isspace() for c in pin_name):
		msg = (
			f'The {widget_type} "{obj_name}" pin name "{pin_name}" contains an '
			'invalid whitespace character. The HAL pin can not be created.'
		)
	# Step 5: Check max HAL pin length (41 total - 8 for 'flexhal.' = 33)
	elif len(pin_name) > MAX_PIN_LEN:
		msg = (
			f'The {widget_type} "{obj_name}" pin_name "{pin_name}" is '
			f'{len(pin_name)} characters long (max {MAX_PIN_LEN}). '
			'The HAL pin can not be created.'
		)
	# Step 6: Check for invalid HAL characters and report exact matches
	elif INVALID_HAL_CHAR_RE.search(pin_name): # not catching my#/bad^na:me<> no debug prints
		bad_chars = _format_invalid_chars(pin_name)
		msg = (
			f'The {widget_type} "{obj_name}" pin_name "{pin_name}" contains invalid '
			f'character(s): {bad_chars}. The HAL pin can not be created.'
		)
	# Step 7: Check if pin_name is already used on parent or in halcomp
	elif hasattr(parent, pin_name) or _pin_exists(parent.halcomp, pin_name):
		msg = (
			f'The {widget_type} "{obj_name}" pin_name "{pin_name}" is already used '
			'in Flex GUI. The HAL pin can not be created.'
		)

	if msg is not None:
		info = f'The {widget_type} "{obj_name}" will be disabled.'
		dialogs.error_msg_ok(parent, 'Configuration Error', msg, info)
		child.setEnabled(False)
		text_widgets = ['QPushButton', 'QCheckBox', 'QRadioButton', 'QLabel',
		'LEDButton', 'IndicatorButton', 'IndicatorLabel']
		if widget_type in text_widgets:
			child.setText('Error!')
		return False
	return True

def validate_hal_type(parent, child):
	pin_name = child.property('pin_name')
	hal_type = child.property('hal_type')
	widget_type = type(child).__name__
	obj_name = child.objectName()
	msg = None

	if hal_type is None:
		msg = (f'The {widget_type} "{obj_name}" Dynamic Property hal_type is '
		'missing. The HAL pin can not be created.')
	elif hal_type.strip() == '':
		msg = (f'The {widget_type} "{obj_name}" Dynamic Property hal_type is blank '
		'The HAL pin can not be created.')
	elif TYPE_ALIASES.get(str(hal_type).strip().upper()) is None:
		msg = (f'The {widget_type} "{obj_name}" hal_type "{hal_type}" is not a '
		'valid hal_type. The HAL pin can not be created.')
	elif TYPE_ALIASES.get(str(hal_type).strip().upper()) is not None:
		return TYPE_ALIASES.get(str(hal_type).strip().upper())

	if msg is not None:
		text_widgets = ['QPushButton', 'QCheckBox', 'QRadioButton', 'QLabel',
		'LEDButton', 'IndicatorButton', 'IndicatorLabel']
		info = f'The {widget_type} "{obj_name}" will be disabled.'
		dialogs.error_msg_ok(parent, 'Configuration Error', msg, info)
		child.setEnabled(False)
		if widget_type in text_widgets:
			child.setText('Error!')
		return None

def setup_hal_leds(parent):
	# Label LED as background no text, String function=hal_led, Indicator
	# shape can be either round centered in the label or square filling the label
	parent.hal_leds = {}
	for child in parent.findChildren(QLabel):
		if isdeleted(child):
			continue
		if child.property('function') == 'hal_led':
			obj_name = child.objectName()
			pin_name = child.property('pin_name')

			if not validate_pin_name(parent, child):
				continue

			led_dict = {}
			led_dict['name'] = child.objectName()
			dia = child.property('diameter') or False
			if dia:
				led_dict['diameter'] = int(dia)
			else: # use the label size
				led_dict['diameter'] = min(child.width(), child.height())

			margins = child.contentsMargins()
			margin = max((margins.left() + margins.right()), (margins.top() + margins.bottom()))
			edge_margin = child.property('edge_margin')
			if edge_margin:
				led_dict['margin'] = max(margin, edge_margin)
			else:
				led_dict['margin'] = margin

			led_dict['on_color'] = child.property('on_color') or parent.led_on_color
			led_dict['off_color'] = child.property('off_color') or parent.led_off_color
			led_shape = child.property('led_shape') # validate shape
			if led_shape in ['square', 'round']:
				led_dict['shape'] = led_shape
			elif led_shape is None:
				led_dict['shape'] = 'round'
			elif led_shape is not None and led_shape not in ['square', 'round']:
				title = 'Configuration Error'
				msg = (f'The HAL LED Label"{obj_name}" Dynamic Property "led_shape" is '
				'blank or not one of "square" or "round".')
				info = f'The LED shape will be round.'
				dialogs.error_msg_ok(parent, title, msg, info)

			led_dict['shape'] = led_shape if led_shape == 'square' else 'round'
			led_dict['function'] = child.property('function')
			# set old object function to none so the hal pin is not duplicated
			child.setProperty('function', 'none')
			led_dict['pin_name'] = child.property('pin_name')

			new_led = Indicator(**led_dict)
			new_led.setProperty('function', led_dict['function'])
			new_led.setProperty('pin_name', led_dict['pin_name'])

			layout = child.parent().layout()
			if layout is not None:
				child_layout = find_widget_layout(layout, child)
				if child_layout is not None:
					child_layout.replaceWidget(child, new_led)
			else: # widget is not in a layout
				geometry = child.geometry()
				child_parent = child.parent()
				new_led.setParent(child_parent)
				new_led.setGeometry(geometry)

			child.deleteLater()
			gc.collect()
			new_led.setObjectName(led_dict['name'])
			setattr(parent, led_dict['name'], new_led) # give the new label the old name
			parent.hal_leds[led_dict['name']] = led_dict['pin_name']
			#parent.led_pin_names.append(pin_name)

def setup_hal_led_text_labels(parent):
	parent.hal_led_text_labels = {}
	for child in parent.findChildren(QLabel):
		if isdeleted(child):
			continue

		if child.property('function') == 'hal_led_text':
			if not validate_pin_name(parent, child):
				continue

			led_dict = {}
			led_dict['name'] = child.objectName()
			led_dict['pin_name'] = child.property('pin_name')
			led_dict['on_text'] = child.property('on_text') or 'True'
			led_dict['off_text'] = child.property('off_text') or 'False'
			led_dict['on_bg_color'] = child.property('on_bg_color') or parent.led_on_bg_color
			led_dict['off_bg_color'] = child.property('off_bg_color') or parent.led_off_bg_color
			led_dict['on_text_color'] = child.property('on_text_color') or parent.led_on_text_color
			led_dict['off_text_color'] = child.property('off_text_color') or parent.led_off_text_color
			led_dict['font_family'] = child.property('font_family') or QFont('Courier', 16)
			led_dict['font_bold'] = child.property('font_bold') or False
			led_dict['alignment'] = child.alignment()
			led_dict['function'] = child.property('function')
			# set old object function to none so the hal pin is not duplicated
			child.setProperty('function', 'None')

			new_led = LEDTextLabel(**led_dict)
			new_led.setProperty('function', led_dict['function'])
			new_led.setProperty('pin_name', led_dict['pin_name'])

			layout = child.parent().layout()
			if layout is not None:
				child_layout = find_widget_layout(layout, child)
				if child_layout is not None:
					child_layout.replaceWidget(child, new_led)
			else: # widget is not in a layout
				geometry = child.geometry()
				child_parent = child.parent()
				new_led.setParent(child_parent)
				new_led.setGeometry(geometry)

			child.deleteLater()
			gc.collect()
			new_led.setObjectName(led_dict['name'])
			setattr(parent, led_dict['name'], new_led) # give the new label the old name
			parent.hal_led_text_labels[led_dict['name']] = child.property('pin_name')

def setup_hal_led_labels(parent):
	parent.hal_led_labels = {}
	for child in parent.findChildren(QLabel):
		if isdeleted(child):
			continue

		if child.property('function') == 'hal_led_label':
			if not validate_pin_name(parent, child):
				continue

			led_dict = {}
			led_dict['name'] = child.objectName()
			led_dict['text'] = child.text()
			led_dict['diameter'] = child.property('led_diameter') or parent.led_diameter
			led_dict['top_offset'] = child.property('led_top_offset') or parent.led_top_offset
			led_dict['right_offset'] = child.property('led_right_offset') or parent.led_right_offset
			led_dict['on_color'] = child.property('led_on_color') or parent.led_on_color
			led_dict['off_color'] = child.property('led_off_color') or parent.led_off_color
			led_dict['function'] = child.property('function')
			# set old object function to none so the hal pin is not duplicated
			child.setProperty('function', 'none')
			led_dict['pin_name'] = child.property('pin_name')

			new_label = IndicatorLabel(**led_dict)
			new_label.setProperty('function', led_dict['function'])
			new_label.setProperty('pin_name', led_dict['pin_name'])

			layout = child.parent().layout()
			if layout is not None:
				child_layout = find_widget_layout(layout, child)
				if child_layout is not None:
					child_layout.replaceWidget(child, new_label)
			else: # widget is not in a layout
				geometry = child.geometry()
				child_parent = child.parent()
				new_label.setParent(child_parent)
				new_label.setGeometry(geometry)

			# copy style from old label to new label
			new_label.setAlignment(child.alignment())
			new_label.setSizePolicy(child.sizePolicy())
			new_label.setFrameShape(child.frameShape())
			new_label.setFrameShadow(child.frameShadow())
			new_label.setFont(child.font())

			child.deleteLater()
			gc.collect()
			new_label.setObjectName(led_dict['name'])
			setattr(parent, led_dict['name'], new_label) # give the new label the old name
			parent.hal_led_labels[led_dict['name']] = led_dict['pin_name']

def setup_hal_led_buttons(parent):
	##### HAL LED QPushButtons #####
	# find led buttons and get all properties
	for child in parent.findChildren(QPushButton):
		if isdeleted(child):
			continue
		if child.property('function') == 'hal_led_button':
			obj_name = child.objectName()
			pin_name = child.property('pin_name')
			confirm = child.property('confirm')

			if confirm and not child.isCheckable():
				title = 'Configuration Error'
				msg = ('Confirm only works with a QPushButton set to checkable. '
				f'The {obj_name} QPushButton with the text of {child.text()} '
				'will not use the confirm option.')
				info = 'Set the QPushButton to checkable.'
				dialogs.error_msg_ok(parent, title, msg, info)
				continue

			if not validate_pin_name(parent, child):
				continue

			led_dict = {}
			led_dict['name'] = child.objectName()
			led_dict['text'] = child.text()
			skip_names = ['diameter', 'right_offset', 'top_offset', 'on_color', 'off_color']
			# get dynamic properties that are not specific to led
			for prop_name_bytes in child.dynamicPropertyNames():
				prop_name = prop_name_bytes.data().decode('utf-8')
				prop_value = child.property(prop_name)
				if prop_name not in skip_names: # add other properties not specific to led
					led_dict[prop_name] = prop_value
			led_dict['diameter'] = child.property('led_diameter') or parent.led_diameter
			led_dict['right_offset'] = child.property('led_right_offset') or parent.led_right_offset
			led_dict['top_offset'] = child.property('led_top_offset') or parent.led_top_offset
			led_dict['on_color'] = child.property('led_on_color') or parent.led_on_color
			led_dict['off_color'] = child.property('led_off_color') or parent.led_off_color
			new_button = LEDButton(**led_dict)

			# copy style from old button to new button
			new_button.setFont(child.font())
			new_button.setSizePolicy(child.sizePolicy())
			new_button.setMinimumSize(child.minimumSize())
			new_button.setMaximumSize(child.maximumSize())
			new_button.setStyleSheet(child.styleSheet())
			new_button.setCheckable(child.isCheckable())

			layout = child.parent().layout()
			if layout is not None:
				child_layout = find_widget_layout(layout, child)
				if child_layout is not None:
					child_layout.replaceWidget(child, new_button)
			else: # widget is not in a layout
				geometry = child.geometry()
				child_parent = child.parent()
				new_button.setParent(child_parent)
				new_button.setGeometry(geometry)

			# copy dynamic properties
			for prop_name_bytearray in child.dynamicPropertyNames():
				prop_name = prop_name_bytearray.data().decode('utf-8')
				prop_value = child.property(prop_name)
				# Set the property on the new button
				new_button.setProperty(prop_name, prop_value)

			child.deleteLater()
			gc.collect()
			new_button.setObjectName(led_dict['name'])
			setattr(parent, led_dict['name'], new_button) # give the new button the old name

	##### LED Indicator QPushButton #####
	# Control Button with a LED in the upper right corner, Bool=led_indicator
	led_prop_map = {
		'led_diameter': ('diameter', parent.led_diameter, float),
		'led_right_offset': ('right_offset', parent.led_right_offset, float),
		'led_top_offset': ('top_offset', parent.led_top_offset, float),
		'led_on_color': ('on_color', parent.led_on_color, QColor),
		'led_off_color': ('off_color', parent.led_off_color, QColor),
	}
	reserved_keys = {'name', 'text', 'led_indicator', *led_prop_map.keys()}

	for child in parent.findChildren(QPushButton):
		if isdeleted(child):
			continue

		if child.property('led_indicator'):
			btn_dict = {
				'name': child.objectName(),
				'text': child.text(),
			}

			# get dynamic properties that are not specific to led
			for prop_name_bytes in child.dynamicPropertyNames():
				prop_name = prop_name_bytes.data().decode('utf-8')
				if prop_name not in reserved_keys:
					btn_dict[prop_name] = child.property(prop_name)

			# preserve 0 values by checking "is not None" instead of "or"
			for qt_prop, (kwarg_key, default_val, cast) in led_prop_map.items():
				val = child.property(qt_prop)
				btn_dict[kwarg_key] = cast(val if val is not None else default_val)

			new_button = IndicatorButton(**btn_dict)

			layout = child.parent().layout()
			if layout is not None:
				child_layout = find_widget_layout(layout, child)
				if child_layout is not None:
					child_layout.replaceWidget(child, new_button)
			else: # widget is not in a layout
				geometry = child.geometry()
				child_parent = child.parent()
				new_button.setParent(child_parent)
				new_button.setGeometry(geometry)

			# copy dynamic properties
			for prop_name_bytearray in child.dynamicPropertyNames():
				prop_name = prop_name_bytearray.data().decode('utf-8')
				new_button.setProperty(prop_name, child.property(prop_name))

			# copy style from old button to new button
			new_button.setFont(child.font())
			new_button.setSizePolicy(child.sizePolicy())
			new_button.setMinimumSize(child.minimumSize())
			new_button.setMaximumSize(child.maximumSize())
			new_button.setStyleSheet(child.styleSheet())
			new_button.setCheckable(child.isCheckable())

			child.deleteLater()
			gc.collect()
			new_button.setObjectName(btn_dict['name'])
			setattr(parent, btn_dict['name'], new_button)

'''
from this point on use parent.child_names to get the widgets because the LED
widgets are no longer QPushButton but led.LEDButton for example
'''
def find_children(parent): # get the object names of all widgets
	# Initialize child names list
	parent.child_names = []

	# 1. Collect named QWidgets
	for child in parent.findChildren(QWidget):
		if child.objectName():
			parent.child_names.append(child.objectName())

	# 2. Collect named QMenus
	for menu in parent.findChildren(QMenu):
		if menu.objectName():
			parent.child_names.append(menu.objectName())

	# 3. Handle QActions and Toolbar dynamic assignment
	for action in parent.findChildren(QAction):
		action_name = action.objectName()
		if action_name:
			parent.child_names.append(action_name)

		# Process toolbar widgets associated with actions
		if 'toolBar' in parent.child_names:
			widget = parent.toolBar.widgetForAction(action)
			if widget is not None:
				# Generate dynamic name (e.g., stripping 'action' prefix)
				clean_name = action_name[6:].replace(" ", "_") if len(action_name) > 6 else action_name
				widget_name = f'flex_{clean_name}'

				# Assign object name and class attribute
				widget.setObjectName(widget_name)
				setattr(parent, widget_name, widget)
				parent.child_names.append(widget_name)

def setup_menus(parent):
	menus = parent.findChildren(QMenu)
	parent.shortcuts = []
	for menu in menus:
		menu_list = menu.actions()
		for index, action in enumerate(menu_list):
			if action.objectName() == 'actionOpen':
				if index + 1 < len(menu_list):
					parent.menuRecent = QMenu('Recent', parent)
					parent.menuRecent.setObjectName('menuRecent')
					parent.child_names.append('menuRecent')
					parent.menuFile.insertMenu(menu_list[index + 1], parent.menuRecent)
					# if any files have been opened add them
					keys = parent.settings.allKeys()
					for key in keys:
						if key.startswith('recent_files'):
							path = parent.settings.value(key)
							name = os.path.basename(path)
							a = parent.menuRecent.addAction(name)
							a.triggered.connect(partial(getattr(actions, 'load_file'), parent, path))

			elif action.objectName() == 'actionHoming': # add homing actions
				action.setMenu(QMenu('Homing', parent))
				parent.child_names.append('actionHoming')

				# add Home All if the home sequence is set for all axes homey
				if utilities.home_all_check(parent):
					setattr(parent, 'actionHome_All', QAction('Home All', parent))
					getattr(parent, 'actionHome_All').setObjectName('actionHome_all')
					action.menu().addAction(getattr(parent, 'actionHome_All'))
					parent.child_names.append('actionHome_All')
					getattr(parent,'actionHome_All').triggered.connect(partial(commands.home_all, parent))

				# add Home menu item for each axis
				for i, axis in enumerate(parent.axis_letters):
					setattr(parent, f'actionHome_{i}', QAction(f'Home {axis}', parent))
					getattr(parent, f'actionHome_{i}').setObjectName(f'actionHome_{i}')
					action.menu().addAction(getattr(parent, f'actionHome_{i}'))
					parent.child_names.append(f'actionHome_{i}')
					getattr(parent, f'actionHome_{i}').triggered.connect(partial(commands.home, parent))

			# add the unhoming menu items
			elif action.objectName() == 'actionUnhoming':
				action.setMenu(QMenu('Unhoming', parent))
				setattr(parent, 'actionUnhome_All', QAction('Unhome All', parent))
				getattr(parent, 'actionUnhome_All').setObjectName('actionUnhome_All')
				action.menu().addAction(getattr(parent, 'actionUnhome_All'))
				getattr(parent,'actionUnhome_All').triggered.connect(partial(commands.unhome_all, parent))

				for i, axis in enumerate(parent.axis_letters):
					setattr(parent, f'actionUnhome_{i}', QAction(f'Unhome {axis}', parent))
					getattr(parent, f'actionUnhome_{i}').setObjectName(f'actionUnhome_{i}')
					action.menu().addAction(getattr(parent, f'actionUnhome_{i}'))
					parent.child_names.append(f'actionUnhome_{i}')
					getattr(parent, f'actionUnhome_{i}').triggered.connect(partial(commands.unhome, parent))

			elif action.objectName() == 'actionClear_Offsets':
				action.setMenu(QMenu('Clear Offsets', parent))
				cs = ['Current', 'G54', 'G55', 'G56', 'G57', 'G58', 'G59', 'G59.1',
				'G59.2', 'G59.3', 'G92', 'Rotation']
				for i, item in enumerate(cs):
					setattr(parent, f'actionClear_{i}', QAction(f'Clear {item}', parent))
					getattr(parent, f'actionClear_{i}').setObjectName(f'actionClear_{i}')
					action.menu().addAction(getattr(parent, f'actionClear_{i}'))
					getattr(parent, f'actionClear_{i}').triggered.connect(partial(commands.clear_cs, parent))

			if len(action.shortcut().toString()) > 0: # collect shortcuts for quick reference
				parent.shortcuts.append(f'{action.text()}\t{action.shortcut().toString()}')

def setup_actions(parent): # setup menu actions
	actions_dict = {
		'actionOpen': 'action_open',
		'actionEdit': 'action_edit',
		'actionReload': 'action_reload',
		'actionEdit_Tool_Table': 'action_edit_tool_table',
		'actionReload_Tool_Table': 'action_reload_tool_table',
		'actionLadder_Editor': 'action_ladder_editor',
		'actionQuit': 'action_quit',
		'actionE_Stop': 'action_estop',
		'actionPower': 'action_power',
		'actionRun': 'action_run',
		'actionRun_From_Line': 'action_run_from_line',
		'actionStep': 'action_step',
		'actionPause': 'action_pause',
		'actionResume': 'action_resume',
		'actionStop': 'action_stop',
		'actionSave_MDI': 'action_save_mdi',
		'actionClear_MDI_History': 'action_clear_mdi',
		'actionCopy_MDI_History': 'action_copy_mdi',
		'actionOverlay': 'action_toggle_overlay',
		'actionShow_HAL': 'action_show_hal',
		'actionHAL_Meter': 'action_hal_meter',
		'actionHAL_Scope': 'action_hal_scope',
		'actionAbout': 'action_about',
		'actionQuick_Reference': 'action_quick_reference',
		'actionClear_Live_Plot': 'action_clear_live_plot'}

	# if an action is found connect it to the function
	for key, value in actions_dict.items():
		if key in parent.child_names:
			getattr(parent, f'{key}').triggered.connect(partial(getattr(actions, f'{value}'), parent))

	save_actions = {'actionSave': 'action_save', 'actionSave_As': 'action_save_as'}

	for key, value in save_actions.items():
		if key in parent.child_names:
			if 'gcode_pte' in parent.child_names:
				getattr(parent, key).triggered.connect(partial(getattr(actions, value), parent))
			else:
				getattr(parent, key).setEnabled(False)
				title = 'Configuration Error'
				msg = (f'The {getattr(parent, key).text()} requires the "gcode_pte" '
				'Plain Text Edit.')
				info = f'The {getattr(parent, key).text()} Menu Item will be disabled!'
				dialogs.error_msg_ok(parent, title, msg, info)

	# special check for MDI
	if 'mdi_history_lw' in parent.child_names:
		if 'actionClear_MDI_History' in parent.child_names:
			parent.actionClear_MDI_History.setEnabled(False)
		if 'actionCopy_MDI_History' in parent.child_names:
			parent.actionCopy_MDI_History.setEnabled(False)

def update_check(parent):
	if 'feedrate_lb' in parent.child_names:
		title = 'Object Name Changed'
		msg = ('The Feed Override Percent Label object name "feedrate_lb" has been '
		'changed to "feed_override_lb". Change the object name in the ui file.')
		info = 'The label will be disabled and will not function.'
		dialogs.error_msg_ok(parent, title, msg, info)
		parent.feedrate_lb.setEnabled(False)
		parent.feedrate_lb.setText('Error!')

def setup_enables(parent):

	# power controls
	for item in ['power_pb', 'actionPower']:
		if item in parent.child_names:
			parent.power_controls.append(item)

	# run controls
	for item in ['run_pb', 'actionRun', 'run_from_line_pb', 'actionRun_From_Line']:
		if item in parent.child_names:
			parent.run_controls.append(item)

	# step controls
	for item in ['step_pb', 'actionStep']:
		if item in parent.child_names:
			parent.step_controls.append(item)

	# pause controls
	for item in ['pause_pb', 'actionPause']:
		if item in parent.child_names:
			parent.pause_controls.append(item)

	# resume controls
	for item in ['resume_pb', 'actionResume']:
		if item in parent.child_names:
			parent.resume_controls.append(item)

	# jog controls
	for item in ['jog_selected_plus', 'jog_selected_minus']:
		if item in parent.child_names:
			parent.jog_controls.append(item)

	for i in range(9):
		if f'jog_plus_pb_{i}' in parent.child_names:
			parent.jog_controls.append(f'jog_plus_pb_{i}')
		if f'jog_minus_pb_{i}' in parent.child_names:
			parent.jog_controls.append(f'jog_minus_pb_{i}')

	# file open controls
	for item in ['open_pb', 'actionOpen', 'menuRecent']:
		if item in parent.child_names:
			parent.file_open_controls.append(item)

	# file open buttons
	for child in parent.findChildren(QPushButton):
		if child.property('function') == 'load_file':
			child.clicked.connect(partial(actions.load_file, parent))
			parent.file_open_controls.append(child.objectName())

	# file save controls
	if 'gcode_pte' in parent.child_names:
		for item in ['save_pb', 'actionSave', 'save_as_pb', 'actionSave_As']:
			if item in parent.child_names:
				parent.file_save_controls.append(item)

	# file edit controls
	for item in ['edit_pb', 'actionEdit', 'reload_pb', 'actionReload']:
		if item in parent.child_names:
			parent.file_edit_controls.append(item)

	# coolant controls
	for item in ['flood_pb', 'mist_pb']:
		if item in parent.child_names:
			parent.coolant_controls.append(item)

	# tool table controls
	for item in ['edit_tool_table_pb', 'reload_tool_table_pb',
	'actionEdit_Tool_Table', 'actionReload_Tool_Table']:
		if item in parent.child_names:
			parent.tool_table_controls.append(item)

	# classic ladder
	for item in ['edit_ladder_pb', 'actionLadder_Editor']:
		if item in parent.child_names:
			if hal.component_exists("classicladder_rt"):
				parent.ladder_editor_control.append(item)
			else:
				title = 'Configuration Error'
				msg = (f'The Classic Ladder control "{item}" was found but Classic '
				'Ladder is not loaded.')
				info = f'The "{item}" will be disabled!'
				dialogs.error_msg_ok(parent, title, msg, info)
				getattr(parent, item).setEnabled(False)

	# home controls
	for item in ['home_all_pb', 'actionHoming', 'actionHome_All']:
		if item in parent.child_names:
			parent.home_controls.append(item)

	for joint in range(parent.joints):
		if f'home_pb_{joint}' in parent.child_names:
			parent.home_controls.append(f'home_pb_{joint}')
		if f'actionHome_{joint}' in parent.child_names:
			parent.home_controls.append(f'actionHome_{joint}')

	# unhome controls
	for item in ['unhome_all_pb', 'actionUnhoming', 'actionUnhome_All']:
		if item in parent.child_names:
			parent.unhome_controls.append(item)

	for joint in range(parent.joints):
		if f'unhome_pb_{joint}' in parent.child_names:
			parent.unhome_controls.append(f'unhome_pb_{joint}')
		if f'actionUnhome_{joint}' in parent.child_names:
			parent.unhome_controls.append(f'actionUnhome_{joint}')

	# coordinate system controls
	for i in range(1, 10):
		if f'change_cs_{i}' in parent.child_names:
			parent.coordinate_system_controls.append(f'change_cs_{i}')
	for i in range(12):
		if f'clear_coord_{i}' in parent.child_names:
			parent.coordinate_system_controls.append(f'clear_coord_{i}')
	if 'actionClear_Offsets' in parent.child_names:
		parent.coordinate_system_controls.append('actionClear_Offsets')
	for i in range(12):
		if f'actionClear_{i}' in parent.child_names:
			parent.coordinate_system_controls.append(f'actionClear_{i}')

def setup_buttons(parent): # connect buttons to functions
	if 'estop_pb' in parent.child_names:
		parent.estop_pb.toggled.connect(partial(actions.action_estop, parent))
		parent.estop_pb.setCheckable(True)

		off_text = parent.estop_pb.property('off_text')
		if off_text is not None:
			parent.state_estop_names['estop_pb'] = off_text

		on_text = parent.estop_pb.property('on_text')
		if on_text is not None:
			parent.state_estop_reset_names['estop_pb'] = on_text

	if 'power_pb' in parent.child_names:
		parent.power_pb.toggled.connect(partial(actions.action_power, parent))
		parent.power_pb.setCheckable(True)

		on_text = parent.power_pb.property('on_text')
		if on_text is not None:
			parent.state_on_names['power_pb'] = on_text

		off_text = parent.power_pb.property('off_text')
		if off_text is not None:
			parent.state_estop_names['power_pb'] = off_text

		on_text = parent.power_pb.property('on_text')
		if on_text is not None:
			parent.state_on_names['power_pb'] = on_text

	if 'manual_mode_pb' in parent.child_names:
		title = 'Depreciated Control'
		msg = ('The manual_mode_pb is no longer used. This was only used for '
		'testing in the early days.')
		info = 'The button will be disabled'
		dialogs.error_msg_ok(parent, title, msg, info)
		parent.manual_mode_pb.setEnabled(False)
		parent.manual_mode_pb.setText('Error!')

	command_buttons = {
	'abort_pb': 'abort', 'home_all_pb': 'home_all', 'unhome_all_pb': 'unhome_all'
	}
	for i in range(9):
		command_buttons[f'home_pb_{i}'] = 'home'
		command_buttons[f'unhome_pb_{i}'] = 'unhome'

	for key, value in command_buttons.items():
		if key in parent.child_names:
			getattr(parent, key).clicked.connect(partial(getattr(commands, value), parent))

	action_buttons = {
	'run_pb': 'action_run',
	'run_from_line_pb': 'action_run_from_line',
	'step_pb': 'action_step',
	'pause_pb': 'action_pause',
	'resume_pb': 'action_resume',
	'stop_pb': 'action_stop',
	'open_pb': 'action_open',
	'edit_pb': 'action_edit',
	'reload_pb': 'action_reload',
	'edit_tool_table_pb': 'action_edit_tool_table',
	'edit_ladder_pb': 'action_ladder_editor',
	'reload_tool_table_pb': 'action_reload_tool_table',
	'quit_pb': 'action_quit',
	'show_hal_pb': 'action_show_hal',
	'hal_meter_pb': 'action_hal_meter',
	'hal_scope_pb': 'action_hal_scope',
	'about_pb': 'action_about',
	'quick_reference_pb': 'action_quick_reference'
	}

	for key, value in action_buttons.items():
		if key in parent.child_names:
			getattr(parent, key).clicked.connect(partial(getattr(actions, value), parent))

	save_buttons = {'save_pb': 'action_save', 'save_as_pb': 'action_save_as'}

	for key, value in save_buttons.items():
		if key in parent.child_names:
			if 'gcode_pte' in parent.child_names:
				getattr(parent, key).clicked.connect(partial(getattr(actions, value), parent))
			else:
				getattr(parent, key).setEnabled(False)
				title = 'Configuration Error'
				msg = ('File Save controls require the "gcode_pte" Plain Text Edit.')
				info = f'The File Save control {key} will be disabled!'
				dialogs.error_msg_ok(parent, title, msg, info)

	mdi_history_buttons = {
	'clear_mdi_history_pb': 'action_clear_mdi',
	'copy_mdi_history_pb': 'action_copy_mdi',
	'save_mdi_history_pb': 'action_save_mdi',
	}

	for key, value in mdi_history_buttons.items():
		if key in parent.child_names:
			if 'mdi_history_lw' in parent.child_names:
				getattr(parent, key).clicked.connect(partial(getattr(actions, value), parent))
			else:
				title = 'Configuration Error'
				msg = (f'The "{key}" button was found but the "mdi_history_lw" was not '
				'found.')
				info = f'The {key}" button will be disabled!'
				dialogs.error_msg_ok(parent, title, msg, info)
				getattr(parent, key).setEnabled(False)

	if 'errors_pte' in parent.child_names:
		if 'clear_errors_pb' in parent.child_names:
			parent.clear_errors_pb.clicked.connect(partial(utilities.clear_errors, parent))

		if 'copy_errors_pb' in parent.child_names:
			parent.copy_errors_pb.clicked.connect(partial(utilities.copy_errors, parent))

	if 'clear_info_pb' in parent.child_names:
		if 'info_pte' in parent.child_names:
			parent.clear_info_pb.clicked.connect(partial(utilities.clear_info, parent))

	# touch off coordinate system combo box
	if 'touchoff_system_cb' in parent.child_names:
		parent.touchoff_system_cb.setView(QListView())
		coordinate_systems = {'Current': 0, 'G54': 1, 'G55': 2, 'G56': 3, 'G57': 4,
			'G58': 5, 'G59': 6, 'G59.1': 7, 'G59.2': 8, 'G59.3': 9}
		for key, value in coordinate_systems.items():
			parent.touchoff_system_cb.addItem(key, value)

	# change coordinate system buttons
	for i in range(1, 10):
		name = f'change_cs_{i}'
		if name in parent.child_names:
			button = getattr(parent, name)
			button.clicked.connect(partial(commands.change_cs, parent))
			#parent.program_running_disabled.append(name)

	# Clear coordinate system buttons
	for i in range(12):
		name = f'clear_coord_{i}'
		if name in parent.child_names:
			button = getattr(parent, name)
			button.clicked.connect(partial(commands.clear_cs, parent))
			#parent.program_running_disabled.append(name)

	checkable_buttons = {'flood_pb': 'flood_toggle', 'mist_pb': 'mist_toggle',
		'optional_stop_pb': 'optional_stop_toggle',
		'block_delete_pb': 'block_delete_toggle',
		'feed_override_pb': 'feed_override_toggle',
	}

	for key, value in checkable_buttons.items():
		if key in parent.child_names: # make sure checkable is set to true
			if not getattr(parent, key).isCheckable():
				getattr(parent, key).setCheckable(True)
			getattr(parent, key).clicked.connect(partial(getattr(commands, value), parent))

	# set the button checked states
	if 'feed_override_pb' in parent.child_names:
		parent.feed_override_pb.setChecked(parent.status.feed_override_enabled)

	# clear axis offset button setup
	for axis in AXES:
		name = f'clear_{axis}_pb'
		if name in parent.child_names:
			button = getattr(parent, name)
			button.clicked.connect(partial(commands.clear_axis_offset, parent, axis.upper()))

	# override preset buttons
	for item in parent.child_names:
		if item.startswith('feed_percent_'):
			button = getattr(parent, item)
			value = item.split('_')[-1]
			if utilities.is_int(value):
				button.clicked.connect(partial(commands.feed_override_preset, parent))
			else:
				title = 'Object Name Error'
				msg = (f'The button named "{item}" with the button text of '
				f'"{button.text()}" the value "{value}" did not evaluate to an integer')
				info = 'The button will be disabled.'
				dialogs.error_msg_ok(parent, title, msg, info)
				button.setText('Error!')
				getattr(parent, item).setEnabled(False)

		elif item.startswith('rapid_percent_'):
			button = getattr(parent, item)
			value = item.split('_')[-1]
			if utilities.is_int(value):
				if int(value) <= 100:
					button.clicked.connect(partial(commands.rapid_override_preset, parent))
				else:
					title = 'Object Name Error'
					msg = (f'The button named "{item}" with the button text of '
					f'"{button.text()}". The value "{value}" is higher than the maximum '
					'of 100')
					info = 'The button will be disabled.'
					dialogs.error_msg_ok(parent, title, msg, info)
					button.setText('Error!')
					getattr(parent, item).setEnabled(False)
			else:
				title = 'Object Name Error'
				msg = (f'The button named "{item}" with the button text of '
				f'"{button.text()}" the value "{value}" did not evaluate to an integer')
				info = 'The button will be disabled.'
				dialogs.error_msg_ok(parent, title, msg, info)
				button.setText('Error!')
				getattr(parent, item).setEnabled(False)

	# nc code search
	if 'search_pb' in parent.child_names:
		parent.search_pb.clicked.connect(partial(dialogs.find, parent))

	# flashing buttons
	parent.flashing_buttons = []
	for child in parent.findChildren(QPushButton):
		if isdeleted(child): # check if the QPushButton has been deleted
			continue
		if child.property('flash_state') in ['checked', 'unchecked']:
			if child.isCheckable():
				parent.flashing_buttons.append(child.objectName())
			else:
				title = 'Configuration Error'
				msg = (f'The flashing button named "{child.objectName()}" with the text '
				f'of "{child.text()}" is not set to checkable.')
				info = 'This button will not flash.'
				dialogs.error_msg_ok(parent, title, msg, info)

def setup_labels(parent):
	parent.axis_labels = {}
	for axis in AXES:
		name = f'axis_lb_{axis}'
		if name in parent.child_names:
			child = getattr(parent, name)
			# Set initial default state
			child.setProperty('homed', False)
			parent.axis_labels[axis] = child

def setup_status_labels(parent):
	parent.stat_dict = {'adaptive_feed_enabled': {0: False, 1: True},
	'motion_mode': {1: 'MODE FREE', 2: 'MODE COORD', 3: 'MODE TELEOP'},
	'exec_state': {1: 'ERROR', 2: 'DONE', 3: 'WAITING FOR MOTION',
		4: 'WAITING FOR MOTION QUEUE', 5: 'WAITING FOR IO',
		7: 'WAITING FOR MOTION AND IO', 8: 'WAITING FOR DELAY',
		9: 'WAITING FOR SYSTEM CMD', 10: 'WAITING FOR SPINDLE ORIENTED',},
	'estop': {0: False, 1: True},
	'flood': {0: 'OFF', 1: 'ON'},
	'mist': {0: 'OFF', 1: 'ON'},
	'g5x_index': {1: 'G54', 2: 'G55', 3: 'G56', 4: 'G57', 5: 'G58', 6: 'G59',
		7: 'G59.1', 8: 'G59.2', 9: 'G59.3'},
	'interp_state': {1: 'IDLE', 2: 'READING',
		3: 'PAUSED', 4: 'WAITING'},
	'interpreter_errcode': {0: 'OK', 1: 'EXIT',
		2: 'EXECUTE FINISH', 3: 'ENDFILE', 4: 'FILE NOT OPEN',
		5: 'ERROR'},
	'kinematics_type': {1: 'IDENTITY', 2: 'FORWARD ONLY',
		3: 'INVERSE ONLY', 4: 'BOTH'},
	'motion_mode': {1: 'MODE FREE', 2: 'MODE COORD', 3: 'MODE TELEOP'},
	'motion_type': {0: 'TYPE NONE', 1: 'TYPE TRAVERSE',
		2: 'TYPE FEED', 3: 'TYPE ARC', 4: 'TYPE TOOLCHANGE',
		5: 'TYPE PROBING', 6: 'TYPE INDEXROTARY'},
	'state': {1: 'DONE', 2: 'EXEC', 3: 'ERROR'},
	'task_mode': {1: 'MANUAL', 2: 'AUTO', 3: 'MDI', },
	'task_state': {1: 'ESTOP', 2: 'ESTOP RESET', 4: 'ON', },
	}

	status_items = ['active_queue', 'actual_position', 'ain', 'aout', 'axis',
	'adaptive_feed_enabled', 'axis_mask', 'block_delete', 'call_level', 'command',
	'current_line', 'debug', 'din', 'echo_serial_number', 'enabled', 'estop',
	'exec_state', 'feed_hold_enabled', 'feed_override_enabled', 'flood',
	'g5x_index', 'g5x_offset', 'homed', 'ini_filename', 'inpos', 'input_timeout',
	'interp_state', 'interpreter_errcode', 'joint', 'joint_actual_position',
	'joint_position', 'joints', 'kinematics_type', 'limit', 'lube', 'lube_level',
	'mist', 'motion_line', 'motion_mode', 'motion_type', 'optional_stop',
	'paused', 'pocket_prepped', 'position', 'probe_tripped', 'probe_val',
	'probed_position', 'probing', 'queue', 'queue_full', 'read_line', 'spindle',
	'spindles', 'state', 'task_mode', 'task_paused', 'task_state',
	'tool_from_pocket', 'tool_offset', 'tool_table']

	# check for status labels in the ui key is label and value is status item
	parent.status_labels = {} # create an empty dictionary
	for item in status_items: # iterate the status items list
		if f'{item}_lb' in parent.child_names: # if the label is found
			if hasattr(parent.status, item):
				parent.status_labels[f'{item}_lb'] = item # add the status and label
			else:
				getattr(parent, f'{item}_lb').setText('Error')
				title = 'Deprecated Status Label'
				msg = (f'The status label "{item}_lb" is no longer supported '
					f'in LinuxCNC {parent.emc_version}.')
				info = f'Please remove "{item}_lb" from your UI file.'
				dialogs.error_msg_ok(parent, title, msg, info)

	# machine status label
	paused = parent.status.paused or parent.status.interp_state == emc.INTERP_PAUSED
	parent.machine_state = [parent.status.task_state, parent.probing, paused, parent.status.task_mode]
	#parent.machine_state = [parent.probing, paused, parent.status.task_mode]

	#parent.machine_state = [parent.probing, parent.status.paused, parent.status.task_mode]
	if 'machine_state_lb' in parent.child_names:
		if parent.status.task_state == emc.STATE_ESTOP:
			parent.machine_state_lb.setText('E-STOP')
		elif parent.status.task_state == emc.STATE_ESTOP_RESET:
			parent.machine_state_lb.setText('POWER OFF')
		elif parent.probing: # probing
			parent.machine_state_lb.setText('PROBING')
		elif paused:
			parent.machine_state_lb.setText('PAUSED')
		else:
			parent.machine_state_lb.setText(f'{TASK_MODES[parent.status.task_mode]}')

	# status exponent labels
	parent.status_exponent_labels = {}
	status_exponent_items = ['acceleration', 'max_acceleration', 'max_velocity']
	for item in status_exponent_items: # iterate the status items list
		if f'{item}_lb' in parent.child_names: # if the label is found
			parent.status_exponent_labels[f'{item}_lb'] = item # label & item

	# status float labels
	parent.status_float_labels = {}
	status_float_items = ['angular_units', 'current_vel',
	'cycle_time', 'delay_left', 'distance_to_go', 'linear_units',
	'rapidrate', 'rotation_xy']

	for item in status_float_items: # iterate the status items list
		if f'{item}_lb' in parent.child_names: # if the label is found
			p = getattr(parent, f'{item}_lb').property('precision')
			p = p if p is not None else parent.default_precision
			parent.status_float_labels[item] = p # item & precision

	# check for joint labels in ui
	# reflects [JOINT_n]BACKLASH. Fails if not in the ini file
	for i in range(parent.joints):
		if f'joint_{i}_backlash_lb' in parent.child_names:
			backlash = parent.inifile.find(f'JOINT_{i}', 'BACKLASH') or False
			if backlash:
				getattr(parent, f'joint_{i}_backlash_lb').setText(backlash)
			else:
				getattr(parent, f'joint_{i}_backlash_lb').setText('N/A')

	joint_items = ['enabled', 'fault', 'ferror_current',
	'ferror_highmark', 'homed', 'homing', 'inpos', 'input', 'jointType',
	'max_ferror', 'max_hard_limit', 'max_position_limit', 'max_soft_limit',
	'min_ferror', 'min_hard_limit', 'min_position_limit', 'min_soft_limit',
	'output', 'override_limits']

	parent.status_joints = {} # create an empty dictionary
	for i in range(parent.joints):
		for item in joint_items:
			if f'joint_{i}_{item}_lb' in parent.child_names:
				parent.status_joints[f'joint_{i}_{item}_lb'] = item

	# joint float labels key is item value is [joint, precision]
	# joint[1]["homed"]
	joint_number_items = ['units', 'velocity']
	parent.status_joint_prec = {}
	for i in range(parent.joints):
		for item in joint_number_items:
			if f'joint_{i}_{item}_lb' in parent.child_names: # if the label is found
				p = getattr(parent, f'joint_{i}_{item}_lb').property('precision')
				p = p if p is not None else parent.default_precision
				parent.status_joint_prec[item] = [i, p] # add the label, tuple position & precision

	parent.status_position = {} # create an empty dictionary
	for i, axis in enumerate(AXES):
		label = f'actual_lb_{axis}'
		if label in parent.child_names:
			p = getattr(parent, label).property('precision')
			p = p if p is not None else parent.default_precision
			parent.status_position[f'{label}'] = [i, p] # label , joint & precision

	# DRO labels
	parent.status_dro = {} # create an empty dictionary
	for i, axis in enumerate(AXES):
		label = f'dro_lb_{axis}'
		if label in parent.child_names:
			p = getattr(parent, label).property('precision')
			p = p if p is not None else parent.default_precision
			parent.status_dro[f'{label}'] = [i, p] # add the label, tuple position & precision

	# G5x Offset Labels
	parent.status_g5x_offset = {} # create an empty dictionary
	for i, axis in enumerate(AXES):
		label = f'g5x_lb_{axis}'
		if label in parent.child_names:
			p = getattr(parent, label).property('precision')
			p = p if p is not None else parent.default_precision
			parent.status_g5x_offset[f'{label}'] = [i, p] # add the label, tuple position & precision

	# G92 Offset Labels
	parent.status_g92 = {} # create an empty dictionary
	for i, axis in enumerate(AXES):
		label = f'g92_lb_{axis}'
		if label in parent.child_names:
			p = getattr(parent, label).property('precision')
			p = p if p is not None else parent.default_precision
			parent.status_g92[f'{label}'] = [i, p] # add the label, tuple position & precision

	# Distance to Go Labels
	parent.status_dtg = {} # create an empty dictionary
	for i, axis in enumerate(AXES):
		label = f'dtg_lb_{axis}'
		if label in parent.child_names:
			p = getattr(parent, label).property('precision')
			p = p if p is not None else parent.default_precision
			parent.status_dtg[f'{label}'] = [i, p] # add the label, tuple position & precision

	parent.status_axes = {} # create an empty dictionary
	for i in range(parent.axis_count):
		for item in ['max_position_limit', 'min_position_limit', 'velocity']:
			label = f'axis_{i}_{item}_lb'
			if label in parent.child_names:
				p = getattr(parent, label).property('precision')
				p = p if p is not None else parent.default_precision
				parent.status_axes[label] = [i, item, p] # axis, status item, precision

	# two joint velocity
	if 'two_vel_lb' in parent.child_names:
		title = 'Configuration Error'
		msg = ('The "two_vel_lb" label is depreciated. See the  Velocity Labels '
		'section of the Labels Documents for correct configuration.')
		info = 'The label will not function!'
		dialogs.error_msg_ok(parent, title, msg, info)
		parent.two_vel_lb.setText('Error!')
		parent.two_vel_lb.setEnabled(False)

	parent.two_vel = {}

	for child in parent.findChildren(QLabel):
		if child.property('function') == 'two_joint_velocity':
			obj_name = child.objectName()
			joint_0 = child.property('joint_0')
			joint_1 = child.property('joint_1')

			if not isinstance(joint_0, int):
				title = 'Configuration Error'
				msg = (f'The two joint velocity label {obj_name} "joint_0" property '
				'is missing or not an integer type. See the Velocity Labels section of '
				'the Labels Documents for correct configuration.')
				info = 'The label will not function!'
				dialogs.error_msg_ok(parent, title, msg, info)
				child.setText('Error!')
				child.setEnabled(False)
				continue

			if not isinstance(joint_1, int):
				title = 'Configuration Error'
				msg = (f'The two joint velocity label {obj_name} "joint_1" property '
				'is missing or not an integer type. See the Velocity Labels section of '
				'the Labels Documents for correct configuration.')
				info = 'The label will not function!'
				dialogs.error_msg_ok(parent, title, msg, info)
				child.setText('Error!')
				child.setEnabled(False)
				continue

			if len(set([joint_0, joint_1])) != 2:
				title = 'Configuration Error'
				msg = (f'The two joint velocity label {obj_name} the joints are not '
				'unique. See the Velocity Labels section of the Labels Documents for '
				'correct configuration.')
				info = 'The label will not function!'
				dialogs.error_msg_ok(parent, title, msg, info)
				child.setText('Error!')
				child.setEnabled(False)
				continue

			p = child.property('precision')
			p = p if p is not None else parent.default_precision
			parent.two_vel[obj_name] = [joint_0, joint_1, p]

	# three joint velocity
	if 'three_vel_lb' in parent.child_names:
		title = 'Configuration Error'
		msg = ('The "three_vel_lb" label is depreciated. See the  Velocity Labels '
		'section of the Labels Documents for correct configuration.')
		info = 'The label will not function!'
		dialogs.error_msg_ok(parent, title, msg, info)
		parent.three_vel_lb.setText('Error!')
		parent.three_vel_lb.setEnabled(False)

	parent.three_vel = {}

	for child in parent.findChildren(QLabel):
		if child.property('function') == 'three_joint_velocity':
			obj_name = child.objectName()
			joint_0 = child.property('joint_0')
			joint_1 = child.property('joint_1')
			joint_2 = child.property('joint_2')

			if not isinstance(joint_0, int):
				title = 'Configuration Error'
				msg = (f'The three joint velocity label {obj_name} "joint_0" property '
				'is missing or not an integer type. See the Velocity Labels section of '
				'the Labels Documents for correct configuration.')
				info = 'The label will not function!'
				dialogs.error_msg_ok(parent, title, msg, info)
				child.setText('Error!')
				child.setEnabled(False)
				continue

			if not isinstance(joint_1, int):
				title = 'Configuration Error'
				msg = (f'The three joint velocity label {obj_name} "joint_1" property '
				'is missing or not an integer type. See the Velocity Labels section of '
				'the Labels Documents for correct configuration.')
				info = 'The label will not function!'
				dialogs.error_msg_ok(parent, title, msg, info)
				child.setText('Error!')
				child.setEnabled(False)
				continue

			if not isinstance(joint_2, int):
				title = 'Configuration Error'
				msg = (f'The three joint velocity label {obj_name} "joint_2" property '
				'is missing or not an integer type. See the Velocity Labels section of '
				'the Labels Documents for correct configuration.')
				info = 'The label will not function!'
				dialogs.error_msg_ok(parent, title, msg, info)
				child.setText('Error!')
				child.setEnabled(False)
				continue

			if len(set([joint_0, joint_1, joint_2])) != 3:
				title = 'Configuration Error'
				msg = (f'The three joint velocity label "{obj_name}" the joints are '
				'not unique. See the Velocity Labels section of the Labels Documents '
				'for the correct configuration.')
				info = 'The label will not function!'
				dialogs.error_msg_ok(parent, title, msg, info)
				child.setText('Error!')
				child.setEnabled(False)
				continue

			p = child.property('precision')
			p = p if p is not None else parent.default_precision
			parent.three_vel[obj_name] = [joint_0, joint_1, joint_2, p]

	# joint velocity joint_velocity_n_lb parent.status.joint[0]['velocity']
	parent.joint_vel_sec = {}
	for i in range(parent.status.joints):
		if f'joint_{i}_vel_sec_lb' in parent.child_names: # if the label is found
			p = getattr(parent, f'joint_{i}_vel_sec_lb').property('precision')
			p = p if p is not None else parent.default_precision
			parent.joint_vel_sec[f'joint_{i}_vel_sec_lb'] = [i, p] # add the label, tuple position & precision

	# joint[0]['velocity'] joint_0_vel_min_lb
	parent.joint_vel_min = {}
	for i in range(parent.status.joints):
		if f'joint_{i}_vel_min_lb' in parent.child_names: # if the label is found
			p = getattr(parent, f'joint_{i}_vel_min_lb').property('precision')
			p = p if p is not None else parent.default_precision
			parent.joint_vel_min[f'joint_{i}_vel_min_lb'] = [i, p] # add the label, tuple position & precision

	override_items = {'feed_override_lb': 'feedrate' , 'rapid_override_lb': 'rapidrate'}

	parent.overrides = {}
	for key, value in override_items.items():
		if key in parent.child_names:
			parent.overrides[key] = value

	# Digital I/0
	parent.status_dio = {}
	for i in range(parent.dio):
		for item in ['din', 'dout']:
			label = f'{item}_{i}_lb'
			if label in parent.child_names:
				parent.status_dio[label] = [item, i] # add label and stat
				parent.stat_dict[f'{item}[{i}]'] = {0: False, 1: True}

	# Analog I/O
	parent.status_aio = {}
	for i in range(parent.aio):
		for item in ['ain', 'aout']:
			label = f'{item}_{i}_lb'
			if label in parent.child_names:
				p = getattr(parent, f'{item}_{i}_lb').property('precision')
				p = p if p is not None else parent.default_precision
				parent.status_aio[label] = [item, i, p] # add label, stat and precision

	# check for tool table labels in the ui , 'comment'
	# id and orientation are integers and the rest are floats
	parent.current_tool = {}
	if 'tool_in_spindle_lb' in parent.child_names:
		parent.current_tool['tool_in_spindle_lb'] = 'tool_in_spindle'

	parent.current_tool_intergers = {}
	tool_table_intergers = ['id', 'orientation']

	parent.current_tool_floats = {}
	tool_table_floats = ['xoffset', 'yoffset', 'zoffset', 'aoffset',
		'boffset', 'coffset', 'uoffset', 'voffset', 'woffset', 'diameter',
		'frontangle', 'backangle']

	for item in tool_table_intergers:
		if f'tool_{item}_lb' in parent.child_names:
			parent.current_tool_intergers[f'tool_{item}_lb'] = item

	for item in tool_table_floats:
		if f'tool_{item}_lb' in parent.child_names:
			prec = getattr(parent, f'tool_{item}_lb').property('precision')
			prec = prec if prec is not None else parent.default_precision
			parent.current_tool_floats[f'tool_{item}_lb'] = [item, prec]

	# add file name if loaded from the ini
	if 'file_lb' in parent.child_names:
		gcode_file = parent.loaded_file or False
		if gcode_file:
			parent.file_lb.setText(os.path.basename(gcode_file))
			if 'start_line_lb' in parent.child_names:
				parent.start_line_lb.setText('0')
		else:
			parent.file_lb.setText('N/A')
			if 'start_line_lb' in parent.child_names:
				parent.start_line_lb.setText('n/a')

	parent.home_status = []
	for i in range(9):
		if f'home_lb_{i}' in parent.child_names:
			parent.home_status.append(f'home_lb_{i}')

	# Special case in case you want to use the label to annotate
	# multiple places in the UI.
	parent.program_units_labels = []
	for child in parent.child_names:
		if child.startswith('program_units_lb'):
			parent.program_units_labels.append(child)

		# These don't change and only need to be set once during startup
		if child.startswith('machine_units_lb'):
			suffix = getattr(parent, child).property('suffix') or ''
			getattr(parent, child).setText(f'{parent.units}{suffix}')

def setup_list_widgets(parent):
	if 'file_lw' in parent.child_names:
		utilities.read_dir(parent) # this is called from actions as well
		parent.file_lw.itemClicked.connect(partial(actions.file_selector, parent))

def setup_plain_text_edits(parent):
	# for gcode_pte update
	parent.motion_line = -1
	if 'gcode_pte' in parent.child_names:
		parent.gcode_pte.viewport().setObjectName('gcode_pte_viewport')
		parent.gcode_pte.setCenterOnScroll(True)
		parent.gcode_pte.ensureCursorVisible()
		parent.gcode_pte.viewport().installEventFilter(parent)
		parent.gcode_pte.cursorPositionChanged.connect(partial(utilities.update_qcode_pte, parent))
		parent.gcode_pte.textChanged.connect(partial(utilities.nc_code_changed, parent))
		if 'start_line_lb' in parent.child_names:
			parent.nc_viewer.append('gcode_pte_viewport')

def setup_stacked_widgets(parent):
	for child in parent.findChildren(QPushButton):
		if child.property('change_page'):
			child.clicked.connect(partial(utilities.change_page, parent))
		elif child.property('next_page'):
			child.clicked.connect(partial(utilities.next_page, parent))
		elif child.property('previous_page'):
			child.clicked.connect(partial(utilities.previous_page, parent))

def setup_line_edits(parent):
	for child in parent.findChildren(QLineEdit):
		if child.property('input') == 'number': # enable the number pad
			parent.number_le.append(child.objectName())
			child.installEventFilter(parent)
		elif child.property('input') == 'nccode': # enable the nc code pad
			parent.nccode_le.append(child.objectName())
			child.installEventFilter(parent)
		elif child.property('input') == 'keyboard': # enable the keyboard pad
			parent.keyboard_le.append(child.objectName())
			child.installEventFilter(parent)

def setup_spin_boxes(parent):
	parent.touch_sb = []
	for child in parent.findChildren(QAbstractSpinBox):
		if child.property('input') == 'number' or parent.touch_spinbox: # enable the number pad
			sb_child = child.findChild(QLineEdit)
			sb_child.setObjectName(f'{child.objectName()}_child')
			parent.touch_sb.append(sb_child.objectName())
			sb_child.installEventFilter(parent)

def load_postgui(parent): # load post gui hal and tcl files if found
	if parent.postgui_halfiles:
		for f in parent.postgui_halfiles:
			if os.path.exists(os.path.join(parent.config_path, f)):
				if f.lower().endswith('.tcl'):
					res = os.spawnvp(os.P_WAIT, "haltcl", ["haltcl", "-i", parent.ini_path, f])
				else:
					res = os.spawnvp(os.P_WAIT, "halcmd", ["halcmd", "-i", parent.ini_path, "-f", f])
				if res: raise SystemExit(res)
			else:
				title = 'Configuration Error'
				msg = (f'The POSTGUI_HALFILE "{f}" was not found in the configuration '
				'directory.')
				info = 'The post gui file is not loaded!'
				dialogs.error_msg_ok(parent, title, msg, info)

def setup_mdi(parent):
	# mdi_command_le is required to run mdi commands
	# run_mdi_pb and mdi_history_lw are optional
	parent.mdi_command = ''

	if 'mdi_command_le' in parent.child_names:
		parent.mdi_command_le.returnPressed.connect(partial(commands.run_mdi, parent))

	if 'run_mdi_pb' in parent.child_names:
		if 'mdi_command_le' in parent.child_names:
			parent.run_mdi_pb.clicked.connect(partial(commands.run_mdi, parent))
			parent.mdi_controls.append('run_mdi_pb')
		else:
			parent.run_mdi_pb.setEnabled(False)
			title = 'Configuration Error'
			msg = (f'The run_mdi_pb QPushButton was found in the configuration '
			'but the mdi_command_le QLineEdit was not found.')
			info = 'The run_mdi_pb will be disabled!'
			dialogs.error_msg_ok(parent, title, msg, info)

	if 'mdi_history_lw' in parent.child_names:
		path = os.path.dirname(parent.status.ini_filename)
		mdi_file = os.path.join(path, 'mdi_history.txt')
		if os.path.exists(mdi_file): # load mdi history
			with open(mdi_file, 'r') as f:
				history_list = f.readlines()
				for item in history_list:
					parent.mdi_history_lw.addItem(item.strip())
		parent.mdi_history_lw.itemSelectionChanged.connect(partial(commands.add_mdi, parent))

def setup_mdi_buttons(parent):
	for child in parent.findChildren(QPushButton):
		if child.property('function') == 'mdi':
			if child.property('command'):
				obj_name = child.objectName()
				child.clicked.connect(partial(commands.mdi_button, parent))
				if not obj_name.startswith('probe_'):
					parent.mdi_controls.append(obj_name)
			else:
				title = 'Configuration Error'
				msg = (f'The MDI Button "{child.text()}" does not have the Dynamic '
				'Property "command" with a MDI command')
				info = f'"{child.text()}" will be disabled.'
				dialogs.error_msg_ok(parent, title, msg, info)
				child.setText('Error!')
				child.setEnabled(False)

def setup_jog(parent):
	# keyboard jog
	parent.kb_jog_cb_enabled = False
	parent.kb_jog_ctrl_enabled = False

	if 'keyboard_jog_cb' in parent.child_names and not parent.ctrl_kb_jogging:
		parent.keyboard_jog_cb.toggled.connect(partial(utilities.jog_toggled, parent))
		if parent.keyboard_jog_cb.isChecked():
			parent.kb_jog_cb_enabled = True
		else:
			parent.kb_jog_cb_enabled = False
	elif parent.ctrl_kb_jogging and not 'keyboard_jog_cb' in parent.child_names:
		parent.kb_jog_ctrl_enabled = True
	elif 'keyboard_jog_cb' in parent.child_names and parent.ctrl_kb_jogging:
		title = 'Configuration Error'
		msg = ('The Keyboard Jog checkbox "keyboard_jog_cb" and the ini entry '
		'KEYBOARD_JOG were both found. Only one type of keyboard jog can be used.')
		info = 'Keyboard jog is disabled!'
		dialogs.error_msg_ok(parent, title, msg, info)
		parent.keyboard_jog_cb.setEnabled(False)
		parent.kb_jog_ctrl_enabled = False
		parent.kb_jog_cb_enabled = False

	if parent.kb_jog_focus and 'keyboard_jog_cb' not in parent.child_names:
		title = 'Configuration Error'
		msg = ('Auto keyboard jog focus handling requires the '
		'"keyboard_jog_cb" checkbox.')
		info = 'Keyboard jog is disabled!'
		dialogs.error_msg_ok(parent, title, msg, info)
		parent.kb_jog_focus = False

	if parent.kb_jog_focus and parent.ctrl_kb_jogging:
		title = 'Configuration Error'
		msg = ('Auto keyboard jog focus handling and control-based keyboard '
		'jogging are both enabled. Both auto focus handling and control-based '
		'keyboard jog can not be used together.')
		info = 'Keyboard jog is disabled!'
		dialogs.error_msg_ok(parent, title, msg, info)
		parent.kb_jog_focus = False
		parent.kb_jog_ctrl_enabled = False

	required_jog_items = ['jog_vel_sl', 'jog_modes_cb']
	parent.jog_buttons = []
	for i in range(9):
		if f'jog_plus_pb_{i}' in parent.child_names:
			parent.jog_buttons.append(f'jog_plus_pb_{i}')
		if f'jog_minus_pb_{i}' in parent.child_names:
			parent.jog_buttons.append(f'jog_minus_pb_{i}')

	if len(parent.jog_buttons) > 0:
		for item in required_jog_items:
			# don't make the connection if all required widgets are not present
			if item not in parent.child_names:
				title = 'Configuration Error'
				msg = (f'The "{item}" is required to jog but was not found.')
				info = 'Jog Buttons will be disabled.'
				dialogs.error_msg_ok(parent, title, msg, info)
				for item in parent.jog_buttons:
					getattr(parent, item).setEnabled(False)
				return

		# ok to connect if we get this far
		for item in parent.jog_buttons: # connect jog buttons
			getattr(parent, item).pressed.connect(partial(getattr(commands, 'jog'), parent))
			getattr(parent, item).released.connect(partial(getattr(commands, 'jog'), parent))

	if 'jog_vel_sl' in parent.child_names:
		if parent.min_jog_vel:
			parent.jog_vel_sl.setMinimum(int(float(parent.min_jog_vel) * 60))
			if 'min_jog_vel_lb' in parent.child_names:
				parent.min_jog_vel_lb.setText(f'{int(float(parent.min_jog_vel) * 60)}')

		if parent.default_jog_vel:
			parent.jog_vel_sl.blockSignals(True)
			parent.jog_vel_sl.setValue(int(float(parent.default_jog_vel) * 60))
			parent.jog_vel_sl.blockSignals(False)

		if parent.max_jog_vel:
			parent.jog_vel_sl.setMaximum(int(float(parent.max_jog_vel) * 60))
			if 'max_jog_vel_lb' in parent.child_names:
				parent.max_jog_vel_lb.setText(f'{int(float(parent.max_jog_vel) * 60)}')
		elif parent.max_linear_vel:
			parent.jog_vel_sl.setMaximum(int(float(parent.max_linear_vel) * 60))
			if 'max_jog_vel_lb' in parent.child_names:
				parent.max_jog_vel_lb.setText(f'{int(float(parent.max_linear_vel) * 60)}')
		else:
			if parent.joints > 0:
				maxjv = []
				for i in range(parent.joints):
					maxjv.append(parent.inifile.find(f'JOINT_{i}', 'MAX_VELOCITY'))
				parent.max_jog_vel = min(maxjv)
				parent.jog_vel_sl.setMaximum(int(float(parent.max_jog_vel) * 60))
				title = 'Configuration Error'
				msg = ('The DISPLAY key MAX_LINEAR_VELOCITY or TRAJ MAX_LINEAR_VELOCITY '
				'was not found. The jog slider maximum will be set to the lowest joint '
				'maximum velocity')
				dialogs.error_msg_ok(parent, title, msg)

		if 'jog_vel_lb' in parent.child_names:
			parent.jog_vel_sl.valueChanged.connect(partial(utilities.update_jog_lb, parent))
			parent.jog_vel_lb.setText(f'{parent.jog_vel_sl.value()}')
			utilities.update_jog_lb(parent)

		# machine units are inch
		# do not convert in or inch
		# convert mil to inch mil * 0.001 = inch
		# convert cm to inch divide the value by 2.54
		# convert mm to inch divide the value by 25.4
		# convert um to inch divide the value by 25400

		# machine units are mm
		# convert inches to mm multiply the value by 25.4
		# convert mil to mm mil * 0.001 = inch multiply the value by 25.4
		# convert cm to mm multiply the length value by 10
		# no conversion for mm
		# convert um to mm divide the length value by 1000

		if 'jog_modes_cb' in parent.child_names:
			parent.jog_modes_cb.setView(QListView())
			parent.jog_modes_cb.addItem('Continuous', False)

			# setup the jog increment combo box items
			if parent.jog_increments:
				for item in parent.jog_increments.split(','):
					item = item.strip()
					text, data, suffix = utilities.is_valid_increment(parent, item)
					if data:
						jog_distance = conv_units(data, suffix.lower(), parent.units)
						parent.jog_modes_cb.addItem(text, jog_distance)
					else:
						title = 'Configuration Error'
						msg = (f'The DISPLAY INCREMENTS entry in the ini "{item}" is not '
						'a valid unit and will not be used. INCREMENTS must be comma '
						'seperated. See the Jogging section of the manual.')
						info = f'The "{item}" will not be used!'
						dialogs.error_msg_ok(parent, title, msg, info)

	# keyboard jog increment check that jog_modes_cb exists
	if parent.kb_jog_increment:
		if 'jog_modes_cb' not in parent.child_names:
			title = 'Configuration Error'
			msg = ('The keyboard jog increment setting requires the jog_modes_cb to '
			'work.')
			info = f'Keyboard Jog Increments will be disabled.'
			dialogs.error_msg_ok(parent, title, msg, info)
			parent.kb_jog_increment = False

def conv_units(value, suffix, units):
	if units == 'IN':
		if suffix == 'in' or suffix == 'inch':
			return float(value)
		elif suffix == 'mil':
			return float(value) * 0.001
		elif suffix == 'cm':
			return float(value) / 2.54
		elif suffix == 'mm':
			return float(value) / 25.4
		elif suffix == 'um':
			return float(value) / 25400

	elif units == 'MM':
		if suffix == 'in' or suffix == 'inch':
			return float(value) * 25.4
		elif suffix == 'mil':
			return float(value) * 0.0254
		elif suffix == 'cm':
			return float(value) * 10
		elif suffix == 'mm':
			return float(value)
		elif suffix == 'um':
			return float(value) / 1000

def setup_spindle(parent):
	# create the spindle tuple
	parent.status_spindle = ()

	# create dictionaries
	parent.spindle_int = {}
	#parent.spindle_bool = {}
	#parent.spindle_dir = {}
	parent.spindle_speed = {}
	parent.status_spindle_lcd = {}
	parent.spindle_override = {}
	parent.spindle_cmd_speed = {}
	#parent.single_spindle_int = {}
	#parent.single_spindle_float = {}
	#parent.single_spindle_cmd_speed = {}
	#parent.single_spindle_percent = {}
	parent.spindle_setting_labels = {}

	#### Check for Spindle Items more than Spindles ####
	if parent.status.spindles < 8:
		multi_spindle_items = ['spindle_fwd_s_pb', 'spindle_rev_s_pb',
			'spindle_stop_s_pb', 'spindle_plus_s_pb', 'spindle_minus_s_pb',
			'spindle_speed_s_sb', 'spindle_speed_s_sl', 'spindle_brake_s_lb',
			'spindle_direction_s_lb', 'spindle_enabled_s_lb', 'spindle_override_s_sl',
			'spindle_override_enabled_s_lb', 'spindle_speed_s_lb',
			'spindle_speed_s_lcd', 'spindle_cmd_speed_s_lb', 'spindle_override_s_lb',
			'spindle_orient_state_s_lb']
		for i in range(parent.status.spindles, 8): # only check above number of spindles
			for item in multi_spindle_items:
				item = item.replace('_s_', f'_{i}_')
				if item in parent.child_names:
					getattr(parent, item).setEnabled(False)
					getattr(parent, item).setText('Error')
					title = 'Configuration Error'
					msg = (f'The spindle item named "{item}" is more than the number '
					f'spindles "{parent.status.spindles}" found.')
					info = 'The item will be disabled.'
					dialogs.error_msg_ok(parent, title, msg, info)

	#### Spindle Controls ####
	spindle_buttons = ['spindle_fwd_s_pb', 'spindle_rev_s_pb',
		'spindle_stop_s_pb', 'spindle_plus_s_pb', 'spindle_minus_s_pb']
	for i in range(parent.status.spindles):
		targets = [item.replace('_s_', f'_{i}_') for item in spindle_buttons]
		if i == 0:
			targets.extend([item.replace('_s_', '_') for item in spindle_buttons])

		for item in targets:
			if item in parent.child_names: # connect them to commands.spindle_control
				action = item.split('_')[1]
				getattr(parent, item).clicked.connect(partial(
					commands.spindle_control, parent, i, action))
				parent.spindle_controls.append(item)

	# FIXME duplicate code
	'''
	#### Single Spindle Controls ####
	single_spindle_buttons = ['spindle_fwd_pb', 'spindle_rev_pb',
		'spindle_stop_pb', 'spindle_plus_pb', 'spindle_minus_pb']
	for item in single_spindle_buttons:
		if item in parent.child_names: # connect them to commands.spindle
			action = item.split('_')[1]
			getattr(parent, item).clicked.connect(partial(commands.spindle_control, parent, 0, action))
			parent.spindle_controls.append(item)
	'''

	#### Spindle Speed Inputs ####
	spindle_speed_widgets = ['spindle_speed_s_sb', 'spindle_speed_s_sl']
	for i in range(parent.spindles):
		targets = [item.replace('_s_', f'_{i}_') for item in spindle_speed_widgets]
		if i == 0:
			targets.extend([item.replace('_s_', '_') for item in spindle_speed_widgets])

		min_rpm = parent.spindle_list[i]['min_input']
		max_rpm = parent.spindle_list[i]['max_input']
		default_rpm = parent.spindle_list[i]['default_rpm']
		increment_rpm = parent.spindle_list[i]['increment_rpm']

		for item in targets:
			if item in parent.child_names: # connect them to commands.spindle_control
				action = item.split('_')[1]
				widget = getattr(parent, item)
				widget.blockSignals(True)
				widget.setRange(min_rpm, max_rpm)
				widget.setValue(default_rpm)
				if item.endswith('_sl'):
					widget.setPageStep(increment_rpm)
				elif item.endswith('_sb'):
					widget.setSingleStep(increment_rpm)
				widget.blockSignals(False)

				widget.valueChanged.connect(partial(
					commands.spindle_control, parent, i, action))


	# FIXME duplicate code
	'''
	#### Single Spindle Speed Controls ####
	single_spindle_numbers = ['spindle_speed_sb', 'spindle_speed_sl']
	for item in single_spindle_numbers:
		if item in parent.child_names:
			action = item.split('_')[1]
			min_rpm = parent.spindle_list[0]['min_input']
			max_rpm = parent.spindle_list[0]['max_input']
			default_rpm = parent.spindle_list[0]['default_rpm']
			increment_rpm = parent.spindle_list[0]['increment_rpm']
			getattr(parent, item).blockSignals(True)
			getattr(parent, item).setRange(min_rpm, max_rpm)
			getattr(parent, item).setValue(default_rpm)
			if item == 'spindle_speed_sl':
				getattr(parent, item).setPageStep(increment_rpm)
			elif item == 'spindle_speed_sb':
				getattr(parent, item).setSingleStep(increment_rpm)
			getattr(parent, item).blockSignals(False)
			getattr(parent, item).valueChanged.connect(partial(
				commands.spindle_control, parent, 0, action))
	'''

	# FIXME duplicate code
	'''
	if all(item in parent.child_names for item in single_spindle_numbers):
		parent.spindle_speed_sb.valueChanged.connect(
			partial(utilities.sync_widgets, parent.spindle_speed_sl))
		parent.spindle_speed_sl.valueChanged.connect(
			partial(utilities.sync_widgets, parent.spindle_speed_sb))
		'''

	#### Spindle Speed Presets ####
	for item in parent.child_names:
		if item.startswith('spindle_set_'):
			parts = item.split('_')
			# Single spindle: spindle_set_<rpm> (3 parts) -> spindle 0
			if len(parts) == 3 and utilities.is_int(parts[2]):
				spindle_num = 0
				rpm = int(parts[2])
			# Multiple spindle: spindle_set_<spindle>_<rpm> (4 parts)
			elif len(parts) == 4 and utilities.is_int(parts[2]) and utilities.is_int(parts[3]):
				spindle_num = int(parts[2])
				rpm = int(parts[3])
			else:
				continue

			if spindle_num < parent.spindles:
				min_fwd_rpm = parent.spindle_list[spindle_num]['min_fwd']
				max_fwd_rpm = parent.spindle_list[spindle_num]['max_fwd']
				min_rev_rpm = parent.spindle_list[spindle_num]['min_rev']
				max_rev_rpm = parent.spindle_list[spindle_num]['max_rev']
				min_rpm = min(min_fwd_rpm, min_rev_rpm)
				max_rpm = max(max_fwd_rpm, max_rev_rpm)

				button = getattr(parent, item)
				if min_rpm <= rpm <= max_rpm:
					button.clicked.connect(partial(
						commands.spindle_control, parent, spindle_num, 'preset', rpm))
					parent.spindle_controls.append(item)
				else:
					title = 'Configuration Error'
					msg = (f'The RPM "{rpm}" of "{button.objectName()}" exceeds either '
					f'the spindle "{spindle_num}" Minimum Limit "{min_rpm}" RPM or the Maximum '
					f'Limit "{max_rpm}" RPM.')
					info = f'The Button "{button.objectName()}" will be disabled.'
					dialogs.error_msg_ok(parent, title, msg, info)
					button.setEnabled(False)
					button.setText('Error!')


	# FIXME duplicate code
	'''
	#### Single Spindle Speed Presets ####
	for item in parent.child_names:
		if item.startswith(f'spindle_set_') and len(parts := item.split('_')) == 3:
			min_fwd_rpm = parent.spindle_list[0]['min_fwd']
			max_fwd_rpm  = parent.spindle_list[0]['max_fwd']
			min_rev_rpm = parent.spindle_list[0]['min_rev']
			max_rev_rpm  = parent.spindle_list[0]['max_rev']
			min_rpm = max(min_fwd_rpm, min_rev_rpm)
			max_rpm = max(max_fwd_rpm, max_rev_rpm)
			button = getattr(parent, item)
			value = item.split('_')[-1]
			if utilities.is_int(value):
				rpm = int(value)
				if min_rpm <= rpm <= max_rpm:
					button.clicked.connect(partial(commands.spindle_control, parent, 0, 'preset', rpm))
					parent.spindle_controls.append(item) # FIXME not sure if this is needed
				else:
					title = 'Configuration Error'
					msg = (f'The RPM "{rpm}" of "{button.objectName()}" exceeds either '
					f'the spindle "{i}" Minimum Limit "{min_rpm}" RPM or the Maximum '
					f'Limit "{max_rpm}" RPM.')
					info = f'The Button "{button.objectName()}" will be disabled.'
					dialogs.error_msg_ok(parent, title, msg, info)
					button.setEnabled(False)
					button.setText('Error!')
	'''

	#### Spindle Override Sliders ####
	for spindle in range(parent.spindles):
		targets = [f'spindle_override_{spindle}_sl']
		if spindle == 0:
			targets.append('spindle_override_sl')

		min_override = parent.spindle_list[spindle]['min_override']
		max_override = parent.spindle_list[spindle]['max_override']
		default_override = parent.spindle_list[spindle]['default_override']

		for item in targets:
			if item in parent.child_names:
				slider = getattr(parent, item)
				slider.blockSignals(True)
				slider.setRange(min_override, max_override)
				slider.setValue(default_override)
				slider.blockSignals(False)
				slider.valueChanged.connect(partial(
					commands.spindle_override, parent, spindle))

	# FIXME duplicate code
	'''
	#### Single Spindle Override Slider ####
	if 'spindle_override_sl' in parent.child_names:
		parent.spindle_override_sl.valueChanged.connect(partial(
			commands.spindle_override, parent, 0))
		parent.spindle_override_sl.blockSignals(True)
		parent.spindle_override_sl.setMinimum(parent.spindle_list[0]['min_override'])
		parent.spindle_override_sl.setMaximum(parent.spindle_list[0]['max_override'])
		parent.spindle_override_sl.setValue(parent.spindle_list[0]['default_override'])
		parent.spindle_override_sl.blockSignals(False)
	'''

	# FIXME duplicate code
	'''
	if all(item in parent.child_names for item in
		['spindle_override_sl', 'spindle_override_0_sl']):
		parent.spindle_override_sl.valueChanged.connect(
			partial(utilities.sync_widgets, parent.spindle_override_0_sl))
		parent.spindle_override_0_sl.valueChanged.connect(
			partial(utilities.sync_widgets, parent.spindle_override_sl))
		'''

	#### Spindle Override Preset Buttons ####
	for item in parent.child_names:
		if item.startswith('spindle_percent_'):
			parts = item.split('_')
			if len(parts) == 3:
				spindle = 0
				value = parts[2]
			elif len(parts) == 4 and utilities.is_int(parts[2]):
				spindle = int(parts[2])
				value = parts[3]
			else:
				continue

			if spindle < parent.spindles:
				button = getattr(parent, item)
				msg = None
				if utilities.is_int(value):
					override_value = int(value)
					min_override = parent.spindle_list[spindle]['min_override']
					max_override = parent.spindle_list[spindle]['max_override']
					if min_override <= override_value <= max_override:
						button.clicked.connect(partial(
							commands.spindle_override, parent, spindle, override_value))
					else:
						msg = (f'The button named "{item}" with the button text of '
						f'"{button.text()}". The "{value}" is not in range '
						f'"{min_override}-{max_override}".')
				else:
					msg = (f'The button named "{item}" with the button text of '
					f'"{button.text()}" "{value}" did not evaluate to an integer.')
				if msg is not None:
					title = 'Configuration Error'
					info = 'The button will be disabled.'
					dialogs.error_msg_ok(parent, title, msg, info)
					button.setEnabled(False)
					button.setText('Error!')


	# FIXME duplicate code
	'''
	#### Single Spindle Override Preset Buttons #### spindle_percent_nnn
	for item in parent.child_names:
		if item.startswith('spindle_percent_') and len(parts := item.split('_')) == 3:
			button = getattr(parent, item)
			value = parts[-1]
			msg = None
			if utilities.is_int(value):
				override_value = int(value)
				min_override = parent.spindle_list[0]['min_override']
				max_override = parent.spindle_list[0]['max_override']
				if min_override <= override_value <= max_override:
					button.clicked.connect(partial(
						commands.spindle_override, parent, 0, override_value))
				else:
					msg = (f'The button named "{item}" with the button text of '
					f'"{button.text()}". The "{value}" is not in range '
					f'"{min_override}-{max_override}".')
			else:
				msg = (f'The button named "{item}" with the button text of '
				f'"{button.text()}" "{value}" did not evaluate to an integer.')
			if msg is not None:
				title = 'Configuration Error'
				info = 'The button will be disabled.'
				dialogs.error_msg_ok(parent, title, msg, info)
				button.setEnabled(False)
				button.setText('Error!')
	'''

	#### Spindle Status Labels ####
	spindle_status_map = {
		'spindle_brake': ['brake', {0: 'Off', 1: 'On'}],
		'spindle_enabled': ['enabled', {0: 'False', 1: 'True'}],
		'spindle_direction': ['direction', {-1: 'Rev', 0: 'Off', 1: 'Fwd'}],
		'spindle_homed': ['homed', {False: 'No', True: 'Homed'}],
		'spindle_override_enabled': ['override_enabled', {False: 'Off', True: 'On'}],
		'spindle_orient_state': ['orient_state', {0: 'Off', 1: 'Done', 2: 'Moving', 3: 'Error'}],
	}

	for i in range(parent.spindles):
		# Mapped status labels
		for base_name, (key, lookup) in spindle_status_map.items():
			targets = [f'{base_name}_{i}_lb']
			if i == 0:
				targets.append(f'{base_name}_lb')
			for item in targets:
				if item in parent.child_names:
					parent.spindle_int[item] = [i, key, lookup]

		# Numeric labels & LCDs
		numeric_widgets = [
			(f'spindle_speed_{i}_lb', 'spindle_speed_lb', parent.spindle_speed, 'speed'),
			(f'spindle_speed_{i}_lcd', 'spindle_speed_lcd', parent.status_spindle_lcd, 'speed'),
			(f'spindle_override_{i}_lb', 'spindle_override_lb', parent.spindle_override, 'override'),
			(f'spindle_cmd_speed_{i}_lb', 'spindle_cmd_speed_lb', parent.spindle_cmd_speed, 'speed'),
		]

		for multi_name, single_name, target_dict, status_key in numeric_widgets:
			targets = [multi_name]
			if i == 0:
				targets.append(single_name)
			for item in targets:
				if item in parent.child_names:
					target_dict[item] = [i, status_key]


	# FIXME duplicate code
	'''
	#### Single Spindle Status Labels ####
	single_spindle_status = {'spindle_brake_lb': ['brake', {0: 'Off', 1: 'On'}],
		'spindle_enabled_lb': ['enabled', {0: 'False', 1: 'True'}],
		'spindle_direction_lb': ['direction', {-1: 'Rev', 0: 'Off', 1: 'Fwd'}],
		'spindle_homed_lb': ['homed', {False: 'No', True: 'Homed'}],
		'spindle_override_enabled_lb': ['override_enabled', {False: 'Off', True: 'On'}],
		'spindle_orient_state_lb': ['orient_state', {0: 'Off', 1: 'Done', 2: 'Moving', 3: 'Error'}]}
	for key, value in single_spindle_status.items():
		if key in parent.child_names:
			parent.single_spindle_int[key] = value

	if 'spindle_speed_lb' in parent.child_names:
		parent.single_spindle_float['spindle_speed_lb'] = 'speed'

	if 'spindle_override_lb' in parent.child_names:
		parent.single_spindle_percent['spindle_override_lb'] = 'override'

	if 'spindle_cmd_speed_lb' in parent.child_names:
		parent.single_spindle_cmd_speed['spindle_cmd_speed_lb'] = 'speed'
	'''

	#### Spindle Settings Labels ####
	spindle_settings = ['spindle_s_min_fwd_rpm_lb',
		'spindle_s_max_fwd_rpm_lb', 'spindle_s_min_rev_rpm_lb',
		'spindle_s_max_rev_rpm_lb', 'spindle_s_increment_rpm_lb',
		'spindle_s_default_rpm_lb', 'spindle_s_min_override_lb',
		'spindle_s_max_override_lb', 'spindle_s_default_override_lb']

	for i in range(parent.spindles):
		for base_item in spindle_settings:
			setting = "_".join(base_item.split('_')[2:4])
			val_str = str(parent.spindle_list[i][setting])

			targets = [base_item.replace('_s_', f'_{i}_')]
			if i == 0:
				targets.append(base_item.replace('_s_', '_'))

			for item in targets:
				if item in parent.child_names:
					getattr(parent, item).setText(val_str)


	# FIXME duplicate code
	'''
	#### Single Spindle Settings Labels ####
	single_spindle_settings = ['spindle_min_fwd_rpm_lb', 'spindle_max_fwd_rpm_lb',
		'spindle_min_rev_rpm_lb', 'spindle_max_rev_rpm_lb', 'spindle_increment_rpm_lb',
		'spindle_default_rpm_lb', 'spindle_min_override_lb',
		'spindle_max_override_lb', 'spindle_default_override_lb']
	for item in single_spindle_settings:
		if item in parent.child_names:
			setting = "_".join(item.split('_')[1:3])
			getattr(parent, item).setText(str(parent.spindle_list[0][setting]))
	'''

	# FIXME duplicate code
	'''
	#### Multiple Spindle Controls ####
	multiple_spindle_buttons = ['spindle_fwd_s_pb', 'spindle_rev_s_pb',
		'spindle_stop_s_pb', 'spindle_plus_s_pb', 'spindle_minus_s_pb']
	for i in range(parent.status.spindles):
		for item in multiple_spindle_buttons:
			item = item.replace('_s_', f'_{i}_')
			if item in parent.child_names: # connect them to commands.spindle
				action = item.split('_')[1]
				getattr(parent, item).clicked.connect(partial(
					commands.spindle_control, parent, i, action))
				parent.spindle_controls.append(item)
	'''
	# FIXME duplicate code
	'''
	#### Multiple Spindle Speed Inputs ####
	multiple_spindle_numbers = ['spindle_speed_s_sb', 'spindle_speed_s_sl']
	for i in range(parent.spindles):
		for item in multiple_spindle_numbers:
			item = item.replace('_s_', f'_{i}_')
			if item in parent.child_names: # connect them to commands.spindle
				action = item.split('_')[1]
				min_rpm = parent.spindle_list[i]['min_input']
				max_rpm = parent.spindle_list[i]['max_input']
				default_rpm = parent.spindle_list[i]['default_rpm']
				increment_rpm = parent.spindle_list[i]['increment_rpm']
				getattr(parent, item).blockSignals(True)
				getattr(parent, item).setRange(min_rpm, max_rpm)
				getattr(parent, item).setValue(default_rpm)
				if item == f'spindle_speed_{i}_sl':
					getattr(parent, item).setPageStep(increment_rpm)
				elif item == f'spindle_speed_{i}_sb':
					getattr(parent, item).setSingleStep(increment_rpm)
				getattr(parent, item).blockSignals(False)

				getattr(parent, item).valueChanged.connect(partial(
					commands.spindle_control, parent, i, action))
	'''
	# FIXME duplicate code
	'''
	#### Multiple Spindle Speed Presets ####
	for i in range(parent.spindles):
		for item in parent.child_names:
			if item.startswith(f'spindle_set_{i}_') and len(parts := item.split('_')) == 4:
				min_fwd_rpm = parent.spindle_list[0]['min_fwd']
				max_fwd_rpm  = parent.spindle_list[0]['max_fwd']
				min_rev_rpm = parent.spindle_list[0]['min_rev']
				max_rev_rpm  = parent.spindle_list[0]['max_rev']
				min_rpm = max(min_fwd_rpm, min_rev_rpm)
				max_rpm = max(max_fwd_rpm, max_rev_rpm)
				button = getattr(parent, item)
				value = item.split('_')[-1]
				if utilities.is_int(value):
					rpm = int(value)
					if min_rpm <= rpm <= max_rpm:
						button.clicked.connect(partial(commands.spindle_control, parent, i, 'preset', rpm))
						parent.spindle_controls.append(item) # FIXME not sure if this is needed
					else:
						title = 'Configuration Error'
						msg = (f'The RPM "{rpm}" of "{button.objectName()}" exceeds either '
						f'the spindle "{i}" Minimum Limit "{min_rpm}" RPM or the Maximum '
						f'Limit "{max_rpm}" RPM.')
						info = f'The Button "{button.objectName()}" will be disabled.'
						dialogs.error_msg_ok(parent, title, msg, info)
						button.setEnabled(False)
						button.setText('Error!')
	'''

	# FIXME duplicate code
	'''
	#### Multiple Spindle Override Sliders ####
	for spindle in range(parent.spindles):
		if f'spindle_override_{spindle}_sl' in parent.child_names:
			min_override = parent.spindle_list[0]['min_override']
			max_override = parent.spindle_list[0]['max_override']
			default_override = parent.spindle_list[0]['default_override']
			getattr(parent, f'spindle_override_{spindle}_sl').blockSignals(True)
			getattr(parent, f'spindle_override_{spindle}_sl').setMinimum(min_override)
			getattr(parent, f'spindle_override_{spindle}_sl').setMaximum(max_override)
			getattr(parent, f'spindle_override_{spindle}_sl').setValue(default_override)
			getattr(parent, f'spindle_override_{spindle}_sl').blockSignals(False)

			getattr(parent, f'spindle_override_{spindle}_sl').valueChanged.connect(
			partial(commands.spindle_override, parent, spindle))
	'''

	# FIXME duplicate code
	'''
	#### Multiple Spindle Override Preset Buttons ####
	for spindle in range(parent.spindles):
		for item in parent.child_names:
			if item.startswith(f'spindle_percent_{spindle}') and len(parts := item.split('_')) == 4:
				button = getattr(parent, item)
				value = parts[-1]
				if utilities.is_int(value):
					override_value = int(value)
					min_override = parent.spindle_list[spindle]['min_override']
					max_override = parent.spindle_list[spindle]['max_override']
					if min_override <= override_value <= max_override:
						button.clicked.connect(partial(
							commands.spindle_override, parent, spindle, int(value)))
					else:
						msg = (f'The button named "{item}" with the button text of '
						f'"{button.text()}". The "{value}" is not in range '
						f'"{min_override}-{max_override}".')
				else:
					msg = (f'The spindle override preset button named "{item}" with the '
					f'button text of "{button.text()}" "{value}" did not evaluate to an '
					'integer.')
				if msg is not None:
					title = 'Configuration Error'
					info = 'The button will be disabled.'
					dialogs.error_msg_ok(parent, title, msg, info)
					button.setText('Error!')
					button.setEnabled(False)
	'''

	# FIXME duplicate code
	'''
	#### Multiple Spindle Status Labels #### FIXME add homed hmm might be better to copy single spindle status code
	spindle_int ={'spindle_brake': 'brake','spindle_enabled': 'enabled',
		'spindle_homed': 'homed','spindle_orient_state': 'orient_state'}

	for key, value in spindle_int.items():
		for i in range(parent.spindles):
			if f'{key}_{i}_lb' in parent.child_names:
				parent.spindle_int[f'{key}_{i}_lb'] = [i, value]

	for i in range(parent.spindles):
		if f'spindle_override_enabled_{i}_lb' in parent.child_names:
			parent.spindle_bool[f'spindle_override_enabled_{i}_lb'] = [i, 'override_enabled']

	for i in range(parent.spindles):
		if f'spindle_direction_{i}_lb' in parent.child_names:
			parent.spindle_dir[f'spindle_direction_{i}_lb'] = [i, 'direction']

	for i in range(parent.spindles):
		if f'spindle_speed_{i}_lb' in parent.child_names:
			parent.spindle_speed[f'spindle_speed_{i}_lb'] = [i, 'speed']

	for i in range(parent.spindles):
		if f'spindle_speed_{i}_lcd' in parent.child_names:
			parent.status_spindle_lcd[f'spindle_speed_{i}_lcd'] = [i, 'speed']

	for i in range(parent.spindles):
		if f'spindle_cmd_speed_{i}_lb' in parent.child_names:
			parent.spindle_cmd_speed[f'spindle_cmd_speed_{i}_lb'] = [i, 'override']

	for i in range(parent.spindles): # spindle_override_0_lb
		if f'spindle_override_{i}_lb' in parent.child_names:
			parent.spindle_override[f'spindle_override_{i}_lb'] = [i, 'override']
	'''

	# FIXME duplicate code
	'''
	#### Multiple Spindle Settings Labels ####
	single_spindle_settings = ['spindle_s_min_fwd_rpm_lb',
		'spindle_s_max_fwd_rpm_lb', 'spindle_s_min_rev_rpm_lb',
		'spindle_s_max_rev_rpm_lb', 'spindle_s_increment_rpm_lb',
		'spindle_s_default_rpm_lb', 'spindle_s_min_override_lb',
		'spindle_s_max_override_lb', 'spindle_s_default_override_lb']
	for i in range(parent.spindles):
		for item in single_spindle_settings:
			item = item.replace('_s_', f'_{i}_')
			if item in parent.child_names:
				setting = "_".join(item.split('_')[2:4])
				getattr(parent, item).setText(str(parent.spindle_list[0][setting]))
	'''

def setup_spindle_old(parent): # FIXME remove this after testing the above
	#### emc reports at least 1 spindle no matter what
	# spindles are numbered 0-7 but parent.status.spindles reports 1-8
	print(f'parent.status.spindles {parent.status.spindles}')
	for i in range(parent.status.spindles):
		setattr(parent, f'spindle_speed_{i}', 0) 

	##### Single Spindle Controls #####
	# test if single and multiple controls exist

	if 'spindle_speed_sl' in parent.child_names:
		if 'spindle_speed_0_sl' in parent.child_names:
			title = 'Configuration Error'
			msg = ('The old style "spindle_speed_sl" was found and the new style '
			'"spindle_speed_0_sl" was found.')
			info = 'The old style will be disabled.'
			dialogs.error_msg_ok(parent, title, msg, info)
			parent.spindle_speed_sl.setEnabled(False)
		else: # only the old style is present
			min_rpm = parent.spindle_0_min_fwd_rpm
			max_rpm = parent.spindle_0_max_fwd_rpm
			parent.spindle_speed_sl.blockSignals(True)
			parent.spindle_speed_sl.setRange(min_rpm, max_rpm)
			#parent.spindle_speed_sl.setValue(parent.spindle_rpm_0) FIXME
			parent.spindle_speed_sl.blockSignals(False)
			parent.spindle_speed_sl.valueChanged.connect(partial(
			commands.spindle_control, parent, 0, 'speed'))

	if 'spindle_fwd_pb' in parent.child_names:
		if 'spindle_fwd_0_pb' in parent.child_names:
			title = 'Configuration Error'
			msg = ('The old style "spindle_fwd_pb" was found and the new style '
			'"spindle_fwd_0_pb" was found.')
			info = 'The old style will be disabled.'
			dialogs.error_msg_ok(parent, title, msg, info)
			parent.spindle_fwd_pb.setEnabled(False)
		else: # only the old style is present
			parent.spindle_fwd_pb.clicked.connect(partial(commands.spindle_control, parent, 0, 'fwd'))
			parent.spindle_controls.append('spindle_fwd_pb')

	if 'spindle_rev_pb' in parent.child_names:
		if 'spindle_rev_0_pb' in parent.child_names:
			title = 'Configuration Error'
			msg = ('The old style "spindle_rev_pb" was found and the new style '
			'"spindle_rev_0_pb" was found.')
			info = 'The old style will be disabled.'
			dialogs.error_msg_ok(parent, title, msg, info)
			parent.spindle_rev_pb.setEnabled(False)
		else: # only the old style is present
			parent.spindle_rev_pb.clicked.connect(partial(commands.spindle_control, parent, 0, 'rev'))
			parent.spindle_controls.append('spindle_rev_pb')

	if 'spindle_stop_pb' in parent.child_names:
		if 'spindle_stop_0_pb' in parent.child_names:
			parent.spindle_stop_pb.setEnabled(False)
			title = 'Configuration Error'
			msg = ('The old style "spindle_stop_pb" was found and the new style '
			'"spindle_stop_0_pb" was found.')
			info = 'The old style will be disabled.'
			dialogs.error_msg_ok(parent, title, msg, info)
		else: # only the old style is present
			parent.spindle_stop_pb.clicked.connect(partial(commands.spindle_control, parent, 0, 'stop'))
			parent.spindle_controls.append('spindle_stop_pb')

	if 'spindle_plus_pb' in parent.child_names:
		if 'spindle_plus_0_pb' in parent.child_names:
			title = 'Configuration Error'
			msg = ('The old style "spindle_plus_pb" was found and the new style '
			'"spindle_plus_0_pb" was found.')
			info = 'The old style will be disabled.'
			dialogs.error_msg_ok(parent, title, msg, info)
			parent.spindle_plus_pb.setEnabled(False)
		else: # only the old style is present
			parent.spindle_plus_pb.clicked.connect(partial(commands.spindle_control, parent, 0, 'plus'))
			parent.spindle_controls.append('spindle_plus_pb')

	if 'spindle_minus_pb' in parent.child_names:
		if 'spindle_minus_0_pb' in parent.child_names:
			title = 'Configuration Error'
			msg = ('The old style "spindle_minus_pb" was found and the new style '
			'"spindle_minus_0_pb" was found.')
			info = 'The old style will be disabled.'
			dialogs.error_msg_ok(parent, title, msg, info)
			parent.spindle_minus_pb.setEnabled(False)
		else: # only the old style is present
			parent.spindle_minus_pb.clicked.connect(partial(commands.spindle_control, parent, 0, 'minus'))
			parent.spindle_controls.append('spindle_minus_pb')


	if 'spindle_speed_sb' in parent.child_names:
		if 'spindle_speed_0_sb' in parent.child_names:
			parent.spindle_speed_sb.setEnabled(False)
			title = 'Configuration Error'
			msg = ('The old style "spindle_speed_sb" was found and the new style '
			'"spindle_speed_0_sb" was found.')
			info = 'The old style will be disabled.'
			dialogs.error_msg_ok(parent, title, msg, info)
		else: # only the old style is present
			parent.spindle_speed_sb.valueChanged.connect(partial(commands.spindle_control, parent, 0, 'speed'))
			parent.spindle_speed_sb.blockSignals(True)
			parent.spindle_speed_sb.setSingleStep(parent.spindle_0_rpm_increment)
			parent.spindle_speed_sb.setMinimum(parent.spindle_0_min_fwd_rpm)
			parent.spindle_speed_sb.setMaximum(parent.spindle_0_max_fwd_rpm)
			#parent.spindle_speed_sb.setValue(parent.spindle_rpm_0) FIXME
			parent.spindle_speed_sb.blockSignals(False)



	##### Check for old object names
	if 'spindle_actual_speed_lb' in parent.child_names:
		title = 'Configuration Error'
		msg = ('The spindle speed label "spindle_actual_speed_lb" name has '
		'been changed to "spindle_speed_0_lb" to limit confustion about what the '
		'name implies. See the spindle documents for more information.')
		info = 'The label will be disabled!'
		dialogs.error_msg_ok(parent, title, msg, info)
		parent.spindle_actual_speed_lb.setEnabled(False)
		parent.spindle_actual_speed_lb.setText('Error!')

	##### Start of Multiple Spindle #####



	# check for number of spindles matches the number of controls
	multi_spindle_controls = ['spindle_fwd', 'spindle_rev', 'spindle_stop',
	'spindle_plus', 'spindle_minus', 'spindle_speed']

	# set up multiple spindle controls
	for i in range(8):
		for item in ['spindle_fwd', 'spindle_rev', 'spindle_stop', 'spindle_plus', 'spindle_minus']:
			if f'{item}_{i}_pb' in parent.child_names:
				if i <= max_spindle:
						action = item.split('_')[-1]
						getattr(parent, f'{item}_{i}_pb').clicked.connect(
						partial(commands.spindle_control, parent, i, action))
						parent.spindle_controls.append(f'{item}_{i}_pb')
				else:
					title = 'Configuration Error'
					msg = (f'The spindle control "{item}_{i}_pb" is  more than the '
					'number of spindles.')
					info = 'The control will be disabled!'
					dialogs.error_msg_ok(parent, title, msg, info)
					getattr(parent, f'{item}_{i}_pb').setText('Error!')
					getattr(parent, f'{item}_{i}_pb').setEnabled(False)

	# set spindle S word
	for i in range(8):
		if f'set_speed_{i}_pb' in parent.child_names:
			if i <= max_spindle:
				action = 'set_s_word'
				getattr(parent, f'set_speed_{i}_pb').clicked.connect(
				partial(commands.spindle_control, parent, i, action))
				parent.mdi_controls.append(f'set_speed_{i}_pb')
			else:
				title = 'Configuration Error'
				msg = (f'The spindle control "set_speed_{i}_pb" is  more than the '
				'number of spindles.')
				info = 'The control will be disabled!'
				dialogs.error_msg_ok(parent, title, msg, info)
				getattr(parent, f'set_speed_{i}_pb').setText('Error!')
				getattr(parent, f'set_speed_{i}_pb').setEnabled(False)


	# Spindle Speed Spin Boxes
	for i in range(8):
		if f'spindle_speed_{i}_sb' in parent.child_names:
			if i <= max_spindle:
				min_rpm = getattr(parent, f'spindle_{i}_min_fwd_rpm')
				max_rpm = getattr(parent, f'spindle_{i}_max_fwd_rpm')
				increment = getattr(parent, f'spindle_{i}_rpm_increment')
				getattr(parent, f'spindle_speed_{i}_sb').blockSignals(True)
				getattr(parent, f'spindle_speed_{i}_sb').setMaximum(max_rpm)
				getattr(parent, f'spindle_speed_{i}_sb').setMinimum(min_rpm)
				getattr(parent, f'spindle_speed_{i}_sb').setSingleStep(increment)
				#def_rpm  = getattr(parent, f'spindle_rpm_{i}') FIXME
				#getattr(parent, f'spindle_speed_{i}_sb').setValue(def_rpm) FIXME
				getattr(parent, f'spindle_speed_{i}_sb').blockSignals(False)

				getattr(parent, f'spindle_speed_{i}_sb').valueChanged.connect(
				partial(commands.spindle_control, parent, i, 'speed'))
				parent.spindle_controls.append(f'spindle_speed_{i}_sb')
			else:
				title = 'Configuration Error'
				msg = (f'The spindle control spindle_speed_{i}_sb is '
				'more than the number of spindles')
				info = 'The spinbox will be disabled!'
				dialogs.error_msg_ok(parent, title, msg, info)
				getattr(parent, f'spindle_speed_{i}_sb').setEnabled(False)

	# Spindle Speed Sliders spindle_speed_0_sl
	for i in range(8):
		if f'spindle_speed_{i}_sl' in parent.child_names:
			if i <= max_spindle:
				min_rpm = getattr(parent, f'spindle_{i}_min_fwd_rpm')
				max_rpm  = getattr(parent, f'spindle_{i}_max_fwd_rpm')
				#default_rpm = getattr(parent, f'spindle_rpm_{i}') FIXME
				getattr(parent, f'spindle_speed_{i}_sl').blockSignals(True)
				getattr(parent, f'spindle_speed_{i}_sl').setRange(min_rpm, max_rpm)
				#getattr(parent, f'spindle_speed_{i}_sl').setValue(default_rpm) FIXME
				getattr(parent, f'spindle_speed_{i}_sl').blockSignals(False)
				getattr(parent, f'spindle_speed_{i}_sl').valueChanged.connect(partial(
				commands.spindle_control, parent, i, 'speed'))
			else:
				title = 'Configuration Error'
				msg = (f'The spindle control spindle_speed_{i}_sl is '
				'more than the number of spindles')
				info = 'The slider will be disabled!'
				dialogs.error_msg_ok(parent, title, msg, info)
				getattr(parent, f'spindle_speed_{i}_sl').setEnabled(False)

	# Spindle Speed Presets
	for i in range(8): # FIXME which to check for fwd or rev?
		for item in parent.child_names:
			if item.startswith(f'spindle_set_{i}'):
				if i <= max_spindle:
					min_fwd_rpm = getattr(parent, f'spindle_{i}_min_fwd_rpm')
					max_fwd_rpm  = getattr(parent, f'spindle_{i}_max_fwd_rpm')
					min_rev_rpm = getattr(parent, f'spindle_{i}_min_rev_rpm')
					max_rev_rpm  = getattr(parent, f'spindle_{i}_max_rev_rpm')
					min_rpm = max(min_fwd_rpm, min_rev_rpm)
					max_rpm = max(max_fwd_rpm, max_rev_rpm)
					button = getattr(parent, item)
					value = item.split('_')[-1]
					if utilities.is_int(value):
						rpm = int(value)
						if min_rpm <= rpm <= max_rpm:
							button.clicked.connect(partial(commands.spindle_control, parent, i, 'preset', rpm))
						else:
							title = 'Configuration Error'
							msg = (f'The RPM "{rpm}" of "{button.objectName()}" exceeds either '
							f'the spindle "{i}" Minimum Limit "{min_rpm}" RPM or the Maximum '
							f'Limit "{max_rpm}" RPM.')
							info = f'The Button "{button.objectName()}" will be disabled.'
							dialogs.error_msg_ok(parent, title, msg, info)
							button.setEnabled(False)
							button.setText('Error!')
				else:
					title = 'Configuration Error'
					msg = (f'The spindle preset "{item}" is '
					'more than the number of spindles')
					info = 'The pushbutton will be disabled!'
					dialogs.error_msg_ok(parent, title, msg, info)
					button.setEnabled(False)
					button.setText('Error!')


	##### End of Multi Spindles #####

def setup_jog_selected(parent):
	parent.axes_group = QButtonGroup()
	for i in range(9):
		if f'axis_select_{i}' in parent.child_names:
			parent.axes_group.addButton(getattr(parent, f'axis_select_{i}'))
	if len(parent.axes_group.buttons()) > 0:
		parent.axes_group.buttons()[0].setChecked(True)
		if 'jog_selected_plus' in parent.child_names:
			parent.jog_selected_plus.pressed.connect(partial(commands.jog_selected, parent))
			parent.jog_selected_plus.released.connect(partial(commands.jog_selected, parent))
		if 'jog_selected_minus' in parent.child_names:
			parent.jog_selected_minus.pressed.connect(partial(commands.jog_selected, parent))
			parent.jog_selected_minus.released.connect(partial(commands.jog_selected, parent))

def setup_tool_change(parent):
	tool_change_required = ['tool_change_pb', 'tool_change_cb']

	# if neither required is present just skip on by
	if set(tool_change_required).isdisjoint(parent.child_names):
		return

	# if either required is present check everything
	if not set(tool_change_required).isdisjoint(parent.child_names):
		# check that both required items are present
		if set(tool_change_required).issubset(parent.child_names):

			# check the tool table has tools
			for tool in parent.status.tool_table[1:]:
				if tool.id > 0:
					break
			else:
				title = 'Configuration Error'
				msg = (f'Tool Change controls were found but no tools were found in the '
				f'tool table "{parent.tool_table}". Tool change controls are disabled '
				'if no tools are in the tool table')
				info = 'Would you like to add one?'
				result = dialogs.warn_msg_yes_no(parent, title, msg, info)
				if result:
					tool_table_file = os.path.join(parent.config_path, parent.tool_table)
					with open(tool_table_file, "w") as file:
						file.write(';\nT1 P1 ;Added by Flex GUI\n')
					# update the tool table
					parent.command.load_tool_table()
					parent.command.wait_complete()
					parent.status.poll()
				else:
					for item in tool_change_required:
						if item in parent.child_names:
							getattr(parent, item).setEnabled(False)
					return

		else:
			missing = ' '.join(list(set(tool_change_required) - set(parent.child_names)))
			found = ' '.join(list(set(tool_change_required) & set(parent.child_names)))
			title = 'Configuration Error'
			msg = ('Tool change requires both the "tool_change_cb" combo box and the '
			f'"tool_change_pb" push button. The "{missing}" item was not found.')
			info = f'The "{found}" item will be disabled!'
			dialogs.error_msg_ok(parent, title, msg, info)
			for item in tool_change_required:
				if item in parent.child_names:
					getattr(parent, item).setEnabled(False)
			return

	# if we get this far everything checks out ok
	parent.tool_change_pb.clicked.connect(partial(commands.tool_change, parent))
	parent.tool_change_controls.append('tool_change_pb')

	# tool change with description
	if parent.tool_change_cb.property('option') == 'description':
		parent.tool_change_cb.addItem('T0: No Tool in Spindle', 0)
		tools = os.path.join(parent.config_path, parent.tool_table)
		with open(tools, 'r') as t:
			tool_list = t.readlines()
		for line in tool_list:
			if line.find('T') >= 0:
				t = line.find('T')
				p = line.find('P')
				tool = line[t:p].strip()
				d = line.find(';')
				if d > 0:
					desc = line[d:]
				else:
					desc = 'No Description'
				number = int(line[t+1:p].strip())
				parent.tool_change_cb.addItem(f'{tool} {desc.strip()}', number)

	elif parent.tool_change_cb.property('prefix') is not None:
		prefix = parent.tool_change_cb.property('prefix')
		tool_len = len(parent.status.tool_table)
		parent.tool_change_cb.addItem(f'{prefix}0', 0)
		for i in range(1, tool_len):
			tool_id = parent.status.tool_table[i][0]
			parent.tool_change_cb.addItem(f'{prefix}{tool_id}', tool_id)

	else:
		tool_len = len(parent.status.tool_table)
		parent.tool_change_cb.addItem('Tool 0', 0)
		for i in range(1, tool_len):
			tool_id = parent.status.tool_table[i][0]
			parent.tool_change_cb.addItem(f'Tool {tool_id}', tool_id)

def setup_tool_change_buttons(parent): # Tool Change Buttons
	# tool change push buttons is a MDI command so power on and all homed
	tool_list = []
	parent.status.poll()
	for tool in parent.status.tool_table:
		if tool.id > 0:
			tool_list.append(tool.id)

	for i in range(100):
		item = f'tool_change_pb_{i}'
		if item in parent.child_names:
			if i == 0 or i in tool_list:
				getattr(parent, item).clicked.connect(partial(commands.tool_change, parent))
				parent.tool_change_controls.append(f'tool_change_pb_{i}')
			else:
				title = 'Configuration Error'
				msg = (f'The tool "{i}" for the tool change button is not in the Tool '
				'Table.')
				info = 'The Tool Change button will be disabled!'
				dialogs.error_msg_ok(parent, title, msg, info)
				getattr(parent, item).setEnabled(False)
				getattr(parent, item).setText('Error')

def setup_manual_tool_change(parent):
	if parent.manual_tool_change:
		# verify the hal_manualtoolchange componen is not loaded
		if hal.component_exists('hal_manualtoolchange'):
			title = 'Configuration Error'
			msg = ('The Flex Manual Tool Change can not function with the '
			'"hal_manualtoolchange" component. You must find and remove the '
			'"hal_manualtoolchange" component! See the Docs for more info.')
			info = 'The Flex Manual Tool Change will be disabled!'
			dialogs.error_msg_ok(parent, title, msg, info)
			parent.manual_tool_change = False
			return

		# verify these pins are not connected
		tool_change_pins = ['iocontrol.0.tool-prepare', 'iocontrol.0.tool-prepared',
		'iocontrol.0.tool-prep-number', 'iocontrol.0.tool-change']
		for pin_name in tool_change_pins:
			if hal.pin_has_writer(pin_name):
				title = 'Configuration Error'
				msg = (f'The "{pin_name}" is connected in HAL. The Flex Manual Tool '
				'Change uses this pin so it can not be connected. See the Docs for '
				'more info.')
				info = 'The Flex Manual Tool Change will be disabled!'
				dialogs.error_msg_ok(parent, title, msg, info)
				parent.manual_tool_change = False
				return
		parent.toolcomp.newpin('number', ACTIVE_TYPES['SINT'], ACTIVE_DIRS['IN'])
		parent.toolcomp.newpin('change', ACTIVE_TYPES['BOOL'], ACTIVE_DIRS['IN'])
		parent.toolcomp.newpin('changed', ACTIVE_TYPES['BOOL'], ACTIVE_DIRS['OUT'])
		parent.toolcomp.ready()
		parent.tool_change = hal.get_value('tool-change.change')

		hal.new_sig('tool-prepare-loopback',ACTIVE_TYPES['BOOL'])
		hal.connect('iocontrol.0.tool-prepare','tool-prepare-loopback')
		hal.connect('iocontrol.0.tool-prepared','tool-prepare-loopback')

		hal.new_sig('tool-number',ACTIVE_TYPES['SINT'])
		hal.connect('iocontrol.0.tool-prep-number','tool-number')
		hal.connect('tool-change.number','tool-number')

		hal.new_sig('tool-change',ACTIVE_TYPES['BOOL'])
		hal.connect('iocontrol.0.tool-change','tool-change')
		hal.connect('tool-change.change','tool-change')

def setup_tool_touchoff(parent):
	if 'tool_touchoff_le' in parent.child_names:
		parent.tool_touchoff_le.setText('0')
		if parent.tool_touchoff_le.property('input') == 'number': # enable the number pad
			parent.tool_touchoff_le.installEventFilter(parent)
			parent.number_le.append('tool_touchoff_le')

def setup_tool_touchoff_selected(parent):
	# Axis style tool touch off
	if 'tool_touchoff_selected_pb' in parent.child_names:
		 # check to see if at least one axis select radio button is there
		for joint in range(9):
			item = f'axis_select_{joint}'
			if item in parent.child_names:
				parent.tool_touchoff_selected_pb.clicked.connect(partial(dialogs.tool_touchoff_selected, parent))
				parent.tool_touchoff_controls.append('tool_touchoff_selected_pb')
				break
		else:
			title = 'Configuration Error'
			msg = ('The "tool_touchoff_selected_pb" was found '
			'but no axis_select radio buttons were found.')
			info = 'The "tool_touchoff_selected_pb" will be disabled!'
			dialogs.error_msg_ok(parent, title, msg, info)
			parent.tool_touchoff_selected_pb.setEnabled(False)

def setup_touchoff(parent): # touchoff an axis
	# check for required items touchoff_le touchoff_pb_{axis} touchoff_system_cb
	if 'touchoff_le' in parent.child_names:
		parent.touchoff_le.setText('0')
		if parent.touchoff_le.property('input') == 'number': # enable the number pad
			parent.touchoff_le.installEventFilter(parent)
			parent.number_le.append('touchoff_le')

	# setup touch off buttons, source is a QLineEdit for that button
	# source just needs to verify that the QLineEdit exists
	# also need to check to see if the axis is in the configuration
	for axis in AXES:
		item = f'touchoff_pb_{axis}'
		if item in parent.child_names:
			source = getattr(parent, item).property('source')
			if source is None:
				if 'touchoff_le' in parent.child_names: # check for touchoff_le
					getattr(parent, item).clicked.connect(partial(getattr(commands, 'touchoff'), parent))
					parent.axis_touchoff_controls.append(item)
				else:
					title = 'Configuration Error'
					msg = ('The Touchoff Axis button requires a QLineEdit named '
					'touchoff_le or a Dynamic Property named source that '
					'has the name of the QLineEdit to be used.')
					info = f'The "{item}" button will be disabled!'
					dialogs.error_msg_ok(parent, title, msg, info)
					getattr(parent, item).setEnabled(False)
					getattr(parent, item).setText('Error!')
			else: # property source is found
				if source in parent.child_names:
					getattr(parent, item).clicked.connect(partial(getattr(commands, 'touchoff'), parent))
					parent.axis_touchoff_controls.append(item)
					getattr(parent, source).setText('0')
				else:
					title = 'Configuration Error'
					msg = (f'The Tool Touchoff button source object name "{source}" for '
					f'button "{item}" was not found.')
					info = f'The QPushButton "{item}" will be disabled.'
					dialogs.error_msg_ok(parent, title, msg, info)
					getattr(parent, item).setEnabled(False)
					getattr(parent, item).setText('Error!')

def setup_touchoff_current(parent):
	for axis in AXES:
		name = f'zero_pb_{axis}'
		if name in parent.child_names:
			getattr(parent, name).clicked.connect(
				lambda clicked, a=axis: commands.touchoff_current(parent, a)
			)
			parent.mdi_controls.append(name)

	if 'zero_pb_all' in parent.child_names:
		parent.zero_pb_all.clicked.connect(
			lambda clicked: commands.touchoff_current(parent, 'all')
		)
		parent.mdi_controls.append('zero_pb_all')


def setup_touchoff_selected(parent):
	# setup Axis style touch off buttons
	if 'touchoff_selected_pb' in parent.child_names:
		for i in range(9):
			if f'axis_select_{i}' in parent.child_names:
				parent.touchoff_selected_pb.clicked.connect(partial(dialogs.touchoff_selected, parent))
				parent.axis_touchoff_controls.append('touchoff_selected_pb')
				break
		else:
			title = 'Configuration Error'
			msg = ('The "touchoff_selected_pb" was found '
			'but no axis_select radio buttons were found.')
			info = 'The push button "touchoff_selected_pb" will be disabled.'
			dialogs.error_msg_ok(parent, title, msg, info)
			parent.touchoff_selected_pb.setEnabled(False)

	for axis in AXES:
		item = f'tool_touchoff_{axis}'
		if item in parent.child_names:
			source = getattr(parent, item).property('source')
			if source is None: # check for tool_touchoff_le
				if 'tool_touchoff_le' in parent.child_names:
					getattr(parent, item).clicked.connect(partial(getattr(commands, 'tool_touchoff'), parent))
					parent.tool_touchoff_controls.append(item)
				else:
					title = 'Configuration Error'
					msg = ('The Tool Touchoff Button requires the Tool Offset Line Edit '
					'"tool_touchoff_le" or a Dynamic Property named "source" that '
					'has the object name of the Line Edit to be used.')
					info = 'The Tool Touch Off Button will be disabled'
					dialogs.error_msg_ok(parent, title, msg, info)
					getattr(parent, item).setEnabled(False)
					getattr(parent, item).setText('Error!')
			else: # property source is found
				if source in parent.child_names:
					getattr(parent, item).clicked.connect(partial(getattr(commands, 'tool_touchoff'), parent))
					parent.tool_touchoff_controls.append(item)
					getattr(parent, source).setText('0')
				else: # the source was not found
					title = 'Configuration Error'
					msg = (f'The Tool Touch Off line edit "{source}" for "{item}" was not found.')
					info = f'The push button "{item}" will be disabled.'
					dialogs.error_msg_ok(parent, title, msg, info)
					getattr(parent, item).setEnabled(False)
					getattr(parent, item).setText('Error!')

def setup_sliders(parent):
	if 'feed_override_sl' in parent.child_names:
		parent.feed_override_sl.valueChanged.connect(partial(utilities.feed_override, parent))
		parent.feed_override_sl.blockSignals(True)
		parent.feed_override_sl.setMaximum(int(float(parent.max_feed_override) * 100))
		parent.feed_override_sl.setValue(100)
		parent.feed_override_sl.blockSignals(False)

	if 'rapid_override_sl' in parent.child_names:
		parent.rapid_override_sl.valueChanged.connect(partial(utilities.rapid_override, parent))
		parent.rapid_override_sl.blockSignals(True)
		parent.rapid_override_sl.setMaximum(100)
		parent.rapid_override_sl.setValue(100)
		parent.rapid_override_sl.blockSignals(False)

	if 'max_vel_sl' in parent.child_names:
		if parent.max_linear_vel:
			parent.max_vel_sl.valueChanged.connect(partial(utilities.max_velocity, parent))
			max_units_min = int(float(parent.max_linear_vel) * 60)
			parent.max_vel_sl.blockSignals(True)
			parent.max_vel_sl.setMaximum(max_units_min)
			parent.max_vel_sl.setValue(max_units_min)
			parent.max_vel_sl.blockSignals(False)
		else:
			title = 'Configuration Error'
			msg = ('The [TRAJ] section key MAX_LINEAR_VELOCITY was not found.')
			info = 'The max_linear_vel slider will be disabled\n'
			dialogs.error_msg_ok(parent, title, msg, info)
			parent.max_vel_sl.setEnabled(False)

def setup_overrides(parent): # jog limit switch override checkbox
	if 'override_limits_cb' in parent.child_names:
		parent.override_limits_cb.setEnabled(False)

def setup_defaults(parent):
	if 'optional_stop_pb' in parent.child_names:
		if parent.optional_stop_pb.isChecked():
			parent.command.set_optional_stop(True)
		else:
			parent.command.set_optional_stop(False)

	if parent.open_file and parent.open_file != '""':
		actions.load_file(parent, parent.open_file)

def setup_probing(parent):
	# any object name that starts with probe_ is disabled
	for child in parent.child_names:
		if child.startswith('probe_'):
			if isinstance(parent.findChild(QWidget, child), QPushButton):
				getattr(parent, child).setEnabled(False)
				if 'probing_enable_pb' in parent.child_names:
					parent.probe_controls.append(child)
				else:
					title = 'Configuration Error'
					msg = (f'The Probe Control "{child}" was found but the Probing Enable '
					'Push Button "probing_enable_pb" was not found. Probe controls '
					'require the "probing_enable_pb" to function.')
					info = f'The "{child}" will be disabled.'
					dialogs.error_msg_ok(parent, title, msg, info)
					getattr(parent, child).setText('Error!')

	if len(parent.probe_controls) > 0:
		if 'probing_enable_pb' in parent.child_names:
			if not parent.probing_enable_pb.isCheckable():
				parent.probing_enable_pb.setCheckable(True)
			parent.probing_enable_pb.toggled.connect(partial(probe.toggle, parent))
			parent.probe_enable.append('probing_enable_pb')

			on_text = parent.probing_enable_pb.property('on_text')
			off_text = parent.probing_enable_pb.property('off_text')
			if None not in [on_text, off_text]:
				parent.probing_enable_pb.setText(off_text)
			#if parent.probe_enable_off_color:
			#	parent.probing_enable_pb.setStyleSheet(parent.probe_enable_off_color)

def setup_set_var(parent):
	# variables are floats so only put them in a QDoubleSpinBox
	var_file = os.path.join(parent.config_path, parent.var_file)
	with open(var_file, 'r') as f:
		var_list = f.readlines()

	parent.set_var = {}
	for child in parent.findChildren(QDoubleSpinBox):
		if child.property('function') == 'set_var':
			obj_name = child.objectName()
			var = child.property('variable')
			if var not in ['', None]:
				for line in var_list:
					if line.startswith(var):
						child.setValue(float(line.split()[1]))
						found = True
						child.valueChanged.connect(partial(utilities.var_value_changed, parent))
						parent.set_var[obj_name] = var
						parent.homed_controls.append(obj_name)
						break
				else:
					title = 'Configuration Error'
					msg = (f'The set parameter Dynamic Property "variable" "{var}" for '
					f'"{obj_name}" was not found in the parameters file '
					f'"{parent.var_file}".')
					info = f'The "{obj_name}"" will be disabled'
					dialogs.error_msg_ok(parent, title, msg, info)
					child.setEnabled(False)
			else:
				title = 'Configuration Error'
				msg = (f'The set parameter Dynamic Property "variable" for '
				f'"{obj_name}" was not found or it is blank.')
				info = f'The "{obj_name}" will be disabled'
				dialogs.error_msg_ok(parent, title, msg, info)
				child.setEnabled(False)

def setup_watch_var(parent):
	parent.watch_var = {}
	for child in parent.findChildren(QLabel):
		if child.property('function') == 'watch_var':
			var = child.property('variable')
			prec = child.property('precision')
			prec = prec if prec is not None else 6
			obj_name = child.objectName()
			parent.watch_var[obj_name] = [var, prec]

	if len(parent.watch_var) > 0: # update the labels
		var_file = os.path.join(parent.config_path, parent.var_file)
		with open(var_file, 'r') as f:
			var_list = f.readlines()
		for key, value in parent.watch_var.items():
			for line in var_list:
				if line.startswith(value[0]):
					getattr(parent, key).setText(f'{float(line.split()[1]):.{value[1]}f}')

def setup_hal(parent):
	# LinuxCNC all imports are handled above, is there any way to improve this code?
	# this creates all the HAL pins for HAL widgets

	hal_labels = []
	hal_avr_f_labels = [] # average float labels
	hal_avr_i_labels = [] # average int labels
	hal_ms_labels = [] # multi state labels
	hal_pushbuttons = []
	hal_checkboxes = []
	hal_radiobuttons = []
	hal_spinboxes = []
	hal_dbl_spinboxes = []
	hal_sliders = []
	hal_lcds = []
	hal_progressbar = []
	parent.hal_io_check = {}
	parent.hal_io_int = {}
	parent.hal_io_float = {}
	parent.hal_avr_float = {}
	parent.hal_avr_int = {}
	parent.hal_readers = {}
	parent.hal_ms_labels = {}
	parent.hal_bool_labels = {}
	parent.hal_integer_labels = {}
	parent.hal_float_labels = {}
	parent.hal_float_lcds = {}
	parent.hal_progressbars = {}

	var_file = os.path.join(parent.config_path, parent.var_file)
	with open(var_file, 'r') as f:
		var_list = f.readlines()

	##### HAL LED #####
	# These are not QLabel but Indicator
	# All validity checks are done when the Indicator is created
	for child in parent.findChildren(Indicator):
		if child.property('function') == 'hal_led':
			pin_name = child.property('pin_name')
			#hal_dir = getattr(hal, f'HAL_IN')
			if not validate_pin_name(parent, child):
				continue
			setattr(parent, f'{pin_name}', parent.halcomp.newpin(pin_name, ACTIVE_TYPES['BOOL'], ACTIVE_DIRS['IN']))

	##### HAL_LED_TEXT_LABELS #####
	# These are not QLabel but LEDTextLabel
	# All validity checks are done when the LEDTextLabel is created
	for child in parent.findChildren(LEDTextLabel):
		if child.property('function') == 'hal_led_text':
			pin_name = child.property('pin_name')
			#hal_dir = getattr(hal, 'HAL_IN')
			if not validate_pin_name(parent, child):
				continue
			setattr(parent, f'{pin_name}', parent.halcomp.newpin(pin_name, ACTIVE_TYPES['BOOL'], ACTIVE_DIRS['IN']))

	##### HAL_LED_LABELS #####
	# These are not QLabel but IndicatorLabel
	# All validity checks are done when the IndicatorLabel is created
	for child in parent.findChildren(IndicatorLabel):
		if child.property('function') == 'hal_led_label':
			pin_name = child.property('pin_name')
			#hal_dir = getattr(hal, 'HAL_IN')
			if not validate_pin_name(parent, child):
				continue
			setattr(parent, f'{pin_name}', parent.halcomp.newpin(pin_name, ACTIVE_TYPES['BOOL'], ACTIVE_DIRS['IN']))

	##### HAL_LED_BUTTONS #####
	# these are not QPushButtons but LEDButton
	# All validity checks are done when the LEDButton is created
	for child in parent.findChildren(LEDButton):

		if child.property('function') == 'hal_led_button':
			pin_name = child.property('pin_name')
			#hal_dir = getattr(hal, 'HAL_OUT')
			if not validate_pin_name(parent, child):
				continue
			setattr(parent, f'{pin_name}', parent.halcomp.newpin(pin_name, ACTIVE_TYPES['BOOL'], ACTIVE_DIRS['OUT']))
			pin = getattr(parent, f'{pin_name}')
			set_hal_enables(parent, child)
			confirm = child.property('confirm')

			if child.isCheckable() and not confirm:
				child.toggled.connect(lambda checked, pin=pin: (pin.set(checked)))
				# set the hal pin default
				setattr(parent.halcomp, pin_name, child.isChecked())
			elif child.isCheckable() and confirm:
				child.toggled.connect(partial(utilities.hal_confirm, parent))
			else:
				child.pressed.connect(lambda pin=pin: (pin.set(True)))
				child.released.connect(lambda pin=pin: (pin.set(False)))

	##### HAL_IO #####
	for child in parent.findChildren(QWidget):
		if not isdeleted(child):  
			if child.property('function') == 'hal_io':
				obj_name = child.objectName()
				pin_name = child.property('pin_name')
				hal_type_name = child.property('hal_type')

				if isinstance(child, QCheckBox):
					if not validate_pin_name(parent, child):
						continue

					setattr(parent, f'{pin_name}', parent.halcomp.newpin(pin_name, ACTIVE_TYPES['BOOL'], ACTIVE_DIRS['IO']))
					child.stateChanged.connect(partial(utilities.update_hal_io, parent))
					parent.hal_io_check[obj_name] = pin_name
					set_hal_enables(parent, child)

				elif isinstance(child, QPushButton):
					if not validate_pin_name(parent, child):
						continue

					if child.isCheckable():
						setattr(parent, f'{pin_name}', parent.halcomp.newpin(pin_name, ACTIVE_TYPES['BOOL'], ACTIVE_DIRS['IO']))
						child.toggled.connect(partial(utilities.update_hal_io, parent))
						parent.hal_io_check[obj_name] = pin_name
						set_hal_enables(parent, child)
					else:
						title = 'Configuration Error'
						msg = (f'The push button "{obj_name}" must be '
						'set to checkable to be a I/O button.')
						info = 'The push button will be disabled.'
						dialogs.error_msg_ok(parent, title, msg, info)
						child.setEnabled(False)
						child.setText('Error!')
						continue

				elif isinstance(child, QRadioButton):
					if not validate_pin_name(parent, child):
						continue

					setattr(parent, f'{pin_name}', parent.halcomp.newpin(pin_name, ACTIVE_TYPES['BOOL'], ACTIVE_DIRS['IO']))
					child.toggled.connect(partial(utilities.update_hal_io, parent))
					parent.hal_io_check[obj_name] = pin_name
					set_hal_enables(parent, child)

				elif isinstance(child, QSpinBox):
					if not validate_pin_name(parent, child):
						continue

					hal_type = validate_hal_type(parent, child)
					valid_types = (ACTIVE_TYPES['SINT'], ACTIVE_TYPES['UINT'])
					if hal_type is not None and hal_type in valid_types:
						setattr(parent, f'{pin_name}', parent.halcomp.newpin(pin_name, hal_type, ACTIVE_DIRS['IO']))
						child.valueChanged.connect(partial(utilities.update_hal_io, parent))
						parent.hal_io_int[obj_name] = pin_name
						set_hal_enables(parent, child)

				elif isinstance(child, QSlider):
					if not validate_pin_name(parent, child):
						continue

					hal_type = validate_hal_type(parent, child)
					valid_types = (ACTIVE_TYPES['SINT'], ACTIVE_TYPES['UINT'])
					if hal_type is not None and hal_type in valid_types:
						setattr(parent, f'{pin_name}', parent.halcomp.newpin(pin_name, hal_type, ACTIVE_DIRS['IO']))
						child.valueChanged.connect(partial(utilities.update_hal_io, parent))
						parent.hal_io_int[obj_name] = pin_name
						set_hal_enables(parent, child)

				elif isinstance(child, QDoubleSpinBox):
					if not validate_pin_name(parent, child):
						continue

					setattr(parent, f'{pin_name}', parent.halcomp.newpin(pin_name, ACTIVE_TYPES['REAL'], ACTIVE_DIRS['IO']))
					child.valueChanged.connect(partial(utilities.update_hal_io, parent))
					parent.hal_io_float[obj_name] = pin_name
					set_hal_enables(parent, child)

	for child in parent.findChildren(QWidget):
		if child.property('function') == 'hal_pin':
			if isinstance(child, QPushButton):
				hal_pushbuttons.append(child)
			elif isinstance(child, QCheckBox):
				hal_checkboxes.append(child)
			elif isinstance(child, QRadioButton):
				hal_radiobuttons.append(child)
			elif isinstance(child, QSpinBox):
				hal_spinboxes.append(child)
			elif isinstance(child, QDoubleSpinBox):
				hal_dbl_spinboxes.append(child)
			elif isinstance(child, QSlider):
				hal_sliders.append(child)
			elif isinstance(child, QLabel):
				hal_labels.append(child)
			elif isinstance(child, QProgressBar):
				hal_progressbar.append(child)
			elif isinstance(child, QLCDNumber):
				hal_lcds.append(child)
		elif child.property('function') == 'hal_avr_f':
			if isinstance(child, QLabel):
				hal_avr_f_labels.append(child)
		elif child.property('function') == 'hal_avr_i':
			if isinstance(child, QLabel):
				hal_avr_i_labels.append(child)
		elif child.property('function') == 'hal_msl':
			if isinstance(child, QLabel):
				hal_ms_labels.append(child)

	##### HAL PUSHBUTTON #####
	if len(hal_pushbuttons) > 0:
		for child in hal_pushbuttons:
			obj_name = child.objectName()
			pin_name = child.property('pin_name')
			state_off = child.property('state_off')
			home_required = child.property('required')
			confirm = child.property('confirm')

			if confirm and not child.isCheckable():
				title = 'Configuration Error'
				msg = ('Confirm only works with a QPushButton set to checkable. '
				f'The {obj_name} QPushButton with the text of {child.text()} '
				'will not use the confirm option.')
				info = 'Set the QPushButton to checkable.'
				dialogs.error_msg_ok(parent, title, msg, info)
				continue

			if not validate_pin_name(parent, child):
				continue

			controls = ['open_pb', 'edit_pb', 'reload_pb', 'edit_tool_table_pb',
			'edit_ladder_pb', 'reload_tool_table_pb', 'save_pb', 'save_as_pb',
			'quit_pb', 'estop_pb', 'power_pb', 'run_pb', 'run_from_line_pb',
			'step_pb', 'pause_pb', 'resume_pb', 'stop_pb', 'home_all_pb',
			'unhome_all_pb', 'manual_mode_pb', 'flood_pb', 'mist_pb',
			'clear_errors_pb', 'copy_errors_pb', 'clear_info_pb', 'show_hal_pb',
			'hal_meter_pb', 'hal_scope_pb', 'about_pb', 'quick_reference_pb']

			for i in range(9):
				controls.append(f'home_pb_{i}')
				controls.append(f'unhome_pb_{i}')

			for axis in AXES:
				controls.append(f'clear_{axis}_pb')

			if obj_name in controls:
				title = 'Configuration Error'
				msg = (f'The control "{obj_name}" can not be a HAL pin.')
				info = 'The HAL pin will not be created!'
				dialogs.error_msg_ok(parent, title, msg, info)
				continue

			#hal_dir = getattr(hal, 'HAL_OUT')
			setattr(parent, f'{pin_name}', parent.halcomp.newpin(pin_name, ACTIVE_TYPES['BOOL'], ACTIVE_DIRS['OUT']))
			pin = getattr(parent, f'{pin_name}')

			if child.isCheckable() and not confirm:
				child.toggled.connect(lambda checked, pin=pin: (pin.set(checked)))
				# set the hal pin default
				setattr(parent.halcomp, pin_name, child.isChecked())
			elif child.isCheckable() and confirm:
				child.toggled.connect(partial(utilities.hal_confirm, parent))
			else:
				child.pressed.connect(lambda pin=pin: (pin.set(True)))
				child.released.connect(lambda pin=pin: (pin.set(False)))

			set_hal_enables(parent, child)

	##### HAL CHECKBOX #####
	elif len(hal_checkboxes) > 0:
		for child in hal_checkboxes:
			obj_name = child.objectName()
			pin_name = child.property('pin_name')

			if not validate_pin_name(parent, child):
				continue

			#hal_dir = getattr(hal, 'HAL_OUT')
			setattr(parent, f'{pin_name}', parent.halcomp.newpin(pin_name, ACTIVE_TYPES['BOOL'], ACTIVE_DIRS['OUT']))
			pin = getattr(parent, f'{pin_name}')


	##### HAL RADIOBUTTON #####
	elif len(hal_radiobuttons) > 0:
		for child in hal_checkboxes:
			obj_name = child.objectName()
			pin_name = child.property('pin_name')

			if not validate_pin_name(parent, child):
				continue

			#hal_dir = getattr(hal, 'HAL_OUT')
			setattr(parent, f'{pin_name}', parent.halcomp.newpin(pin_name, ACTIVE_TYPES['BOOL'], ACTIVE_DIRS['OUT']))
			pin = getattr(parent, f'{pin_name}')

	##### HAL SPINBOX #####
	if len(hal_spinboxes) > 0: # QSpinBox can be either signed or unsigned int
		for child in hal_spinboxes:
			obj_name = child.objectName()
			pin_name = child.property('pin_name')
			hal_type_name = child.property('hal_type')

			if not validate_pin_name(parent, child):
				continue

			hal_type = validate_hal_type(parent, child)
			valid_types = (ACTIVE_TYPES['SINT'], ACTIVE_TYPES['UINT'])

			if hal_type is not None:
				parent.halcomp.newpin(pin_name, hal_type, ACTIVE_DIRS['OUT'])
				setattr(parent.halcomp, pin_name, child.value())
				child.valueChanged.connect(partial(utilities.update_hal_spinbox, parent))
				set_hal_enables(parent, child)

	##### HAL Double Spinboxes #####
	if len(hal_dbl_spinboxes) > 0:
		for child in hal_dbl_spinboxes:
			obj_name = child.objectName()
			pin_name = child.property('pin_name')

			if not validate_pin_name(parent, child):
				continue

			parent.halcomp.newpin(pin_name, ACTIVE_TYPES['REAL'], ACTIVE_DIRS['OUT'])
			# set the default value of the spin box to the hal pin
			setattr(parent.halcomp, pin_name, child.value())
			child.valueChanged.connect(partial(utilities.update_hal_spinbox, parent))

			set_hal_enables(parent, child)

	##### HAL SLIDERS #####
	if len(hal_sliders) > 0:
		valid_types = (ACTIVE_TYPES['SINT'], ACTIVE_TYPES['UINT'])

		for child in hal_sliders:
			obj_name = child.objectName()
			pin_name = child.property('pin_name')
			hal_type_name = child.property('hal_type')

			if not validate_pin_name(parent, child):
				continue

			hal_type = validate_hal_type(parent, child)
			if hal_type is not None:

				#hal_dir = getattr(hal, 'HAL_OUT')
				parent.halcomp.newpin(pin_name, hal_type, ACTIVE_DIRS['OUT'])
				# set the default value of the spin box to the hal pin
				setattr(parent.halcomp, pin_name, child.value())
				child.valueChanged.connect(partial(utilities.update_hal_slider, parent))
				set_hal_enables(parent, child)

	##### HAL LCD #####
	if len(hal_lcds) > 0:
		valid_types = (ACTIVE_TYPES['SINT'], ACTIVE_TYPES['UINT'],
			ACTIVE_TYPES['REAL'])

		for child in hal_lcds:
			obj_name = child.objectName()
			pin_name = child.property('pin_name')
			hal_type_name = child.property('hal_type')

			if not validate_pin_name(parent, child):
				continue

			hal_type = validate_hal_type(parent, child)

			if hal_type is not None:
				#hal_dir = getattr(hal, 'HAL_IN')
				setattr(parent, f'{pin_name}', parent.halcomp.newpin(pin_name, hal_type, ACTIVE_DIRS['IN']))
				# if hal type is float add it to hal_float with precision
				if hal_type == ACTIVE_TYPES["REAL"]: # HAL_FLOAT or REAL
					p = child.property('precision')
					p = p if p is not None else parent.default_precision
					parent.hal_float_lcds[f'{obj_name}'] = [pin_name, p] # lcd ,status item, precision
				else:
					integer_digits = child.property('integer_digits')
					parent.hal_readers[obj_name] = [pin_name, integer_digits]
			else:
				title = 'Configuration Error'
				msg = (f'The HAL Type "{hal_type_name}" is not a valid type for a HAL LCD. ')
				info = f'The HAL LCD "{obj_name}" will be disabled.'
				dialogs.error_msg_ok(parent, title, msg, info)
				child.setEnabled(False)
				continue

	##### HAL LABEL #####
	if len(hal_labels) > 0:

		for child in hal_labels:
			obj_name = child.objectName()
			pin_name = child.property('pin_name')
			hal_type_name = child.property('hal_type')

			if not validate_pin_name(parent, child):
				continue

			hal_type = validate_hal_type(parent, child)
			#hal_type = resolve_hal_type(label.property('hal_type'))
			if hal_type is not None:
				true_text = child.property('true_text')
				false_text = child.property('false_text')
				#hal_dir = getattr(hal, 'HAL_IN')

				##### HAL BIT LABEL #####
				if hal_type == ACTIVE_TYPES['BOOL']:
					if true_text is None or true_text.strip() == '':
						true_text = 'True'
					if false_text is None or false_text.strip() == '':
						false_text = 'False'
					parent.hal_bool_labels[obj_name] = [pin_name, true_text, false_text]
					setattr(parent, pin_name, parent.halcomp.newpin(pin_name, hal_type, ACTIVE_DIRS['IN']))
					continue

				##### HAL INTEGER LABEL #####
				if hal_type in (ACTIVE_TYPES['SINT'], ACTIVE_TYPES['UINT']):
					if child.property('integer_digits'):
						title = 'Configuration Error'
						msg = ('The Dynamic Property "integer_digits" has been replaced with '
						'"zero_padding" which better describes what the property is for.')
						info = 'The "integer_digits" is no longer used.'
						dialogs.error_msg_ok(parent, title, msg, info)
					zero_padding = child.property('zero_padding')
					if zero_padding in [None, '']:
						zero_padding = 00
					parent.hal_integer_labels[obj_name] = [pin_name, zero_padding]
					setattr(parent, pin_name, parent.halcomp.newpin(pin_name, hal_type, ACTIVE_DIRS['IN']))
					continue

				##### HAL FLOAT LABEL #####
				if hal_type == ACTIVE_TYPES['REAL']:
					p = child.property('precision')
					p = p if p is not None else parent.default_precision
					parent.hal_float_labels[obj_name] = [pin_name, p] # label ,status item, precision
					setattr(parent, pin_name, parent.halcomp.newpin(pin_name, hal_type, ACTIVE_DIRS['IN']))

	##### HAL AVERAGE FLOAT LABEL #####
	if len(hal_avr_f_labels) > 0:
		for child in hal_avr_f_labels:
			obj_name = child.objectName()
			pin_name = child.property('pin_name')

			if not validate_pin_name(parent, child):
				continue

			s = child.property('samples') or 10
			r = child.property('rounding') or parent.default_precision

			setattr(parent, f'{pin_name}', parent.halcomp.newpin(pin_name, TYPE_ALIASES['FLOAT'], ACTIVE_DIRS['IN']))

			p = child.property('precision')
			p = p if p is not None else parent.default_precision

			parent.hal_avr_float[obj_name] = [pin_name, deque([0], maxlen=s), p, r]

	##### HAL AVERAGE INT LABEL #####
	if len(hal_avr_i_labels) > 0:

		for child in hal_avr_i_labels:
			obj_name = child.objectName()
			pin_name = child.property('pin_name')
			hal_type_name = child.property('hal_type')
			hal_type = validate_hal_type(parent, child)

			if not validate_pin_name(parent, child):
				continue

			s = child.property('samples') or 10

			if hal_type in (ACTIVE_TYPES['SINT'], ACTIVE_TYPES['UINT']): # FIXME need to standardize this

				setattr(parent, f'{pin_name}', parent.halcomp.newpin(pin_name, hal_type, ACTIVE_DIRS['IN']))
				parent.hal_avr_int[obj_name] = [pin_name, deque([0], maxlen=s)]

	##### HAL MULTI STATE LABEL #####
	if len(hal_ms_labels) > 0:
		for child in hal_ms_labels:
			obj_name = child.objectName()
			pin_name = child.property('pin_name')

			if not validate_pin_name(parent, child):
				continue

			#hal_dir = getattr(hal, 'HAL_IN')
			setattr(parent, f'{pin_name}"', parent.halcomp.newpin(pin_name, TYPE_ALIASES['UINT'], ACTIVE_DIRS['IN']))
			# 1. Get the list of all dynamic property names (as QByteArray)
			prop_names = child.dynamicPropertyNames()
			# 2. Iterate through them, decode, and fetch values
			dynamic_props = {}
			for name in prop_names:
				prop_name = name.data().decode("utf-8")
				prop_value = child.property(prop_name)
				# Store in a dictionary
				dynamic_props[prop_name] = prop_value
			text_dict = {}

			# test for at least one key
			if not any(key.startswith('text_') for key in dynamic_props.keys()):
				title = 'Configuration Error'
				msg = (f'The HAL Multi State Label requires at least one Dynamic '
				'Property that starts with "text_".')
				info = f'The "{obj_name}" will be disabled.'
				dialogs.error_msg_ok(parent, title, msg, info)
				child.setEnabled(False)
				child.setText('Error!')
				continue

			for key, value in dynamic_props.items():
				if key.startswith('text_'):
					num = key.split('_')[-1]
					if utilities.is_int(num):
						text_dict[int(num)] = value
					else:
						title = 'Configuration Error'
						msg = (f'HAL Multi State Label "{obj_name}" Dynamic Property '
						f'"{key}" suffix "{num}" did not evaluate to an integer. The HAL '
						'pin can not be created.')
						info = f'The "{obj_name}" will be disabled.'
						dialogs.error_msg_ok(parent, title, msg, info)
						child.setEnabled(False)
						child.setText('Error!')
						continue

			parent.hal_ms_labels[obj_name] = [pin_name, text_dict]

	##### HAL PROGRESSBAR #####
	if len(hal_progressbar) > 0:
		for child in hal_progressbar:
			obj_name = child.objectName()
			pin_name = child.property('pin_name')

			if not validate_pin_name(parent, child):
				continue

			#hal_type = getattr(hal, 'HAL_U32')
			#hal_dir = getattr(hal, 'HAL_IN')
			setattr(parent, f'{pin_name}', parent.halcomp.newpin(pin_name, TYPE_ALIASES['UINT'], ACTIVE_DIRS['IN']))
			parent.hal_progressbars[obj_name] = pin_name

	##### HAL TOOL CHANGE #####
	setattr(parent, 'tc_ok', parent.halcomp.newpin('tc-ok', TYPE_ALIASES['BOOL'], ACTIVE_DIRS['IN']))

	# Wrap the pin with hal_glib to enable signals
	parent.pin_watcher = hal_glib.GPin(parent.tc_ok)

	parent.halcomp.ready()
	if 'hal_comp_name_lb' in parent.child_names:
		parent.hal_comp_name_lb.setText(f'{parent.halcomp}')

def setup_hal_io_state(parent):
	# Mapping of dictionary names to their respective UI setter methods
	io_mappings = [
		(parent.hal_io_check, "setChecked"),
		(parent.hal_io_int, "setValue"),
		(parent.hal_io_float, "setValue")
	]

	for io_dict, setter_method in io_mappings:
		for ui_key, hal_pin in io_dict.items():
			# 1. Get the current state from the HAL pin
			hal_value = getattr(parent.halcomp, hal_pin)

			# 2. Find the target UI widget
			ui_element = getattr(parent, ui_key)

			# 3. Apply the HAL state directly to the UI widget
			getattr(ui_element, setter_method)(hal_value)

def check_pin_exists(parent, child, *pins):
	# make a list of pins and issues for the dialog.error_msg_ok
	name = child.objectName()
	pins_ok = False
	msg = None
	for pin in pins:
		pin_name = child.property(pin)
		if pin_name is None: # update msg
			msg = (f'Watch Label {name} pin "{pin}" is missing.')
			pins_ok = False
		elif not isinstance(pin_name, str): # update msg
			msg = (f'Watch Label {name} pin "{pin}" is not a string')
			pins_ok = False
		elif pin_name.strip() == '': # update msg
			msg = (f'Watch Label {name} pin "{pin}" is blank')
			pins_ok = False
		elif pin_name is not None: # try if pin exists
			try:
				hal.get_value(pin_name)
				pins_ok = True
			except RuntimeError: # update msg
				msg = (f'Watch Label {name} HAL pin "{pin_name}" not found')
				pins_ok = False
		if msg is not None:
			title = 'Configuration Error'
			info = 'The Label will be disabled!'
			dialogs.error_msg_ok(parent, title, msg, info)
			child.setText('Error!')
			child.setEnabled(False)
			msg = None
	if not pins_ok:
		child.setText('Error!')
	return pins_ok

def setup_hal_watch(parent):
	# Initialize HAL watch storage dictionaries
	parent.hal_watch_bit = {}
	parent.hal_watch_int = {}
	parent.hal_watch_float = {}
	parent.hal_watch_time_hm = {}
	parent.hal_watch_time_hms = {}

	for child in parent.findChildren(QLabel):
		if child.property('function') is not None:
			match child.property('function'):
				case 'hal_watch_bit':
					if check_pin_exists(parent, child, 'pin_name'):
						pin = child.property('pin_name')
						parent.hal_watch_bit[child.objectName()] = pin
				case 'hal_watch_int':
					if check_pin_exists(parent, child, 'pin_name'):
						pin = child.property('pin_name')
						parent.hal_watch_int[child.objectName()] = pin
				case 'hal_watch_float':
					if check_pin_exists(parent, child, 'pin_name'):
						pin = child.property('pin_name')
						p = child.property('precision')
						precision = p if p is not None else parent.default_precision
						parent.hal_watch_float[child.objectName()] = [pin, precision]
				case 'hal_watch_time_hm':
					if check_pin_exists(parent, child, 'hours', 'minutes'):
						pins = [child.property('hours'), child.property('minutes')]
						parent.hal_watch_time_hm[child.objectName()] = pins
				case 'hal_watch_time_hms':
					if check_pin_exists(parent, child, 'hours', 'minutes', 'seconds'):
						pins = [child.property('hours'), child.property('minutes'), child.property('seconds')]
						parent.hal_watch_time_hms[child.objectName()] = pins

def setup_toolbar(parent):
	if 'flex_E_Stop' in parent.child_names:
		parent.flex_E_Stop.setStyleSheet(parent.selected_style)

def setup_plotter(parent):
	if 'plot_widget' in parent.child_names:
		# add the plotter to the container
		from libflexgui import flexplot
		parent.plotter = flexplot.emc_plot(parent)
		layout = QVBoxLayout(parent.plot_widget)
		layout.addWidget(parent.plotter)

		parent.plotter._font = f'monospace bold {parent.dro_font_size}'

		if parent.plot_background_color:
			parent.plotter.background_color = parent.plot_background_color

		# set view in plotter to default view
		parent.plotter.current_view = parent.default_view

		# set view push button for current view selected
		match parent.default_view:
			case 'p' if 'flex_View_P' in parent.child_names:
				parent.flex_View_P.setStyleSheet(parent.selected_style)
			case 'x' if 'flex_View_X' in parent.child_names:
				parent.flex_View_X.setStyleSheet(parent.selected_style)
			case 'y' if 'flex_View_Y' in parent.child_names:
				parent.flex_View_Y.setStyleSheet(parent.selected_style)
			case 'y2' if 'flex_View_Y2' in parent.child_names:
				parent.flex_View_Y2.setStyleSheet(parent.selected_style)
			case 'z' if 'flex_View_Z' in parent.child_names:
				parent.flex_View_Z.setStyleSheet(parent.selected_style)
			case 'z2' if 'flex_View_Z2' in parent.child_names:
				parent.flex_View_Z2.setStyleSheet(parent.selected_style)

		#key object name, value[0] function, value[1] plot function
		plot_actions = {
		'actionDRO': ['action_toggle_dro', 'enable_dro'],
		'actionLimits': ['action_toggle_limits', 'show_limits'],
		'actionExtents_Option': ['action_toggle_extents_option', 'show_extents_option'],
		'actionLive_Plot': ['action_toggle_live_plot', 'show_live_plot'],
		'actionVelocity': ['action_toggle_velocity', 'show_velocity'],
		'actionMetric_Units': ['action_toggle_metric_units', 'metric_units'],
		'actionProgram': ['action_toggle_program', 'show_program'],
		'actionRapids': ['action_toggle_rapids', 'show_rapids'],
		'actionTool': ['action_toggle_tool', 'show_tool'],
		'actionLathe_Radius': ['action_toggle_lathe_radius', 'show_lathe_radius'],
		'actionDTG': ['action_toggle_dtg', 'show_dtg'],
		'actionOffsets': ['action_toggle_offsets', 'show_offsets'],
		'actionOverlay': ['action_toggle_overlay', 'show_overlay']
		}

		for key, value in plot_actions.items():
			if key in parent.child_names:
				getattr(parent, f'{key}').triggered.connect(partial(getattr(actions, f'{value[0]}'), parent))
				getattr(parent, key).setCheckable(True)
				if parent.settings.contains(f'PLOT/{key}'):
					state = True if parent.settings.value(f'PLOT/{key}') == 'true' else False
				else: # add it and set to default
					state = getattr(parent.plotter, value[1])
					parent.settings.beginGroup('PLOT')
					parent.settings.setValue(key, state)
					parent.settings.endGroup()
				getattr(parent, key).setChecked(state)
				setattr(parent.plotter, value[1], state)

		view_checkboxes = {
			'view_dro_cb': ['action_toggle_dro', 'enable_dro'],
			'view_limits_cb': ['action_toggle_limits', 'show_limits'],
			'view_extents_option_cb': ['action_toggle_extents_option', 'show_extents_option'],
			'view_live_plot_cb': ['action_toggle_live_plot', 'show_live_plot'],
			'view_velocity_cb': ['action_toggle_velocity', 'show_velocity'],
			'view_metric_units_cb': ['action_toggle_metric_units', 'metric_units'],
			'view_program_cb': ['action_toggle_program', 'show_program'],
			'view_rapids_cb': ['action_toggle_rapids', 'show_rapids'],
			'view_tool_cb': ['action_toggle_tool', 'show_tool'],
			'view_lathe_radius_cb': ['action_toggle_lathe_radius', 'show_lathe_radius'],
			'view_dtg_cb': ['action_toggle_dtg', 'show_dtg'],
			'view_offsets_cb': ['action_toggle_offsets', 'show_offsets'],
			'view_overlay_cb': ['action_toggle_overlay', 'show_overlay']
		}

		# if a checkbox is found connect it to the function
		for key, value in view_checkboxes.items():
			if key in parent.child_names:
				getattr(parent, f'{key}').clicked.connect(partial(getattr(actions, f'{value[0]}'), parent))
				if parent.settings.contains(f'PLOT/{key}'):
					state = True if parent.settings.value(f'PLOT/{key}') == 'true' else False
				else: # add it and set to default
					state = getattr(parent.plotter, value[1])
					parent.settings.beginGroup('PLOT')
					parent.settings.setValue(key, state)
					parent.settings.endGroup()
				getattr(parent, key).setChecked(state)
				setattr(parent.plotter, value[1], state)

		view_pushbuttons = {
			'view_dro_pb': ['action_toggle_dro', 'enable_dro'],
			'view_limits_pb': ['action_toggle_limits', 'show_limits'],
			'view_extents_option_pb': ['action_toggle_extents_option', 'show_extents_option'],
			'view_live_plot_pb': ['action_toggle_live_plot', 'show_live_plot'],
			'view_velocity_pb': ['action_toggle_velocity', 'show_velocity'],
			'view_metric_units_pb': ['action_toggle_metric_units', 'metric_units'],
			'view_program_pb': ['action_toggle_program', 'show_program'],
			'view_rapids_pb': ['action_toggle_rapids', 'show_rapids'],
			'view_tool_pb': ['action_toggle_tool', 'show_tool'],
			'view_lathe_radius_pb': ['action_toggle_lathe_radius', 'show_lathe_radius'],
			'view_dtg_pb': ['action_toggle_dtg', 'show_dtg'],
			'view_offsets_pb': ['action_toggle_offsets', 'show_offsets'],
			'view_overlay_pb': ['action_toggle_overlay', 'show_overlay']
		}

		# if a pushbutton is found connect it to the function
		for key, value in view_pushbuttons.items():
			if key in parent.child_names:
				getattr(parent, f'{key}').clicked.connect(partial(getattr(actions, f'{value[0]}'), parent))
				getattr(parent, f'{key}').setCheckable(True)
				if parent.settings.contains(f'PLOT/{key}'):
					state = True if parent.settings.value(f'PLOT/{key}') == 'true' else False
				else: # add it and set to default
					state = getattr(parent.plotter, value[1])
					parent.settings.beginGroup('PLOT')
					parent.settings.setValue(key, state)
					parent.settings.endGroup()
				getattr(parent, key).setChecked(state)
				setattr(parent.plotter, value[1], state)

		if parent.auto_plot_units: # disable metric units
			if 'view_metric_units_cb' in parent.child_names:
				title = 'Configuration Error'
				msg = ('The INI entry PLOT_UNITS = True in the [FLEXGUI] section '
				'disables any metric unit plotter controls.')
				info = 'The "view_metric_units_cb" will be disabled'
				dialogs.error_msg_ok(parent, title, msg, info)
				parent.view_metric_units_cb.setEnabled(False)

				bitch = True
			if 'view_metric_units_pb' in parent.child_names:
				parent.view_metric_units_pb.setEnabled(False)
				title = 'Configuration Error'
				msg = ('The INI entry PLOT_UNITS = True in the [FLEXGUI] section '
				'disables any metric unit plotter controls.')
				info = 'The "view_metric_units_pb" will be disabled'
				dialogs.error_msg_ok(parent, title, msg, info)
				parent.view_metric_units_pb.setEnabled(False)

			if 'actionMetric_Units' in parent.child_names:
				title = 'Configuration Error'
				msg = ('The INI entry PLOT_UNITS = True in the [FLEXGUI] section '
				'disables any metric unit plotter controls.')
				info = 'The "actionMetric_Units" will be disabled'
				dialogs.error_msg_ok(parent, title, msg, info)
				parent.actionMetric_Units.setEnabled(False)

		parent.plotter.update()

		view_controls = {
			'view_rotate_up_pb': ('rotateView', 0, -5),
			'view_rotate_down_pb': ('rotateView', 0, 5),
			'view_rotate_left_pb': ('rotateView', 5, 0),
			'view_rotate_right_pb': ('rotateView', -5, 0),
			'view_pan_up_pb': ('panView', 0, -5),
			'view_pan_down_pb': ('panView', 0, 5),
			'view_pan_left_pb': ('panView', -5, 0),
			'view_pan_right_pb': ('panView', 5, 0),
			'view_zoom_in_pb': ('zoomin',),
			'view_zoom_out_pb': ('zoomout',),
			'view_clear_pb': ('clear_live_plotter',)
		}

		for key, value in view_controls.items():
			if key in parent.child_names:
				button = getattr(parent, key)
				if len(value) == 3:
					method, vertical, horizontal = value
					button.clicked.connect(lambda _, m=method, v=vertical, h=horizontal: (
						getattr(parent.plotter, m)(vertical=v, horizontal=h)
					))
				elif len(value) == 1:
					method = value[0]
					button.clicked.connect(lambda _, m=method: (
						getattr(parent.plotter, m)()
					))

		views = {
			'view_p_pb': 'p',
			'view_x_pb': 'x',
			'view_y_pb': 'y',
			'view_y2_pb': 'y2',
			'view_z_pb': 'z',
			'view_z2_pb': 'z2'
		}

		# this connects the view buttons to the plotter
		for key, value in views.items():
			if key in parent.child_names:
				button = getattr(parent, key)
				button.clicked.connect(lambda _, v=value: (
					parent.plotter.makeCurrent(),
					setattr(parent.plotter, 'current_view', v),
					parent.plotter.set_current_view()
				))

		action_view_controls = {
			'actionView_Zoom_In': 'zoomin',
			'actionView_Zoom_Out': 'zoomout',
			'actionView_Clear': 'clear_live_plotter'
		}

		for key, value in action_view_controls.items():
			if key in parent.child_names:
				action = getattr(parent, key)
				action.triggered.connect(lambda _, m=value: (
					getattr(parent.plotter, m)()))

		# toolbar view actions
		view_actions = {
		'actionView_P': 'p',
		'actionView_X': 'x',
		'actionView_Y': 'y',
		'actionView_Y2': 'y2',
		'actionView_Z': 'z',
		'actionView_Z2': 'z2',
		}

		for key, value in view_actions.items():
			if key in parent.child_names:
				action = getattr(parent, key)
				action.triggered.connect(lambda _, v=value: (
					parent.plotter.makeCurrent(),
					setattr(parent.plotter, 'current_view', v),
					parent.plotter.set_current_view(),
					utilities.sync_toolbuttons(parent, v)
				))

		# Setup Plotter Grid Toggle # FIXME add view_grid_pb
		default_grid_size = 0.0
		menu = parent.findChild(QAction, 'actionGrids') or parent.findChild(QMenu, 'actionGrids')
		if 'view_grid_cb' in parent.child_names:
			if parent.default_grid:
				parent.view_grid_cb.toggled.connect(partial(utilities.toggle_grid, parent))
				if parent.settings.contains(f'PLOT/view_grid_cb'):
					state = True if parent.settings.value(f'PLOT/view_grid_cb') == 'true' else False
					parent.view_grid_cb.setChecked(state)
			else:
				title = 'Configuration Error'
				msg = ('The DEFAULT_GRID key is either missing in the INI file or not '
				'a valid value.')
				info = 'The view_grid_cb checkbox will be disabled'
				dialogs.error_msg_ok(parent, title, msg, info)
				parent.view_grid_cb.setEnabled(False)
				parent.view_grid_cb.setText('Error')

		if 'view_grid_pb' in parent.child_names:
			if parent.default_grid:
				if not parent.view_grid_pb.isCheckable():
					parent.view_grid_pb.setCheckable(True)
				parent.view_grid_pb.toggled.connect(partial(utilities.toggle_grid, parent))
				if parent.settings.contains(f'PLOT/view_grid_pb'):
					state = True if parent.settings.value(f'PLOT/view_grid_pb') == 'true' else False
			else:
				title = 'Configuration Error'
				msg = ('The DEFAULT_GRID key is either missing in the INI file or not '
				'a valid value.')
				info = 'The view_grid_pb pushbutton will be disabled'
				dialogs.error_msg_ok(parent, title, msg, info)
				parent.view_grid_pb.setEnabled(False)
				parent.view_grid_pb.setText('Error')

		# Setup Plotter Grid Menu
		elif menu:
			if not parent.grids: # use default grids
				inch_grids = '0.5 in, 1 in, 2 in, 3 in, 4 in'
				metric_grids = '10 mm, 20 mm, 50 mm, 100 mm, 250 mm'
				default_grids = inch_grids if parent.units == "IN" else metric_grids

			if not isinstance(menu, QMenu):
				# If this action is in a submenu, for example inside "View"
				if menu.menu():
					menu = menu.menu()
				else:
					# Create and attach menu
					new_menu = QMenu(menu.parent())
					menu.setMenu(new_menu)
					menu = new_menu

			grid_settings = (parent.grids or default_grids).split(',')
			for index, item in enumerate(grid_settings):
				item = item.strip()
				text, data, suffix = utilities.is_valid_increment(parent, item)
				if data:
					grid_size = conv_units(data, suffix.lower(), parent.units)
				else:
					title = 'Configuration Error'
					msg = (f'The FLEXGUI PLOT_GRID entry "{item}" is not a '
					'valid unit and will not be used.')
					dialogs.error_msg_ok(parent, title, msg)
					continue

				if grid_size: # If we have a valid grid_size and it is not 0.0
					new_action = QAction(text, parent)
					new_action.setData(grid_size)
					new_action.setCheckable(True)
					new_action.triggered.connect(partial(utilities.update_grid_size, parent, grid_size))
					menu.addAction(new_action)
					if index == 0:
						default_grid_size = grid_size

			current_actions = menu.actions()
			if len(current_actions) > 0:
				new_action = QAction("None", parent)
				new_action.setData(0.0)
				new_action.setCheckable(True)
				new_action.triggered.connect(partial(utilities.update_grid_size, parent, 0.0))
				menu.insertAction(current_actions[0], new_action)

			set_grid_size = parent.settings.value('PLOT/grid_size', default_grid_size, type=float)
			utilities.update_grid_size(parent, set_grid_size)

	else: # no plot widget
		parent.plotter = False

def setup_fsc(parent): # mill feed and speed calculator
	if 'fsc_container' in parent.child_names:
		from libflexgui import fsc
		parent.fsc_calc = fsc.fs_calc(parent)
		layout = QVBoxLayout(parent.fsc_container)
		layout.addWidget(parent.fsc_calc)
		if parent.fsc_container.property('input') == 'number':
			fsc_items = ['fsc_diameter_le', 'fsc_rpm_le', 'fsc_flutes_le', 'fsc_feed_le', 'fsc_chip_load_le']
			for item in fsc_items:
				getattr(parent.fsc_calc, f'{item}').installEventFilter(parent)
				parent.number_le.append(item)

def setup_dsf(parent): # drill speed and feed calculator
	if 'dsf_container' in parent.child_names:
		from libflexgui import dsf
		parent.dsf_calc = dsf.dsf_calc(parent)
		if parent.dsf_container.layout() is None:
			layout = QVBoxLayout(parent.dsf_container)
			layout.setContentsMargins(0, 0, 0, 0)
		else:
			layout = parent.dsf_container.layout()

		layout.addWidget(parent.dsf_calc)

		# touch screen popups
		if parent.dsf_container.property('input') == 'number':
			dsf_items = ['dfs_diameter_le', 'dfs_surface_speed_le']
			for item in dsf_items:
				getattr(parent.dsf_calc, f'{item}').installEventFilter(parent)
				parent.number_le.append(item)

def setup_tpc(parent): # three point center calculator
	if 'tpc_container' in parent.child_names:
		from libflexgui import tpc
		parent.tpc_calc = tpc.tpc_calc(parent)

		# Ensure the target container (bc_calc placeholder) has a layout to hold the widget
		if parent.tpc_container.layout() is None:
			layout = QVBoxLayout(parent.tpc_container)
			layout.setContentsMargins(0, 0, 0, 0)
		else:
			layout = parent.tpc_container.layout()

		layout.addWidget(parent.tpc_calc)

def setup_bcc(parent): # bolt circle g code generator
	if 'bc_gen' in parent.child_names:
		from libflexgui import bcc # bcc.py has all the logic and widgets

		# Instantiate the calculator object/widget passing the parent window reference
		parent.bc_gen_widget = bcc.bc_gen(parent)

		# Ensure the target container has a layout to hold the widget
		if parent.bc_gen.layout() is None:
			layout = QVBoxLayout(parent.bc_gen)
			layout.setContentsMargins(0, 0, 0, 0)
		else:
			layout = parent.bc_gen.layout()

		# Add the generated calculator widget to the container's layout
		layout.addWidget(parent.bc_gen_widget)

def setup_import(parent):
	# Dynamically loads Python modules specified in the INI file
	modules = parent.inifile.findall('FLEXGUI', 'IMPORT_PYTHON') or False

	if modules:
		for module_name in modules:
			_, ext = os.path.splitext(module_name)

			if bool(ext):
				title = 'Configuration Error'
				msg = (f'The INI entry for "IMPORT_PYTHON" "{module_name}" has an '
				'extension. The INI entry is the name only of the python file.')
				info = 'The python module will not be loaded!'
				dialogs.error_msg_ok(parent, title, msg, info)
				continue

			module_path = os.path.join(parent.config_path, f'{module_name}.py')
			if os.path.exists(module_path):
				try:
					sys.path.append(parent.config_path)
					module = importlib.import_module(module_name)
					module.startup(parent)
				except Exception:
					print(traceback.format_exc())
					title = 'Import Failed'
					msg = (f'The python file {module_path} has an error in the module '
					'code.\n'
					f'{traceback.format_exc()}')
					info = 'The python module will not be loaded!'
					dialogs.error_msg_ok(parent, title, msg, info)
			else:
				title = 'Import Failed'
				msg = (f'The python file "{module_path}" was not found.\n')
				info = 'The python module will not be loaded!'
				dialogs.error_msg_ok(parent, title, msg, info)

		# Always remove path from sys.path to prevent namespace pollution
		if parent.config_path in sys.path:
			sys.path.remove(parent.config_path)

def setup_help(parent): # Flex GUI custom help
	children = parent.findChildren(QPushButton)
	for child in children:
		if child.property('function') == 'help':
			child.clicked.connect(partial(dialogs.help_dialog, parent))

def setup_tabs(parent):
	# Pull focus away from other controls (QLineEdits)
	# When a tab is changed.
	for child in parent.findChildren(QTabWidget):
		child.tabBarClicked.connect(parent.setFocus)

def setup_statusbar(parent):
	if 'statusbar' in parent.child_names:
		parent.clear_status_btn = QPushButton('X')
		parent.clear_status_btn.setFixedSize(20, 20)
		parent.clear_status_btn.setStyleSheet('''
			QPushButton {
				min-width: 0px;
				max-width: 20px;
				min-height: 0px;
				max-height: 20px;
				padding: 0px;
				margin: 0px;
				font-weight: bold;
				border: none;
			}
		''')

		parent.clear_status_btn.setToolTip('Dismiss message')
		parent.clear_status_btn.hide()
		parent.clear_status_btn.clicked.connect(parent.statusbar.clearMessage)
		parent.statusbar.addPermanentWidget(parent.clear_status_btn)
		parent.statusbar.messageChanged.connect(partial(utilities.on_status_message_changed, parent))


