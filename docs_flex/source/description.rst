========
Flex GUI
========

Flex GUI is a flexible GUI that can be customized to suit your needs.

Description
-----------

Creating a GUI with Flex requires NO programming or coding experience. All you
need to do is drag and drop widgets into a Qt Main Window and change the object
name to match the function. It's just that simple.

* Uses stock Qt Designer 5 or 6 so no special libraries are needed
* Widget names are used to connect controls to the correct code
* Widget functions are auto-discovered at startup
* Special widgets only need Dynamic Properties to be discovered and created
* Your GUI can have exactly the controls and labels you want
* You can create and use your own style sheet, changing fonts, colors, etc.
* All Flex GUI configuration is done in the .ini file
* Flex GUI remembers the size and position of your GUI
* Flex GUI has built in Touch Screen support for all data entry widgets
* Flex GUI works on both PC and Raspberry Pi
* Flex GUI includes NC Code Generators and Calculators

For more information about Dynamic Properties see :doc:`property`

Features
--------

* Status Labels
* Menu Actions
* Button Actions
* Button Controls
* Plotter
* MDI Input and Buttons
* Spindle Controls
* Probing with Spindle Safety
* Tool Change Controls
* Coordinate System Controls
* HAL Buttons, Spinboxes, Sliders, Labels and LCDs
* HAL I/O Controls
* Touch Screen Controls and Popups
* Multiple Spindle Support

Tools
-----

Flex GUI ships with several tools to help you design your perfect GUI. The
documents for them are in the tools.

* Flex QSS Builder - Helps you build the stylesheet
* Flex Resources - Builds the image file needed to add images in the stylesheet
* Flex Copy Examples - Copies the Flex GUI Examples to your config directory

Calculators
-----------

Flex GUI has several built in calculators that you just drag and drop and name
them to get a built in calculator. See :ref:`speed_feed_calc`

* Bolt Circle Calculator
* Drilling Speed and Feed Calculator
* Milling Speed and Feed Calculator

Acronyms
--------

The following acronyms will be found in this document

* NC = `Numerical Control` code includes G, M and O codes
* G = `Geometric` code is used for geometric movements
* M = `Miscellaneous` code is used for non-movement functions
* O = `Organizing` code is used in CNC programs to control flow
