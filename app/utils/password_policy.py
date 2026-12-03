# -*- coding: utf-8 -*-
"""密码安全策略：弱密码拦截 + 复杂度校验。

约定：
- 所有设置密码的入口（管理员建号/编辑、CSV 导入、个人改密、种子脚本）
  最终都经过 ``User.set_password``，因此校验统一放在模型层，避免漏网。
- 开发/演示种子使用 ``validate=False`` 保留历史弱口令，生产环境首次登录
  必须改密；校验开关由 ``PASSWORD_POLICY_ENFORCE`` 控制，测试环境关闭。
- 错误提示以中文为规范源，生成时即按当前语言翻译，避免运行时消息无法被模板层包装。
"""
import re

from flask import current_app

from app.utils.i18n_context import t

# 常见弱口令/默认口令：命中即拒绝（大小写不敏感）
COMMON_WEAK_PASSWORDS = frozenset({
    '123456', '1234567', '12345678', '123456789', '1234567890', '123123',
    '111111', '222222', '333333', '444444', '555555', '666666', '777777',
    '888888', '999999', '000000', '654321', 'abcd1234', 'abc12345',
    'qwerty', 'qwerty123', 'password', 'password123', 'admin', 'admin123',
    'root', 'test', 'test123', 'welcome', 'welcome1', 'letmein', 'iloveyou',
    'factory', 'factory123', 'a123456', 'aa123456', 'abc123', '1q2w3e4r',
})

# 连续字符序列片段（正向/反向），命中 4 位及以上视为弱密码
_SEQUENCES = (
    '0123456789', 'abcdefghijklmnopqrstuvwxyz', 'qwertyuiop', 'asdfghjkl', 'zxcvbnm',
)


class WeakPasswordError(ValueError):
    """弱密码异常：消息可直接 flash 给用户。"""


def _has_sequential_chars(lower: str, min_len: int = 4) -> bool:
    """是否包含连续 4 位以上的数字/字母序列（正序或倒序）。"""
    for seq in _SEQUENCES:
        candidates = (seq, seq[::-1])
        for candidate in candidates:
            for i in range(len(candidate) - min_len + 1):
                if candidate[i:i + min_len] in lower:
                    return True
    return False


def password_strength_errors(raw_password: str, username: str = '', name: str = '',
                             employee_no: str = '') -> list:
    """返回密码不符合策略的原因列表；空列表表示通过。"""
    if not isinstance(raw_password, str) or not raw_password:
        return [t('密码不能为空')]

    errors = []
    min_len = int(current_app.config.get('PASSWORD_MIN_LENGTH', 10)) if current_app else 10
    if len(raw_password) < min_len:
        errors.append(t('密码至少 %s 位') % min_len)
    if len(raw_password) > 128:
        errors.append(t('密码不能超过 128 位'))

    classes = sum(bool(re.search(pattern, raw_password)) for pattern in (
        r'[a-z]', r'[A-Z]', r'\d', r'[^A-Za-z0-9]',
    ))
    if classes < 3:
        errors.append(t('密码需包含大写字母、小写字母、数字、特殊字符中的至少 3 类'))

    lower = raw_password.lower()
    if lower in COMMON_WEAK_PASSWORDS:
        errors.append(t('密码过于常见，请更换'))
    if _has_sequential_chars(lower):
        errors.append(t('密码不能包含连续的数字或字母'))

    # 不允许与公司标识/登录名/姓名/工号等个人信息直接相关
    personal = [str(value).strip().lower() for value in (username, name, employee_no)
                if value and str(value).strip()]
    personal.extend(('admin', 'factory'))
    for token in personal:
        if len(token) >= 3 and token in lower:
            errors.append(t('密码不能包含登录名、姓名、工号或系统名称'))
            break

    if len(set(raw_password)) < 4:
        errors.append(t('密码字符过于重复'))
    return errors


def validate_password(raw_password: str, user=None) -> None:
    """校验密码；不符合策略抛出 ``WeakPasswordError``。"""
    if not current_app or not current_app.config.get('PASSWORD_POLICY_ENFORCE', True):
        return
    username = name = employee_no = ''
    if user is not None:
        username = getattr(user, 'username', '') or ''
        name = getattr(user, 'name', '') or ''
        employee_no = getattr(user, 'employee_no', '') or ''
    errors = password_strength_errors(raw_password, username, name, employee_no)
    if errors:
        raise WeakPasswordError('；'.join(errors))
