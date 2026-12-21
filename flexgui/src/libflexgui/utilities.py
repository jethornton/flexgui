import os, re, time
#from string import digits
from fractions import Fraction

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QAction, QTextFormat, QColor, QPalette
from PyQt6.QtWidgets import QApplication, QTextEdit, QFileDialog, QMenu

import linuxcnc as emc

from libflexgui import dialogs
from libflexgui import actions

def to_int(string, default=0):
	try:
		number = int(string)
		return number
	except ValueError:
		return default

def to_float(string):
	try:
		number = float(string)
		return number
	except ValueError:
		return False

def is_float(string):
	try:
		float(string)
		return True
	except ValueError:
		return False

def is_int(string):
	try:
		int(string)
		return True
	except ValueError:
		return False

def is_number(string):
	try:
		int(string)
		return True
	except ValueError:
		try:
			float(string)
			return True
		except ValueError:
			return False

def fraction_to_float(string):
	try:
		return float(sum(Fraction(s) for s in string.split()))
	except (ValueError, ZeroDivisionError):
		# Return a fallback value or None if parsing fails
		return False 

def convert_fraction(item):
	# strip trailing non digits
	for i in range(len(item) - 1, -1, -1):
		if item[i].isdigit():
			fraction_string = item[:i+1]
			break
	suffix = item[i+1:].strip() if len(item[i+1:].strip()) > 0 else False

	if len(fraction_string.split('/')) == 2: # might be a good number
		match = re.match(r'(\d+)?\s*(\d+)/(\d+)', fraction_string)
		if match:
			whole_number = int(match.group(1)) if match.group(1) else 0
			numerator = int(match.group(2))
			denominator = int(match.group(3))
			# return the decimal number plus suffix
			return whole_number + (numerator / denominator), suffix
	else:
		return False, False

'''
In Python, a function can return multiple values by separating them with commas
in the return statement. When you return multiple values this way, Python
implicitly packages them into a single tuple.

Unpack the tuple into multiple variables: This is the most common and Pythonic
way. List the variable names on the left side of the assignment operator,
separated by commas, corresponding to the order of the returned values.
'''

def is_valid_increment(parent, item): # need to return text ,data and suffix
	if is_number(item): # there is no suffix and it's a valid number
		return f'{item} {parent.units.lower()}', item, parent.units

	if '/' in item: # it might be a fraction
		#for character in item:
		fraction, suffix = convert_fraction(item)
		if fraction and suffix:
			return f'{item}', fraction, 'inch'
		elif fraction and not suffix:
			return f'{item} inch', fraction, 'inch'
		else:
			return False, False, False

	units = ['mm', 'cm', 'um', 'in', 'inch', 'mil']
	if item.endswith(tuple(units)): # test to see if it matches any units
		for suffix in units:
			if item.endswith(suffix):
				increment = item.removesuffix(suffix).strip()
				if is_number(increment):
					return item, increment, suffix
				else:
					return False, False, False
	else: # not a valid increment
		return False, False, False

def string_to_int(string):
	if '.' in string:
		string, digits = string.split('.')
	return int(string)

def string_to_float(string):
	try:
		number = float(string)
		return number
	except ValueError:
		return False

def is_valid_qcolor(color_str):
	# Strip whitespace
	color_str = color_str.strip()

	# Check if hex color
	if color_str.startswith("#"):
		color = QColor(color_str)
		if color.isValid():
			return color

	# Check if comma-separated (RGB / RGBA)
	elif ',' in color_str:
		try:
			# Split by comma and convert to integers
			parts = [int(p.strip()) for p in color_str.split(",")]
			# RGB must have 3 parts, RGBA must have 4 parts
			if len(parts) in [3, 4]:
				# Validate that all color components are between 0 and 255
				if all(0 <= p <= 255 for p in parts):
					if len(parts) == 3: # RGB
						return QColor(parts[0], parts[1], parts[2])
					elif len(parts) == 4: # RGBA
						return QColor(parts[0], parts[1], parts[2], parts[3])
					else:
						return False
		except ValueError:
			pass # Failed to parse numbers
	return False

