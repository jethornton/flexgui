
def save_settings(parent):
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

