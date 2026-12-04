import unittest
from unittest.mock import patch, Mock
from quality.quiz_blueprint import create_blueprint, PLAN_SOURCE_BYTES
from quality.source_validator import SourceBlock, evidence_exists
from quality.llm_evaluator import JudgeError, JsonJudge


def source_blocks(n):
    return [SourceBlock(f'S{i}', f'Topic {i}: verified supporting concept. ' + 'Dữ liệu lập trình. '*170, 0, 3100) for i in range(1,n+1)]

class FakePlanner:
    def __init__(self, fail_large=False, unsupported=(), fake_quote=False):
        self.seen=set(); self.calls=[]; self.fail_large=fail_large; self.unsupported=set(unsupported); self.fake_quote=fake_quote
    def __call__(self, instruction, data):
        sources=data['sources']; self.calls.append(sources)
        if self.fail_large and (len(sources)>1 or len(sources[0]['text'])>1800) and sources[0]['id'].startswith('S'):
            raise JudgeError('Judge HTTP 413')
        if sources[0]['id'].startswith('S'):
            self.seen.update(s['id'] for s in sources)
        candidates=[s for s in sources if s['id'] not in self.unsupported]
        if not candidates:
            return {'supported':False}
        # Select last source to make it easy to prove end-of-document evidence survives.
        s=candidates[-1]
        return {'supported':True,'topics':[{'name':'Concept '+s['id'],'target':data['question_count'], 'block_id':s['id'], 'quote': 'Fabricated quote not in source' if self.fake_quote else s['text'][:90].strip()}]}

class LargeBlueprintTests(unittest.TestCase):
    def test_all_regions_inspected_and_original_id_retained(self):
        blocks=source_blocks(13); judge=FakePlanner()
        plan=create_blueprint(blocks,5,'progressive','','',judge)
        self.assertEqual(judge.seen,{b.id for b in blocks})
        self.assertEqual(sum(t.target for t in plan.topics),5)
        self.assertTrue(all(evidence_exists(blocks,t.block_id,t.quote) for t in plan.topics))
        self.assertEqual(plan.topics[0].block_id,'S13')
    def test_413_splits_blocks_and_keeps_original_ids(self):
        blocks=source_blocks(4); judge=FakePlanner(fail_large=True)
        plan=create_blueprint(blocks,5,'medium','','',judge)
        self.assertEqual(judge.seen,{b.id for b in blocks})
        self.assertTrue(all(evidence_exists(blocks,t.block_id,t.quote) for t in plan.topics))
    def test_focus_only_at_end(self):
        blocks=source_blocks(6); judge=FakePlanner(unsupported={b.id for b in blocks[:-1]})
        plan=create_blueprint(blocks,5,'medium','focus','',judge)
        self.assertEqual(plan.topics[0].block_id,'S6')
    def test_no_supported_focus(self):
        blocks=source_blocks(4); judge=FakePlanner(unsupported={b.id for b in blocks})
        with self.assertRaises(JudgeError): create_blueprint(blocks,5,'medium','focus','',judge)
    def test_fake_evidence_rejected(self):
        with self.assertRaises(JudgeError): create_blueprint(source_blocks(4),5,'medium','','',FakePlanner(fake_quote=True))
    def test_http_429_retries_then_success(self):
        busy=Mock(status_code=429,headers={'Retry-After':'3'})
        ok=Mock(status_code=200);ok.json.return_value={'choices':[{'message':{'content':'{"ok":true}'}}]}
        judge=JsonJudge('openai_compatible','openai/gpt-oss-20b','dummy','https://api.groq.com/openai/v1')
        with patch('quality.llm_evaluator.requests.post',side_effect=[busy,ok]) as post, patch('quality.llm_evaluator.time.sleep') as sleep:
            self.assertEqual(judge('test',{}),{'ok':True});self.assertEqual(post.call_count,2);sleep.assert_called_once_with(3)
    def test_http_413_not_retried_unchanged(self):
        import requests
        r=Mock(status_code=413);r.raise_for_status.side_effect=requests.HTTPError(response=r)
        judge=JsonJudge('openai_compatible','openai/gpt-oss-20b','dummy','https://api.groq.com/openai/v1')
        with patch('quality.llm_evaluator.requests.post',return_value=r) as post:
            with self.assertRaisesRegex(JudgeError,'HTTP 413'):judge('test',{})
            self.assertEqual(post.call_count,1)
