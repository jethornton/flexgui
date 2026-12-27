=======
Jogging
=======

Jog Requirements
~~~~~~~~~~~~~~~~
Jogging requires a `Jog Velocity Slider` and `Jog Mode Selector`. If either
is not found, Jogging will be disabled.


.. csv-table:: **Required Jog Widgets**
   :width: 100%
   :align: left
   :widths: 33 33 33

	**Function**, **Widget**, **Name**
	Jog Velocity Slider, QSlider, jog_vel_sl
	Jog Mode Selector, QComboBox, jog_modes_cb

Jog Velocity Label
~~~~~~~~~~~~~~~~~~

The Jog Velocity Label shows the current jog velocity setting from the Jog
Velocity Slider

.. csv-table:: **Optional Jog Widgets**
   :width: 100%
   :align: left
   :widths: 33 33 33

	**Function**, **Widget**, **Name**
	Jog Velocity Label, QLabel, jog_vel_lb

.. _incremental-jog:

Incremental Jog
~~~~~~~~~~~~~~~

To add incremental jogging to your GUI the jog increments are set the ini entry
[FLEXGUI] JOG_INCREMENTS section. See :ref:`Jog Settings <jog-settings>` for
more information on setting up jog increments.

If an incremental jog is interrupted for any reason the status bar will warn
that the jog was not completed.

.. note:: `Jog Mode Selector` reads the ini entry [FLEXGUI] JOG_INCREMENTS and
   if not found, only `Continuous` will be an option.

.. _keyboard-jog:

Keyboard Jog
------------

Keyboard jogging uses the following keys to jog the X, Y, Z, A, B and C axes.

* Right Arrow jogs the X axis in the positive direction
* Left Arrow jogs the X axis in the negative direction
* Up Arrow jogs the Y axis in the positive direction
* Down Arrow jogs the Y axis in the negative direction
* Page Up jogs the Z axis in the positive direction
* Page Down jogs the Z axis in the negative direction
* Insert jogs the A axis in the positive direction
* Delete jogs the A axis in the negative direction
* Home jogs the B axis in the positive direction
* End jogs the B axis in the negative direction
* < jogs the C axis in the positive direction
* > jogs the C axis in the negative direction

Keyboard jogging can jog more than one axis at the same time.

To enable keyboard jogging add the following to the ini file.

.. code-block:: text

	[FLEXGUI]
	KEYBOARD_JOG = True

When keyboard jogging is enabled in this manner the Ctrl key must be pressed
before pressing one of the jog keys. If you release the Ctrl key all axes will
stop jogging. Multiple axes can jog at the same time, if an axis key is released
that axis will stop jogging.

When jogging in incremental mode for safety you must hold the keys down until
the jog is finished.

Turbo Jog
~~~~~~~~~

The `Shift` key can be used to jog at turbo speed. The turbo speed is set in the
INI file in Section FLEXGUI. The speed is in user units per second and it
applies to all axes. If your configuration is in inches a value of 1.0 would be
60 inches per minute.

Releasing `Shift` key while jogging in Turbo mode will stop the jog.

.. code-block:: text

	[FLEXGUI]
	KEYBOARD_SHIFT_VEL = 1.0

Jog Increment Select
~~~~~~~~~~~~~~~~~~~~

To use the keyboard to select the jog increment in the `jog_modes_cb` combobox
add the following to the [FLEXGUI] section of the INI file. If you can press and
hold the Ctrl key while pressing a number key to select jog incrments in the `jog_modes_cb` combobox. The zero key selects `Continous` and the nubmber keys
select each jog increment in order of how they are in the ini.

.. code-block:: text

	[FLEXGUI]
	KB_JOG_INCREMENT = True

Auto Jog Focus
~~~~~~~~~~~~~~

This funcion is depreciated and will be removed due to safety reasons where
sometimes the jog will not stop.

The `keyboard_jog_cb` QCheckbox is no longer used in Flex GUI due to safety
issues with unwanted jogging when the operator thinks they are just using the
navigation keys.

When using the `keyboard_jog_cb` QCheckbox to control jogging, the arrow keys
may conflict with some controls (eg. edit lines, text boxes, spin boxes, and 
other controls that use the arrow keys)

FlexGUI can disable keyboard jogging when the keyboard focus is in one of these
controls, and re-enable jogging when focus leaves that control.

To enable this mode, add the following configuration to the ini file:

.. code-block:: text

	[FLEXGUI]
	KB_JOG_FOCUS = True

.. note:: This mode cannot be used with the `KEYBOARD_JOG` mode, and requires
   the `keyboard_jog_cb` QCheckBox to function.

.. note:: Qt Designer has various "focus policies" and options for navigating 
   the GUI using the keyboard.  Be sure that you understand how these options 
   interact with one another and with keyboard jogging.  Test your GUI's 
   keyboard jog and keyboard focus configuration thoroughly.

Jog Controls
------------
`Jog Controls Tutorial <https://youtu.be/ReVeEB5tEYM>`_

This type of jog controls provides a button for each axis and jog direction.

.. csv-table:: **Jog Button Widgets**
   :width: 100%
   :align: left
   :widths: 33 33 33

	**Function**, **Widget**, **Name**
	Jog Plus Axis (0-8), QPushButton, jog_plus_pb_(0-8)
	Jog Minus Axis (0-8), QPushButton, jog_minus_pb_(0-8)

.. csv-table:: **Jog Button Object Names**
   :width: 100%
   :align: left
   :widths: 33 33 33

	**Axis**, **Jog Plus**, **Jog Minus**
	X, jog_plus_pb_0, jog_minus_pb_0
	Y, jog_plus_pb_1, jog_minus_pb_1
	Z, jog_plus_pb_2, jog_minus_pb_2
	A, jog_plus_pb_3, jog_minus_pb_3
	B, jog_plus_pb_4, jog_minus_pb_4
	C, jog_plus_pb_5, jog_minus_pb_5
	U, jog_plus_pb_6, jog_minus_pb_6
	V, jog_plus_pb_7, jog_minus_pb_7
	W, jog_plus_pb_8, jog_minus_pb_8

Jog Selected Axis
-----------------

To add Axis style jog controls where you select an axis then the plus/minus
buttons jog the selected axis add a QRadioButton for each axis and a QPushButton
for Plus and Minus. Axes are 0-8 for X, Y, Z, A, B, C, U, V, W.

.. csv-table:: **Jog Selected Widgets**
   :width: 100%
   :align: left
   :widths: 33 33 33

	**Function**, **Widget**, **Name**
	Axis Select (0-8), QRadioButton, axis_select_(0-8)
	Jog Plus, QPushButton, jog_selected_plus
	Jog Minus, QPushButton, jog_selected_minus

Axis Index
----------

LinuxCNC axes use the following index map.

.. code-block:: text

	X 0
	Y 1
	Z 2 
	A 3
	B 4
	C 5
	U 6
	V 7
	W 8

