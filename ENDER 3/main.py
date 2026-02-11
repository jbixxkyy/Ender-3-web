import sys
from PyQt6.QtWidgets import QApplication
from printer import EnderPrinter
from ui_main import MainUI

app = QApplication(sys.argv)

printer = EnderPrinter()
ui = MainUI(printer)
ui.show()

sys.exit(app.exec())
