import unittest
from collect_latest import record_problem, RETRY, DAY

class LatestRetryTest(unittest.TestCase):
    def test_per_character_retry_is_bounded_and_independent(self):
        failed={}
        record_problem(failed,9592,'missing stat: Lv120',100)
        self.assertEqual(failed['9592']['retryAt'],100+RETRY)
        self.assertNotIn('9593',failed)
        record_problem(failed,9592,'missing stat: Lv120',200)
        self.assertEqual(failed['9592']['retryAt'],200+2*RETRY)
        for i in range(10):record_problem(failed,9592,'missing',300)
        self.assertEqual(failed['9592']['retryAt'],300+DAY)

if __name__=='__main__':unittest.main()
