"""Textfeld mit Rechtschreibprüfung und Textbausteinen."""
from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QTextEdit, QWidget
from qfluentwidgets import Action, CaptionLabel, FlowLayout, FluentIcon, PlainTextEdit, RoundMenu, TransparentPushButton

from .. import rechtschreibung
from .stil import leeren, spalte, text

GEZEIGT = 6


class Schreibfeld(QWidget):
    geaendert = Signal()

    def __init__(self, kern, eltern=None):
        super().__init__(eltern)
        self.kern, self.bekannt, self.funde, self.geprueft = kern, "", [], ""
        self.feld = PlainTextEdit()
        self.stand = text("", CaptionLabel, still=True, umbruch=True)
        self.liste = QWidget()
        self.fluss = FlowLayout(self.liste)
        self.fluss.setContentsMargins(0, 0, 0, 0)
        self.fluss.setVerticalSpacing(2)
        self.setLayout(spalte((self.feld, 1), self.stand, self.liste, abstand=4))
        self.uhr = QTimer(self, singleShot=True, interval=900)
        self.uhr.timeout.connect(self.pruefen)
        self.feld.textChanged.connect(lambda: (self.uhr.start(), self.geaendert.emit()))

    def setzen(self, inhalt, bekannt=""):
        self.bekannt = bekannt
        self.feld.setPlainText(inhalt)

    def inhalt(self) -> str:
        return self.feld.toPlainText()

    def showEvent(self, ev):
        super().showEvent(ev)
        self.uhr.start()

    def pruefen(self):
        inhalt = self.inhalt()
        if not self.isVisible() or inhalt == self.geprueft:
            return
        bekannt = " ".join([self.bekannt, *self.kern.e.woerter])

        def fertig(funde):
            if inhalt == self.inhalt():
                self.funde, self.geprueft = funde, inhalt
                self._zeigen()
        self.kern.im_hintergrund(lambda: rechtschreibung.pruefen(inhalt, bekannt), fertig,
                                 lambda f: self.stand.setText(f"Rechtschreibprüfung nicht möglich: {type(f).__name__}"))

    def _zeigen(self):
        markiert = []
        for f in self.funde:
            m = QTextEdit.ExtraSelection()
            m.cursor = self._stelle(f)
            m.format.setUnderlineStyle(QTextCharFormat.SpellCheckUnderline)
            m.format.setUnderlineColor(QColor("#D13438"))
            markiert.append(m)
        self.feld.setExtraSelections(markiert)
        self.stand.setText(f"Rechtschreibung: {len(self.funde)} Auffälligkeiten, anklicken zum Verbessern" if self.funde
                           else "Rechtschreibung: nichts gefunden. Grammatik bitte selbst prüfen.")
        leeren(self.fluss)
        for f in self.funde[:GEZEIGT]:
            k = TransparentPushButton(f.wort.strip()[:24] or "Leerzeichen")
            k.setToolTip(f.meldung)
            k.clicked.connect(lambda *_, f=f, k=k: self._menue(f, k))
            self.fluss.addWidget(k)
        self.liste.setVisible(bool(self.funde))

    def _stelle(self, f) -> QTextCursor:
        c = self.feld.textCursor()
        # Qt zählt Zeichen außerhalb der Grundebene doppelt
        ab = len(self.geprueft[:f.ab].encode("utf-16-le")) // 2
        c.setPosition(ab)
        c.setPosition(ab + len(f.wort.encode("utf-16-le")) // 2, QTextCursor.KeepAnchor)
        return c

    def _menue(self, f, knopf):
        if self.inhalt() != self.geprueft:
            return
        self.feld.setTextCursor(self._stelle(f))
        self.feld.ensureCursorVisible()
        if f.meldung != "unbekanntes Wort":
            self.stand.setText(f"„{f.wort.strip()}“: {f.meldung}")
            return
        knopf.setEnabled(False)
        self.stand.setText("Vorschläge werden gesucht …")

        def fertig(worte):
            if self.inhalt() != self.geprueft:
                return
            knopf.setEnabled(True)
            self.stand.setText(f"„{f.wort}“: {', '.join(worte) or 'kein Vorschlag'}")
            m = RoundMenu(parent=self)
            for w in worte:
                m.addAction(Action(FluentIcon.EDIT, w, triggered=lambda *_, w=w: self._stelle(f).insertText(w)))
            m.addAction(Action(FluentIcon.ACCEPT, "Ist richtig, merken", triggered=lambda *_: self._merken(f.wort)))
            m.exec(knopf.mapToGlobal(knopf.rect().bottomLeft()))
        self.kern.im_hintergrund(lambda: rechtschreibung.vorschlaege(f.wort), fertig)

    def _merken(self, wort):
        self.kern.e.woerter.append(wort)
        self.kern.spaeter_sichern()
        self.geprueft = ""
        self.pruefen()

    def einfuegen(self, satz):
        self.feld.textCursor().insertText(satz)
        self.feld.setFocus()