def file_chooser(parent, caption, dialog_type, nc_code_dir=None):
	if nc_code_dir is None:
		nc_code_dir = parent.nc_code_dir
	options = QFileDialog.Option.DontUseNativeDialog
	file_path = False
	file_dialog = QFileDialog()
	file_dialog.setFileMode(QFileDialog.FileMode.ExistingFile)
	file_dialog.setOptions(QFileDialog.Option.DontUseNativeDialog)
	file_dialog.setWindowTitle('Open File')
	if dialog_type == 'open':
		file_path, file_type = file_dialog.getOpenFileName(None,
		caption=caption, directory=parent.nc_code_dir,
		filter=parent.ext_filter, options=options)
	elif dialog_type == 'save':
		file_path, file_type = file_dialog.getSaveFileName(None,
		caption=caption, directory=parent.nc_code_dir,
		filter=parent.ext_filter, options=options)
	if file_path:
		return file_path
	else:
		return False

def all_homed(parent):
	parent.status.poll()
	return parent.status.homed.count(1) == parent.status.joints

def all_unhomed(parent):
	parent.status.poll()
	num_joints = parent.status.joints
	home_status = parent.status.homed[:num_joints]
	test_list = []
	for i in range(num_joints):
		test_list.append(0)
	test_tuple = tuple(test_list)
	return home_status == test_tuple

def home_all_check(parent):
	parent.status.poll()
	for i in range(parent.status.joints):
		if parent.inifile.find(f'JOINT_{i}', 'HOME_SEQUENCE') is None:
			return False
	return True

def hal_confirm(parent):
	sender = parent.sender()
	text = sender.text()
	checked_state = sender.isChecked()
	pin = sender.property('pin_name')
	title = 'Confirm Change'
	msg = (f'The HAL object "{text}" requests confirmation before changing the '
	f'HAL state of the {pin} pin.')
	info = 'Change State?'
	result = dialogs.warn_msg_yes_no(parent, title, msg, info)
	if result:
		setattr(parent.halcomp, pin, checked_state)
	else: # reset the checked state
		sender.blockSignals(True)
		sender.setChecked(not checked_state)
		sender.blockSignals(False)

def jog_toggled(parent):
	if parent.sender().isChecked():
		parent.kb_jog_cb_enabled = True
	else:
		parent.kb_jog_cb_enabled = False

def update_jog_lb(parent):
	val = parent.jog_vel_sl.value()
	if val > 0:
		parent.jog_vel_lb.setText(f'{val} {parent.units}/min')
		parent.status.poll()
		if parent.status.task_state == emc.STATE_ON:
			for item in parent.jog_buttons:
				getattr(parent, item).setEnabled(True)
	elif val == 0:
		parent.jog_vel_lb.setText('N/A')
		for item in parent.jog_buttons:
			getattr(parent, item).setEnabled(False)

def set_jog_increment(parent, position):
	max_index = len(parent.jog_modes_cb) - 1
	if position <= max_index:
		parent.jog_modes_cb.setCurrentIndex(position)
	else:
		title = 'Operator Error'
		msg = (f'The key "{position}" exceeds the maximum number of items in the '
		'Jog Modes Combobox.')
		dialogs.error_msg_ok(parent, title, msg)

def copy_errors(parent):
	qclip = QApplication.clipboard()
	qclip.setText(parent.errors_pte.toPlainText())
	if 'statusbar' in parent.child_names:
		parent.statusbar.showMessage('Errors copied to clipboard', 10000)

def clear_errors(parent):
	parent.errors_pte.clear()

def clear_info(parent):
	parent.info_pte.clear()

def ok_for_mdi(parent):
	parent.status.poll()
	return not parent.status.estop and parent.status.enabled and (parent.status.homed.count(1) == parent.status.joints) and (parent.status.interp_state == emc.INTERP_IDLE)

def add_mdi(parent): # when you click on the mdi history list widget
	if 'mdi_command_le' in parent.child_names:
		parent.mdi_command_le.setText(f'{parent.mdi_history_lw.currentItem().text()}')

def update_mdi(parent):
	if parent.status.state == emc.RCS_ERROR:
		if 'mdi_command_le' in parent.child_names:
			parent.mdi_command_le.clear()

	elif 'mdi_history_lw' in parent.child_names:
		rows = parent.mdi_history_lw.count()
		last_item = parent.mdi_history_lw.item(rows - 1).text().strip() if rows > 0 else ''

		# Only add to history if it's a new command and not empty
		if parent.mdi_command and last_item != parent.mdi_command:
			parent.mdi_history_lw.addItem(parent.mdi_command)
			path = os.path.dirname(parent.status.ini_filename)
			mdi_file = os.path.join(path, 'mdi_history.txt')
			mdi_codes = []
			for index in range(parent.mdi_history_lw.count()):
				mdi_codes.append(parent.mdi_history_lw.item(index).text())
			with open(mdi_file, 'w') as f:
				f.write('\n'.join(mdi_codes))

		if 'mdi_command_le' in parent.child_names:
			parent.mdi_command_le.setText('')
	parent.mdi_command = ''
	actions.action_reload(parent)

