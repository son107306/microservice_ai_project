import json
import unittest
from unittest.mock import Mock, patch
from quality.llm_evaluator import JsonJudge, JudgeError, ITEM_PROMPT


def response(content, finish='stop'):
    r=Mock(status_code=200)
    r.json.return_value={'choices':[{'finish_reason':finish,'message':{'content':content}}]}
    return r


class OpenRouterOutputTests(unittest.TestCase):
    def setUp(self):
        self.judge=JsonJudge('openai_compatible','baidu/ernie-5.5-flash-preview:free','dummy','https://openrouter.ai/api/v1')

    def test_item_strict_schema(self):
        with patch('quality.llm_evaluator.requests.post',return_value=response('{"ok":true}')) as post:
            self.judge(ITEM_PROMPT,{})
            body=post.call_args.kwargs['json']
            self.assertEqual(body['response_format']['type'],'json_schema')
            self.assertTrue(body['response_format']['json_schema']['strict'])
            self.assertTrue(body['provider']['require_parameters'])
            self.assertNotIn('max_completion_tokens',body)

    def test_blueprint_json_object(self):
        with patch('quality.llm_evaluator.requests.post',return_value=response('{}')) as post:
            self.judge('plan',{})
            self.assertEqual(post.call_args.kwargs['json']['response_format'],{'type':'json_object'})

    def test_invalid_json_retry(self):
        with patch('quality.llm_evaluator.requests.post',side_effect=[response('{'),response('{"ok":true}')]) as post:
            self.assertEqual(self.judge('test',{}),{'ok':True})
            self.assertEqual(post.call_count,2)

    def test_empty_retry_exhaustion(self):
        with patch('quality.llm_evaluator.requests.post',return_value=response(None)) as post:
            with self.assertRaisesRegex(JudgeError,'OpenRouter invalid output'):
                self.judge('test',{})
            self.assertEqual(post.call_count,2)

    def test_truncation_retry_increases_budget(self):
        budgets=[]
        def fake(*a,**kw):
            budgets.append(kw['json']['max_tokens'])
            return response('{}','length' if len(budgets)==1 else 'stop')
        with patch('quality.llm_evaluator.requests.post',side_effect=fake):
            self.assertEqual(self.judge('test',{}),{})
        self.assertEqual(budgets,[4096,8192])

    def test_fenced_json(self):
        with patch('quality.llm_evaluator.requests.post',return_value=response('```json\n{"ok":true}\n```')) as post:
            self.assertEqual(self.judge('test',{}),{'ok':True})
            self.assertEqual(post.call_count,1)

    def test_schema_retry_preserves_validation(self):
        from quality.llm_evaluator import assess_item, ITEM_PROMPT
        from quality.quiz_blueprint import create_blueprint
        from quality.source_validator import make_blocks
        from tests.test_quality_week7 import SOURCE, FakeJudge, question
        blocks = make_blocks(SOURCE)
        plan = create_blueprint(blocks, 1, 'medium', '', '', FakeJudge())
        q = question()
        valid = FakeJudge()(ITEM_PROMPT, {'question':vars(q), 'topics':[{'id':'T1'}], 'expected_difficulty':'medium'})
        with patch('quality.llm_evaluator.requests.post',side_effect=[response('{}'),response(json.dumps(valid))]) as post:
            result=assess_item(self.judge,q,blocks,plan,'medium')
            self.assertTrue(result['evidence_verified'])
            self.assertEqual(post.call_count,2)

    def test_schema_retry_does_not_accept_invalid(self):
        from quality.llm_evaluator import assess_item
        from quality.quiz_blueprint import create_blueprint
        from quality.source_validator import make_blocks
        from tests.test_quality_week7 import SOURCE, FakeJudge, question
        blocks=make_blocks(SOURCE)
        plan=create_blueprint(blocks,1,'medium','','',FakeJudge())
        with patch('quality.llm_evaluator.requests.post',return_value=response('{}')) as post:
            with self.assertRaisesRegex(JudgeError,'Invalid item assessment schema'):
                assess_item(self.judge,question(),blocks,plan,'medium')
            self.assertEqual(post.call_count,2)
