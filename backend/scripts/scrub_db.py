"""Remove personal data from a copy of the database before it is pushed to the public `data` branch.

GitHub Actions never takes sign-ups (there is no live API there), so these tables should already be empty.
This is a belt-and-braces guard so an email address can never end up in a public repo.
"""

import sqlite3
import sys

db = sqlite3.connect(sys.argv[1])
db.execute("DELETE FROM subscribers")
db.execute("DELETE FROM sends")
db.execute("UPDATE reports SET email = NULL")
db.execute(
    "UPDATE items SET extra = json_remove(extra, '$.contact_email') WHERE json_extract(extra, '$.contact_email') IS NOT NULL"
)
db.commit()
db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
db.execute("VACUUM")
db.close()
print("scrubbed", sys.argv[1])
