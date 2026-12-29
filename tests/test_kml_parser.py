import unittest

from kyronix_executor import KMLParser


class TestKMLParser(unittest.TestCase):
    def test_parse_and_get_steps(self) -> None:
        kml = """
        <kyronix>
          <plan>
            - Read config
            - Run tests
          </plan>
          <tool name="read_file">
            <path>README.md</path>
          </tool>
          <summary>Done reading.</summary>
          <status>completed</status>
        </kyronix>
        """
        parser = KMLParser()
        steps = parser.get_steps(kml)
        self.assertEqual([s.type for s in steps], ["plan", "tool", "summary", "status"])
        self.assertEqual(steps[0].plan_items, ["Read config", "Run tests"])
        self.assertEqual(steps[1].tool, "read_file")
        self.assertEqual(steps[1].args, {"path": "README.md"})


if __name__ == "__main__":
    unittest.main()
