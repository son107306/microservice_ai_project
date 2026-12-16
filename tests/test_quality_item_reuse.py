"""Reuse only clean, unchanged, source-grounded items during a single repair."""
import unittest
from copy import deepcopy
from dataclasses import replace
from unittest.mock import patch

from quality.batch_evaluator import iter_assessments
from quality.llm_evaluator import JsonJudge, JudgeError, ITEM_PROMPT, BATCH_PROMPT
from quality.quality_gate import assess_and_repair, assess_quiz
from quality.quiz_blueprint import create_blueprint
from quality.source_validator import make_blocks
from tests.test_quality_week7 import SOURCE, FakeJudge, question, payload


class CountingJudge(FakeJudge):
    def __init__(self, **overrides):
        super().__init__(**overrides)
        self.items = []
        self.diversity_calls = 0

    def __call__(self, instruction, data):
        if instruction.startswith(ITEM_PROMPT):
            self.items.append(deepcopy(data['question']))
        if 'Inspect the quiz' in instruction:
            self.diversity_calls += 1
        return super().__call__(instruction, data)


class ItemReuseTests(unittest.TestCase):
    def setUp(self):
        self.blocks = make_blocks(SOURCE)
        self.plan = create_blueprint(self.blocks, 2, 'medium', '', '', FakeJudge())
        self.quiz = payload(question(), question(2, determinant=True))

    def test_repair_only_changed_question_rejudged(self):
        self.quiz.questions[1].correct_answer = 'C'
        judge = CountingJudge()
        _, reports = assess_and_repair(self.quiz, self.blocks, self.plan, judge,
                                      lambda *_: question(2, determinant=True))
        self.assertTrue(reports[-1].passed)
        self.assertEqual(len(judge.items), 3)
        self.assertEqual(judge.diversity_calls, 2)
        self.assertEqual(reports[0].assessment_stats, {'fresh_items':2,'reused_items':0})
        self.assertEqual(reports[1].assessment_stats, {'fresh_items':1,'reused_items':1})
        self.assertEqual(reports[1].score, 100)
        self.assertEqual(self.quiz.questions[1].correct_answer, 'C')

    def test_failed_item_not_reused_even_if_unchanged(self):
        self.quiz.questions[1].correct_answer = 'C'
        judge = CountingJudge()
        _, reports = assess_and_repair(self.quiz, self.blocks, self.plan, judge,
                                      lambda old,*_: deepcopy(old))
        self.assertEqual(len(reports), 3)
        self.assertEqual(len(judge.items), 4)
        self.assertEqual(judge.diversity_calls, 3)
        self.assertFalse(reports[-1].passed)
        self.assertEqual(reports[-1].repair_ids, [2])

    def test_no_reuse_across_jobs(self):
        judge = CountingJudge()
        for _ in range(2):
            _, reports = assess_and_repair(self.quiz, self.blocks, self.plan, judge)
            self.assertTrue(reports[-1].passed)
            self.assertEqual(reports[-1].assessment_stats['reused_items'],0)
        self.assertEqual(len(judge.items), 4)

    def test_any_question_field_change_invalidates(self):
        for field,value in [('question','Tính 2+3*4?'),('options',['11','14','20','8']),
                            ('correct_answer','A'),('explanation','Một giải thích khác.')]:
            with self.subTest(field=field):
                memo={}; judge=CountingJudge(); quiz=deepcopy(self.quiz)
                list(iter_assessments(quiz,self.blocks,self.plan,judge,memo=memo))
                setattr(quiz.questions[0],field,value)
                stats={}
                list(iter_assessments(quiz,self.blocks,self.plan,judge,memo=memo,stats=stats))
                self.assertEqual(stats,{'fresh_items':1,'reused_items':1})
                self.assertEqual(len(judge.items),3)

    def test_changed_source_blueprint_or_judge_invalidates(self):
        for mode in ('source','blueprint','judge'):
            with self.subTest(mode=mode):
                judge=CountingJudge(); memo={}
                list(iter_assessments(self.quiz,self.blocks,self.plan,judge,memo=memo))
                blocks=make_blocks(SOURCE+' More text.') if mode=='source' else self.blocks
                plan=replace(self.plan,custom_prompt='New request') if mode=='blueprint' else self.plan
                if mode=='judge': judge=CountingJudge()
                stats={}
                list(iter_assessments(self.quiz,blocks,plan,judge,memo=memo,stats=stats))
                self.assertEqual(stats,{'fresh_items':2})

    def test_cached_result_copy_and_evidence_revalidation(self):
        memo={}; judge=CountingJudge()
        results=list(iter_assessments(self.quiz,self.blocks,self.plan,judge,memo=memo))
        results[0][2]['scores']['relevance']=0
        again=list(iter_assessments(self.quiz,self.blocks,self.plan,judge,memo=memo))
        self.assertEqual(again[0][2]['scores']['relevance'],4)
        memo[1][1]['quote']='Fabricated evidence not in source'
        stats={}
        list(iter_assessments(self.quiz,self.blocks,self.plan,judge,memo=memo,stats=stats))
        self.assertEqual(stats,{'fresh_items':1,'reused_items':1})

    def test_duplicate_repair_rejudges_target_and_whole_quiz(self):
        judge=CountingJudge(duplicate_pairs=[{'first':1,'second':2,'reason':'fixture duplicate'}])
        def repair(*_):
            judge.overrides['duplicate_pairs']=[]
            q=question(2,determinant=True)
            q.explanation+=' Revised.'
            return q
        _, reports=assess_and_repair(self.quiz,self.blocks,self.plan,judge,repair)
        self.assertEqual(reports[0].repair_ids,[2])
        self.assertTrue(reports[-1].passed)
        self.assertEqual(judge.diversity_calls,2)
        self.assertEqual(reports[-1].assessment_stats,{'fresh_items':1,'reused_items':1})

    def test_structure_and_math_checks_rerun(self):
        self.quiz.questions[1].correct_answer='C'
        from quality.math_validator import validate_math
        with patch('quality.quality_gate.validate_math',wraps=validate_math) as math:
            _, reports=assess_and_repair(self.quiz,self.blocks,self.plan,CountingJudge(),lambda *_: question(2,determinant=True))
        self.assertEqual(math.call_count,4)
        self.assertTrue(reports[-1].passed)
        memo={}; judge=CountingJudge()
        assess_quiz(self.quiz,self.blocks,self.plan,judge,_memo=memo)
        self.quiz.questions[0].options[0]='14'
        before=len(judge.items)
        r=assess_quiz(self.quiz,self.blocks,self.plan,judge,_memo=memo)
        self.assertEqual(len(judge.items),before)
        self.assertFalse(r.passed)

    def test_sparse_misses_still_batched_and_ordered(self):
        quiz=payload(question(),question(2,determinant=True),question(3,determinant=True))
        plan=create_blueprint(self.blocks,3,'medium','','',FakeJudge())
        judge=JsonJudge('openai_compatible','baidu/ernie-5.5-flash-preview:free','dummy','https://openrouter.ai/api/v1')
        memo={}; batches=[]
        def fake(instruction,data):
            if instruction.startswith(BATCH_PROMPT):
                batches.append([i['id'] for i in data['items']])
                return {'assessments':[{'id':i['id'],'assessment':FakeJudge()(ITEM_PROMPT,{**i,'topics':data['topics']})} for i in data['items']]}
            return FakeJudge()(instruction,data)
        with patch.dict('os.environ',{'QUALITY_BATCH_SIZE':'3'}),patch.object(JsonJudge,'__call__',side_effect=fake):
            list(iter_assessments(quiz,self.blocks,plan,judge,memo=memo))
            memo.pop(1); memo.pop(3)
            out=list(iter_assessments(quiz,self.blocks,plan,judge,memo=memo))
        self.assertEqual(batches,[[1,2,3],[1,3]])
        self.assertEqual([x[0] for x in out],[1,2,3])

    def test_rate_limit_after_hit_retains_partial_not_pass(self):
        judge=CountingJudge(); memo={}
        assess_quiz(self.quiz,self.blocks,self.plan,judge,_memo=memo)
        self.quiz.questions[1].explanation+=' Changed.'
        with patch.object(CountingJudge,'__call__',side_effect=JudgeError('Judge HTTP 429')):
            r=assess_quiz(self.quiz,self.blocks,self.plan,judge,_memo=memo)
        self.assertEqual(r.status,'needs_review')
        self.assertIsNone(r.score)
        self.assertEqual(r.assessment_stats,{'fresh_items':0,'reused_items':1})
        self.assertEqual([q['id'] for q in r.question_reports],[1])

if __name__=='__main__': unittest.main()
