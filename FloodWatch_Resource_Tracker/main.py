"""Entry point: python main.py"""
import sys
from pathlib import Path

from PyQt6.QtWidgets import QApplication

from database import Database
from main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    window = MainWindow(Database(Path(__file__).with_name("floodwatch.db")))
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
