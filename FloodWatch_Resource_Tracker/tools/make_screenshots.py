"""Drives the real MainWindow with a temporary database and saves labelled screenshots."""
import os, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from datetime import date, timedelta
from PyQt6.QtCore import QDate, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication
from database import Database
from main_window import MainWindow

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "screenshots")
app = QApplication([])
db = Database(os.path.join(tempfile.mkdtemp(), "demo.db"))
w = MainWindow(db); w.show()
click = lambda b: QTest.mouseClick(b, Qt.MouseButton.LeftButton)
snap = lambda name: (app.processEvents(), w.grab().save(os.path.join(OUT, name)))

def fill(name, qty, unit, cat=0, reorder=10, expiry=None):
    w.nameEdit.setText(name); w.categoryBox.setCurrentIndex(cat)
    w.quantityEdit.setText(qty); w.unitEdit.setText(unit); w.reorderSpin.setValue(reorder)
    w.perishableCheck.setChecked(expiry is not None)
    if expiry: w.expiryEdit.setDate(QDate(expiry.year, expiry.month, expiry.day))

def select(name):
    w.table.selectRow([r.name for r in w._shown].index(name))

snap("01_empty_window.png")
fill("Drinking Water", "50", "bottles"); snap("02_form_filled.png")
click(w.addButton)
fill("First Aid Kit", "0", "boxes", 1, 5); click(w.addButton)
fill("Canned Goods", "8", "cans", 0, 10, date.today() + timedelta(days=45)); click(w.addButton)
fill("Rice", "30", "sacks", 0, 5, date.today() - timedelta(days=2)); click(w.addButton)
fill("Rescue Rope", "20", "rolls", 2); click(w.addButton)
snap("03_inventory_after_adds.png")
select('Drinking Water'); snap("04_row_selected_form_filled.png")
w.amountSpin.setValue(20); w.reasonEdit.setText("Relief distribution, Barangay 12"); click(w.issueButton)
snap("05_issue_stock_success.png")
w.amountSpin.setValue(500); w.reasonEdit.setText("Too many"); click(w.issueButton)
snap("06_issue_more_than_stock_error.png")
w.clear_form(); fill("Life Vest", "-3", "pieces", 2); click(w.addButton)
snap("07_invalid_quantity_error.png")
fill("drinking water", "5", "bottles"); click(w.addButton)
snap("08_duplicate_name_error.png")
w.clear_form(); w.searchEdit.setText("wat"); snap("09_search_filter.png")
w.searchEdit.clear(); select('Rice')
w.confirm = lambda text: True; click(w.deleteButton)
snap("10_after_delete.png")
