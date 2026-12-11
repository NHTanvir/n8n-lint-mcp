import json
import tempfile
import unittest
from pathlib import Path

import n8n_lint_mcp as m


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = temp.name

    def file(self, name, text):
        path = Path(self.folder) / name
        path.write_text(text)
        return str(path)


FLOW = {
    "name": "Demo",
    "nodes": [
        {"name": "Hook", "type": "n8n-nodes-base.webhook", "parameters": {}},
        {"name": "Call", "type": "n8n-nodes-base.httpRequest",
         "parameters": {"apiKey": "abc123", "token": "={{ $json.token }}",
                        "headers": [{"name": "Authorization", "value": "Bearer abc123"}]},
         "credentials": {"httpBasicAuth": {"id": "1", "name": "My login"}}},
        {"name": "Loose", "type": "n8n-nodes-base.set"},
        {"name": "Note", "type": "n8n-nodes-base.stickyNote"},
    ],
    "connections": {"Hook": {"main": [[{"node": "Call"}], None, [{"node": "Gone"}]]}},
}


class WorkflowTest(Base):
    def setUp(self):
        super().setUp()
        self.flow = self.file("flow.json", json.dumps(FLOW))

    def test_describe(self):
        result = m.describe_workflow(self.flow)
        self.assertEqual(result["triggers"], ["Hook"])
        self.assertIn("Hook -> Call", result["connections"])
        self.assertEqual(len(result["nodes"]), 3)

    def test_lint(self):
        issues = m.lint_workflow(self.flow)
        self.assertEqual(sorted((i["level"], i["node"]) for i in issues), [
            ("error", "Call"), ("error", "Call"), ("error", "Gone"),
            ("warning", "Hook"), ("warning", "Loose")])
        self.assertNotIn("abc123", json.dumps(issues))

    def test_credentials(self):
        self.assertEqual(m.list_credentials(self.flow)[0]["credential"], "My login")

    def test_other_json(self):
        with self.assertRaises(ValueError):
            m.lint_workflow(self.file("other.json", "[]"))


class ProtocolTest(unittest.TestCase):
    def test_tools_are_listed(self):
        tools = m.handle({"id": 1, "method": "tools/list"})["result"]["tools"]
        self.assertEqual({tool["name"] for tool in tools}, set(m.TOOLS))

    def test_bad_arguments_are_reported(self):
        for name in m.TOOLS:
            result = m.handle({"id": 1, "method": "tools/call",
                               "params": {"name": name}})["result"]
            self.assertTrue(result["isError"])


if __name__ == "__main__":
    unittest.main()
