import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from quality.blueprint_cache import cached_blueprint
from quality.llm_evaluator import JsonJudge, JudgeError
from quality.source_validator import make_blocks
from quality.worker_bridge import prepare_quality

SOURCE = 'Encapsulation restricts direct access to internal data. Classes define objects.'
QUOTE = 'Encapsulation restricts direct access to internal data.'


class BlueprintCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = patch.dict(os.environ, {'QUALITY_BLUEPRINT_CACHE_DIR': self.tmp.name,
                                          'QUALITY_BLUEPRINT_CACHE_TTL_SECONDS': '86400'})
        self.env.start(); self.addCleanup(self.env.stop)
        self.judge = JsonJudge('openai_compatible','model-a','fake-key', 'https://example.com/v1')
        self.calls = 0
        def answer(judge, instruction, data):
            self.calls += 1
            return {'supported': True, 'topics': [{'name': 'Encapsulation', 'target': data['question_count'],
                                                    'block_id': 'S1', 'quote': QUOTE}]}
        self.api = patch.object(JsonJudge, '__call__', answer)
        self.api.start(); self.addCleanup(self.api.stop)

    def plan(self, source=SOURCE, count=2, difficulty='medium', focus='', custom='', judge=None):
        return cached_blueprint(make_blocks(source), count, difficulty, focus, custom, judge or self.judge)

    def file(self):
        return next(Path(self.tmp.name).glob('*.json'))

    def test_hit_skips_api(self):
        self.assertEqual(self.plan(), self.plan())
        self.assertEqual(self.calls, 1)
        self.assertNotIn('fake-key', self.file().read_text())

    def test_source_and_configuration_invalidate(self):
        self.plan(); self.plan(source=SOURCE+' More text.'); self.plan(count=3)
        self.plan(difficulty='easy'); self.plan(focus='Encapsulation'); self.plan(custom='Use English')
        self.assertEqual(self.calls, 6)

    def test_model_and_endpoint_invalidate(self):
        self.plan()
        self.plan(judge=JsonJudge('openai_compatible','model-b','fake-key','https://example.com/v1'))
        self.plan(judge=JsonJudge('openai_compatible','model-a','fake-key','https://other.example/v1'))
        self.assertEqual(self.calls, 3)

    def test_expired_cache(self):
        self.plan(); p=self.file(); obj=json.loads(p.read_text()); obj['created_at']=time.time()-86401
        p.write_text(json.dumps(obj)); self.plan(); self.assertEqual(self.calls, 2)

    def test_invalid_evidence_rebuilds(self):
        self.plan(); p=self.file(); obj=json.loads(p.read_text()); obj['blueprint']['topics'][0]['quote']='Fabricated source quotation.'
        p.write_text(json.dumps(obj)); self.assertEqual(self.plan().topics[0].quote, QUOTE)
        self.assertEqual(self.calls, 2)

    def test_corrupt_cache_rebuilds(self):
        self.plan(); self.file().write_text('{'); self.plan(); self.assertEqual(self.calls, 2)

    def test_disabled_cache(self):
        with patch.dict(os.environ, {'QUALITY_BLUEPRINT_CACHE_TTL_SECONDS':'0'}):
            self.plan(); self.plan()
        self.assertEqual(self.calls, 2); self.assertEqual(list(Path(self.tmp.name).iterdir()), [])

    def test_failed_planning_not_cached(self):
        with patch.object(JsonJudge, '__call__', side_effect=JudgeError('HTTP 429')):
            with self.assertRaises(JudgeError): self.plan()
        self.assertEqual(list(Path(self.tmp.name).iterdir()), [])

    def test_worker_bridge_uses_cache(self):
        a=prepare_quality(SOURCE,2,'medium','','','gemini',self.judge)
        b=prepare_quality(SOURCE,2,'medium','','','gemini',self.judge)
        self.assertEqual(a[1],b[1]); self.assertEqual(self.calls,1)

    def test_write_failure_nonfatal(self):
        with patch('quality.blueprint_cache.os.replace', side_effect=OSError('unwritable')):
            self.assertEqual(self.plan().topics[0].quote,QUOTE)
        self.assertEqual(list(Path(self.tmp.name).iterdir()), [])
