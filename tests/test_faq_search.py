# -*- coding: utf-8 -*-
"""FAQ 检索纯函数单测：分词口径、打分加成、阈值、排序、命中理由与热门。"""
import re

from app.services import faq_search_service as svc


class FakeFaq:
    """duck typing 假条目：只提供服务层读取的属性，不依赖 ORM 或 app context。"""

    def __init__(self, faq_id, question, answer='', category='通用', keywords='',
                 sort_weight=50, is_active=True, is_deleted=False, updated_at=None):
        self.id = faq_id
        self.question = question
        self.answer = answer
        self.category = category
        self.keywords = keywords
        self.sort_weight = sort_weight
        self.is_active = is_active
        self.is_deleted = is_deleted
        self.updated_at = faq_id if updated_at is None else updated_at

    def keywords_list(self):
        return [part.strip() for part in re.split(r'[、,，]', self.keywords or '')
                if part.strip()]


def test_normalize_and_tokenize():
    assert svc.normalize(' ＡＢＣ　怎么打卡？') == 'abc怎么打卡'
    assert svc.tokenize('怎么打卡') == ['么打', '打卡']
    assert svc.tokenize('考勤打卡在哪里')[:3] == ['考勤', '勤打', '打卡']
    assert svc.tokenize('的吗呢啊') == []
    assert svc.tokenize('的') == []
    # 归一化按口径去空白，连续英文/数字合并为一个整词 token
    assert svc.tokenize('wo bom 123') == ['wobom123']
    assert svc.tokenize('csrf') == ['csrf']
    assert svc.tokenize('打卡打卡') == ['打卡', '卡打']


def test_sample_queries_hit_expected_item():
    items = [
        FakeFaq(11, '怎么打卡？迟到早退怎么判定？', answer='考勤打卡签到签退，迟到早退判定。',
                keywords='考勤、打卡、迟到、早退'),
        FakeFaq(12, '怎么领料？库存不足怎么办？', answer='领料生成出库单，库存不足先入库。',
                keywords='领料、库存'),
    ]
    for query in ('怎么打卡', '考勤打卡在哪里', '迟到怎么算'):
        results = svc.search(query, items, top_n=5)
        assert results, query
        assert results[0]['id'] == 11, query
        assert results[0]['score'] >= svc.MIN_SCORE, query


def test_no_hit_returns_empty():
    items = [FakeFaq(21, '怎么打卡？', answer='考勤打卡签到签退', keywords='考勤、打卡')]
    assert svc.search('今天天气', items) == []


def test_exact_bonus_takes_max_not_sum():
    item = FakeFaq(31, question='abcd', keywords='abc', answer='')
    row = svc.score_item('abc', svc.tokenize('abc'), item)
    # 基础分 0.3（仅关键词覆盖）+ 整串包含取 max 0.15 + 关键词整串命中 0.10
    assert row['score'] == 0.55


def test_equal_question_bonus_is_not_stacked():
    item = FakeFaq(41, question='怎么打卡', keywords='无关', answer='无关')
    row = svc.score_item('怎么打卡', svc.tokenize('怎么打卡'), item)
    # 0.15 与 0.30 取最大 0.30：0.5 + 0.30 = 0.80
    assert row['score'] == 0.8


def test_sort_weight_only_affects_order():
    low = FakeFaq(51, '怎么打卡？', answer='考勤打卡', keywords='考勤', sort_weight=10)
    high = FakeFaq(52, '怎么打卡？', answer='考勤打卡', keywords='考勤', sort_weight=90)
    rows = svc.search('怎么打卡', [low, high])
    assert [row['id'] for row in rows] == [52, 51]
    assert rows[0]['score'] == rows[1]['score']
    same_score = svc.score_item(
        '怎么打卡', svc.tokenize('怎么打卡'),
        FakeFaq(51, '怎么打卡？', answer='考勤打卡', keywords='考勤', sort_weight=99))
    assert same_score['score'] == rows[1]['score']


def test_same_score_order_by_id():
    first = FakeFaq(61, '怎么打卡？', answer='考勤打卡', keywords='考勤', sort_weight=50)
    second = FakeFaq(62, '怎么打卡？', answer='考勤打卡', keywords='考勤', sort_weight=50)
    rows = svc.search('怎么打卡', [second, first])
    assert [row['id'] for row in rows] == [61, 62]


def test_matched_fields_follow_query_order():
    item = FakeFaq(71, '打卡考勤', answer='考勤打卡请签到', keywords='考勤、打卡')
    row = svc.score_item('考勤打卡', svc.tokenize('考勤打卡'), item)
    assert row['matched']['question'] == ['考勤', '打卡']
    assert row['matched']['keywords'] == ['考勤', '勤打', '打卡']
    assert row['matched']['answer'] == ['考勤', '勤打', '打卡']


def test_top_n_cap_and_default():
    items = [
        FakeFaq(80 + index, '怎么打卡？', answer='考勤打卡', keywords='考勤',
                sort_weight=index)
        for index in range(1, 13)
    ]
    assert len(svc.search('怎么打卡', items, top_n=99)) == 10
    assert len(svc.search('怎么打卡', items)) == 5
    assert len(svc.search('怎么打卡', items, top_n=2)) == 2


def test_inactive_and_deleted_are_excluded():
    active = FakeFaq(101, '怎么打卡？', answer='考勤打卡', keywords='考勤')
    inactive = FakeFaq(102, '怎么打卡？', answer='考勤打卡', keywords='考勤',
                       is_active=False)
    deleted = FakeFaq(103, '怎么打卡？', answer='考勤打卡', keywords='考勤',
                      is_deleted=True)
    rows = svc.search('怎么打卡', [active, inactive, deleted])
    assert [row['id'] for row in rows] == [101]


def test_get_hot_order_and_active_filter():
    items = [
        FakeFaq(111, '低权重', sort_weight=50),
        FakeFaq(112, '高权重小号', sort_weight=90),
        FakeFaq(113, '高权重大号', sort_weight=90),
        FakeFaq(114, '停用条目', sort_weight=100, is_active=False),
    ]
    hot = svc.get_hot(items, 3)
    assert [row['id'] for row in hot] == [112, 113, 111]
    assert hot[0]['category'] == '通用'


def test_cached_tokens_invalidate_on_updated_at():
    item = FakeFaq(121, '怎么打卡', updated_at=1)
    assert svc.cached_tokens(item)[0] == ['么打', '打卡']
    item.question = '库存盘点'
    assert svc.cached_tokens(item)[0] == ['么打', '打卡']
    item.updated_at = 2
    assert svc.cached_tokens(item)[0] == ['库存', '存盘', '盘点']
