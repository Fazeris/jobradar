"""Seite „Postfach“: nur Mails, die zu Bewerbungen gehören."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QStackedWidget, QTableWidgetItem
from PySide6.QtGui import QColor
from qfluentwidgets import Action, FluentIcon, PushButton, RoundMenu, SegmentedWidget, TableWidget

from ..postfach import mailart, zugehoerig
from .seite import Seite
from .stil import Leer, adresse_oeffnen, kopf, kopieren, spalte, tag, text, zeile
from .uebersicht import MAILFARBE


class Postfach(Seite):
    def __init__(self, fenster):
        super().__init__(fenster, "postfach")
        self.pruefen = PushButton(FluentIcon.SYNC, "Postfach prüfen")
        self.pruefen.clicked.connect(fenster.postfach_pruefen)
        self.kern.beschaeftigt.connect(lambda an: self.pruefen.setEnabled(not an))
        self.reiter = SegmentedWidget()
        for k in ("Alle", "Einladung", "Antwort", "Bestätigung", "Absage", "Gesendet"):
            self.reiter.addItem(k, {"Einladung": "Einladungen", "Antwort": "Antworten", "Bestätigung": "Bestätigungen",
                                    "Absage": "Absagen"}.get(k, k))
        self.reiter.setCurrentItem("Alle")
        self.reiter.currentItemChanged.connect(lambda _: self.auffrischen())
        self.tabelle = t = TableWidget()
        t.setColumnCount(4)
        t.setHorizontalHeaderLabels(["Datum", "Art", "Von / an", "Betreff"])
        t.verticalHeader().hide()
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.setBorderVisible(True)
        t.setBorderRadius(8)
        t.setWordWrap(False)
        t.setColumnWidth(0, 105)
        t.setColumnWidth(1, 115)
        t.setColumnWidth(2, 250)
        t.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        t.setContextMenuPolicy(Qt.CustomContextMenu)
        t.customContextMenuRequested.connect(self._menue)
        t.cellDoubleClicked.connect(lambda z, _: self._stelle(z))
        k = PushButton(FluentIcon.MAIL, "Gmail verbinden")
        k.clicked.connect(lambda: fenster.einstellung("konten"))
        self.leer = Leer(FluentIcon.MAIL, "Gmail ist nicht verbunden", "Jobradar liest dann nur Mails, die nach Bewerbung "
                         "aussehen. Alles bleibt auf diesem PC.", k)
        self.nichts = Leer(FluentIcon.MAIL, "Keine Mails", "In dieser Auswahl gibt es keine Bewerbungsmail.")
        self.stapel = QStackedWidget()
        for w in (t, self.nichts, self.leer):
            self.stapel.addWidget(w)
        self.fuss = text("Die Art ist nach Stichworten geschätzt. Doppelklick öffnet die passende Stelle, Rechtsklick zeigt mehr.",
                         still=True)
        self.mails = []
        self.setLayout(spalte(kopf("Postfach", "Nur Mails, die zu Bewerbungen gehören", self.pruefen), 4,
                              zeile(self.reiter, None), (self.stapel, 1), self.fuss, rand=(28, 22, 28, 20)))

    def auffrischen(self):
        art = self.reiter.currentRouteKey()
        alle = [(m, mailart(m)) for m in self.kern.speicher.bewerbungsmails()]
        self.mails = [(m, a) for m, a in alle if art in ("Alle", a)][:500]
        t = self.tabelle
        t.setRowCount(len(self.mails))
        for n, (m, a) in enumerate(self.mails):
            for s, inhalt in enumerate((tag(m["datum"]), a, m["gegenueber"], m["betreff"])):
                z = QTableWidgetItem(inhalt)
                z.setToolTip(inhalt[:300] if s > 1 else "")
                if s == 1:
                    z.setForeground(QColor(MAILFARBE[a]))
                t.setItem(n, s, z)
        self.stapel.setCurrentIndex(2 if not alle and not self.kern.gmail_bereit() else 0 if self.mails else 1)

    def _stelle(self, zeile_):
        passend = zugehoerig(self.mails[zeile_][0], self.kern.speicher.alle())
        if passend:
            self.fenster.stelle_zeigen(passend[0]["id"])
        else:
            self.fenster.hinweis("Keine passende Stelle", "Zu dieser Mail ist keine Stelle in der Liste.", "info")

    def _menue(self, punkt):
        z = self.tabelle.rowAt(punkt.y())
        if not 0 <= z < len(self.mails):
            return
        self.tabelle.selectRow(z)
        mail = self.mails[z][0]
        m = RoundMenu(parent=self)
        passend = zugehoerig(mail, self.kern.speicher.alle())[:3]
        for s in passend:
            m.addAction(Action(FluentIcon.VIEW, f"Stelle öffnen: {s['titel'][:50]}",
                               triggered=lambda *_, i=s["id"]: self.fenster.stelle_zeigen(i)))
        if passend:
            i = passend[0]["id"]
            m.addSeparator()
            m.addAction(Action(FluentIcon.CHAT, "Stelle auf „Im Gespräch“", triggered=lambda *_: self.fenster.status([i], "antwort")))
            m.addAction(Action(FluentIcon.CLOSE, "Stelle auf „Absage“", triggered=lambda *_: self.fenster.status([i], "absage")))
            m.addSeparator()
        from urllib.parse import quote
        m.addAction(Action(FluentIcon.MAIL, "In Gmail suchen", triggered=lambda *_: adresse_oeffnen(
            "https://mail.google.com/mail/u/0/#search/" + quote(f'subject:"{mail["betreff"][:80]}"', safe=""))))
        m.addAction(Action(FluentIcon.COPY, "Betreff kopieren", triggered=lambda *_: kopieren(mail["betreff"])))
        m.exec(self.tabelle.viewport().mapToGlobal(punkt))
