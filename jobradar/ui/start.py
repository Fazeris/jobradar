"""Qt starten und das kleine Fenster beim Update. Ohne die große Oberfläche, damit es sofort da ist."""
from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QLocale, Qt, QTranslator
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QLabel, QProgressBar, QVBoxLayout, QWidget

BILD = Path(__file__).parents[1] / "bild"


def logo() -> QIcon:
    return QIcon(str(BILD / "logo.ico"))


WORTE = {"Cut": "Ausschneiden", "Copy": "Kopieren", "Paste": "Einfügen", "Undo": "Rückgängig", "Redo": "Wiederholen",
         "Select all": "Alles auswählen", "Cancel": "Abbrechen", "Back": "Zurück", "Open Navigation": "Menü ausklappen",
         "Close Navigation": "Menü einklappen", "Return": "Eingabe"}


class Deutsch(QTranslator):
    """QFluentWidgets bringt kein Deutsch mit."""

    def translate(self, _, quelle, *__):
        return WORTE.get(quelle)

    def isEmpty(self):
        return False


def programm() -> QApplication:
    app = QApplication.instance()
    if not app:
        app = QApplication(["Jobradar"])
        app.setApplicationName("Jobradar")
        QLocale.setDefault(QLocale(QLocale.German, QLocale.Germany))
        app.deutsch = Deutsch(app)
        app.qtdeutsch = QTranslator(app)
        app.qtdeutsch.load("qtbase_de", QLibraryInfo.path(QLibraryInfo.TranslationsPath))
        app.installTranslator(app.qtdeutsch)
        app.installTranslator(app.deutsch)
        app.setWindowIcon(logo())
        app.setQuitOnLastWindowClosed(False)
    return app


class Ladefenster(QWidget):
    def __init__(self, titel):
        super().__init__(None, Qt.Dialog | Qt.CustomizeWindowHint | Qt.WindowTitleHint)
        self.setWindowTitle("Jobradar")
        self.setFixedSize(400, 210)
        bild, self.zeile, self.balken = QLabel(), QLabel(titel), QProgressBar()
        bild.setPixmap(logo().pixmap(64, 64))
        self.zeile.setStyleSheet("font-size:14px")
        self.balken.setTextVisible(False)
        self.balken.setRange(0, 100)
        self.balken.setFixedHeight(6)
        self.balken.setStyleSheet("QProgressBar{border:none;border-radius:3px;background:rgba(128,128,128,0.25);}"
                                  "QProgressBar::chunk{border-radius:3px;background:#D9480F;}")
        v = QVBoxLayout(self)
        v.setContentsMargins(36, 26, 36, 28)
        v.setSpacing(16)
        v.addWidget(bild, 0, Qt.AlignHCenter)
        v.addWidget(self.zeile, 0, Qt.AlignHCenter)
        v.addWidget(self.balken)

    def setzen(self, anteil: float, inhalt: str = ""):
        self.balken.setValue(int(anteil * 100))
        if inhalt:
            self.zeile.setText(inhalt)
