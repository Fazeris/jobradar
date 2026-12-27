"""Zeichnet das Logo. Aufruf „python -m jobradar.ui.logo“ schreibt die Bilddateien neu."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen


def zeichnen(groesse: int) -> QImage:
    bild = QImage(groesse, groesse, QImage.Format_ARGB32)
    bild.fill(Qt.transparent)
    p = QPainter(bild)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(groesse / 256, groesse / 256)
    grund = QLinearGradient(0, 0, 256, 256)
    grund.setColorAt(0, QColor("#FF7A3D"))
    grund.setColorAt(1, QColor("#C93A06"))
    p.setPen(Qt.NoPen)
    p.setBrush(grund)
    p.drawRoundedRect(QRectF(8, 8, 240, 240), 58, 58)
    weiss = QColor("#ffffff")
    klein = groesse <= 24
    # J, der Punkt darüber ist das Signal
    j = QPainterPath(QPointF(132, 112))
    j.lineTo(132, 164)
    j.cubicTo(132, 214, 62, 214, 62, 166)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(weiss, 34 if klein else 28, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(j)
    p.setPen(Qt.NoPen)
    p.setBrush(weiss)
    p.drawEllipse(QPointF(132, 66), 21 if klein else 17, 21 if klein else 17)
    p.setBrush(Qt.NoBrush)
    for radius, deckung in ((46, 1.0), (78, 0.6)):
        farbe = QColor(weiss)
        farbe.setAlphaF(deckung)
        p.setPen(QPen(farbe, 20 if klein else 14, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(QRectF(132 - radius, 66 - radius, 2 * radius, 2 * radius), -52 * 16, 74 * 16)
    p.end()
    return bild


if __name__ == "__main__":
    import io
    from pathlib import Path

    from PIL import Image
    from PySide6.QtCore import QBuffer
    ordner = Path(__file__).parents[1] / "bild"
    bilder = []
    for g in (256, 128, 64, 48, 32, 24, 16):
        puffer = QBuffer()
        puffer.open(QBuffer.ReadWrite)
        zeichnen(g).save(puffer, "PNG")
        bilder.append(Image.open(io.BytesIO(bytes(puffer.data()))))
    bilder[0].save(ordner / "logo.png")
    bilder[0].save(ordner / "logo.ico", sizes=[b.size for b in bilder], append_images=bilder[1:])