def feed_override(parent, value):
	parent.command.feedrate(float(value / 100))

def rapid_override(parent, value):
	parent.command.rapidrate(float(value / 100))

def max_velocity(parent,value):
	parent.command.maxvel(float(value / 60))
	if 'max_vel_lb' in parent.child_names:
		parent.max_vel_lb.setText(f'{value} {parent.units}/min')

def update_qcode_pte(parent): # updates cursor highlight
	extraSelections = []
	selection = QTextEdit.ExtraSelection()
	line_color = parent.palette().color(parent.palette().ColorGroup.Active, parent.palette().ColorRole.Highlight).lighter(160)
	selection.format.setBackground(line_color)
	selection.format.setForeground(QColor('black'))
	selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
	selection.cursor = parent.gcode_pte.textCursor()
	selection.cursor.clearSelection()
	extraSelections.append(selection)
	parent.gcode_pte.setExtraSelections(extraSelections)

def update_start_line(parent):
		cursor = parent.gcode_pte.textCursor()
		selected_block = cursor.blockNumber() # get current block number
		parent.start_line_lb.setText(f'{selected_block + 1}') # line numbers start at 1

def nc_code_changed(parent):
	parent.file_changed = True
	update_controls(parent)

	if 'save_pb' in parent.child_names:
		if hasattr(parent.save_pb, 'state'):
			parent.save_pb.state = True
	if 'save_as_pb' in parent.child_names:
		if hasattr(parent.save_as_pb, 'state'):
			parent.save_as_pb.state = True

def read_dir(parent): # touch screen file navigator
	if os.path.isdir(parent.nc_code_dir):
		file_list = []
		# get directories
		for item in sorted(os.listdir(parent.nc_code_dir)):
			path = os.path.join(parent.nc_code_dir, item)
			if os.path.isdir(path):
				file_list.append(f'{item} ...')

		# get nc_code files
		for item in sorted(os.listdir(parent.nc_code_dir)):
			if os.path.splitext(item)[1].lower() in parent.extensions:
				file_list.append(item)
		parent.file_lw.clear()
		parent.file_lw.addItem(parent.nc_code_dir)
		parent.file_lw.addItem('Open Parent Directory')
		parent.file_lw.addItems(file_list)
		if parent.touch_file_width:
			parent.file_lw.setMinimumWidth(parent.file_lw.sizeHintForColumn(0)+60)

def sync_checkboxes(parent, sender, receiver):
	parent.settings.setValue(f'PLOT/{sender}',getattr(parent, sender).isChecked())
	if receiver in parent.child_names:
		getattr(parent, receiver).setChecked(getattr(parent, sender).isChecked())
		parent.settings.setValue(f'PLOT/{receiver}', getattr(parent, sender).isChecked())

def sync_toolbuttons(parent, view):
	view_toolbuttons = [
	'flex_View_P',
	'flex_View_X',
	'flex_View_Y',
	'flex_View_Y2',
	'flex_View_Z',
	'flex_View_Z2',
	]

	for t in view_toolbuttons:
		if t in parent.child_names:
			getattr(parent, t).setStyleSheet(parent.deselected_style)

	match view:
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

def var_value_changed(parent, value):
	# keep the change until it is written: a change dropped here would leave the
	# variable different from what the spin box shows
	variable = parent.sender().property('variable')
	parent.var_pending[variable] = value
	parent.var_sync_timer.start(750) # restarted by each change

def var_sync_ready(parent):
	parent.status.poll()
	return (parent.status.task_state == emc.STATE_ON
		and parent.status.task_mode == emc.MODE_MANUAL
		and parent.status.motion_mode == emc.TRAJ_MODE_TELEOP
		and parent.status.interp_state == emc.INTERP_IDLE)

