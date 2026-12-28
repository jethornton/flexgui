========
Controls
========
`Command Buttons Tutorial <https://youtu.be/X_SMoJ9sYbI>`_
`Home Controls Tutorial <https://youtu.be/R8Z_oCdaAXM>`_

Push Buttons
------------

Controls are QPushButtons that can be placed anywhere you like. Use the Name
from the list below for each control widget objectName. Replace the `(0-8)`
with the joint number or `Axis Index`_. More controls are in :doc:`tools`.

.. csv-table:: **Control Push Buttons**
   :width: 100%
   :align: center
   :widths: 28 25 47

	**Control Name**, **Object Name**, **Function**
	Open, open_pb, Open a G-code File
	Edit, edit_pb, Edit a G-code File
	Reload, reload_pb, Reload a G-code File
	Edit Tool Table, edit_tool_table_pb, Edit the tool table
	Edit Ladder, edit_ladder_pb, Open the Ladder Editor
	Reload Tool Table, reload_tool_table_pb, Reload the tool table
	Save, save_pb, Save the current file
	Save As, save_as_pb, Save the current file as new name
	Quit the Program, quit_pb, Exit the Program
	E-Stop, estop_pb, Toggle the E-Stop state
	Power Toggle, power_pb, Toggle the Power state
	Run, run_pb, Run a Loaded G-code File
	Run From Line, run_from_line_pb, Run from the current selected line
	Step, step_pb, Run one Logical Line
	Pause, pause_pb, Pause a Running Program
	Resume, resume_pb, Resume a Paused Program
	Stop, stop_pb, Stop a Running Program
	Home All, home_all_pb, Home All Joints if possible
	Home, home_pb_(0-8), Home a Joint (0-8)
	Unhome All, unhome_all_pb, Unhome all Joints
	Unhome, unhome_pb_(0-8), Unhome a Joint (0-8)
	Clear an Axis Offset, clear_(axis letter)_pb, Clear axis offset in the current
	Manual Mode, manual_mode_pb, Change to Manual mode
	Probe Enable, probing_enable_pb, Enables Probing and disables other controls
	Flood, flood_pb, Toggle the flood output
	Mist, mist_pb, Toggle the mist output
	Clear Error History, clear_errors_pb, Clears the Errors text box
	Copy Error History, copy_errors_pb, Copy the Errors to the clipboard
	Clear Information History, clear_info_pb, Clears the Information text box
	Clear Statusbar Message, clear_status_pb, Clears the message in the Statusbar
	Show HAL, show_hal_pb, Runs the Show HAL program
	HAL Meter, hal_meter_pb, Runs the HAL Meter program
	HAL Scope, hal_scope_pb, Runs the HAL Scope program
	Help About, about_pb, Opens the About dialog
	Quick Reference, quick_reference_pb, Opens the Quick Reference Dialog

.. note:: You don't have to use any of these controls; Flex GUI is flexible.

.. image:: /images/controls-01.png
   :align: center

.. note:: Touch-Off buttons require a Double Spin Box named `touchoff_dsb`

.. note:: Tool-Touch-Off buttons require a Double Spin Box named
   `tool_touchoff_dsb`

E Stop and Power
----------------

The E Stop push button Open/Closed state text can be set by adding two string
type Dynamic Properties `off_text` and `on_text`. The text in those two
properties will be used if found. See :doc:`property` for more information.

.. image:: /images/estop-01.png
   :align: center

The Power push button On/Off state text can be set by adding two string type
Dynamic Properties `on_text` and `off_text`. The text in those two properties
will be used if found.

.. image:: /images/power-01.png
   :align: center

.. note:: To have two words be above and below insert a backslash and n between the words.

.. image:: /images/estop-02.png
   :align: center

This is how the above looks in the GUI

.. image:: /images/estop-03.png
   :align: center

.. _led_buttons:

External E Stop
---------------

To add an external E Stop you need to change the HAL code. First you need to
find and remove the following code

.. code-block:: text

	net estop-out <= iocontrol.0.user-enable-out
	net estop-out => iocontrol.0.emc-enable-in

Next you need to add the estop_latch component and make the connections to
iocontrol.

