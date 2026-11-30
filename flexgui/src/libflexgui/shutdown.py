
def save_settings(parent):
	'''
	user choices for the window are minimized, maximized or normal
	full is only set in the program FIXME just set state, size and position here
	and deal with size policy on startup because it might change
	'''
	if parent.isFullScreen():
		parent.settings.remove('gui/window_state')
	elif parent.isMinimized():
		parent.settings.setValue('gui/window_state', 'minimized')
	elif parent.isMaximized():
		parent.settings.setValue('gui/window_state', 'maximized')
	else:
		parent.settings.setValue('gui/window_state', 'normal')

	parent.settings.setValue('gui/window_position', parent.pos())
	parent.settings.setValue('gui/window_size', parent.size())
	parent.settings.sync()