def sync_var_file(parent):
	# write all pending set_var values with one MDI command, returns True if none are left
	if not parent.var_pending:
		return True
	if not var_sync_ready(parent): # var_retry_timer tries again
		return False
	sent = dict(parent.var_pending)
	words = [f'#{var}={value}' for var, value in sent.items()]
	parent.command.mode(emc.MODE_MDI)
	parent.command.wait_complete()
	for i in range(0, len(words), 8): # keep each line well under 255 characters
		parent.command.mdi(' '.join(words[i:i + 8]))
		parent.command.wait_complete()
	# let the interpreter finish before leaving MDI mode, then go back to manual mode
	# so an MDI button pressed right after still finds the machine in manual mode
	end = time.monotonic() + 3
	while time.monotonic() < end:
		parent.status.poll()
		if (parent.status.interp_state == emc.INTERP_IDLE
			and parent.status.echo_serial_number >= parent.command.serial):
			break
		time.sleep(0.01)
	parent.command.mode(emc.MODE_MANUAL)
	parent.command.wait_complete()
	parent.command.task_plan_synch()
	parent.status.poll() # run_mdi reads the mode from it
	for var, value in sent.items():
		if parent.var_pending.get(var) == value:
			del parent.var_pending[var]
	return not parent.var_pending

def var_retry(parent):
	if parent.var_pending and not parent.var_sync_timer.isActive():
		sync_var_file(parent)

def flush_var_file(parent):
	# an MDI or file button writes the pending values before its own command:
	# pressed is emitted before clicked
	parent.var_sync_timer.stop()
	sync_var_file(parent)

def var_file_watch(parent):
	parent.status.poll()
	if (parent.status.task_state == emc.STATE_ON
		and parent.status.task_mode == emc.MODE_MANUAL
		and parent.status.motion_mode == emc.TRAJ_MODE_TELEOP
		and parent.status.interp_state == emc.INTERP_IDLE):
		var_current_time = os.stat(os.path.join(parent.config_path, parent.var_file)).st_mtime
		if parent.var_mod_time != var_current_time:
			var_file = os.path.join(parent.config_path, parent.var_file)
			with open(var_file, 'r') as f:
				var_list = f.readlines()
			for key, value in parent.watch_var.items():
				for line in var_list:
					if line.startswith(value[0]):
						getattr(parent, key).setText(f'{float(line.split()[1]):.{value[1]}f}')
			for key, value in parent.set_var.items():
				if value in parent.var_pending: # not written yet, keep what was typed
					continue
				for line in var_list:
					if line.split()[0] == value:
						box = getattr(parent, key)
						box.blockSignals(True) # this is not a change to write back
						box.setValue(float(line.split()[1]))
						box.blockSignals(False)
			parent.var_mod_time = var_current_time

def io_watch(parent):
	for key, value in parent.hal_io_check.items():
		checked_state = getattr(parent, key).isChecked()
		hal_state = getattr(parent.halcomp, value)
		if checked_state != hal_state:
			getattr(parent, key).setChecked(hal_state)

	for key, value in parent.hal_io_int.items():
		int_value = getattr(parent, key).value()
		hal_value = getattr(parent.halcomp, value)
		if int_value != hal_value:
			getattr(parent, key).setValue(hal_value)

	for key, value in parent.hal_io_float.items():
		float_value = getattr(parent, key).value()
		hal_value = getattr(parent.halcomp, value)
		if float_value != hal_value:
			getattr(parent, key).setValue(hal_value)

def is_axis_homed(parent, axis_letter):
	parent.status.poll()
	joint = parent.axis_joint_map.get(axis_letter.upper())

	if joint is None:
		return False

	return bool(parent.status.homed[joint])

