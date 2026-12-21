=============
Touch Screens
=============

Popup Keypads
-------------

A touch-screen popup can be added to any QLineEdit or QSpinBox or
QDoubleSpinBox. Popup types are `number`, `gcode` and `keyboard`. In addition
you can configure the popup to issue a click event on a QPushButton when you
press `Save`.

The Number Dialog

.. image:: /images/touch-04.png
   :align: center

To add the Number Dialog add a String type Dynamic Property to the QLineEdit,
QSpinBox or QDoubleSpinBox named `input` and set the value to `number`.

The G codes Dialog

.. image:: /images/touch-01.png
   :align: center

To add the G codes Dialog add a String type Dynamic Property to the QLineEdit,
QSpinBox or QDoubleSpinBox named `input` and set the value to `gcode`.


The arrow buttons change the letters section to different letters

.. image:: /images/touch-02.png
   :align: center

The Keyboard Dialog

.. image:: /images/touch-03.png
   :align: center

To add the Keyboard Dialog add a String type Dynamic Property to the QLineEdit,
QSpinBox or QDoubleSpinBox named `input` and set the value to `keyboard`.

To add the click event to the popup add a String type Dynamic Property to the
QLineEdit, QSpinBox or QDoubleSpinBox named `enter_key` and set the value to
object name of the QPushButton.

If you drag a popup keypad to a different location, next time you use the keypad
for that object the popup keypad will remember the last location and move to
that location.

If you use a custom stylesheet for the popup keypads the letters and numbers
start with key so they can be targeted with the following QSS style for example
to change the font size and weight. See :ref:`Touch Section<touch_ini>` of the
ini settings document.

.. code-block:: text

	QPushButton[objectName*="key"] {
		font-size: 24px;
		font-weight: 700;
	}

See :doc:`property` for more information on adding a Dynamic Property

Tool Bar
--------

To add a button to the tool bar without having a menu item that creates an
action, you just have to create the action yourself

.. image:: /images/new-action-01.png
   :align: center

The action creating window, when you type in the Text name, the Object name is
created for you

.. image:: /images/new-action-02.png
   :align: center

.. warning:: Make sure the Object name matches the Action Name created when
   you create a menu item - see the :doc:`menu` section for the full list of
   Action Names.

Now you just drag the action into the tool bar to create a new tool bar button

.. image:: /images/new-action-03.png
   :align: center

Another option is to just use QPushButtons in a QFrame, as every menu action
has a QPushButton as well that executes the same function.

Popup Location
--------------

If you drag a popup keypad to a different location, next time you use the keypad
for that object the popup keypad will remember the last location and move to
that location.

If you use a custom stylesheet for the popup keypads the letters and numbers
start with key so they can be targeted with the following QSS style for example
to change the font size and weight. See :ref:`Touch Section<touch_ini>` of the
ini settings document.

.. code-block:: text

	QPushButton[objectName*="key"] {
		font-size: 24px;
		font-weight: 700;
	}

File Navigator
--------------

If a QListWidget with an objectName of `file_lw` is found, a touch-friendly
file selector is added. A Parent Directory and possibly a directory name with
an ellipsis can be used to change directories. Touch a file name and it is
loaded into the GUI.

If PROGRAM_PREFIX is specified, that will be the starting directory:

.. image:: /images/touch-06.png
   :align: center
