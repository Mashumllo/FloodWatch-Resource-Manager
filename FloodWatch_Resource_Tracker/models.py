"""OOP layer: Resource classes with validation (encapsulation, inheritance, polymorphism)."""
from datetime import date

CATEGORIES = (
    "Food and Water",
    "Medical Supplies",
    "Rescue Equipment",
    "Protective Gear",
    "Other",
)


class ValidationError(ValueError):
    """Raised when a value breaks a business rule (bad name, negative quantity, ...)."""


class Resource:
    """A standard emergency resource. Attributes are private; access goes through
    properties whose setters validate every value."""

    kind = "standard"

    def __init__(self, name, category, quantity, unit, reorder_level=10, resource_id=None):
        self._id = resource_id
        self.name = name              # each assignment runs the property setter below
        self.category = category
        self.quantity = quantity
        self.unit = unit
        self.reorder_level = reorder_level

    # ---- read-only id
    @property
    def id(self):
        return self._id

    # ---- validated properties
    @property
    def name(self):
        return self._name

    @name.setter
    def name(self, value):
        value = str(value).strip()
        if not value:
            raise ValidationError("Resource name cannot be empty.")
        self._name = value

    @property
    def category(self):
        return self._category

    @category.setter
    def category(self, value):
        if value not in CATEGORIES:
            raise ValidationError("Please choose a valid category.")
        self._category = value

    @property
    def quantity(self):
        return self._quantity

    @quantity.setter
    def quantity(self, value):
        self._quantity = self._whole_number(value, "Quantity", minimum=0)

    @property
    def unit(self):
        return self._unit

    @unit.setter
    def unit(self, value):
        value = str(value).strip()
        if not value:
            raise ValidationError("Unit cannot be empty.")
        self._unit = value

    @property
    def reorder_level(self):
        return self._reorder_level

    @reorder_level.setter
    def reorder_level(self, value):
        self._reorder_level = self._whole_number(value, "Reorder level", minimum=0)

    @staticmethod
    def _whole_number(value, label, minimum):
        if isinstance(value, bool):
            raise ValidationError(f"{label} must be a whole number.")
        try:
            number = int(str(value).strip())
        except ValueError:
            raise ValidationError(f"{label} must be a whole number.") from None
        if number < minimum:
            raise ValidationError(f"{label} cannot be negative.")
        return number

    # ---- behaviour
    def issue(self, amount):
        """Remove stock (e.g. relief goods given out)."""
        amount = self._whole_number(amount, "Amount", minimum=1)
        if amount > self._quantity:
            raise ValidationError(
                f"Cannot issue {amount}; only {self._quantity} {self._unit} in stock.")
        self._quantity -= amount

    def receive(self, amount):
        """Add stock (e.g. a new delivery)."""
        self._quantity += self._whole_number(amount, "Amount", minimum=1)

    def status(self, today=None):
        if self._quantity == 0:
            return "OUT"
        if self._quantity <= self._reorder_level:
            return "LOW"
        return "OK"

    def extra_info(self):
        return ""

    def describe(self):
        return f"{self._name}: {self._quantity} {self._unit} [{self.status()}]"


class PerishableResource(Resource):
    """A resource with an expiry date (food, medicine). Inherits everything from
    Resource and overrides status() and describe()."""

    kind = "perishable"

    def __init__(self, name, category, quantity, unit, expiry_date,
                 reorder_level=10, resource_id=None):
        super().__init__(name, category, quantity, unit, reorder_level, resource_id)
        self.expiry_date = expiry_date

    @property
    def expiry_date(self):
        return self._expiry_date

    @expiry_date.setter
    def expiry_date(self, value):
        if isinstance(value, date):
            self._expiry_date = value
            return
        try:
            self._expiry_date = date.fromisoformat(str(value).strip())
        except ValueError:
            raise ValidationError("Expiry date must be a valid date.") from None

    def status(self, today=None):                      # polymorphism: overrides Resource.status
        today = today or date.today()
        if self._expiry_date < today:
            return "EXPIRED"
        return super().status(today)

    def extra_info(self):
        return self._expiry_date.isoformat()

    def describe(self):                                # polymorphism: overrides Resource.describe
        return f"{super().describe()} - expires {self._expiry_date.isoformat()}"


def resource_from_row(row):
    """Factory: build the correct class from a database row."""
    if row["kind"] == "perishable":
        return PerishableResource(row["name"], row["category"], row["quantity"], row["unit"],
                                  row["expiry_date"], row["reorder_level"], row["id"])
    return Resource(row["name"], row["category"], row["quantity"], row["unit"],
                    row["reorder_level"], row["id"])
