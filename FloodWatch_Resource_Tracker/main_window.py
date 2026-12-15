"""PyQt6 interface for the FloodWatch Resource Tracker."""
from PyQt6.QtCore import QDate, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QFormLayout, QGroupBox,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from database import Database, DatabaseError
from models import CATEGORIES, PerishableResource, Resource, ValidationError

STATUS_COLORS = {"LOW": "#FFF3C4", "OUT": "#FFD6D6", "EXPIRED": "#FFD6D6"}
COLUMNS = ("ID", "Name", "Category", "Qty", "Unit", "Status", "Expiry")


class MainWindow(QMainWindow):
    def __init__(self, db=None):
        super().__init__()
        self.setWindowTitle("FloodWatch Resource Tracker")
        self.resize(1100, 640)
        self.db = db or Database()
        self.selected_id = None
        self._shown = []                       # resources currently displayed in the table
        self.confirm = self._ask_confirmation  # replaceable so tests can answer automatically
        self._build_ui()
        self._connect_signals()
        self.refresh()

    # ----------------------------------------------------------------- UI
    def _build_ui(self):
        # --- resource form
        self.nameEdit = QLineEdit()
        self.categoryBox = QComboBox()
        self.categoryBox.addItems(CATEGORIES)
        self.quantityEdit = QLineEdit()
        self.quantityEdit.setPlaceholderText("whole number, 0 or more")
        self.unitEdit = QLineEdit()
        self.unitEdit.setPlaceholderText("e.g. packs, boxes")
        self.reorderSpin = QSpinBox()
        self.reorderSpin.setRange(0, 100000)
        self.reorderSpin.setValue(10)
        self.perishableCheck = QCheckBox("Perishable (has expiry date)")
        self.expiryEdit = QDateEdit(QDate.currentDate().addDays(30))
        self.expiryEdit.setCalendarPopup(True)
        self.expiryEdit.setDisplayFormat("yyyy-MM-dd")
        self.expiryEdit.setEnabled(False)

        form = QFormLayout()
        form.addRow("Name:", self.nameEdit)
        form.addRow("Category:", self.categoryBox)
        form.addRow("Quantity:", self.quantityEdit)
        form.addRow("Unit:", self.unitEdit)
        form.addRow("Reorder level:", self.reorderSpin)
        form.addRow(self.perishableCheck)
        form.addRow("Expiry date:", self.expiryEdit)

        self.addButton = QPushButton("Add")
        self.updateButton = QPushButton("Update selected")
        self.deleteButton = QPushButton("Delete selected")
        self.clearButton = QPushButton("Clear form")
        buttons = QHBoxLayout()
        for button in (self.addButton, self.updateButton, self.deleteButton, self.clearButton):
            buttons.addWidget(button)

        formBox = QGroupBox("Resource details")
        formLayout = QVBoxLayout(formBox)
        formLayout.addLayout(form)
        formLayout.addLayout(buttons)

        # --- stock adjustment
        self.amountSpin = QSpinBox()
        self.amountSpin.setRange(1, 100000)
        self.reasonEdit = QLineEdit()
        self.reasonEdit.setPlaceholderText("e.g. Relief distribution, Barangay 12")
        self.issueButton = QPushButton("Issue stock")
        self.receiveButton = QPushButton("Receive stock")
        stockForm = QFormLayout()
        stockForm.addRow("Amount:", self.amountSpin)
        stockForm.addRow("Reason:", self.reasonEdit)
        stockButtons = QHBoxLayout()
        stockButtons.addWidget(self.issueButton)
        stockButtons.addWidget(self.receiveButton)
        stockBox = QGroupBox("Stock movement (select a resource first)")
        stockLayout = QVBoxLayout(stockBox)
        stockLayout.addLayout(stockForm)
        stockLayout.addLayout(stockButtons)

        left = QVBoxLayout()
        left.addWidget(formBox)
        left.addWidget(stockBox)
        left.addStretch()

        # --- tables
        self.searchEdit = QLineEdit()
        self.searchEdit.setPlaceholderText("Search by name...")
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        for col in range(len(COLUMNS)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)

        self.logTable = QTableWidget(0, 4)
        self.logTable.setHorizontalHeaderLabels(("Resource", "Change", "Reason", "Time"))
        self.logTable.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.logTable.verticalHeader().setVisible(False)
        self.logTable.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.logTable.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.logTable.setMaximumHeight(170)

        right = QVBoxLayout()
        right.addWidget(QLabel("Inventory"))
        right.addWidget(self.searchEdit)
        right.addWidget(self.table, 3)
        right.addWidget(QLabel("Recent stock movements"))
        right.addWidget(self.logTable, 1)

        # --- feedback label
        self.feedback = QLabel("Ready.")
        self.feedback.setWordWrap(True)

        body = QHBoxLayout()
        body.addLayout(left, 0)
        body.addLayout(right, 1)
        root = QVBoxLayout()
        root.addLayout(body)
        root.addWidget(self.feedback)
        central = QWidget()
        central.setLayout(root)
        self.setCentralWidget(central)
        self.setStyleSheet("QGroupBox { font-weight: bold; }")

    def _connect_signals(self):
        self.addButton.clicked.connect(self.on_add)
        self.updateButton.clicked.connect(self.on_update)
        self.deleteButton.clicked.connect(self.on_delete)
        self.clearButton.clicked.connect(self.clear_form)
        self.issueButton.clicked.connect(lambda: self.on_adjust(-1))
        self.receiveButton.clicked.connect(lambda: self.on_adjust(+1))
        self.searchEdit.textChanged.connect(lambda _text: self.refresh())
        self.table.itemSelectionChanged.connect(self.on_select)
        self.perishableCheck.toggled.connect(self.expiryEdit.setEnabled)

    # ------------------------------------------------------------ feedback
    def show_message(self, text):
        self.feedback.setStyleSheet("color: #146c2e;")
        self.feedback.setText(text)
        self.statusBar().showMessage(text, 5000)

    def show_error(self, text):
        self.feedback.setStyleSheet("color: #b00020; font-weight: bold;")
        self.feedback.setText("Error: " + text)
        self.statusBar().showMessage("Error: " + text, 5000)

    def _ask_confirmation(self, text):
        answer = QMessageBox.question(self, "Please confirm", text,
                                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        return answer == QMessageBox.StandardButton.Yes

    # ---------------------------------------------------- form <-> object
    def read_form(self):
        """Build a Resource (or PerishableResource) from the form. The model's setters
        validate the values and raise ValidationError for bad input."""
        common = (self.nameEdit.text(), self.categoryBox.currentText(),
                  self.quantityEdit.text(), self.unitEdit.text())
        if self.perishableCheck.isChecked():
            return PerishableResource(*common, self.expiryEdit.date().toString("yyyy-MM-dd"),
                                      self.reorderSpin.value(), self.selected_id)
        return Resource(*common, self.reorderSpin.value(), self.selected_id)

    def fill_form(self, resource):
        self.nameEdit.setText(resource.name)
        self.categoryBox.setCurrentText(resource.category)
        self.quantityEdit.setText(str(resource.quantity))
        self.unitEdit.setText(resource.unit)
        self.reorderSpin.setValue(resource.reorder_level)
        perishable = resource.kind == "perishable"
        self.perishableCheck.setChecked(perishable)
        if perishable:
            self.expiryEdit.setDate(QDate.fromString(resource.extra_info(), "yyyy-MM-dd"))

    def clear_form(self):
        self.selected_id = None
        self.table.clearSelection()
        self.nameEdit.clear()
        self.quantityEdit.clear()
        self.unitEdit.clear()
        self.categoryBox.setCurrentIndex(0)
        self.reorderSpin.setValue(10)
        self.perishableCheck.setChecked(False)

    # ------------------------------------------------------------ handlers
    def on_add(self):
        try:
            self.selected_id = None
            saved = self.db.add_resource(self.read_form())
        except (ValidationError, DatabaseError) as error:
            self.show_error(str(error))
            return
        self.clear_form()
        self.refresh()
        self.show_message(f"Added '{saved.name}' ({saved.quantity} {saved.unit}).")

    def on_update(self):
        if self.selected_id is None:
            self.show_error("Select a resource in the table first.")
            return
        try:
            saved = self.db.update_resource(self.read_form())
        except (ValidationError, DatabaseError) as error:
            self.show_error(str(error))
            return
        self.refresh(select_id=saved.id)
        self.show_message(f"Updated '{saved.name}'.")

    def on_delete(self):
        if self.selected_id is None:
            self.show_error("Select a resource in the table first.")
            return
        name = self.nameEdit.text()
        if not self.confirm(f"Delete '{name}' and its movement history?"):
            return
        try:
            self.db.delete_resource(self.selected_id)
        except DatabaseError as error:
            self.show_error(str(error))
            return
        self.clear_form()
        self.refresh()
        self.show_message(f"Deleted '{name}'.")

    def on_adjust(self, direction):
        if self.selected_id is None:
            self.show_error("Select a resource in the table first.")
            return
        reason = self.reasonEdit.text().strip()
        if not reason:
            self.show_error("Please enter a reason for the stock movement.")
            return
        try:
            saved = self.db.adjust_quantity(self.selected_id, direction * self.amountSpin.value(), reason)
        except (ValidationError, DatabaseError) as error:
            self.show_error(str(error))
            return
        self.reasonEdit.clear()
        self.refresh(select_id=saved.id)
        verb = "Received" if direction > 0 else "Issued"
        self.show_message(f"{verb} {self.amountSpin.value()} {saved.unit} of '{saved.name}'. "
                          f"New quantity: {saved.quantity}.")

    def on_select(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        resource = self._shown[rows[0].row()]
        self.selected_id = resource.id
        self.fill_form(resource)

    # ------------------------------------------------------------- display
    def refresh(self, select_id=None):
        try:
            self._shown = self.db.list_resources(self.searchEdit.text())
            movements = self.db.get_movements()
        except DatabaseError as error:
            self.show_error(str(error))
            return
        self.table.blockSignals(True)
        self.table.setRowCount(len(self._shown))
        for row, res in enumerate(self._shown):
            status = res.status()
            values = (res.id, res.name, res.category, res.quantity, res.unit, status, res.extra_info())
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if status in STATUS_COLORS:
                    item.setBackground(QColor(STATUS_COLORS[status]))
                    item.setForeground(QColor("#222222"))
                self.table.setItem(row, col, item)
            if res.id == select_id:
                self.table.selectRow(row)
                self.fill_form(res)          # keep the form in step with the saved record
        self.table.blockSignals(False)
        self.selected_id = select_id
        self.logTable.setRowCount(len(movements))
        for row, m in enumerate(movements):
            for col, value in enumerate((m["name"], f"{m['change']:+d}", m["reason"], m["created_at"])):
                self.logTable.setItem(row, col, QTableWidgetItem(str(value)))
