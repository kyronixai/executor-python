import json
import tempfile
import unittest
from pathlib import Path

from kyronix_executor import KyronixExecutor


class TestKyronixExecutor(unittest.TestCase):
    def test_filesystem_tools_and_custom_handler(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ex = KyronixExecutor(base_path=tmp)
            ex.register("echo_custom", lambda args: f"custom:{args['msg']}")

            kml = """
            <kyronix>
              <tool name="write_file">
                <path>hello.txt</path>
                <content>line1
line2
line3</content>
              </tool>
              <tool name="read_lines">
                <path>hello.txt</path>
                <from>2</from>
                <to>3</to>
              </tool>
              <tool name="echo_custom">
                <msg>ok</msg>
              </tool>
            </kyronix>
            """
            results = ex.execute(kml)
            self.assertEqual(len(results), 3)
            self.assertTrue(all(r.success for r in results))
            self.assertEqual(results[1].output, "line2\nline3")
            self.assertEqual(results[2].output, "custom:ok")
            self.assertTrue((Path(tmp) / "hello.txt").exists())

    def test_permission_gating_and_ws_message(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ex = KyronixExecutor(base_path=tmp)
            ex.on_permission_request(lambda req: "deny")

            payload = json.dumps(
                {
                    "type": "kml_request",
                    "executionId": "exec_123",
                    "kmlResponse": '<kyronix><tool name="terminal"><command>echo hi</command></tool></kyronix>',
                }
            )
            resp_raw = ex.handle_ws_message(payload)
            self.assertIsNotNone(resp_raw)
            resp = json.loads(resp_raw or "{}")
            self.assertEqual(resp["type"], "kml_result")
            self.assertEqual(resp["executionId"], "exec_123")
            self.assertFalse(resp["results"][0]["success"])
            self.assertIn("Permission denied", resp["results"][0]["error"])


if __name__ == "__main__":
    unittest.main()
