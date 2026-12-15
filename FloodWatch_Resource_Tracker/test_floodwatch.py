"""Automated tests. Run:  python -m unittest -v test_floodwatch
The GUI tests use Qt's 'offscreen' platform so they also run without a display."""
import os
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from database import Database, DuplicateResourceError, DatabaseError
from main_window import MainWindow
from models import PerishableResource, Resource, ValidationError

app = QApplication.instance() or QApplication([])


class DatabaseTestBase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "test.db")
        self.db = Database(self.path)

    def tearDown(self):
        self.db.close()
        self.dir.cleanup()

    def water(self, qty=50):
        return self.db.add_resource(Resource("Drinking Water", "Food and Water", qty, "bottles"))


class TestModelsAndDatabase(DatabaseTestBase):
    def test_TC01_add_valid_resource(self):
        saved = self.water()
        self.assertEqual((saved.name, saved.quantity, saved.status()), ("Drinking Water", 50, "OK"))
        self.assertEqual(len(self.db.list_resources()), 1)

    def test_TC02_boundary_quantity_zero_is_accepted(self):
        saved = self.db.add_resource(Resource("First Aid Kit", "Medical Supplies", "0", "boxes"))
        self.assertEqual(saved.quantity, 0)
        self.assertEqual(saved.status(), "OUT")

    def test_TC03_negative_quantity_is_rejected(self):
        with self.assertRaises(ValidationError):
            Resource("Life Vest", "Rescue Equipment", -3, "pieces")
        self.assertEqual(self.db.list_resources(), [])

    def test_TC04_non_numeric_quantity_is_rejected(self):
        for bad in ("abc", "5.5", ""):
            with self.assertRaises(ValidationError):
                Resource("Rope", "Rescue Equipment", bad, "rolls")

    def test_TC05_duplicate_name_is_rejected_case_insensitively(self):
        self.water()
        with self.assertRaises(DuplicateResourceError):
            self.db.add_resource(Resource("drinking water", "Food and Water", 5, "bottles"))
        self.assertEqual(len(self.db.list_resources()), 1)

    def test_TC06_search_partial_and_case_insensitive(self):
        self.water()
        self.db.add_resource(Resource("Rope", "Rescue Equipment", 20, "rolls"))
        self.assertEqual([r.name for r in self.db.list_resources("WATER")], ["Drinking Water"])
        self.assertEqual(self.db.list_resources("zzz"), [])

    def test_TC07_update_resource(self):
        saved = self.water()
        edited = Resource("Drinking Water", "Food and Water", 25, "gallons", 5, saved.id)
        updated = self.db.update_resource(edited)
        self.assertEqual((updated.quantity, updated.unit, updated.reorder_level), (25, "gallons", 5))

    def test_TC08_delete_resource_also_removes_its_movements(self):
        saved = self.water()
        self.db.adjust_quantity(saved.id, -5, "Test")
        self.assertTrue(self.db.delete_resource(saved.id))
        self.assertEqual(self.db.list_resources(), [])
        self.assertEqual(self.db.conn.execute("SELECT COUNT(*) FROM movements").fetchone()[0], 0)

    def test_TC09_issue_stock_updates_quantity_and_logs_movement(self):
        saved = self.water()
        after = self.db.adjust_quantity(saved.id, -20, "Relief distribution")
        self.assertEqual(after.quantity, 30)
        log = self.db.get_movements()
        self.assertEqual((log[0]["name"], log[0]["change"], log[0]["reason"]),
                         ("Drinking Water", -20, "Relief distribution"))

    def test_TC10_issue_more_than_stock_changes_nothing(self):
        saved = self.water(10)
        with self.assertRaises(ValidationError):
            self.db.adjust_quantity(saved.id, -11, "Too much")
        self.assertEqual(self.db.get_resource(saved.id).quantity, 10)
        self.assertEqual(self.db.get_movements(), [])

    def test_TC11_rollback_when_log_insert_fails(self):
        """The UPDATE succeeds, then the INSERT breaks a CHECK constraint (blank reason).
        rollback() must undo the UPDATE."""
        saved = self.water(40)
        with self.assertRaises(DatabaseError):
            self.db.adjust_quantity(saved.id, -10, "   ")
        self.assertEqual(self.db.get_resource(saved.id).quantity, 40)

    def test_TC12_polymorphism_perishable_status(self):
        yesterday = date.today() - timedelta(days=1)
        items = [Resource("Rope", "Rescue Equipment", 50, "rolls"),
                 PerishableResource("Rice", "Food and Water", 50, "sacks", yesterday),
                 PerishableResource("Medicine", "Medical Supplies", 3, "boxes",
                                    date.today() + timedelta(days=90))]
        self.assertEqual([i.status() for i in items], ["OK", "EXPIRED", "LOW"])
        self.assertIn("expires", items[1].describe())

    def test_TC13_perishable_round_trip_through_database(self):
        exp = date.today() + timedelta(days=30)
        saved = self.db.add_resource(PerishableResource("Canned Goods", "Food and Water", 60, "cans", exp))
        self.assertIsInstance(self.db.get_resource(saved.id), PerishableResource)
        self.assertEqual(self.db.get_resource(saved.id).expiry_date, exp)

    def test_TC14_data_persists_after_reopening_file(self):
        self.water()
        self.db.close()
        self.db = Database(self.path)
        self.assertEqual([r.name for r in self.db.list_resources()], ["Drinking Water"])

    def test_TC15_foreign_keys_are_enforced(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.conn.execute("INSERT INTO movements (resource_id, change, reason) VALUES (999, 1, 'x')")


class TestGui(DatabaseTestBase):
    def setUp(self):
        super().setUp()
        self.win = MainWindow(self.db)
        self.win.show()

    def fill(self, name, qty, unit, category=0):
        self.win.nameEdit.setText(name)
        self.win.categoryBox.setCurrentIndex(category)
        self.win.quantityEdit.setText(qty)
        self.win.unitEdit.setText(unit)

    def click(self, button):
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)

    def test_TC16_gui_add_resource_appears_in_table(self):
        self.fill("Drinking Water", "50", "bottles")
        self.click(self.win.addButton)
        self.assertEqual(self.win.table.rowCount(), 1)
        self.assertEqual(self.win.table.item(0, 1).text(), "Drinking Water")
        self.assertIn("Added", self.win.feedback.text())

    def test_TC17_gui_invalid_quantity_shows_error_and_adds_nothing(self):
        self.fill("Life Vest", "-3", "pieces", 2)
        self.click(self.win.addButton)
        self.assertEqual(self.win.table.rowCount(), 0)
        self.assertEqual(self.win.feedback.text(), "Error: Quantity cannot be negative.")

    def test_TC18_gui_selecting_row_fills_form(self):
        self.fill("Drinking Water", "50", "bottles")
        self.click(self.win.addButton)
        self.win.table.selectRow(0)
        self.assertEqual(self.win.nameEdit.text(), "Drinking Water")
        self.assertEqual(self.win.quantityEdit.text(), "50")

    def test_TC19_gui_issue_stock_updates_table_and_log(self):
        self.fill("Drinking Water", "50", "bottles")
        self.click(self.win.addButton)
        self.win.table.selectRow(0)
        self.win.amountSpin.setValue(20)
        self.win.reasonEdit.setText("Relief distribution")
        self.click(self.win.issueButton)
        self.assertEqual(self.win.table.item(0, 3).text(), "30")
        self.assertEqual(self.win.logTable.item(0, 1).text(), "-20")

    def test_TC20_gui_delete_requires_confirmation(self):
        self.fill("Drinking Water", "50", "bottles")
        self.click(self.win.addButton)
        self.win.table.selectRow(0)
        self.win.confirm = lambda text: False          # user answers "No"
        self.click(self.win.deleteButton)
        self.assertEqual(self.win.table.rowCount(), 1)
        self.win.confirm = lambda text: True           # user answers "Yes"
        self.click(self.win.deleteButton)
        self.assertEqual(self.win.table.rowCount(), 0)

    def test_TC21_gui_search_box_filters_table(self):
        for name in ("Drinking Water", "Rope"):
            self.fill(name, "20", "units")
            self.click(self.win.addButton)
        self.win.searchEdit.setText("wat")
        self.assertEqual(self.win.table.rowCount(), 1)

    def test_TC22_gui_form_shows_new_quantity_after_issue(self):
        """Regression test for the stale-form defect found while reviewing screenshots."""
        self.fill("Drinking Water", "50", "bottles")
        self.click(self.win.addButton)
        self.win.table.selectRow(0)
        self.win.amountSpin.setValue(20)
        self.win.reasonEdit.setText("Relief distribution")
        self.click(self.win.issueButton)
        self.assertEqual(self.win.quantityEdit.text(), "30")


if __name__ == "__main__":
    unittest.main(verbosity=2)
