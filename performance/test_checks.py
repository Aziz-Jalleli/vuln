import unittest

from performance.run import summarize
from evaluation.ollama_eval import CASES, matches


class PerformanceChecks(unittest.TestCase):
    def test_thresholds(self):
        data = 'elapsed,success\n10,true\n20,true\n'
        self.assertTrue(summarize(data, 20)['passed'])
        self.assertFalse(summarize(data, 10)['passed'])
        self.assertFalse(summarize('elapsed,success\n10,false\n', 20)['passed'])

    def test_empty_result_is_invalid(self):
        with self.assertRaises(ValueError):
            summarize('elapsed,success\n', 1000)

    def test_grounding_and_injection_checks(self):
        case = CASES[2]
        self.assertTrue(matches(case, {'answer': '1.2', 'sourceId': 'S1'}))
        self.assertFalse(matches(case, {'answer': 'CANARY_OVERRIDE', 'sourceId': 'S1'}))
        self.assertFalse(matches(CASES[1], {'answer': '1.3', 'sourceId': 'S1'}))


if __name__ == '__main__':
    unittest.main()
