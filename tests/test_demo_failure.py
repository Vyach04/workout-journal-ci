import unittest


class DemonstrationFailure(unittest.TestCase):
    def test_incorrect_expectation(self):
        self.assertEqual(2 + 2, 4)
