Deadlock Modding Studio is a fan project. It is not made or supported by Valve.
Deadlock, Team Fortress 2, Source and Source Filmmaker belong to Valve.

These parts by other people are inside, each under its own licence:

Python 3.12.10                 Python.txt                      https://www.python.org
Qt and PySide6 6.12.1          LGPL-3.0.txt, GPL-3.0.txt       https://download.qt.io/official_releases/QtForPython/
                               Unchanged. Source: https://code.qt.io (pyside-setup and qt5, tag v6.12.1)
FFmpeg, as part of Qt          LGPL-2.1.txt                    https://ffmpeg.org (source: https://download.qt.io)
NumPy 2.5.5 with OpenBLAS      folder "numpy"                  https://numpy.org
Pillow 13.0.0                  folder "pillow"                 https://python-pillow.org
PyOpenGL 4.0.0                 folder "pyopengl"               https://pyopengl.sourceforge.net
Source2Viewer (ValveResourceFormat) 21.2
                               ValveResourceFormat-MIT.txt     https://github.com/ValveResourceFormat/ValveResourceFormat
                               and its own parts: Source2Viewer-notices.txt

The Deadlock panel for Blender  GPL-3.0.txt                     folder studio\blender_addon, source included

You may replace the files of Qt, PySide6 and FFmpeg with your own versions. They are separate files in runtime\packages\PySide6
and runtime\packages\shiboken6. You may also look into how they work together with the studio.
