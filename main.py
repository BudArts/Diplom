import sys
import logging
from PySide6.QtWidgets import QApplication

if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    app = QApplication(sys.argv)
    from tester_gui import TesterGUI
    window = TesterGUI()
    window.show()
    sys.exit(app.exec_())