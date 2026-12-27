import math

import linuxcnc as emc

from libflexgui import dialogs

def home(parent):
	joint = int(parent.sender().objectName()[-1])
	if parent.status.homed[joint] == 0: # joint not homed
		parent.command.home(joint)

def home_all(parent):
	parent.command.home(-1)

def unhome(parent):
	joint = int(parent.sender().objectName()[-1])
	if parent.status.homed[joint] == 1: # joint is homed
		if parent.status.motion_mode != emc.TRAJ_MODE_FREE:
			parent.command.teleop_enable(False)
			parent.command.wait_complete()
		parent.command.unhome(joint)

def unhome_all(parent):
	if parent.status.motion_mode != emc.TRAJ_MODE_FREE:
		parent.command.teleop_enable(False)
		parent.command.wait_complete()
	parent.command.unhome(-1)

def run_mdi(parent, cmd=''):
	mdi_command = ''
	if cmd: # a command was passed
		mdi_command = cmd
	elif parent.mdi_command_le.text():
		# enter key was pressed while in mdi_command_le so check for a command
		raw_text = parent.mdi_command_le.text()
		mdi_command = raw_text.strip()
		if raw_text and not mdi_command:
			# The text was just whitespace
			parent.mdi_command_le.clear()
	if mdi_command:
		parent.mdi_command = mdi_command
		if parent.status.task_state == emc.STATE_ON:
			if parent.status.task_mode == emc.MODE_MANUAL:
				parent.command.mode(emc.MODE_MDI)
				parent.command.wait_complete()
				parent.command.mdi(mdi_command)
	else:
		title = 'Operator Error'
		msg = 'No MDI command was found!'
		dialogs.error_msg_ok(parent, title, msg)

def add_mdi(parent): # when you click on the mdi history list widget
	parent.mdi_command_le.setText(f'{parent.mdi_history_lw.currentItem().text()}')

def mdi_button(parent):
	cmd = parent.sender().property('command')
	run_mdi(parent, cmd)

def jog_check(parent, velocity):
	if velocity != 0.0:
		return True
	else:
		title = 'Operator Error'
		msg = ('Can not jog at Zero Velocity!')
		dialogs.error_msg_ok(parent, title, msg)
		return False

def set_jog_override(parent):
	if 'override_limits_cb' in parent.child_names:
		parent.override_limits_cb.setChecked(False)
		parent.override_limits_cb.setEnabled(False)

def track_inc_jog(parent, joint_jog_mode, joint, signed_increment, axis_letter):
	parent.status.poll()
	if joint_jog_mode:
		start_pos = parent.status.joint[joint]['input']
	else:
		start_pos = parent.status.position[joint]

	# If this axis already had an active incremental jog, base the new target on its previous target
	# (or start_pos if starting fresh)
	key = (joint_jog_mode, joint)
	if key in parent.inc_jog_targets:
		base_pos = parent.inc_jog_targets[key]['target']
	else:
		base_pos = start_pos

	parent.inc_jog_targets[key] = {
		'state': 'starting',
		'joint_mode': joint_jog_mode,
		'index': joint,
		'target': base_pos + signed_increment,
		'axis': axis_letter,
	}


def jog(parent): # only do jog check if button is down
	# jog buttons are disabled when jogging is not allowed
	jog_command = parent.sender().objectName().split('_')
	joint = int(jog_command[-1])
	axis_letter = parent.joint_axis_map[joint]
	increment = parent.jog_modes_cb.currentData()
	joint_jog_mode = True if parent.motion_mode == emc.TRAJ_MODE_FREE else False
	velocity = parent.jog_vel_sl.value() / 60

	if joint_jog_mode: # not homed use axis_joints
		joint = parent.axis_joints[axis_letter]

	if 'minus' in jog_command:
		velocity = -velocity
	if parent.sender().isDown():
		if jog_check(parent, velocity):
			if increment:
				signed_inc = -increment if 'minus' in jog_command else increment
				track_inc_jog(parent, joint_jog_mode, joint, signed_inc, axis_letter)
				parent.command.jog(emc.JOG_INCREMENT, joint_jog_mode, joint, velocity, increment)
			else:
				parent.command.jog(emc.JOG_CONTINUOUS, joint_jog_mode, joint, velocity)
	else:
		parent.command.jog(emc.JOG_STOP, joint_jog_mode, joint)
		set_jog_override(parent)

