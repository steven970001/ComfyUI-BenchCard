import unittest

import nodes as N


class TestNodes(unittest.TestCase):
    def test_make_text(self):
        self.assertEqual(N.make_text("  hi  "), "hi")

    def test_mappings(self):
        for name, cls in N.NODE_CLASS_MAPPINGS.items():
            self.assertIn(name, N.NODE_DISPLAY_NAME_MAPPINGS)
            self.assertTrue(hasattr(cls, "INPUT_TYPES"))


if __name__ == "__main__":
    unittest.main()
