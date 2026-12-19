import unittest

from src.masoniteorm.collection import Collection
from src.masoniteorm.connections import ConnectionFactory
from src.masoniteorm.models import Model
from src.masoniteorm.query import QueryBuilder
from src.masoniteorm.query.grammars import SQLiteGrammar
from tests.integrations.config.database import DB


class User(Model):
    __connection__ = "dev"
    __timestamps__ = False


class SqliteTestQueryBuilderTransaction(unittest.TestCase):
    maxDiff = None

    def get_builder(self, table="users"):
        connection = ConnectionFactory(resolver=DB).make("sqlite")
        return QueryBuilder(
            grammar=SQLiteGrammar,
            connection_class=connection,
            connection="dev",
            table=table,
            model=User(),
            connection_details=DB.get_connection_details(),
        ).on("dev")

    def test_transaction(self):
        builder = self.get_builder()
        builder.begin()
        builder.create({"name": "phillip3", "email": "phillip3"})
        user = builder.where("name", "phillip3").first()
        self.assertEqual(user["name"], "phillip3")
        builder.rollback()
        user = builder.where("name", "phillip3").first()
        self.assertEqual(user, None)

    def test_transaction_globally(self):
        connection = DB.begin_transaction("dev")
        self.assertEqual(connection, self.get_builder().new_connection())
        DB.commit("dev")
        DB.begin_transaction("dev")
        DB.rollback("dev")

    def test_chunking(self):
        for users in self.get_builder().chunk(10):
            self.assertIsInstance(users, Collection)

    def test_chunk_binds_where_values(self):
        payload = "nobody' OR '1'='1"
        self.assertEqual(
            self.get_builder().where("name", payload).get().count(), 0
        )

        chunks = list(self.get_builder().where("name", payload).chunk(10))
        self.assertEqual(chunks, [])

    def test_chunk_returns_same_rows_as_get(self):
        expected = (
            self.get_builder().where("id", ">", 0).where_not_null("name").get()
        )
        self.assertGreater(expected.count(), 0)

        rows = []
        for users in (
            self.get_builder()
            .where("id", ">", 0)
            .where_not_null("name")
            .chunk(2)
        ):
            self.assertLessEqual(users.count(), 2)
            rows += users.serialize()

        self.assertEqual(rows, expected.serialize())

    def test_chunk_with_quote_in_value(self):
        builder = self.get_builder()
        builder.begin()
        try:
            builder.create({"name": "O'Brien", "email": "obrien"})
            rows = []
            for users in builder.where("name", "O'Brien").chunk(10):
                rows += users.serialize()
        finally:
            builder.rollback()

        self.assertEqual([row["name"] for row in rows], ["O'Brien"])

    def test_select_many_passes_bindings(self):
        name = self.get_builder().where_not_null("name").first()["name"]
        connection = self.get_builder().new_connection()
        rows = []
        for chunk in connection.select_many(
            "SELECT * FROM users WHERE name = '?'", (name,), 10
        ):
            rows += chunk

        self.assertGreater(len(rows), 0)
        self.assertEqual({row["name"] for row in rows}, {name})

    def test_explain_binds_where_values(self):
        payload = "nobody' OR '1'='1"
        with self.assertLogs(
            "masoniteorm.connection.queries", level="DEBUG"
        ) as logs:
            self.get_builder().where("name", payload).explain()

        self.assertNotIn("OR '1'='1'", logs.records[-1].query)
        self.assertEqual(list(logs.records[-1].bindings), [payload])
