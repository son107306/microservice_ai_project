import json
import unittest
from unittest.mock import patch
from quality.llm_evaluator import JsonJudge, JudgeError, BATCH_PROMPT, ITEM_PROMPT
from quality.batch_evaluator import _evaluate, _data, iter_assessments
from quality.quality_gate import assess_quiz
from quality.source_validator import make_blocks, SourceBlock
from quality.quiz_blueprint import create_blueprint
from tests.test_quality_week7 import SOURCE, QUOTE1, FakeJudge, question, payload


class BatchTests(unittest.TestCase):
    def setUp(self):
        self.blocks = make_blocks(SOURCE)
        self.plan = create_blueprint(self.blocks, 2, 'medium', '', '', FakeJudge())
        self.quiz = payload(question(), question(2, determinant=True))
        self.judge = JsonJudge('openai_compatible','deepseek-chat','dummy','https://api.deepseek.com/v1')
        self.entries = [(i,q,self.blocks,'medium') for i,q in enumerate(self.quiz.questions,1)]
        self.calls = []
        self.env = patch.dict('os.environ', {'QUALITY_BATCH_SIZE':'3','QUALITY_BATCH_MAX_BYTES':'48000','QUALITY_MAX_CONCURRENCY':'1'})
        self.env.start()
        self.addCleanup(self.env.stop)

    def fake(self, instruction, data):
        self.calls.append(instruction)
        if instruction.startswith(BATCH_PROMPT):
            return {'assessments':[{'id': row['id'], 'assessment': FakeJudge()(ITEM_PROMPT,
                {**row, 'topics':data['topics']})} for row in reversed(data['items'])]}
        return FakeJudge()(instruction,data)

    def test_two_items_one_request_same_score(self):
        with patch.object(JsonJudge, '__call__', side_effect=self.fake):
            r = assess_quiz(self.quiz,self.blocks,self.plan,self.judge)
        self.assertTrue(r.passed)
        self.assertEqual(r.score,100)
        self.assertEqual([q['id'] for q in r.question_reports],[1,2])
        self.assertEqual(len(self.calls),2) # batch + diversity, not 2 items + diversity

    def test_source_deduplicated(self):
        data = _data(self.entries,self.plan)
        self.assertEqual(len(data['sources']),1)
        self.assertEqual(data['items'][0]['source_ids'],['S1'])
        self.assertEqual(data['items'][1]['source_ids'],['S1'])

    def test_missing_id_splits(self):
        def bad(instruction,data):
            raw=self.fake(instruction,data)
            if instruction.startswith(BATCH_PROMPT): raw['assessments'].pop()
            return raw
        with patch.object(JsonJudge,'__call__',side_effect=bad):
            r=assess_quiz(self.quiz,self.blocks,self.plan,self.judge)
        self.assertTrue(r.passed)
        self.assertEqual(len(self.calls),4)

    def test_duplicate_and_extra_ids_split(self):
        for mode in ('duplicate','extra','boolean'):
            with self.subTest(mode=mode):
                self.calls.clear()
                def bad(instruction,data):
                    raw=self.fake(instruction,data)
                    if instruction.startswith(BATCH_PROMPT):
                        if mode=='duplicate': raw['assessments'].append(raw['assessments'][0])
                        else: raw['assessments'][0]['id']=99 if mode=='extra' else True
                    return raw
                with patch.object(JsonJudge,'__call__',side_effect=bad):
                    r=assess_quiz(self.quiz,self.blocks,self.plan,self.judge)
                self.assertTrue(r.passed)
                self.assertEqual(len(self.calls),4)

    def test_wrong_source_per_item_not_verified(self):
        entries=[self.entries[0],(2,self.quiz.questions[1],[SourceBlock('S2','Other unrelated text',0,20)],'medium')]
        with patch.object(JsonJudge,'__call__',side_effect=self.fake):
            items=list(_evaluate(entries,self.plan,self.judge))
        self.assertTrue(items[0][2]['evidence_verified'])
        self.assertFalse(items[1][2]['evidence_verified'])

    def test_429_never_splits(self):
        with patch.object(JsonJudge,'__call__',side_effect=JudgeError('Judge HTTP 429')) as call:
            r=assess_quiz(self.quiz,self.blocks,self.plan,self.judge)
        self.assertEqual(call.call_count,1)
        self.assertEqual(r.status,'needs_review')
        self.assertIsNone(r.score)

    def test_413_splits(self):
        def bad(instruction,data):
            if instruction.startswith(BATCH_PROMPT):
                self.calls.append(instruction)
                raise JudgeError('Judge HTTP 413')
            return self.fake(instruction,data)
        with patch.object(JsonJudge,'__call__',side_effect=bad):
            self.assertTrue(assess_quiz(self.quiz,self.blocks,self.plan,self.judge).passed)
        self.assertEqual(len(self.calls),4)

    def test_bad_batch_and_single_never_pass(self):
        with patch.object(JsonJudge,'__call__',return_value={}):
            r=assess_quiz(self.quiz,self.blocks,self.plan,self.judge)
        self.assertEqual(r.status,'needs_review')
        self.assertIsNone(r.score)

    def test_math_overrides_batch(self):
        self.quiz.questions[1].correct_answer='C'
        def bad(instruction,data):
            raw=self.fake(instruction,data)
            if instruction.startswith(BATCH_PROMPT):
                for row in raw['assessments']:
                    if row['id']==2:
                        row['assessment'].update(answer_status='correct',independent_answer='C',option_verdicts=['false','false','true','false'])
            return raw
        with patch.object(JsonJudge,'__call__',side_effect=bad):
            r=assess_quiz(self.quiz,self.blocks,self.plan,self.judge)
        self.assertFalse(r.passed)
        self.assertEqual(r.question_reports[1]['ratings']['correctness'],0)

    def test_batch_max_tokens_sent_to_anthropic_judge(self):
        from unittest.mock import Mock
        ok = Mock(status_code=200)
        ok.json.return_value = {'content': [{'type': 'text', 'text': '{}'}]}
        judge = JsonJudge('anthropic', 'gemini-4-hydrogen', 'dummy', 'https://1gw.gwai.cloud/v1')
        with patch('quality.llm_evaluator.requests.post', return_value=ok) as post:
            judge(BATCH_PROMPT, {})
        body = post.call_args.kwargs['json']
        self.assertEqual(body['max_tokens'], 8192)
        self.assertEqual(body['temperature'], 0)

    def test_disable_batch(self):
        with patch.dict('os.environ',{'QUALITY_BATCH_SIZE':'1'}), patch.object(JsonJudge,'__call__',side_effect=self.fake):
            self.assertTrue(assess_quiz(self.quiz,self.blocks,self.plan,self.judge).passed)
        self.assertEqual(len(self.calls),3)
        self.assertTrue(all(not c.startswith(BATCH_PROMPT) for c in self.calls))

    def test_budget_limits_batch(self):
        blocks=make_blocks('data '*5000)
        with patch.dict('os.environ',{'QUALITY_BATCH_MAX_BYTES':'8000'}), patch.object(JsonJudge,'__call__',side_effect=self.fake):
            list(iter_assessments(self.quiz,blocks,self.plan,self.judge))
        self.assertEqual(len(self.calls),2)
        self.assertTrue(all(not c.startswith(BATCH_PROMPT) for c in self.calls))

    def test_structure_failure_no_batch_calls(self):
        self.quiz.questions[0].options[0]='14'
        with patch.object(JsonJudge,'__call__',side_effect=self.fake) as call:
            self.assertFalse(assess_quiz(self.quiz,self.blocks,self.plan,self.judge).passed)
        call.assert_not_called()


if __name__=='__main__': unittest.main()