def jog_selected(parent):
	joint = int(parent.axes_group.checkedButton().objectName().split('_')[-1])
	axis_letter = parent.joint_axis_map[joint]
	direction = parent.sender().objectName().split('_')[-1]
	velocity = parent.jog_vel_sl.value() / 60
	if direction == 'minus':
		velocity = -velocity
	increment = parent.jog_modes_cb.currentData()
	joint_jog_mode = True if parent.motion_mode == emc.TRAJ_MODE_FREE else False

	if joint_jog_mode: # not homed use axis_joints
		joint = parent.axis_joints[axis_letter]

	if parent.sender().isDown():
		if jog_check(parent, velocity):
			if increment:
				signed_inc = -increment if direction == 'minus' else increment
				track_inc_jog(parent, joint_jog_mode, joint, signed_inc, axis_letter)
				parent.command.jog(emc.JOG_INCREMENT, joint_jog_mode, joint, velocity, increment)
			else:
				parent.command.jog(emc.JOG_CONTINUOUS, joint_jog_mode, joint, velocity)
	else:
		parent.command.jog(emc.JOG_STOP, joint_jog_mode, joint)
		set_jog_override(parent)


'''
def jog_selected(parent):
	joint = int(parent.axes_group.checkedButton().objectName().split('_')[-1])
	direction = parent.sender().objectName().split('_')[-1]
	velocity = parent.jog_vel_sl.value() / 60
	if direction == 'minus':
		velocity = -velocity
	increment = parent.jog_modes_cb.currentData()
	joint_jog_mode = True if parent.motion_mode == emc.TRAJ_MODE_FREE else False

	if parent.sender().isDown():
		if jog_check(parent, velocity):
			if increment:
				signed_inc = -increment if direction == 'neg' else increment
				track_inc_jog(parent, joint_jog_mode, joint, signed_inc, axis_letter)
				parent.command.jog(emc.JOG_INCREMENT, joint_jog_mode, joint, velocity, increment)
			else:
				parent.command.jog(emc.JOG_CONTINUOUS, joint_jog_mode, joint, velocity)
	else:
		parent.command.jog(emc.JOG_STOP, joint_jog_mode, joint)
		set_jog_override(parent)
'''
def keyboard_jogging(parent, action, joint=None, direction=None, velocity=None):
	# called by KeyboardJog class, the joint is figured out in KeyboardJog class
	joint_jog_mode = True if parent.motion_mode == emc.TRAJ_MODE_FREE else False

	if joint is not None:
		axis_letter = parent.joint_axis_map[joint]

		if joint_jog_mode: # not homed use axis_joints
			joint = parent.axis_joints[axis_letter]

	if velocity is None:
		velocity = parent.jog_vel_sl.value() / 60
	increment = parent.jog_modes_cb.currentData()
	if direction == 'neg':
		velocity = -velocity

	if parent.status.task_mode == emc.MODE_MANUAL and action:
		if jog_check(parent, velocity):
			if increment:
				signed_inc = -increment if direction == 'neg' else increment
				track_inc_jog(parent, joint_jog_mode, joint, signed_inc, axis_letter)
				parent.command.jog(emc.JOG_INCREMENT, joint_jog_mode, joint, velocity, increment)
			else:
				parent.command.jog(emc.JOG_CONTINUOUS, joint_jog_mode, joint, velocity)
	elif joint == None: # stop all jogging
		for i in range(parent.status.joints):
			parent.command.jog(emc.JOG_STOP, joint_jog_mode, i)
	else:
		parent.command.jog(emc.JOG_STOP, joint_jog_mode, joint)
		set_jog_override(parent)

def change_cs(parent):
	cs = parent.sender().objectName()[-1]
	cd_dict = {'1': 'G54', '2': 'G55', '3': 'G56', '4': 'G57', '5': 'G58',
		'6': 'G59', '7': 'G59.1', '8': 'G59.2', '9': 'G59.3', }
	cmd = cd_dict[cs]
	run_mdi(parent, cmd)

