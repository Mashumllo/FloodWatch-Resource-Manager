"""Verification script: shows why rollback() is needed (run from the project folder)."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sqlite3, tempfile, os
from database import Database
from models import Resource
d = tempfile.mkdtemp(); path = os.path.join(d, "v.db")
db = Database(path)
rid = db.add_resource(Resource("Drinking Water", "Food and Water", 40, "bottles")).id
c = db.conn
q = lambda: c.execute("SELECT quantity FROM resources WHERE id=?", (rid,)).fetchone()[0]
print("1. foreign_keys on app connection:", c.execute("PRAGMA foreign_keys").fetchone()[0])
print("   foreign_keys on a plain sqlite3 connection:", sqlite3.connect(path).execute("PRAGMA foreign_keys").fetchone()[0])
print("2. quantity before:", q())
c.execute("UPDATE resources SET quantity = 30 WHERE id = ?", (rid,))
print("   after UPDATE (not committed):", q())
try:
    c.execute("INSERT INTO movements (resource_id, change, reason) VALUES (?, -10, '  ')", (rid,))
except sqlite3.IntegrityError as e:
    print("   INSERT failed:", e)
print("   quantity still reads:", q(), "(half-finished change)")
c.rollback()
print("   after rollback():", q())
print("3. adjust_quantity with blank reason:")
try:
    db.adjust_quantity(rid, -10, "  ")
except Exception as e:
    print("  ", type(e).__name__, "->", e)
print("   quantity:", q(), "| movements rows:", c.execute("SELECT COUNT(*) FROM movements").fetchone()[0])
