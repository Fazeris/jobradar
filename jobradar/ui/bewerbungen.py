"""Bewerbungen als Tafel: Karten zwischen den Spalten ziehen ändert den Status."""
from PySide6.QtCore import QMimeData, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QAbstractItemView, QListView, QStyle, QStyledItemDelegate
from qfluentwidgets import (FluentIcon, SearchLineEdit, SimpleCardWidget, SmoothScrollDelegate, StrongBodyLabel,
                            TransparentToolButton, isDarkTheme)

from ..modell import normal
from .menue import stellenmenue
from .seite import Seite
from .stellen import ZEILE, Modell
from .stil import STATUS, STATUSFARBE, Schild, kopf, leise, marke, schrift, spalte, tag, text, textfarbe, vor, zeile

ART = "application/x-jobradar-stelle"
SPALTEN = ("interessant", "beworben", "antwort", "absage")


class Tafelmodell(Modell):
    def flags(self, i):
        return super().flags(i) | (Qt.ItemIsDragEnabled if i.isValid() else Qt.ItemIsDropEnabled)

    def mimeTypes(self):
        return [ART]

    def supportedDropActions(self):
        return Qt.MoveAction

    def mimeData(self, stellen):
        m = QMimeData()
        m.setData(ART, ",".join(str(i.data(ZEILE)["id"]) for i in stellen).encode())
        return m


class Zeichner(QStyledItemDelegate):
    def sizeHint(self, *_):
        return QSize(120, 92)

    def paint(self, p: QPainter, o, i):
        z, dunkel = i.data(ZEILE), isDarkTheme()
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(o.rect).adjusted(1, 3, -9, -3)
        gewaehlt = o.state & QStyle.State_Selected
        rand = QColor(STATUSFARBE[z["status"]]) if gewaehlt else QColor(255, 255, 255, 22) if dunkel else QColor(0, 0, 0, 22)
        p.setPen(QPen(rand, 1))
        p.setBrush(QColor(255, 255, 255, 20 if o.state & QStyle.State_MouseOver else 12) if dunkel else
                   QColor("#F7F7F7" if o.state & QStyle.State_MouseOver else "#FFFFFF"))
        p.drawRoundedRect(r, 7, 7)
        x, breite = r.left() + 12, r.width() - 24
        for oben, hoehe, f, farbe, inhalt in (
                (9, 20, schrift(13, True), textfarbe(), z["titel"]),
                (29, 18, schrift(12), leise(), z["firma"] or z["ort"])):
            p.setFont(f)
            p.setPen(farbe)
            p.drawText(QRectF(x, r.top() + oben, breite, hoehe), Qt.AlignVCenter,
                       QFontMetrics(f).elidedText(inhalt, Qt.ElideRight, int(breite)))
        f = schrift(11, True)
        for inhalt, farbe in self.marken(z):
            b = QFontMetrics(f).horizontalAdvance(inhalt) + 14
            if x + b <= r.right() - 8:
                marke(p, QRectF(x, r.top() + 55, b, 19), inhalt, QColor(farbe), f)
                x += b + 5
        p.restore()

    @staticmethod
    def marken(z):
        if z["nachgefasst"]:
            yield f"nachgefasst {tag(z['nachgefasst'])[:6]}", "#B45309"
        elif z["beworben_am"] and z["status"] != "interessant":
            yield vor(z["beworben_am"]), "#2563EB"
        if z["mappe"]:
            yield "Mappe", "#7C3AED"
        if z["notiz"]:
            yield "Notiz", "#6B7280"


class Spalte(QListView):
    def __init__(self, seite, status):
        super().__init__()
        self.seite, self.status = seite, status
        self.setItemDelegate(Zeichner(self))
        self.setSelectionMode(QListView.ExtendedSelection)
        self.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(False)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setStyleSheet("QListView{background:transparent;border:none;outline:none;}")
        self.weich = SmoothScrollDelegate(self)

    def ids(self):
        return [i.data(ZEILE)["id"] for i in self.selectedIndexes()]

    def dragEnterEvent(self, ev):
        ev.acceptProposedAction() if ev.mimeData().hasFormat(ART) else ev.ignore()

    dragMoveEvent = dragEnterEvent

    def dropEvent(self, ev):
        if not ev.mimeData().hasFormat(ART):
            return ev.ignore()
        ids = [int(i) for i in bytes(ev.mimeData().data(ART)).decode().split(",")]
        ev.setDropAction(Qt.CopyAction)  # sonst löscht die Quellspalte die Zeilen selbst
        ev.accept()
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, lambda: self.seite.fenster.status(ids, self.status))

    def contextMenuEvent(self, ev):
        i = self.indexAt(ev.pos())
        if i.isValid():
            if not self.selectionModel().isSelected(i):
                self.setCurrentIndex(i)
            stellenmenue(self.seite.fenster, self.ids()).exec(ev.globalPos())

    def mouseDoubleClickEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.ids():
            self.seite.fenster.stelle_zeigen(self.ids()[0])


class Bewerbungen(Seite):
    def __init__(self, fenster):
        super().__init__(fenster, "bewerbungen")
        self.suche = SearchLineEdit()
        self.suche.setPlaceholderText("Suchen")
        self.suche.setFixedWidth(220)
        self.suche.textChanged.connect(lambda _: self.auffrischen())
        neu = TransparentToolButton(FluentIcon.ADD)
        neu.setToolTip("Bewerbung oder Stelle von Hand eintragen (Strg+N)")
        neu.clicked.connect(fenster.stelle_einfuegen)
        self.spalten = {}
        tafel = []
        for k in SPALTEN:
            zahl, liste, modell = Schild("0", STATUSFARBE[k]), Spalte(self, k), Tafelmodell()
            liste.setModel(modell)
            self.spalten[k] = zahl, liste, modell
            f = SimpleCardWidget()
            f.setBorderRadius(8)
            f.setLayout(spalte(zeile(text(STATUS[k], StrongBodyLabel), None, zahl, rand=(2, 0, 8, 0)), (liste, 1),
                               rand=(12, 12, 4, 8)))
            tafel.append((f, 1))
        self.setLayout(spalte(kopf("Bewerbungen", "Karte in eine andere Spalte ziehen ändert den Status. Doppelklick öffnet die Stelle.",
                                   self.suche, neu), 6, (zeile(*tafel, abstand=12), 1), rand=(28, 22, 28, 24)))

    def auffrischen(self):
        worte = normal(self.suche.text()).split()
        for k, (zahl, _, modell) in self.spalten.items():
            funde = [z for z in self.kern.speicher.liste(k) if all(w in normal(f"{z['titel']} {z['firma']}") for w in worte)]
            funde.sort(key=lambda z: (z["beworben_am"], z["note"]), reverse=True)
            modell.setzen(funde)
            zahl.setzen(str(len(funde)), STATUSFARBE[k])