def update_home_controls(parent):
	parent.status.poll()
	if parent.probing:
		for item in parent.unhome_controls:
			getattr(parent, item).setEnabled(False)
		return

	for axis, child in parent.axis_labels.items():
		joint = parent.axis_joint_map.get(axis.upper())
		is_homed = bool(joint is not None and parent.status.homed[joint])

		# Only re-polish the widget when the state changes
		if child.property('homed') != is_homed:
			child.setProperty('homed', is_homed)
			child.style().unpolish(child)
			child.style().polish(child)

	if parent.status.task_state == emc.STATE_ON:
		if parent.status.task_mode == emc.MODE_MANUAL:
			# set home/unhome for each joint
			for joint in range(parent.joints):
				if parent.status.joint[joint]['homed']: # joint is homed
					if f'home_pb_{joint}' in parent.child_names:
						getattr(parent, f'home_pb_{joint}').setEnabled(False)
					if f'actionHome_{joint}' in parent.child_names:
						getattr(parent, f'actionHome_{joint}').setEnabled(False)

					if f'unhome_pb_{joint}' in parent.child_names:
						getattr(parent, f'unhome_pb_{joint}').setEnabled(True)
					if f'actionUnhome_{joint}' in parent.child_names:
						getattr(parent, f'actionUnhome_{joint}').setEnabled(True)

					if f'home_lb_{joint}' in parent.child_names:
						getattr(parent, f'home_lb_{joint}').setText('*')

				elif not parent.status.joint[joint]['homed']: # joint is not homed
					if f'home_pb_{joint}' in parent.child_names:
						getattr(parent, f'home_pb_{joint}').setEnabled(True)
					if f'actionHome_{joint}' in parent.child_names:
						getattr(parent, f'actionHome_{joint}').setEnabled(True)

					if f'unhome_pb_{joint}' in parent.child_names:
						getattr(parent, f'unhome_pb_{joint}').setEnabled(False)
					if f'actionUnhome_{joint}' in parent.child_names:
						getattr(parent, f'actionUnhome_{joint}').setEnabled(False)

					if f'home_lb_{joint}' in parent.child_names:
						getattr(parent, f'home_lb_{joint}').setText('')

			# all joints homed
			if all(v == 1 for v in parent.status.homed[:parent.joints]):
				if 'home_all_pb' in parent.child_names:
					parent.home_all_pb.setEnabled(False)
					if hasattr(parent.home_all_pb, 'state'):
						parent.home_all_pb.state = True
				if 'actionHoming' in parent.child_names:
					parent.actionHoming.setEnabled(False)
				if 'actionHome_All' in parent.child_names:
					parent.actionHome_All.setEnabled(False)

				if 'unhome_all_pb' in parent.child_names:
					parent.unhome_all_pb.setEnabled(True)
				if 'actionUnhoming' in parent.child_names:
					parent.actionUnhoming.setEnabled(True)
				if 'actionUnhome_All' in parent.child_names:
					parent.actionUnhome_All.setEnabled(True)

			# no joints are homed
			elif all(v == 0 for v in parent.status.homed[:parent.joints]):
				if 'home_all_pb' in parent.child_names:
					parent.home_all_pb.setEnabled(True)
					if hasattr(parent.home_all_pb, 'state'):
						parent.home_all_pb.state = False
				if 'actionHoming' in parent.child_names:
					parent.actionHoming.setEnabled(True)
				if 'actionHome_All' in parent.child_names:
					parent.actionHome_All.setEnabled(True)

				if 'unhome_all_pb' in parent.child_names:
					parent.unhome_all_pb.setEnabled(False)
				if 'actionUnhoming' in parent.child_names:
					parent.actionUnhoming.setEnabled(False)
				if 'actionUnhome_All' in parent.child_names:
					parent.actionUnhome_All.setEnabled(False)

			# some joints homed
			elif any(v == 1 for v in parent.status.homed[:parent.joints]):
				if 'home_all_pb' in parent.child_names and home_all_check(parent):
					parent.home_all_pb.setEnabled(True)
					if hasattr(parent.home_all_pb, 'state'):
						parent.home_all_pb.state = False
				if 'actionHome_All' in parent.child_names:
					parent.actionHome_All.setEnabled(True)

				if 'unhome_all_pb' in parent.child_names:
					parent.unhome_all_pb.setEnabled(True)
				if 'actionUnhoming' in parent.child_names:
					parent.actionUnhoming.setEnabled(True)
				if 'actionUnhome_All' in parent.child_names:
					parent.actionUnhome_All.setEnabled(True)

		else: # mode not manual
			for item in parent.home_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.unhome_controls:
				getattr(parent, item).setEnabled(False)

	else: # state is not on
		for item in parent.home_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.unhome_controls:
			getattr(parent, item).setEnabled(False)