.. code-block:: text

	loadrt estop_latch
	addf estop-latch.0 servo-thread
	net estop-loopout iocontrol.0.emc-enable-in <= estop-latch.0.ok-out
	net estop-loopin iocontrol.0.user-enable-out => estop-latch.0.ok-in
	net estop-reset iocontrol.0.user-request-enable => estop-latch.0.reset
	net remote-estop estop-latch.0.fault-in <= your.physical.input.pin.name

When the physical E Stop is on the estop-latch.0.fault-in is True that prevents
the iocontrol from changing from ESTOP state to ESTOP_RESET state. If you have
an E Stop button on the GUI the checked state is kept in sync with the state. If
your physical E Stop is normally closed you need to reverse the logic with a not
HAL component or change it to normally open.

LED Buttons
-----------

Some push buttons can have a LED to indicate on and off states. The LED is added
to the push button with a Bool type Dynamic Property called `led_indicator`. All
other properties are optional.

.. csv-table:: **LED Buttons**
   :width: 100%
   :align: center
   :widths: 25 25 50

	**Control Name**, **Object Name**, **Function**
	E Stop, estop_pb, E Stop Toggle Button
	Power, power_pb, Power Toggle Button
	Run, run_pb, Runs a loaded NC file
	Flood, flood_pb, Turns on the flood coolant
	Mist, mist_pb, Turns on the mist coolant
	Probe Enable, probing_enable_pb, Enables Probing and disables other controls
	Home All, home_all_pb, Homes all the joints
	Save, save_pb, Saves the NC Code to the same file
	Save As, save_as_pb, Saves the NC Code to a new file

Adding the Bool type Dynamic Property `led_indicator` to the above control
buttons will add the default round LED to the upper right corner of the button.
Each control button can have different options. The default colors are Red when
Off and Green when On.

.. csv-table:: **LED Button Dynamic Properties**
   :width: 100%
   :align: center
   :widths: 25 25 50

	**Property Type**, **Property Name**, **Function**
	Bool, led_indicator, Creates a LED
	Optional
	Int, led_diameter, Sets the Diameter of the LED in pixels
	Int, led_right_offset, Sets the offset from the right edge in pixels
	Int, led_top_offset, Sets the offset from the top edge in pixels
	Color, led_on_color, Sets the color of the LED when on
	Color, led_off_color, Sets the color of the LED when off

To change the LED default options they can be set in the INI file.

See :ref:`LED Settings <led_defaults>` for more information.

.. tip:: A space after the button text gives more room for the LED

Coordinate System
-----------------

A QPushButton can be used to clear the current coordinate system by using 0 as
the index or any one of the 9 coordinate systems with (1-9).

To clear the G92 coordinate system use 10 as the index.

To clear the current G54x coordinate system rotation use 11 as the index.

.. csv-table:: **Clear Coordinate System Offsets**
   :width: 100%
   :align: center
   :widths: 25 30 

	**Function**, **Object Name**
	Clear Current G5x, clear_coord_0
	Clear G5x Coordinate System, clear_coord_(1-9)
	Clear G92 Coordinate System, clear_coord_10
	Clear Current G5x Rotation, clear_coord_11

To clear an axis offset in the current G5x coordinate system use the following.

.. csv-table:: **Clear Axis Offsets**
   :width: 100%
   :align: center
   :widths: 25 30 

	**Function**, **Object Name**
	Clear Current G5x X axis, clear_(axis letter)_pb

Options
-------

The QPushButton options are toggle-type buttons; press to turn on, press again
to turn off. They are normal push buttons but Flex automatically makes them
`checkable`.

.. csv-table:: **Options**
   :width: 100%
   :align: left
   :widths: 30 30 40

	**Function**, **Widget**, **Name**
	Flood Toggle, QPushButton, flood_pb
	Mist Toggle, QPushButton, mist_pb
	Optional Stop at M1, QPushButton, optional_stop_pb
	Block Delete line that starts with /, QPushButton, block_delete_pb
	Feed Override Enable/Disable, QPushButton, feed_override_pb

Axis Index
----------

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

Overrides
---------
`Overrides Tutorial <https://youtu.be/taAtYf3ebDE>`_

