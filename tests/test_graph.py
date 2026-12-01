import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from data_collections.service import CollectionService

class TestCollectionGraph(TestCase):
    def test_list_descendants_includes_indirect_references(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")
            service.register_user("user2", roles=["admin"])
            service.create_collection("user2", "leaf", "", references=[])
            service.create_collection("user2", "middle", "", references=["leaf"])
            service.create_collection("user2", "root", "", references=["middle"])
            descendants = service.list_descendants("user2", "root")
            self.assertCountEqual(descendants, ["middle", "leaf"])

    def test_admin_can_replace_references_and_form_a_cycle(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")
            service.register_user("user2", roles=["admin"])
            service.create_collection("user2", "old", "", references=[])
            service.create_collection("user2", "A", "", references=["old"])
            service.create_collection("user2", "B", "", references=["A"])
            # Replace A's old link with B, forming A -> B -> A.
            service.replace_references("user2", "A", ["B"])
            self.assertEqual(service.list_descendants("user2", "A"), ["B"])

    def test_failed_replacement_preserves_old_references(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")
            service.register_user("user2", roles=["admin"])
            service.create_collection("user2", "old", "", references=[])
            service.create_collection("user2", "new", "", references=[])
            service.create_collection("user2", "A", "", references=["old"])

            with self.assertRaises(sqlite3.IntegrityError):
                service.replace_references("user2", "A", ["new", "missing"])

            self.assertEqual(service.list_descendants("user2", "A"), ["old"])

    def test_self_reference_lists_no_descendants(self):
        with TemporaryDirectory() as directory:
            service = CollectionService(Path(directory) / "collections.sqlite")
            service.register_user("user2", roles=["admin"])
            service.create_collection("user2", "A", "", references=[])
            service.replace_references("user2", "A", ["A"])
            self.assertEqual(service.list_descendants("user2", "A"), [])