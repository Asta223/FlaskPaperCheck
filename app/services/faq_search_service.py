"""FAQ 本地检索服务：归一化、分词、字段覆盖打分、排序与热门条目。

设计约束：
- 全部为模块级纯函数，显式传参；不 import 任何 app.models；
- 条目属性一律通过 getattr 读取，duck typing，脱离 Flask app context 可直接单测；
- 进程内 token 缓存以 (id, updated_at) 为键，编辑条目后 updated_at 变化自然失效。
"""
import re
import unicodedata

MIN_SCORE = 0.12
FIELD_WEIGHTS = {'question': 0.5, 'keywords': 0.3, 'answer': 0.2}
STOPWORDS = {
    '怎么', '如何', '什么', '请问', '一下', '可以', '是否', '这个', '那个',
    '我', '你', '的', '了', '吗', '呢', '啊',
}
STOP_CHARS = set(''.join(STOPWORDS))
FALLBACK_TEXT = ('抱歉，知识库暂未收录该问题。建议：①换一种说法或输入关键词'
                 '（如「迟到」「领料」）；②联系管理员补充；③前往对应业务模块查看。')

_NON_WORD_RE = re.compile(r'[^\w\u4e00-\u9fff]+')
_TOKEN_RE = re.compile(r'[a-z0-9]+|[\u4e00-\u9fff]+')
_KEYWORD_SPLIT_RE = re.compile(r'[、,，]')
_TOKEN_CACHE = {}


def normalize(text: str) -> str:
    """NFKC 归一化 + 转小写 + 去标点空白。"""
    if not text:
        return ''
    value = unicodedata.normalize('NFKC', str(text)).lower()
    return _NON_WORD_RE.sub('', value)


def tokenize(text: str) -> list:
    """中文按相邻 2 字切分（长度 1 保留单字），英文数字按整词切分。

    按文本出现顺序去重；停用词拆单字后，两字均在停用字符集的 bigram 过滤，
    单字 token 命中停用字符集亦过滤。
    """
    normalized = normalize(text)
    raw_tokens = []
    for match in _TOKEN_RE.finditer(normalized):
        chunk = match.group(0)
        if chunk[0].isdigit() or 'a' <= chunk[0] <= 'z':
            raw_tokens.append(chunk)
            continue
        if len(chunk) == 1:
            raw_tokens.append(chunk)
            continue
        raw_tokens.extend(chunk[index:index + 2] for index in range(len(chunk) - 1))

    result = []
    seen = set()
    for token in raw_tokens:
        if token in seen:
            continue
        seen.add(token)
        if len(token) == 1 and token in STOP_CHARS:
            continue
        if len(token) == 2 and token[0] in STOP_CHARS and token[1] in STOP_CHARS:
            continue
        result.append(token)
    return result


def coverage(q_tokens: list, f_tokens: list) -> float:
    """问句 token 在字段 token 中的覆盖率；问句为空返回 0.0。"""
    if not q_tokens:
        return 0.0
    return len(set(q_tokens) & set(f_tokens)) / len(q_tokens)


def _as_int(value, default: int = 0) -> int:
    """把外部传入的排序键安全转成整数。"""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _attr_text(item, name: str) -> str:
    """duck typing 读取条目文本字段，空值统一为空串。"""
    value = getattr(item, name, '') or ''
    return str(value)


def _keyword_list(item) -> list:
    """优先调用条目的 keywords_list()，否则从 keywords 字符串拆分。"""
    getter = getattr(item, 'keywords_list', None)
    values = getter() if callable(getter) else _KEYWORD_SPLIT_RE.split(
        _attr_text(item, 'keywords'))
    result = []
    for value in values or []:
        keyword = str(value).strip()
        if keyword:
            result.append(keyword)
    return result