def clear_axis_offset(parent, axis):
	cmd = f'G10 L2 P0 {axis}0'
	run_mdi(parent, cmd)

def clear_cs(parent):
	cs = parent.sender().objectName().split("_")[-1]
	axes = ''
	for axis in parent.axis_letters:
		axes += f'{axis}0 '
	if int(cs) < 10:
		cmd = f'G10 L2 P{cs} {axes}'
	elif int(cs) == 10:
		cmd = 'G92.1'
	elif int(cs) == 11:
		cmd = 'G10 L2 P0 R0'
	run_mdi(parent, cmd)

def tool_change(parent):
	parent.status.poll()
	tool_len = len(parent.status.tool_table)
	tools = [0]
	for i in range(1, tool_len):
		tools.append(parent.status.tool_table[i][0])
	if parent.sender().objectName().split('_')[-1].isdigit(): # tool button
		parent.new_tool_number = int(parent.sender().objectName().split('_')[-1])
		parent.tool_button = True
		if 'tool_change_cb' in parent.child_names:
			if parent.new_tool_number in tools:
				parent.tool_change_cb.setCurrentIndex(parent.tool_change_cb.findData(parent.new_tool_number))
	else: # using tool change cb
		parent.new_tool_number = parent.tool_change_cb.currentData()
	if parent.new_tool_number not in tools:
		title = 'Tool Change Aborted'
		msg = (f'Tool {parent.new_tool_number} is not in the Tool Table.')
		info = 'Tool Change Aborted!'
		dialogs.error_msg_ok(parent, title, msg, info)
		return

	if parent.new_tool_number != parent.status.tool_in_spindle:
		cmd = f'M6 T{parent.new_tool_number}'
		run_mdi(parent, cmd)

	else:
		title = 'Tool Change Aborted'
		msg = (f'Tool "{parent.new_tool_number}" is already in the Spindle.')
		info = 'Tool Change Aborted!'
		dialogs.error_msg_ok(parent, title, msg, info)

def touchoff(parent):
	if 'touchoff_system_cb' in parent.child_names:
		coordinate_system = parent.touchoff_system_cb.currentData()
	else:
		coordinate_system = 0
	axis = parent.sender().objectName()[-1].upper()
	btn = parent.sender()

	if btn.property('source') is not None:
		source = btn.property('source')
		offset = getattr(parent, source).text()
	elif 'touchoff_le' in parent.child_names:
		offset = parent.touchoff_le.text()

	if offset == '':
		title = 'Error'
		msg = ('The Touchoff Offset can not be blank!')
		dialogs.error_msg_ok(parent, title, msg)
		return

	cmd = f'G10 L20 P{coordinate_system} {axis}{offset}'
	run_mdi(parent, cmd)

def touchoff_current(parent, axis):
	if axis == 'all':
		coords = ' '.join(f'{letter}0' for letter in parent.axis_letters)
		cmd = f'G10 L20 P0 {coords}'
	else:
		cmd = f'G10 L20 P0 {axis.upper()}0'

	run_mdi(parent, cmd)

def tool_touchoff(parent):
	parent.status.poll()
	axis = parent.sender().objectName()[-1].upper()
	cur_tool = parent.status.tool_in_spindle
	btn = parent.sender()

	if btn.property('source') is not None:
		source = btn.property('source')
		offset = getattr(parent, source).text()
	elif 'tool_touchoff_le' in parent.child_names:
		offset = parent.tool_touchoff_le.text()

	if offset == '':
		title = 'Error'
		msg = ('The Tool Touchoff Offset can not be blank!')
		dialogs.error_msg_ok(parent, title, msg)
		return

	if cur_tool > 0:
		cmd = f'G10 L10 P{cur_tool} {axis}{offset} G43'
		#run_mdi(parent, cmd)
		parent.command.mode(emc.MODE_MDI)
		parent.command.wait_complete()
		parent.command.mdi(cmd)
		parent.command.wait_complete()
		parent.command.mdi('G43')
		parent.command.wait_complete()

