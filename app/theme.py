"""Source Filmmaker-style neutral grey theme. `C` is the shared palette for painted widgets."""

C = {
    "window": "#2b2d2f", "panel": "#3a3c3e", "panel2": "#363839", "header": "#434648", "list": "#26282a", "track": "#303335",
    "edge": "#1c1d1f", "grid": "#3b3e41", "text": "#dcdfe2", "dim": "#a3a8ad", "faint": "#6b7075",
    "accent": "#f0b43c", "select": "#4a6784", "playhead": "#7cc878",
}

APP_QSS = """
* { font-family: "Segoe UI"; font-size: 9pt; color: %(text)s; }
QMainWindow, QDialog, QMessageBox { background: %(window)s; }
QWidget#PanelBody, QWidget#TransportBar, QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget { background: %(panel)s; }
QWidget#TransportBar, QWidget#ViewBar { background: %(header)s; border-bottom: 1px solid %(edge)s; }
QWidget#Steps { background: %(window)s; border-bottom: 1px solid %(edge)s; }
QWidget#RailBar { background: %(window)s; border-right: 1px solid %(edge)s; }
QLabel { background: transparent; }
QLabel#Dim { color: %(dim)s; }
QLabel#Title { font-weight: 600; }
QToolTip { background: #1f2123; color: %(text)s; border: 1px solid %(faint)s; padding: 4px; }
QMenuBar { background: %(header)s; border-bottom: 1px solid %(edge)s; padding: 1px 4px; }
QMenuBar::item { padding: 4px 9px; background: transparent; }
QMenuBar::item:selected, QMenu::item:selected { background: %(select)s; color: #fff; }
QMenu { background: %(panel)s; border: 1px solid %(edge)s; padding: 3px; }
QMenu::item { padding: 5px 26px 5px 14px; }
QMenu::item:disabled { color: %(faint)s; }
QMenu::separator { height: 1px; background: %(edge)s; margin: 3px 6px; }
QToolBar { background: %(header)s; border-bottom: 1px solid %(edge)s; spacing: 3px; padding: 3px 6px; }
QToolBar::separator { width: 1px; background: %(edge)s; margin: 3px 5px; }
QToolButton { background: transparent; border: 1px solid transparent; border-radius: 2px; padding: 3px 6px; }
QToolButton:hover { background: #55595c; }
QToolButton:checked { background: %(select)s; border-color: #6d92b8; color: #fff; }
QToolButton:disabled { color: %(faint)s; }
QToolButton#ModeTab { padding: 4px 8px; background: %(panel2)s; border: 1px solid %(edge)s; border-radius: 0; }
QToolButton#ModeTab:checked { background: %(list)s; color: %(accent)s; border-bottom-color: %(accent)s; }
QToolButton#RailBtn { font-size: 8.5pt; padding: 3px 1px; border-radius: 0; border-left: 2px solid transparent; }
QToolButton#RailBtn:checked { background: %(panel)s; border-left: 2px solid %(accent)s; border-color: transparent transparent transparent %(accent)s; }
QDockWidget { titlebar-close-icon: none; titlebar-normal-icon: none; font-weight: 600; }
QDockWidget::title { background: %(header)s; border-bottom: 1px solid %(edge)s; padding: 5px 8px; }
QMainWindow::separator, QSplitter::handle { background: %(edge)s; width: 4px; height: 4px; }
QMainWindow::separator:hover, QSplitter::handle:hover { background: %(select)s; }
QTabBar { background: %(window)s; }
QTabBar::tab { background: %(panel2)s; border: 1px solid %(edge)s; padding: 5px 13px; color: %(dim)s; }
QTabBar::tab:selected { background: %(panel)s; color: %(text)s; border-bottom-color: %(accent)s; }
QTabWidget::pane { border: none; }
QPushButton { background: #505457; border: 1px solid %(edge)s; border-radius: 2px; padding: 4px 10px; }
QPushButton:hover { background: #5e6366; }
QPushButton:pressed { background: %(list)s; }
QPushButton:checked { background: %(select)s; color: #fff; }
QPushButton:disabled { color: %(faint)s; background: %(panel2)s; }
QPushButton:focus, QToolButton:focus { border-color: %(accent)s; }
QPushButton#SectionHeader { background: %(header)s; border: none; border-top: 1px solid %(edge)s; border-radius: 0; padding: 5px 8px; text-align: left; font-weight: 600; }
QPushButton#PrimaryBtn, QPushButton#AccentBtn, QPushButton#GreenBtn { background: %(accent)s; color: #1d1a12; font-weight: 600; }
QPushButton#PrimaryBtn:hover, QPushButton#AccentBtn:hover, QPushButton#GreenBtn:hover { background: #ffc85a; }
QPushButton#PrimaryBtn:disabled { background: #6b5a34; color: #a99b78; }
QPushButton#RecordBtn:checked { background: #8f2f2f; color: #fff; }
QWidget#SegmentedPill { background: %(list)s; border: 1px solid %(edge)s; border-radius: 2px; }
QLineEdit, QDoubleSpinBox, QSpinBox, QComboBox, QPlainTextEdit { background: %(list)s; border: 1px solid %(edge)s; border-radius: 2px; padding: 3px 6px; selection-background-color: %(select)s; }
QLineEdit:focus, QDoubleSpinBox:focus, QSpinBox:focus, QComboBox:focus { border-color: %(accent)s; }
QComboBox QAbstractItemView { background: %(list)s; selection-background-color: %(select)s; }
QTreeWidget, QListWidget { background: %(list)s; border: none; outline: none; }
QTreeWidget::item, QListWidget::item { padding: 2px 4px; }
QTreeWidget::item:hover, QListWidget::item:hover { background: #35393c; }
QTreeWidget::item:selected, QListWidget::item:selected { background: %(select)s; color: #fff; }
QScrollBar:vertical { background: %(list)s; width: 11px; } QScrollBar:horizontal { background: %(list)s; height: 11px; }
QScrollBar::handle { background: #5a5f63; min-height: 24px; min-width: 24px; border: 2px solid %(list)s; border-radius: 4px; }
QScrollBar::handle:hover { background: #757b80; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QStatusBar { background: %(header)s; border-top: 1px solid %(edge)s; }
""" % C
