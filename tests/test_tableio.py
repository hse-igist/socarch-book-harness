import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401
from shared.tableio import TableError, read_rows


class TableIoTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def file(self, data: bytes) -> Path:
        p = self.dir / "t.csv"
        p.write_bytes(data)
        return p

    def test_bom_and_comma(self):
        p = self.file(b"\xef\xbb\xbf" + "id,text\n1,привет\n".encode("utf-8"))
        self.assertEqual(read_rows(p), [{"id": "1", "text": "привет"}])

    def test_semicolon(self):
        p = self.file("id;text\n1;a, b\n".encode("utf-8"))
        self.assertEqual(read_rows(p)[0]["text"], "a, b")

    def test_quoted_comma_and_newline_inside_text(self):
        p = self.file('id,text\n1,"первая строка,\nвторая"\n'.encode("utf-8"))
        self.assertEqual(read_rows(p)[0]["text"], "первая строка,\nвторая")

    def test_cp1251(self):
        p = self.file("id;text\n1;привет\n".encode("cp1251"))
        with self.assertRaises(TableError) as c:
            read_rows(p)
        self.assertIn("UTF-8", str(c.exception))
        self.assertIn("t.csv", str(c.exception))

    def test_missing_file(self):
        with self.assertRaises(TableError) as c:
            read_rows(self.dir / "none.csv")
        self.assertIn("none.csv", str(c.exception))

    def test_extra_fields_in_a_row_are_an_error(self):
        p = self.file("id;labels\ns01;а;б\n".encode("utf-8"))
        with self.assertRaises(TableError) as c:
            read_rows(p)
        self.assertIn("строке 2", str(c.exception))
        self.assertIn("больше значений", str(c.exception))


if __name__ == "__main__":
    unittest.main()
