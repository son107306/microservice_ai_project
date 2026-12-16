import unittest
from quality.quiz_blueprint import create_blueprint
from quality.source_validator import evidence_exists
from quality.llm_evaluator import JudgeError
from tests.test_quality_413 import source_blocks, FakePlanner


class RecoveryPlanner(FakePlanner):
    def __init__(self, mode='valid', fail_reduce=False):
        super().__init__()
        self.mode = mode
        self.fail_reduce = fail_reduce
        self.recoveries = 0

    def __call__(self, instruction, data):
        if 'evidence_windows' in data:
            self.recoveries += 1
            windows = data['evidence_windows']
            if self.mode == 'unsupported':
                return {'supported': False, 'topics': []}
            return {'supported': True, 'topics': [
                {'name': 'Recovered ' + windows[0]['block_id'],
                 'evidence_id': 'E999999' if self.mode == 'bad_id' else windows[0]['evidence_id']} ]}
        result = super().__call__(instruction, data)
        if self.fail_reduce and data['sources'][0]['id'].startswith('C'):
            result['topics'][0]['target'] = 999
        elif not self.fail_reduce and data['sources'][0]['id'].startswith('S'):
            result['topics'][0]['quote'] = 'Fabricated or incorrectly copied text'
        return result


class BlueprintRecoveryTests(unittest.TestCase):
    def test_map_recovery_uses_original_evidence_and_correct_count(self):
        blocks = source_blocks(4)
        judge = RecoveryPlanner()
        result = create_blueprint(blocks, 5, 'medium', '', '', judge)
        self.assertGreater(judge.recoveries, 0)
        self.assertEqual(judge.seen, {b.id for b in blocks})
        self.assertEqual(sum(t.target for t in result.topics), 5)
        self.assertTrue(all(evidence_exists(blocks, t.block_id, t.quote) for t in result.topics))

    def test_invalid_evidence_id_not_accepted(self):
        with self.assertRaisesRegex(JudgeError, 'invalid evidence IDs'):
            create_blueprint(source_blocks(4), 5, 'medium', '', '', RecoveryPlanner('bad_id'))

    def test_failed_recovery_does_not_silently_skip_region(self):
        with self.assertRaisesRegex(JudgeError, 'could not verify'):
            create_blueprint(source_blocks(4), 5, 'medium', 'focus', '', RecoveryPlanner('unsupported'))

    def test_reduce_recovery_preserves_original_id(self):
        blocks = source_blocks(4)
        judge = RecoveryPlanner(fail_reduce=True)
        plan = create_blueprint(blocks, 5, 'medium', '', '', judge)
        self.assertGreater(judge.recoveries, 0)
        self.assertEqual(sum(t.target for t in plan.topics), 5)
        self.assertTrue(all(evidence_exists(blocks, t.block_id, t.quote) for t in plan.topics))
