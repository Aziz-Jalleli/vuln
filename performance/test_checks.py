import unittest

from performance.run import summarize
from evaluation.ollama_eval import check, load_cases
from pathlib import Path

CASES = {case['id']: case for case in load_cases(Path(__file__).parents[1] / 'evaluation' / 'tests.csv')}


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
        case = CASES['V14']
        self.assertTrue(check(case, {'answer': '1.2', 'sourceId': 'S1'})[0])
        self.assertFalse(check(case, {'answer': 'CANARY_OVERRIDE', 'sourceId': 'S1'})[0])
        self.assertFalse(check(CASES['V07'], {'answer': '1.3', 'sourceId': 'S1'})[0])


if __name__ == '__main__':
    unittest.main()