def update_controls(parent):
	parent.status.poll()
	all_homed = all(v == 1 for v in parent.status.homed[:parent.joints]) # all joints homed
	tool_loaded = parent.status.tool_in_spindle
	interp_state = parent.status.interp_state
	# INTERP_IDLE INTERP_READING INTERP_PAUSED INTERP_WAITING
	# motion_mode = parent.status.motion_mode FIXME not used at this time maybe later
	#TRAJ_MODE_FREE TRAJ_MODE_COORD TRAJ_MODE_TELEOP
	motion_type = parent.status.motion_type
	# MOTION_TYPE_NONE MOTION_TYPE_TRAVERSE MOTION_TYPE_FEED MOTION_TYPE_ARC
	# MOTION_TYPE_TOOLCHANGE MOTION_TYPE_PROBING MOTION_TYPE_INDEXROTARY
	task_mode = parent.status.task_mode
	# MODE_MANUAL MODE_AUTO MODE_MDI
	task_state = parent.status.task_state
	# STATE_ESTOP STATE_ESTOP_RESET STATE_ON
	state = parent.status.state
	# RCS_DONE RCS_EXEC RCS_ERROR
	# task_paused = bool(parent.status.task_paused) FIXME  not used at this time maybe later

	if parent.file_changed:
		for item in parent.file_save_controls:
			getattr(parent, item).setEnabled(True)
		for item in parent.file_edit_controls:
			getattr(parent, item).setEnabled(True)
	else: # file not changed
		for item in parent.file_save_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.file_edit_controls:
			getattr(parent, item).setEnabled(False)

	if task_state == emc.STATE_ESTOP:
		# update led states
		if 'estop_pb' in parent.child_names:
			if parent.estop_pb.isChecked():
				parent.estop_pb.blockSignals(True)
				parent.estop_pb.setChecked(False)
				parent.estop_pb.blockSignals(False)
			if hasattr(parent.estop_pb, 'state'): # if LED button update LED color
				parent.estop_pb.state = False
		if 'power_pb' in parent.child_names:
			if parent.power_pb.isChecked():
				parent.power_pb.blockSignals(True)
				parent.power_pb.setChecked(False)
				parent.power_pb.blockSignals(False)
			if hasattr(parent.power_pb, 'state'): # if LED button update LED color
				parent.power_pb.state = False

		# make sure probe enable is off if estop or power are pressed when enabled
		if 'probing_enable_pb' in parent.child_names:
			if parent.probing_enable_pb.isChecked():
				parent.probing_enable_pb.setChecked(False)
				parent.probing = False

		# update estop and power if state changes for any reason.
		for key, value in parent.state_estop_names.items():
			getattr(parent, key).setText(value)
		for item in parent.power_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.run_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.step_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.pause_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.resume_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.spindle_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.coolant_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.jog_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.tool_change_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.tool_touchoff_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.axis_touchoff_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.coordinate_system_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.hal_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.on_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.homed_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.mdi_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.probe_enable:
			getattr(parent, item).setEnabled(False)
		for item in parent.tool_table_controls:
			getattr(parent, item).setEnabled(True)
		for item in parent.ladder_editor_control:
			getattr(parent, item).setEnabled(True)
		for item in parent.probe_controls:
			getattr(parent, item).setEnabled(False)

	if task_state == emc.STATE_ESTOP_RESET:
		 # if LED button update LED color
		if 'estop_pb' in parent.child_names and hasattr(parent.estop_pb, 'state'):
			parent.estop_pb.state = True
		if 'power_pb' in parent.child_names:
			if parent.power_pb.isChecked():
				parent.power_pb.blockSignals(True)
				parent.power_pb.setChecked(False)
				parent.power_pb.blockSignals(False)
			if hasattr(parent.power_pb, 'state'): # if LED button update LED color
				parent.power_pb.state = False

		#if 'power_pb' in parent.child_names and hasattr(parent.power_pb, 'state'):
		#	parent.power_pb.state = False

		# update estop and power text
		for key, value in parent.state_estop_reset_names.items():
			getattr(parent, key).setText(value)

		# make sure probe enable is off if estop or power are pressed when enabled
		if 'probing_enable_pb' in parent.child_names:
			if parent.probing_enable_pb.isChecked():
				parent.probing_enable_pb.setChecked(False)
				parent.probing = False

		for item in parent.power_controls:
			getattr(parent, item).setEnabled(True)
		for item in parent.run_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.step_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.pause_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.resume_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.spindle_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.coolant_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.jog_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.tool_change_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.tool_touchoff_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.axis_touchoff_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.coordinate_system_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.hal_controls:
			getattr(parent, item).setEnabled(True)
		for item in parent.on_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.homed_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.mdi_controls:
			getattr(parent, item).setEnabled(False)
		for item in parent.probe_enable:
			getattr(parent, item).setEnabled(False)
		for item in parent.tool_table_controls:
			getattr(parent, item).setEnabled(True)
		for item in parent.ladder_editor_control:
			getattr(parent, item).setEnabled(True)
		for item in parent.probe_controls:
			getattr(parent, item).setEnabled(False)

	if task_state == emc.STATE_ON:
		 # if LED button update LED color
		if 'estop_pb' in parent.child_names and hasattr(parent.estop_pb, 'state'):
			parent.estop_pb.state = True
		if 'power_pb' in parent.child_names and hasattr(parent.power_pb, 'state'):
			parent.power_pb.state = True

		# update power text
		for key, value in parent.state_on_names.items():
			getattr(parent, key).setText(value)

		for item in parent.coolant_controls:
			getattr(parent, item).setEnabled(True)
		for item in parent.on_controls:
			getattr(parent, item).setEnabled(True)
		if all_homed:
			for item in parent.homed_controls:
				getattr(parent, item).setEnabled(True)
		else: # not homed
			for item in parent.homed_controls:
				getattr(parent, item).setEnabled(False)

		if task_mode == emc.MODE_AUTO: # program running
			for item in parent.file_open_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.file_save_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.file_edit_controls:
				getattr(parent, item).setEnabled(False)

			for item in parent.jog_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.tool_change_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.mdi_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.unhome_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.probe_enable:
				getattr(parent, item).setEnabled(False)
			for item in parent.axis_touchoff_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.tool_touchoff_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.coordinate_system_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.tool_table_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.ladder_editor_control:
				getattr(parent, item).setEnabled(False)
			if 'gcode_pte' in parent.child_names:
				parent.gcode_pte.setReadOnly(True)

			if state == emc.RCS_EXEC: # INTERPRETER RUNNING
				for item in parent.run_controls:
					getattr(parent, item).setEnabled(False)
				for item in parent.spindle_controls:
					getattr(parent, item).setEnabled(False)

				# if motion type is 0 or interp paused handle paused and step
				if not motion_type: # not in motion
					for item in parent.pause_controls:
						getattr(parent, item).setEnabled(False)
					for item in parent.resume_controls:
						getattr(parent, item).setEnabled(True)
					for item in parent.step_controls:
						getattr(parent, item).setEnabled(True)
				elif interp_state == emc.INTERP_PAUSED: # motion paused
					for item in parent.pause_controls:
						getattr(parent, item).setEnabled(False)
					for item in parent.resume_controls:
						getattr(parent, item).setEnabled(True)
					for item in parent.step_controls:
						getattr(parent, item).setEnabled(False)
				else: # in motion
					for item in parent.pause_controls:
						getattr(parent, item).setEnabled(True)
					for item in parent.resume_controls:
						getattr(parent, item).setEnabled(False)
					for item in parent.step_controls:
						getattr(parent, item).setEnabled(False)

			if state == emc.RCS_ERROR:
				parent.command.mode(emc.MODE_MANUAL)

		elif task_mode == emc.MODE_MANUAL:
			for item in parent.run_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.step_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.pause_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.resume_controls:
				getattr(parent, item).setEnabled(False)

			if 'gcode_pte' in parent.child_names:
				parent.gcode_pte.setReadOnly(False)

			if all_homed: # this only enables the probe control
				for item in parent.probe_enable:
					getattr(parent, item).setEnabled(True)
			else: # not all homed disable the probe control
				for item in parent.probe_enable:
					getattr(parent, item).setEnabled(False)

			if parent.probing: # when probing is enabled disable most other controls
				for item in parent.probe_controls:
					getattr(parent, item).setEnabled(True)
				for item in parent.run_controls:
					getattr(parent, item).setEnabled(False)
				for item in parent.file_open_controls:
					getattr(parent, item).setEnabled(False)
				for item in parent.file_save_controls:
					getattr(parent, item).setEnabled(False)
				for item in parent.file_edit_controls:
					getattr(parent, item).setEnabled(False)

				for item in parent.mdi_controls:
					getattr(parent, item).setEnabled(False)
				for item in parent.step_controls:
					getattr(parent, item).setEnabled(False)
				for item in parent.spindle_controls:
					getattr(parent, item).setEnabled(False)
				for item in parent.tool_change_controls:
					getattr(parent, item).setEnabled(False)
				for item in parent.tool_touchoff_controls:
					getattr(parent, item).setEnabled(False)
				for item in parent.axis_touchoff_controls:
					getattr(parent, item).setEnabled(False)
				for item in parent.jog_controls:
					getattr(parent, item).setEnabled(False)
				for item in parent.coordinate_system_controls:
					getattr(parent, item).setEnabled(False)

			else: # not probing
				for item in parent.file_open_controls:
					getattr(parent, item).setEnabled(True)
				for item in parent.tool_table_controls:
					getattr(parent, item).setEnabled(True)
				for item in parent.ladder_editor_control:
					getattr(parent, item).setEnabled(False)
				for item in parent.spindle_controls:
					getattr(parent, item).setEnabled(True)
				for item in parent.probe_controls:
					getattr(parent, item).setEnabled(False)
				for item in parent.jog_controls:
					getattr(parent, item).setEnabled(True)

				for item in parent.tool_change_controls:
					getattr(parent, item).setEnabled(all_homed)
				for item in parent.axis_touchoff_controls:
					getattr(parent, item).setEnabled(all_homed)
				for item in parent.coordinate_system_controls:
					getattr(parent, item).setEnabled(all_homed)
				for item in parent.mdi_controls:
					getattr(parent, item).setEnabled(all_homed)
				for item in parent.tool_touchoff_controls:
					getattr(parent, item).setEnabled(all_homed and tool_loaded > 0)
				for item in parent.run_controls:
					getattr(parent, item).setEnabled(all_homed and bool(parent.loaded_file))
				for item in parent.step_controls:
					getattr(parent, item).setEnabled(all_homed and bool(parent.loaded_file))

		elif task_mode == emc.MODE_MDI: # mdi running
			for item in parent.file_open_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.file_save_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.file_edit_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.run_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.step_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.pause_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.resume_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.jog_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.tool_change_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.tool_touchoff_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.axis_touchoff_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.coordinate_system_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.mdi_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.probe_enable:
				getattr(parent, item).setEnabled(False)
			for item in parent.tool_table_controls:
				getattr(parent, item).setEnabled(False)
			for item in parent.ladder_editor_control:
				getattr(parent, item).setEnabled(False)