def spindle_control(parent, spindle, action, value=None):
	# SPINDLE_DIRECTION = {-1: 'REV', 0: 'OFF', 1: 'FWD'}
	parent.status.poll()

	# get limits for this spindle
	min_fwd_rpm = parent.spindle_list[spindle]['min_fwd']
	max_fwd_rpm = parent.spindle_list[spindle]['max_fwd']
	min_rev_rpm = parent.spindle_list[spindle]['min_rev']
	max_rev_rpm = parent.spindle_list[spindle]['max_rev']
	current_rpm = parent.spindle_list[spindle]['current_rpm']
	increment_rpm = parent.spindle_list[spindle]['increment_rpm']
	direction = parent.status.spindle[spindle]['direction']

	# Get override percentage (whole number like 50 or 120) from override slider if present
	override_targets = [f"spindle_override_{spindle}_sl"]
	if spindle == 0:
		override_targets.append("spindle_override_sl")
	override_name = next((name for name in override_targets if name in parent.child_names), None)

	if override_name:
		override_pct = getattr(parent, override_name).value()
	else:
		# Fallback to LinuxCNC status float (e.g. 1.0 -> 100)
		override_pct = parent.status.spindle[spindle]['override'] * 100

	def apply_rpm(target_rpm, target_dir=direction):
		if target_dir == -1:
			min_rpm = min_rev_rpm
			max_rpm = max_rev_rpm
		else:
			min_rpm = min_fwd_rpm
			max_rpm = max_fwd_rpm

		override_scale = (override_pct / 100.0) if override_pct > 0 else 1.0
		override_rpm = int(target_rpm * override_scale)

		# Check if effective RPM with override exceeds spindle limits
		if override_rpm < min_rpm:
			clamped_rpm = math.ceil(min_rpm / override_scale)
			msg = (f'Override RPM {override_rpm:.0f} Exceeds Spindle {spindle} Limits '
				f'{min_rpm}-{max_rpm}')
			dialogs.status_warning(parent, msg)
		elif override_rpm > max_rpm:
			clamped_rpm = math.floor(max_rpm / override_scale)
			msg = (f'Override RPM {override_rpm:.0f} Exceeds Spindle {spindle} Limits '
				f'{min_rpm}-{max_rpm}')
			dialogs.status_warning(parent, msg)
		else:
			clamped_rpm = target_rpm

		# Also ensure base RPM itself stays within min/max limits
		clamped_rpm = max(min_rpm, min(max_rpm, clamped_rpm))
		parent.spindle_list[spindle]['current_rpm'] = clamped_rpm

		# Send commanded RPM to LinuxCNC (EMC applies its own spindleoverride scale internally)
		if target_dir == 1: # fwd
			parent.command.spindle(emc.SPINDLE_FORWARD, float(clamped_rpm), spindle)
		elif target_dir == -1: # rev
			parent.command.spindle(emc.SPINDLE_REVERSE, float(clamped_rpm), spindle)

		# Update speed spinboxes and sliders with commanded RPM
		targets = [f"spindle_speed_{spindle}_sb", f"spindle_speed_{spindle}_sl"]
		if spindle == 0:
			targets.extend(["spindle_speed_sb", "spindle_speed_sl"])

		sender = parent.sender()
		for name in targets:
			if name in parent.child_names:
				widget = getattr(parent, name)
				# Update if it's another widget, OR if sender itself had to be clamped
				if widget is not sender or clamped_rpm != target_rpm:
					widget.blockSignals(True)
					widget.setValue(int(clamped_rpm))
					widget.blockSignals(False)

	match action:
		case 'fwd':
			apply_rpm(current_rpm, target_dir=1)
		case 'rev':
			apply_rpm(current_rpm, target_dir=-1)
		case 'stop':
			parent.command.spindle(emc.SPINDLE_OFF, spindle)
		case 'plus': #### Increase Speed by Increment
			apply_rpm(current_rpm + increment_rpm)
		case 'minus': #### Decrease Speed by Increment
			apply_rpm(current_rpm - increment_rpm)
		case 'speed': # called by spindle spinboxes and slider
			apply_rpm(value)
		case 'preset': # preset buttons pass a rpm value
			apply_rpm(value)

