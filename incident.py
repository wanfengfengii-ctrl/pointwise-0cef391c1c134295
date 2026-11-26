from concurrent.futures import ThreadPoolExecutor
import unittest

from display.http_screen import json_call
from tests.support import ReadingTest, covered, texts


MARKER = 'CARD_HANDOFF_MISMATCH'


def visible(history):
    return [(texts(item), covered(item)) for item in history]


class IncidentTests(ReadingTest):
    def test_preview_edit_and_lost_reply(self):
        self.prepare('A')
        self.assertEqual(self.request('P-A', 'A', 'slow')['status'], 'accepted')
        self.assertEqual(texts(self.preview('A')), ['放慢'])
        self.assertEqual(self.withdraw('W-A', 'P-A')['status'], 'withdrawn')
        self.assertEqual(self.request('P-B', 'A', 'repeat')['status'], 'accepted')
        dropped = self.schedule.arrange('D-A', 'after')
        pending = self.emit('D-A', 'A', 202)
        self.assertTrue(dropped.arrived.is_set())
        self.assertNotIn('emission', pending)
        self.restart()
        result = self.lookup('D-A')
        history = self.history()
        requests = [self.lookup('P-A'), self.lookup('P-B')]
        frozen = self.report(self.close()['report'])
        with self.subTest(observation='screen'):
            self.assertEqual(visible(history), [(['重读'], ['P-B'])], MARKER + ' screen')
        with self.subTest(observation='lookup'):
            self.assertEqual(
                ([row['status'] for row in requests], requests[1].get('emission'), result.get('emission')),
                (['withdrawn', 'fulfilled'], 'E-1', history[0] if history else None),
                MARKER + ' lookup',
            )
        with self.subTest(observation='report'):
            self.assertEqual((frozen['emissions'], frozen['requests']), (history, requests), MARKER + ' report')

    def test_same_word_keeps_both_formal_requests(self):
        self.prepare('A')
        for number in ('P1', 'P2'):
            self.assertEqual(self.request(number, 'A', 'repeat')['status'], 'accepted')
        result = self.emit('D-A', 'A')
        history = self.history()
        with self.subTest(observation='screen'):
            self.assertEqual(visible(history), [(['重读'], ['P1', 'P2'])], MARKER + ' same-word coverage')
        with self.subTest(observation='dispatch'):
            self.assertEqual([result.get('emission')], history, MARKER + ' same-word receipt')

    def test_formal_admission_during_delivery(self):
        self.prepare('A')
        self.assertEqual(self.request('P1', 'A', 'repeat')['status'], 'accepted')
        held = self.schedule.arrange('D-A', 'before', pause=True)
        with ThreadPoolExecutor(max_workers=1) as workers:
            first = workers.submit(self.emit, 'D-A', 'A')
            try:
                self.assertTrue(held.arrived.wait(5))
                status, edit = json_call(self.console_port, '/request', {
                    'number': 'P2', 'card': 'A', 'word': 'repeat',
                })
                self.assertIn((status, edit.get('status')), ((200, 'accepted'), (202, 'pending')))
                expected = ['P1', 'P2'] if status == 200 else ['P1']
            finally:
                held.release.set()
            first.result(timeout=10)
        self.assertEqual(visible(self.history()), [(['重读'], expected)], MARKER + ' admission cut')

    def test_old_attempt_after_confirmed_unlit(self):
        self.prepare('A')
        self.assertEqual(self.request('P1', 'A', 'slow')['status'], 'accepted')
        held = self.schedule.arrange('D-A', 'before')
        self.assertEqual(self.emit('D-A', 'A', 202)['status'], 'pending')
        self.assertTrue(held.arrived.is_set())
        self.assertEqual(self.history(), [])
        self.withdraw('W1', 'P1', 202)
        self.request('P2', 'A', 'repeat', 202)
        self.restart()
        self.assertEqual(self.lookup('D-A')['status'], 'retryable')
        self.assertEqual(self.lookup('W1')['status'], 'withdrawn')
        self.assertEqual(self.lookup('P2')['status'], 'accepted')
        old_outcome = self.screen('/deliver', held.envelope)
        with self.subTest(observation='late'):
            self.assertEqual(
                (old_outcome, self.history()),
                ({'status': 'not_lit', 'attempt': held.envelope['attempt']}, []),
                MARKER + ' old delivery',
            )
        status, retry = json_call(self.console_port, '/emit', {'number': 'D-A', 'card': 'A'})
        history = self.history()
        with self.subTest(observation='retry'):
            self.assertEqual(
                (status, retry.get('status'), visible(history)),
                (200, 'lit', [(['重读'], ['P2'])]),
                MARKER + ' retry after old delivery',
            )
        if status == 200 and retry.get('status') == 'lit':
            self.assertEqual(self.lookup('P2')['emission'], retry['emission']['emission'], MARKER + ' retry lookup')
            self.assertEqual(self.report(self.close()['report'])['emissions'], history, MARKER + ' retry report')


if __name__ == '__main__':
    unittest.main(verbosity=2)
