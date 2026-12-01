from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from data_collections.service import CollectionService


class TestCollectionService(TestCase):
    def test_analyst_experimentalist_can_create_and_read_collection(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")
            service.register_user("user1", roles=["analyst", "experimentalist"])

            service.create_collection("user1", "id1", "value1", references=[])

            self.assertEqual(service.read_value("user1", "id1"), "value1")

    def test_admin_cannot_read_collection_value(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")
            service.register_user("user2", roles=["admin"])
            service.create_collection("user2", "id1", "", references=[])

            with self.assertRaises(PermissionError):
                service.read_value("user2", "id1")

    def test_experimentalist_without_analyst_role_can_read_value(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")
            service.register_user("writer", roles=["experimentalist"])
            service.create_collection("writer", "id1", "value1", references=[])

            self.assertEqual(service.read_value("writer", "id1"), "value1")

    def test_experimentalist_updates_value_and_analyst_reads_it(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")
            service.register_user("admin1", roles=["admin"])
            service.register_user("writer", roles=["experimentalist"])
            service.register_user("reader", roles=["analyst"])
            service.create_collection("admin1", "id1", "", references=[])

            service.update_value("writer", "id1", "final")

            self.assertEqual(service.read_value("reader", "id1"), "final")

    def test_analyst_cannot_change_stored_value(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")
            service.register_user("writer", roles=["experimentalist"])
            service.register_user("reader", roles=["analyst"])
            service.create_collection("writer", "id1", "draft", references=[])

            with self.assertRaises(PermissionError):
                service.update_value("reader", "id1", "changed")

            self.assertEqual(service.read_value("reader", "id1"), "draft")

    def test_experimentalist_cannot_create_collection_with_references(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")
            service.register_user("admin1", roles=["admin"])
            service.register_user("writer", roles=["experimentalist"])
            service.register_user("reader", roles=["analyst"])
            service.create_collection("admin1", "leaf", "", references=[])

            with self.assertRaises(PermissionError):
                service.create_collection("writer", "draft", "new", references=["leaf"])

            # The denied creation must not leave a partial collection.
            with self.assertRaises(KeyError):
                service.read_value("reader", "draft")

    def test_admin_cannot_create_with_nonempty_value(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")
            service.register_user("admin1", roles=["admin"])
            service.register_user("reader", roles=["analyst"])

            with self.assertRaises(PermissionError):
                service.create_collection("admin1", "draft", "data", references=[])

            service.create_collection("admin1", "draft", "", references=[])
            self.assertEqual(service.read_value("reader", "draft"), "")

    def test_admin_experimentalist_can_create_with_value_and_references(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")
            service.register_user("lead", roles=["admin", "experimentalist"])
            service.register_user("reader", roles=["analyst"])
            service.create_collection("lead", "leaf", "leaf data", references=[])
            service.create_collection("lead", "root", "root data", references=["leaf"])
 
            self.assertEqual(service.read_value("reader", "root"), "root data")
            self.assertEqual(service.list_descendants("reader", "root"), ["leaf"])

    def test_update_value_keeps_references(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")
            service.register_user("admin1", roles=["admin"])
            service.register_user("writer", roles=["experimentalist"])
            service.register_user("reader", roles=["analyst"])
            service.create_collection("admin1", "leaf", "", references=[])
            service.create_collection("admin1", "root", "", references=["leaf"])
 
            service.update_value("writer", "root", "final")
 
            self.assertEqual(service.read_value("reader", "root"), "final")
            self.assertEqual(service.list_descendants("reader", "root"), ["leaf"])

    def test_rejected_registration_saves_nothing(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")

            with self.assertRaises(ValueError):
                service.register_user("user1", roles=["analyst", "superuser"])

            # Succeeds only if the rejected call left no user row behind.
            service.register_user("user1", roles=["admin"])
            service.create_collection("user1", "id1", "", references=[])

            # The rejected analyst role must not have been saved either.
            with self.assertRaises(PermissionError):
                service.read_value("user1", "id1")

    def test_unregistered_user_cannot_read_value(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")
            service.register_user("writer", roles=["experimentalist"])
            service.create_collection("writer", "id1", "value1", references=[])

            with self.assertRaises(PermissionError):
                service.read_value("stranger", "id1")

    def test_analyst_collects_root_and_descendant_values(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")
            service.register_user("builder", roles=["admin", "experimentalist"])
            service.register_user("reader", roles=["analyst"])

            service.create_collection("builder", "leaf", "leaf data", references=[])
            service.create_collection(
                "builder", "middle", "middle data", references=["leaf"]
            )
            service.create_collection(
                "builder", "root", "root data", references=["middle"]
            )
            service.create_collection(
                "builder", "unrelated", "other data", references=[]
            )

            values = service.collect_values("reader", "root")

            self.assertEqual(values, {
                "root": "root data",
                "middle": "middle data",
                "leaf": "leaf data",
            })

    def test_collect_values_handles_cycle_with_shared_descendant(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")
            service.register_user("builder", roles=["admin", "experimentalist"])
            service.register_user("reader", roles=["analyst"])

            # root -> left -> shared and root -> right -> shared, then shared -> root.
            service.create_collection("builder", "shared", "shared data", references=[])
            service.create_collection("builder", "left", "left data", references=["shared"])
            service.create_collection("builder", "right", "right data", references=["shared"])
            service.create_collection(
                "builder", "root", "root data", references=["left", "right"]
            )
            service.replace_references("builder", "shared", ["root"])

            values = service.collect_values("reader", "root")

            self.assertEqual(values, {
                "root": "root data",
                "left": "left data",
                "right": "right data",
                "shared": "shared data",
            })

    def test_collect_values_for_root_without_links(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")
            service.register_user("writer", roles=["experimentalist"])
            service.register_user("reader", roles=["analyst"])
            service.create_collection("writer", "root", "root data", references=[])
            service.create_collection("writer", "unrelated", "other data", references=[])

            self.assertEqual(
                service.collect_values("reader", "root"), {"root": "root data"}
            )

    def test_experimentalist_without_analyst_role_can_collect_values(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")
            service.register_user("builder", roles=["admin", "experimentalist"])
            service.register_user("writer", roles=["experimentalist"])
            service.create_collection("builder", "leaf", "leaf data", references=[])
            service.create_collection("builder", "root", "root data", references=["leaf"])

            self.assertEqual(service.collect_values("writer", "root"), {
                "root": "root data",
                "leaf": "leaf data",
            })

    def test_admin_cannot_collect_values(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")
            service.register_user("admin1", roles=["admin"])
            service.create_collection("admin1", "leaf", "", references=[])
            service.create_collection("admin1", "root", "", references=["leaf"])

            with self.assertRaises(PermissionError):
                service.collect_values("admin1", "root")

    def test_unregistered_user_cannot_collect_values(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")
            service.register_user("writer", roles=["experimentalist"])
            service.create_collection("writer", "root", "root data", references=[])

            with self.assertRaises(PermissionError):
                service.collect_values("stranger", "root")

    def test_collect_values_for_missing_root_raises_key_error(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")
            service.register_user("reader", roles=["analyst"])

            with self.assertRaises(KeyError):
                service.collect_values("reader", "missing")