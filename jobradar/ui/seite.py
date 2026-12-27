from PySide6.QtWidgets import QWidget


class Seite(QWidget):
    """Seite, die sich nur auffrischt, wenn man sie sieht."""

    def __init__(self, fenster, name):
        super().__init__(fenster)
        self.setObjectName(name)
        self.fenster, self.kern, self.veraltet = fenster, fenster.kern, True
        self.kern.geaendert.connect(self.neu)

    def neu(self):
        self.veraltet = True
        if self.isVisible():
            self.veraltet = False
            self.auffrischen()

    def showEvent(self, ev):
        super().showEvent(ev)
        if self.veraltet:
            self.neu()
