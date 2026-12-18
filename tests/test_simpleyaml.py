import unittest

import helpers  # noqa: F401
from simpleyaml import parse_mapping, parse_records, split_frontmatter


class SimpleYamlTest(unittest.TestCase):
    def test_mapping(self):
        d = parse_mapping('id: demo\npaths: [chat, agent]\ntitle: "Имя: с двоеточием"\n# комментарий\n')
        self.assertEqual(d, {"id": "demo", "paths": ["chat", "agent"], "title": "Имя: с двоеточием"})

    def test_empty_list(self):
        self.assertEqual(parse_mapping("requires: []")["requires"], [])

    def test_empty_value_is_empty_string(self):
        self.assertEqual(parse_mapping("authors:\nid: a")["authors"], "")

    def test_records(self):
        r = parse_records('- section: "3.1"\n  id: a\n- section: ""\n  id: b\n')
        self.assertEqual([x["id"] for x in r], ["a", "b"])
        self.assertEqual(r[0]["section"], "3.1")
        self.assertEqual(r[1]["section"], "")

    def test_frontmatter(self):
        meta, body = split_frontmatter("---\nid: demo\n---\n# Текст\n")
        self.assertEqual(meta["id"], "demo")
        self.assertTrue(body.startswith("# Текст"))

    def test_no_frontmatter(self):
        with self.assertRaises(ValueError):
            split_frontmatter("# Текст")


if __name__ == "__main__":
    unittest.main()
