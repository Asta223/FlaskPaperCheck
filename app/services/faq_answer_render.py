"""FAQ 答案中的动态占位符渲染。

知识库条目以纯文本存储；涉及考勤班次等后台可配置参数的句子用占位符保存，
展示时替换为当前配置值，避免改一次参数就要手工改多条 FAQ。
"""
import re

_PLACEHOLDER_RE = re.compile(
    r'\{(SHIFT_START|SHIFT_END|LATE_CUTOFF|EARLY_CUTOFF|LATE_GRACE_MIN|EARLY_GRACE_MIN'
    r'|NIGHT_SHIFT_START|NIGHT_SHIFT_END|NIGHT_LATE_CUTOFF)\}')


def render_answer(text: str) -> str:
    """把答案里的班次占位符替换为当前生效值；无占位符时原样返回。"""
    if not text or '{' not in text:
        return text
    from app.services.attendance_config_service import rule_values
    values = {key: str(value) for key, value in rule_values().items()}
    return _PLACEHOLDER_RE.sub(lambda match: values.get(match.group(1), match.group(0)), text)