def cached_tokens(item) -> tuple:
    """返回 (问句 token, 关键词 token, 答案 token)，进程内按 (id, updated_at) 缓存。"""
    item_id = getattr(item, 'id', None)
    updated_at = getattr(item, 'updated_at', None)
    key = (item_id, updated_at)
    cacheable = item_id is not None and updated_at is not None
    if cacheable and key in _TOKEN_CACHE:
        return _TOKEN_CACHE[key]
    tokens = (
        tokenize(_attr_text(item, 'question')),
        tokenize(_attr_text(item, 'keywords')),
        tokenize(_attr_text(item, 'answer')),
    )
    if cacheable:
        _TOKEN_CACHE[key] = tokens
    return tokens


def _matched_tokens(q_tokens: list, f_tokens: list) -> list:
    """交集 token 去重，保持问句中的出现顺序。"""
    token_set = set(f_tokens)
    seen = set()
    matched = []
    for token in q_tokens:
        if token in token_set and token not in seen:
            seen.add(token)
            matched.append(token)
    return matched


def score_item(query: str, q_tokens: list, item) -> dict:
    """对单条目打分，返回展示所需字段与命中理由。"""
    normalized_query = normalize(query)
    question_tokens, keyword_tokens, answer_tokens = cached_tokens(item)
    base = (
        FIELD_WEIGHTS['question'] * coverage(q_tokens, question_tokens)
        + FIELD_WEIGHTS['keywords'] * coverage(q_tokens, keyword_tokens)
        + FIELD_WEIGHTS['answer'] * coverage(q_tokens, answer_tokens)
    )

    question_normalized = normalize(_attr_text(item, 'question'))
    keywords_normalized = normalize(_attr_text(item, 'keywords'))
    exact = []
    if normalized_query:
        if normalized_query in question_normalized:
            exact.append(0.15)
        if normalized_query == question_normalized:
            exact.append(0.30)
        if keywords_normalized and normalized_query in keywords_normalized:
            exact.append(0.10)
    bonus = max(exact) if exact else 0.0
    if normalized_query and any(
            normalize(keyword) in normalized_query
            for keyword in _keyword_list(item) if normalize(keyword)):
        bonus += 0.10

    score = min(1.0, round(base + bonus, 4))
    return {
        'id': _as_int(getattr(item, 'id', 0), 0),
        'question': _attr_text(item, 'question'),
        'answer': _attr_text(item, 'answer'),
        'category': _attr_text(item, 'category'),
        'score': score,
        'matched': {
            'question': _matched_tokens(q_tokens, question_tokens),
            'keywords': _matched_tokens(q_tokens, keyword_tokens),
            'answer': _matched_tokens(q_tokens, answer_tokens),
        },
        'sort_weight': _as_int(getattr(item, 'sort_weight', 50), 50),
    }


def search(query: str, items, top_n: int = 5) -> list:
    """按相关度取 Top-N：过滤停用/软删与低分，按分数、权重、id 稳定排序。"""
    try:
        limit = int(top_n)
    except (TypeError, ValueError):
        limit = 5
    limit = max(1, min(limit, 10))
    q_tokens = tokenize(query)
    scored = []
    for item in items or []:
        if not getattr(item, 'is_active', True):
            continue
        if getattr(item, 'is_deleted', False):
            continue
        row = score_item(query, q_tokens, item)
        if row['score'] >= MIN_SCORE:
            scored.append(row)
    scored.sort(key=lambda row: (-row['score'], -row['sort_weight'], row['id']))
    return scored[:limit]


def get_hot(items, limit: int = 8) -> list:
    """热门条目：按 sort_weight 降序、id 升序取前 N 条。"""
    try:
        cap = max(0, int(limit))
    except (TypeError, ValueError):
        cap = 8
    rows = [
        item for item in items or []
        if getattr(item, 'is_active', True) and not getattr(item, 'is_deleted', False)
    ]
    rows.sort(key=lambda item: (
        -_as_int(getattr(item, 'sort_weight', 50), 50),
        _as_int(getattr(item, 'id', 0), 0),
    ))
    return [
        {
            'id': _as_int(getattr(item, 'id', 0), 0),
            'question': _attr_text(item, 'question'),
            'category': _attr_text(item, 'category'),
        }
        for item in rows[:cap]
    ]
