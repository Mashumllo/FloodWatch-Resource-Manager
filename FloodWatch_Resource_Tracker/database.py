"""SQLite layer: schema, CRUD operations, and the stock-movement transaction."""
import sqlite3

from models import ValidationError, resource_from_row


class DatabaseError(Exception):
    """A database problem reported in plain language."""


class DuplicateResourceError(DatabaseError):
    """A resource with the same name already exists."""


class NotFoundError(DatabaseError):
    """The requested record does not exist."""


SCHEMA = """
CREATE TABLE IF NOT EXISTS resources (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    category      TEXT    NOT NULL,
    quantity      INTEGER NOT NULL CHECK (quantity >= 0),
    unit          TEXT    NOT NULL,
    reorder_level INTEGER NOT NULL DEFAULT 10 CHECK (reorder_level >= 0),
    kind          TEXT    NOT NULL DEFAULT 'standard'
                          CHECK (kind IN ('standard', 'perishable')),
    expiry_date   TEXT
);
CREATE TABLE IF NOT EXISTS movements (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    change      INTEGER NOT NULL CHECK (change <> 0),
    reason      TEXT    NOT NULL CHECK (length(trim(reason)) > 0),
    created_at  TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


class Database:
    def __init__(self, path="floodwatch.db"):
        try:
            self.conn = sqlite3.connect(path)
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA foreign_keys = ON")   # off by default in SQLite
            self.conn.executescript(SCHEMA)
        except sqlite3.Error as error:
            raise DatabaseError(f"Could not open the database: {error}") from error

    def close(self):
        self.conn.close()

    # ------------------------------------------------------------- CREATE
    def add_resource(self, resource):
        sql = ("INSERT INTO resources (name, category, quantity, unit, reorder_level, kind, expiry_date) "
               "VALUES (?, ?, ?, ?, ?, ?, ?)")
        expiry = resource.extra_info() or None
        try:
            with self.conn:                                  # commit on success, rollback on error
                cursor = self.conn.execute(sql, (resource.name, resource.category, resource.quantity,
                                                 resource.unit, resource.reorder_level,
                                                 resource.kind, expiry))
        except sqlite3.IntegrityError as error:
            raise self._translate(error, resource.name) from error
        except sqlite3.Error as error:
            raise DatabaseError(f"Could not save the resource: {error}") from error
        return self.get_resource(cursor.lastrowid)

    # --------------------------------------------------------------- READ
    def get_resource(self, resource_id):
        row = self.conn.execute("SELECT * FROM resources WHERE id = ?", (resource_id,)).fetchone()
        if row is None:
            raise NotFoundError("That resource no longer exists.")
        return resource_from_row(row)

    def list_resources(self, search=""):
        rows = self.conn.execute(
            "SELECT * FROM resources WHERE name LIKE ? ORDER BY name COLLATE NOCASE",
            (f"%{search.strip()}%",)).fetchall()
        return [resource_from_row(row) for row in rows]

    def get_movements(self, limit=10):
        return self.conn.execute(
            "SELECT m.id, r.name, m.change, m.reason, m.created_at "
            "FROM movements m JOIN resources r ON r.id = m.resource_id "
            "ORDER BY m.id DESC LIMIT ?", (limit,)).fetchall()

    # ------------------------------------------------------------- UPDATE
    def update_resource(self, resource):
        sql = ("UPDATE resources SET name = ?, category = ?, quantity = ?, unit = ?, "
               "reorder_level = ?, kind = ?, expiry_date = ? WHERE id = ?")
        expiry = resource.extra_info() or None
        try:
            with self.conn:
                cursor = self.conn.execute(sql, (resource.name, resource.category, resource.quantity,
                                                 resource.unit, resource.reorder_level, resource.kind,
                                                 expiry, resource.id))
        except sqlite3.IntegrityError as error:
            raise self._translate(error, resource.name) from error
        except sqlite3.Error as error:
            raise DatabaseError(f"Could not update the resource: {error}") from error
        if cursor.rowcount == 0:
            raise NotFoundError("That resource no longer exists.")
        return self.get_resource(resource.id)

    def adjust_quantity(self, resource_id, change, reason):
        """Issue (negative change) or receive (positive change) stock. The quantity update
        and the movement log entry succeed together or not at all."""
        try:
            resource = self.get_resource(resource_id)
            if change < 0:
                resource.issue(-change)
            else:
                resource.receive(change)
            self.conn.execute("UPDATE resources SET quantity = ? WHERE id = ?",
                              (resource.quantity, resource_id))
            self.conn.execute("INSERT INTO movements (resource_id, change, reason) VALUES (?, ?, ?)",
                              (resource_id, change, reason))
            self.conn.commit()
        except (ValidationError, NotFoundError):
            self.conn.rollback()
            raise
        except sqlite3.Error as error:
            self.conn.rollback()
            raise DatabaseError(f"Stock change was cancelled: {error}") from error
        return resource

    # ------------------------------------------------------------- DELETE
    def delete_resource(self, resource_id):
        try:
            with self.conn:
                cursor = self.conn.execute("DELETE FROM resources WHERE id = ?", (resource_id,))
        except sqlite3.Error as error:
            raise DatabaseError(f"Could not delete the resource: {error}") from error
        return cursor.rowcount > 0

    @staticmethod
    def _translate(error, name):
        if "UNIQUE" in str(error):
            return DuplicateResourceError(f"'{name}' already exists. Use a different name.")
        return DatabaseError(f"The database rejected the data: {error}")
