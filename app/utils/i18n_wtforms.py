"""WTForms 展示文案的运行时翻译。

表单 label 与提交按钮的中文由 Python 侧生成，Jinja 编译期看不到文本，
因此这里把 Label.text 改成「读取时翻译」的 property，并 patch Label.__call__
与 SubmitInput.__call__，覆盖模板里两种常见写法：

- {{ form.xxx.label }}      -> Label.__call__ / __str__
- {{ form.xxx.label.text }} -> Label.text property

t() 在默认语言 zh 或无请求上下文时原样返回，因此既有测试与后台任务不受影响。
"""
from wtforms.fields.core import Field, Label
from wtforms.widgets.core import SubmitInput, Select

_original_label_call = Label.__call__
_original_submit_call = SubmitInput.__call__
_original_select_call = Select.__call__
_original_gettext = Field.gettext
_original_validate = Field.validate
_patched = False

# WTForms 内置校验器默认消息（英文）→ 中文源文案；经 t() 后再按当前语言翻译。
# 这样中文界面显示中文提示，切到英/日/韩时走同一套字典，全站表单统一生效。
_VALIDATION_MESSAGES = {
    'This field is required.': '此项为必填',
    'Invalid input.': '输入无效',
    'Invalid email address.': '邮箱地址无效',
    'Invalid IP address.': 'IP 地址无效',
    'Invalid URL.': 'URL 无效',
    'Invalid value, must be one of: %(values)s.': '值无效，必须是以下之一：%(values)s',
    'Number must be at least %(min)s.': '数值不能小于 %(min)s',
    'Number must be at most %(max)s.': '数值不能大于 %(max)s',
    'Number must be between %(min)s and %(max)s.': '数值必须在 %(min)s 与 %(max)s 之间',
    'Field must be equal to %(other_name)s.': '必须与 %(other_name)s 一致',
    'Field must not be equal to %(other_name)s.': '不能与 %(other_name)s 一致',
}


def _translated_gettext(self, string):
    """把 WTForms 内置英文消息翻成当前语言（占位符留给 validator 格式化）。"""
    from app.utils.i18n_context import t
    cn = _VALIDATION_MESSAGES.get(string)
    if cn is not None:
        return t(cn)
    # 未收录的内置消息原样返回，交给 validate 层兜底
    return string


def _translated_validate(self, form, extra_validators=()):
    """校验后统一翻译错误提示（含自定义 message，它们不走 gettext）。"""
    result = _original_validate(self, form, extra_validators)
    if self.errors:
        from app.utils.i18n_context import t
        self.errors = [t(e) for e in self.errors]
    return result


def _get_label_text(self):
    from app.utils.i18n_context import t
    return t(self._i18n_text)


def _set_label_text(self, value):
    self._i18n_text = value


def _translated_label_call(self, text=None, **kwargs):
    from app.utils.i18n_context import t
    display = t(text) if text is not None else self.text
    return _original_label_call(self, display, **kwargs)


def _translated_submit_call(self, field, **kwargs):
    from app.utils.i18n_context import t
    kwargs.setdefault('value', t(field.label.text))
    return _original_submit_call(self, field, **kwargs)


def _translated_select_call(self, field, **kwargs):
    """翻译 SelectField 的每个 option（枚举用 t()，配置主数据用整条精确匹配）。"""
    from app.services.config_i18n import config_text
    from app.utils.i18n_context import t

    def display(text):
        text = str(text)
        # 配置值（部门/仓库/单位/工序等）先按整条查字典，避免短词把名称拆开
        localized = config_text(text)
        return localized if localized != text else t(text)

    # 临时把 iter_choices/iter_groups 产出的 label 经上述规则翻译
    original_iter_choices = field.iter_choices
    original_iter_groups = field.iter_groups

    def translated_iter_choices():
        for value, label, selected, render_kw in original_iter_choices():
            yield value, display(label), selected, render_kw

    def translated_iter_groups():
        for group, choices in original_iter_groups():
            new_choices = [(v, display(lbl), sel, kw) for v, lbl, sel, kw in choices]
            yield display(group), new_choices

    field.iter_choices = translated_iter_choices
    field.iter_groups = translated_iter_groups
    try:
        return _original_select_call(self, field, **kwargs)
    finally:
        field.iter_choices = original_iter_choices
        field.iter_groups = original_iter_groups


def patch_wtforms_i18n():
    """幂等地安装翻译补丁（应用工厂调用一次）。"""
    global _patched
    if _patched:
        return
    Label.text = property(_get_label_text, _set_label_text)
    Label.__call__ = _translated_label_call
    SubmitInput.__call__ = _translated_submit_call
    Select.__call__ = _translated_select_call
    Field.gettext = _translated_gettext
    Field.validate = _translated_validate
    _patched = True
