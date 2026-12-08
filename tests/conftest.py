import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QCoreApplication,QEvent

@pytest.fixture(scope='session',autouse=True)
def qt_application_lifetime():
    # Qt multimedia must not outlive an application and then be reused with a
    # second QApplication in the same process across test modules.
    app=QApplication.instance() or QApplication([])
    yield app
    app.processEvents()

@pytest.fixture(autouse=True)
def release_closed_test_windows(qt_application_lifetime):
    yield
    app=qt_application_lifetime
    app.processEvents()
    # Tests retain Python references through signal closures. Dispose Qt's
    # native player/audio resources before the next window/backend is created.
    for widget in QApplication.topLevelWidgets():
        if not widget.isVisible(): widget.deleteLater()
    QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
    app.processEvents()
