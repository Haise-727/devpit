"""Uses the real window with no screen: clicks, holds and typing inside Qt, on the
demo repos, and reports which devpit commands that ran.

  drive.py HOME [PICTURES]

HOME is a folder demo.py has filled. With PICTURES, a screenshot of every page is
saved there. Prints one JSON object. tests/test_window.py reads it.
"""
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WINDOW = HERE.parents[1] / "window"
home = Path(sys.argv[1]).resolve()
pictures = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None
os.environ.update(HOME=str(home), DEVPIT_CLI=str(HERE / "fake-devpit"), QT_QPA_PLATFORM="offscreen",
                  QT_QUICK_BACKEND="software")
for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "HYPRLAND_INSTANCE_SIGNATURE"):
    os.environ.pop(name, None)
sys.path.insert(0, str(WINDOW))

from PySide6.QtCore import QMetaObject, QObject, QPoint, QPointF, Qt, QUrl, qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402
from PySide6.QtQuick import QQuickItem  # noqa: E402
from PySide6.QtQuickControls2 import QQuickStyle  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

import host  # noqa: E402

warnings = []
qInstallMessageHandler(lambda kind, context, text: warnings.append(text)
                       if ".qml" in text or "QML" in text else None)
app = QGuiApplication(sys.argv[:1])
QQuickStyle.setStyle("Basic")
shell = host.register()
engine = QQmlApplicationEngine()
engine.load(QUrl.fromLocalFile(str(WINDOW / "qml/Main.qml")))
window = engine.rootObjects()[0]
window.setWidth(940)     # the smallest it goes
window.setHeight(600)
window.requestActivate()


def items(item):
    yield item
    for child in item.childItems():
        yield from items(child)


def find(name):
    """The visible item of that objectName."""
    for item in items(window.contentItem()):
        if item.objectName() == name and item.isVisible():
            return item
    raise LookupError(f"nothing called {name} is on screen")


def calls():
    log = home / "calls.log"
    return log.read_text().splitlines() if log.exists() else []


def wait_for(what, seconds=8):
    for _ in range(int(seconds * 20)):
        if what():
            return True
        QTest.qWait(50)
    return False


def middle(item):
    return item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()


def press(name, seconds):
    at = middle(find(name))
    QTest.mouseMove(window, at)
    QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, at)
    QTest.qWait(int(seconds * 1000))
    QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, at)
    QTest.qWait(400)


def ran(start):
    """The commands that change something, since that point in the log."""
    return [c for c in calls()[start:] if c.split()[0] in ("open", "close", "do", "model", "server", "note")
            and c.split()[1:2] not in (["list"], ["status"], ["show"])]


def shot(name):
    if pictures:
        pictures.mkdir(parents=True, exist_ok=True)
        window.grabWindow().save(str(pictures / f"{name}.png"))


report = {}
assert wait_for(lambda: any(c.startswith("overview") for c in calls())), "the window asked for nothing"
assert wait_for(lambda: any(i.objectName() == "remove" and i.isVisible() for i in items(window.contentItem())))
QTest.qWait(600)
shot("repos")

start = len(calls())
press("remove", 0.3)
report["tap"] = ran(start)
start = len(calls())
press("remove", 1.8)
wait_for(lambda: ran(start))
report["hold"] = ran(start)

start = len(calls())
press("close", 0.1)
wait_for(lambda: any(i.objectName() == "confirm" and i.isVisible() for i in items(window.contentItem())))
QTest.qWait(400)
shot("confirm")
report["asked"] = ran(start)
for key in "zzz":            # with the question up, typing goes nowhere
    QTest.keyClick(window, key)
start = len(calls())
press("confirm", 1.4)
wait_for(lambda: ran(start))
report["forced"] = ran(start)

for key in "orch":
    QTest.keyClick(window, key)
QTest.qWait(500)
shot("search")
report["focus"] = window.activeFocusItem().property("text")
QTest.keyClick(window, Qt.Key_Escape)
QTest.qWait(300)

for page in ("models", "chats", "machine", "disk", "settings"):
    shell.pageRequested.emit(page)
    QTest.qWait(1200)
    shot(page)

report["warnings"] = warnings
print(json.dumps(report))
del engine
