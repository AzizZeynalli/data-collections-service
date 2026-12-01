import sqlite3
from contextlib import closing

from data_collections.permissions import (
    CREATE_COLLECTION,
    READ_VALUE,
    VALID_ROLES,
    LIST_DESCENDANTS,
    REPLACE_REFERENCES,
    UPDATE_VALUE,
    require_role,
)


class CollectionService:
    def __init__(self, db_path):
        self.db_path = db_path

    def register_user(self, user_id, roles):
        assigned_roles = set(roles)

        if not user_id or not assigned_roles or not assigned_roles <= VALID_ROLES:
            raise ValueError("Registration requires a user ID and valid roles.")

        with closing(self._connect()) as db:
            with db:
                db.execute("INSERT INTO users (id) VALUES (?)", (user_id,))
                db.executemany(
                    "INSERT INTO user_roles (user_id, role) VALUES (?, ?)",
                    [(user_id, role) for role in sorted(assigned_roles)],
                )

    def create_collection(self, user_id, collection_id, value, references):
        if not collection_id:
            raise ValueError("A collection requires an ID.")

        with closing(self._connect()) as db:
            user_roles = self._roles(db, user_id)
            require_role(user_roles, CREATE_COLLECTION)

            if value != "":
                require_role(user_roles, UPDATE_VALUE)
            if references:
                require_role(user_roles, REPLACE_REFERENCES)

            # The collection and its references commit or roll back together.
            with db:
                db.execute(
                    "INSERT INTO collections (id, value) VALUES (?, ?)",
                    (collection_id, value),
                )
                db.executemany(
                    "INSERT INTO collection_references (parent_id, child_id) VALUES (?, ?)",
                    [(collection_id, child_id) for child_id in sorted(set(references))],
                )

    def read_value(self, user_id, collection_id):
        with closing(self._connect()) as db:
            require_role(self._roles(db, user_id), READ_VALUE)

            row = db.execute(
                "SELECT value FROM collections WHERE id = ?", (collection_id,)
            ).fetchone()

        if row is None:
            raise KeyError(collection_id)
        return row[0]

    def update_value(self, user_id, collection_id, value):
        with closing(self._connect()) as db:
            require_role(self._roles(db, user_id), UPDATE_VALUE)

            # Only the value column changes; references live in their own table.
            with db:
                updated = db.execute(
                    "UPDATE collections SET value = ? WHERE id = ?",
                    (value, collection_id),
                ).rowcount

        if updated == 0:
            raise KeyError(collection_id)

    def _roles(self, db, user_id):
        rows = db.execute("SELECT role FROM user_roles WHERE user_id = ?", (user_id,))
        return {role for (role,) in rows}

    def _connect(self):
        db = sqlite3.connect(self.db_path)
        db.execute("PRAGMA foreign_keys = ON")
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY)")
            db.execute("""
                CREATE TABLE IF NOT EXISTS user_roles (
                    user_id TEXT NOT NULL REFERENCES users(id),
                    role TEXT NOT NULL,
                    PRIMARY KEY (user_id, role)
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS collections (
                    id TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS collection_references (
                    parent_id TEXT NOT NULL REFERENCES collections(id),
                    child_id TEXT NOT NULL REFERENCES collections(id),
                    PRIMARY KEY (parent_id, child_id)
                )
            """)
        return db

    def list_descendants(self, user_id, collection_id):
        """Return sorted reachable IDs, excluding the starting collection."""
        with closing(self._connect()) as db:
            require_role(self._roles(db, user_id), LIST_DESCENDANTS)

            # UNION deduplicates visited IDs so cycles terminate.
            rows = db.execute(
                """
                WITH RECURSIVE reachable(id) AS (
                    SELECT id FROM collections WHERE id = ?
                    UNION
                    SELECT ref.child_id
                    FROM collection_references AS ref
                    JOIN reachable ON ref.parent_id = reachable.id
                )
                SELECT id FROM reachable ORDER BY id
                """,
                (collection_id,),
            ).fetchall()

        if not rows:
            raise KeyError(collection_id)

        return [row[0] for row in rows if row[0] != collection_id]

    def collect_values(self, user_id, collection_id):
        """Return an ID-to-value mapping for the root and all reachable collections."""
        with closing(self._connect()) as db:
            require_role(self._roles(db, user_id), READ_VALUE)

            # One statement walks the graph and reads the values from the same snapshot.
            # UNION deduplicates visited IDs so cycles terminate.
            rows = db.execute(
                """
                WITH RECURSIVE reachable(id) AS (
                    SELECT id FROM collections WHERE id = ?
                    UNION
                    SELECT ref.child_id
                    FROM collection_references AS ref
                    JOIN reachable ON ref.parent_id = reachable.id
                )
                SELECT collections.id, collections.value
                FROM reachable
                JOIN collections ON collections.id = reachable.id
                ORDER BY collections.id
                """,
                (collection_id,),
            ).fetchall()

        if not rows:
            raise KeyError(collection_id)

        return dict(rows)

    def replace_references(self, user_id, collection_id, references):
        with closing(self._connect()) as db:
            require_role(self._roles(db, user_id), REPLACE_REFERENCES)

            # If a new reference is invalid, rollback restores the old references.
            with db:
                exists = db.execute(
                    "SELECT 1 FROM collections WHERE id = ?",
                    (collection_id,),
                ).fetchone()

                if exists is None:
                    raise KeyError(collection_id)

                db.execute(
                    "DELETE FROM collection_references WHERE parent_id = ?",
                    (collection_id,),
                )
                db.executemany(
                    """
                    INSERT INTO collection_references (parent_id, child_id)
                    VALUES (?, ?)
                    """,
                    [(collection_id, child_id) for child_id in set(references)],
                )