def spindle_override(parent, spindle, value=0):
	parent.status.poll()
	rpm = parent.status.spindle[spindle]['speed']
	direction = parent.status.spindle[spindle]['direction']

	# Find all override sliders for this spindle
	targets = [f'spindle_override_{spindle}_sl']
	if spindle == 0:
		targets.append('spindle_override_sl')
	sliders = [getattr(parent, name) for name in targets if name in parent.child_names]

	def sync_sliders(pct):
		sender = parent.sender()
		for sl in sliders:
			# Update other sliders, or the sender itself if we had to clamp it
			if sl is not sender or sl.value() != pct:
				sl.blockSignals(True)
				sl.setValue(pct)
				sl.blockSignals(False)

	# If spindle is stopped, allow setting override freely
	if rpm == 0 or direction == 0:
		parent.command.spindleoverride(float(value / 100), spindle)
		sync_sliders(value)
		return

	if direction == 1:
		min_rpm = parent.spindle_list[spindle]['min_fwd']
		max_rpm = parent.spindle_list[spindle]['max_fwd']
	else:
		min_rpm = parent.spindle_list[spindle]['min_rev']
		max_rpm = parent.spindle_list[spindle]['max_rev']

	abs_rpm = abs(rpm)
	override_rpm = int(abs_rpm * (value / 100))

	if min_rpm <= override_rpm <= max_rpm:
		clamped_pct = value
	else:
		if override_rpm < min_rpm:
			clamped_pct = math.ceil((min_rpm / abs_rpm) * 100)
		else:
			clamped_pct = math.floor((max_rpm / abs_rpm) * 100)

		# Respect slider bounds if a slider exists
		if sliders:
			clamped_pct = max(sliders[0].minimum(), min(sliders[0].maximum(), clamped_pct))

		msg = (f'Override RPM {override_rpm:.0f} Exceeds Spindle {spindle} Limits '
		f'{min_rpm}-{max_rpm}')
		dialogs.status_warning(parent, msg)

	parent.command.spindleoverride(float(clamped_pct / 100), spindle)
	sync_sliders(clamped_pct)

def flood_toggle(parent):
	parent.status.poll()
	if parent.sender().isChecked():
		if parent.status.task_state == emc.STATE_ON:
			parent.command.flood(emc.FLOOD_ON)
	else:
		if parent.status.task_state == emc.STATE_ON:
			parent.command.flood(emc.FLOOD_OFF)

def mist_toggle(parent):
	parent.status.poll()
	if parent.sender().isChecked():
		if parent.status.task_state == emc.STATE_ON:
			parent.command.mist(emc.MIST_ON)
	else:
		if parent.status.task_state == emc.STATE_ON:
			parent.command.mist(emc.MIST_OFF)

def optional_stop_toggle(parent):
	# this can be toggled at any time
	if parent.optional_stop_pb.isChecked():
		parent.command.set_optional_stop(True)
	else:
		parent.command.set_optional_stop(False)

def block_delete_toggle(parent):
	# this can be toggled at any time
	if parent.block_delete_pb.isChecked():
		parent.command.set_block_delete(True)
	else:
		parent.command.set_block_delete(False)

def feed_override_toggle(parent):
	# this can be toggled at any time
	if parent.feed_override_pb.isChecked():
		parent.command.set_feed_override(True)
	else:
		parent.command.set_feed_override(False)

def feed_override_preset(parent):
	value = int(parent.sender().objectName().split('_')[-1])
	parent.command.feedrate(float(value / 100))
	parent.command.wait_complete()
	if 'feed_override_sl' in parent.child_names:
		parent.feed_override_sl.setValue(value)

def rapid_override_preset(parent):
	value = int(parent.sender().objectName().split('_')[-1])
	parent.command.rapidrate(float(value / 100))
	parent.command.wait_complete()
	if 'rapid_override_sl' in parent.child_names:
		parent.rapid_override_sl.setValue(value)