A QSlider is used to control the following functions and the corresponding 
label shows the value of the slider:

.. csv-table:: **Overrides**
   :width: 100%
   :align: left
   :widths: 40 20 40

	**Function**, **Widget**, **Object Name**
	Feed Override Slider, QSlider, feed_override_sl
	Feed Override Percent, QLabel, feed_override_lb
	Rapid Override Slider, QSlider, rapid_override_sl
	Rapid Override Percent, QLabel, rapid_override_lb
	Spindle Override Slider, QSlider, spindle_override_n_sl
	Spindle Override Percent, QLabel, spindle_override_n_lb
	Maximum Velocity, QSlider, max_vel_sl
	Override Limits, QCheckBox, override_limits_cb

For more information on the Spindle Overrides see :doc:`spindle` Documents

The following settings can be used in the DISPLAY section of the ini file:

.. code-block:: text

	Feed Override maximum             MAX_FEED_OVERRIDE
	Spindle Override maximum          MAX_SPINDLE_OVERRIDE

Override Presets
----------------

Feed, Rapid and Spindle overrides can have a preset button(s) for different
preset amounts. Replace the nnn with the percent of override you want that
button to use. For Spindle Override presets see 
:ref:`Spindle Override Presets <spindle_override_presets>` 

.. csv-table:: **Override Presets**
   :width: 100%
   :align: left
   :widths: 40 20 40

	**Function**, **Widget**, **Object Name**
	Feed Override Preset, QPushButton, feed_percent_nnn
	Rapid Override Preset, QPushButton, rapid_percent_nnn

.. note:: The maximum override for Rapid is 100

Stacked Widget
--------------

To change to a specific page on a QStackedWidget add a QPushButton on each page
and set a couple of Dynamic Properties. See :doc:`property` for more information
on adding a Dynamic Property.

.. csv-table:: **Stacked Widget Change Page**
   :width: 100%
   :align: left

	**Dynamic Property Name**, **Value**
	change_page, QStackedWidget Object Name
	index, index of page to change to

.. image:: /images/stacked-01.png
   :align: center

To create a Next Page and Previous Page buttons for a QStackedWidget add two
QPushButtons with the following Dynamic Properties. See :doc:`property` for more information on adding a Dynamic Property.

.. csv-table:: **Stacked Widget Next/Previous Page**
   :width: 100%
   :align: left
   :widths: 30 30 40

	**Button Function**, **Dynamic Property Name**, **Value**
	Next Page, next_page, QStackedWidget Object Name
	Previous Page, previous_page, QStackedWidget Object Name

.. note:: The Forward and Backward Buttons should not be in the QStackedWidget

Load File
---------
To create a QPushButton to load a specific file add two Dynamic Properties.

.. csv-table:: **File Load Buttons**
   :width: 100%
   :align: left
   :widths: 40 30 30

	**Button Function**, **Dynamic Property Name**, **Value**
	Load File Button, function, load_file
	Path to file, filename, file to load

File Name in the PROGRAM_PREFIX path.

.. image:: /images/controls-02.png
   :align: center

File Name with Full Path

.. image:: /images/controls-03.png
   :align: center

File Name in the Configuration Directory

.. image:: /images/controls-04.png
   :align: center

File Name relative to the Users Home Directory

.. image:: /images/controls-05.png
   :align: center


The file name can be just the name and extension if it's in the PROGRAM_PREFIX
path. Or it can be any valid path and file name.

File Name Examples

.. code-block:: text

	A file in the PROGRAM_PREFIX path
	somefile.ngc

	A file in the configuration directory
	./anotherfile.ngc

	A file up one directory from the configuration directory
	../up_one.ngc

	A file relative to the users home directory
	/home/fred/linuxcnc/my_files/afile.ngc
	could be 
	~/linuxcnc/my_files/afile.ngc

.. warning:: The file must be in the directory specified by the INI entry
   PROGRAM_PREFIX in the [DISPLAY] section or have a valid path.

This is useful for probe routine buttons to load the nc code so the
path can be viewed in the plotter and for programs that are ran frequently.

.. note:: The file is not added to the Recent Files list.