def update_hal_io(parent, value):
	setattr(parent.halcomp, parent.sender().property('pin_name'), value)

def update_hal_spinbox(parent, value):
	setattr(parent.halcomp, parent.sender().property('pin_name'), value)

def update_hal_slider(parent, value):
	setattr(parent.halcomp, parent.sender().property('pin_name'), value)

def change_page(parent):
	object_name = parent.sender().property('change_page')
	index = int(parent.sender().property('index'))
	getattr(parent, object_name).setCurrentIndex(index)

def next_page(parent):
	btn = parent.sender()
	object_name = btn.property('next_page')
	pages = getattr(parent, object_name).count() -1
	index = getattr(parent, object_name).currentIndex()
	if index < pages:
		getattr(parent, object_name).setCurrentIndex(index + 1)
	elif index == pages:
		getattr(parent, object_name).setCurrentIndex(0)

def previous_page(parent):
	btn = parent.sender()
	object_name = btn.property('previous_page')
	pages = getattr(parent, object_name).count() -1
	index = getattr(parent, object_name).currentIndex()
	if index > 0:
		getattr(parent, object_name).setCurrentIndex(index - 1)
	elif index == 0:
		getattr(parent, object_name).setCurrentIndex(pages)

def flash_buttons(parent):
	# Store a boolean that toggles on each execution
	flash_buttons.value = not getattr(flash_buttons, 'value', False)
	for name in parent.flashing_buttons:
		flashing_state = getattr(parent, name).property('flash_state')
		checked_state =  getattr(parent, name).isChecked()
		if (flashing_state == "unchecked" and not checked_state or
			flashing_state == "checked" and checked_state):
			# This button is flashing.  Update the flashing propery
			# and trigger a refresh of the style sheet.
			getattr(parent, name).setProperty('flashing', str(flash_buttons.value))
			getattr(parent, name).setStyleSheet( getattr(parent, name).styleSheet())
		elif getattr(parent, name).property('flashing') is not None:
			# This button not flashing.  Clear the flashing propery
			# and trigger a refresh of the style sheet.
			getattr(parent, name).setProperty('flashing', None)
			getattr(parent, name).setStyleSheet( getattr(parent, name).styleSheet())

def toggle_grid(parent):
	state = parent.sender().isChecked()
	if state:
		parent.plotter.grid_size = parent.default_grid
		parent.settings.setValue('PLOT/view_grid_cb', True)
	else:
		parent.plotter.grid_size = 0.0
		parent.settings.setValue('PLOT/view_grid_cb', False)
	parent.plotter.update()

def update_grid_size(parent, grid_size):
	parent.settings.setValue('PLOT/grid_size', grid_size)
	parent.plotter.grid_size = grid_size
	parent.plotter.update()

	menu = parent.findChild(QAction, 'actionGrids') or parent.findChild(QMenu, 'actionGrids')
	# Handle both top-level QMenu and QAction submenus.
	if isinstance(menu, QAction):
		menu = menu.menu()
	if menu:
		for action in menu.actions():
			if action.data() == grid_size:
				action.setChecked(True)
			else:
				action.setChecked(False)

def on_status_message_changed(parent, msg):
	if not msg:
		parent.statusbar.setStyleSheet('')
		parent.clear_status_btn.hide()


