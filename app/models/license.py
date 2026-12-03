# -*- coding: utf-8 -*-
"""软件授权模型：永久买断 / 按月授权 + 分期付款流水。

授权只约束「使用权」，不锁业务数据：到期降级为只读，数据始终可查询与导出。
"""
from app import db
from app.utils.time_utils import now


class LicenseRecord(db.Model):
    """当前生效的软件许可。新许可导入后旧许可置为 superseded 保留审计。"""

    __tablename__ = 'license_records'

    TYPE_LABELS = {'perpetual': '永久授权', 'monthly': '按月授权'}
    STATUS_LABELS = {'active': '生效中', 'expired': '已到期', 'superseded': '已被替换',
                     'invalid': '校验失败'}
    PAYMENT_LABELS = {'one_time': '一次性结清', 'installment': '分期付款'}

    id = db.Column(db.Integer, primary_key=True)
    license_no = db.Column(db.String(64), nullable=False, unique=True, comment='许可证编号')
    customer_name = db.Column(db.String(128), nullable=False, comment='被授权客户')
    license_type = db.Column(db.String(16), nullable=False, default='monthly',
                             comment='perpetual=永久买断 monthly=按月授权')
    fingerprint = db.Column(db.String(64), nullable=False, comment='绑定服务器机器码')
    issue_date = db.Column(db.Date, nullable=False, comment='签发日期')
    expire_date = db.Column(db.Date, nullable=True, comment='到期日期；永久授权为空')
    modules = db.Column(db.String(500), nullable=False, default='',
                        comment='授权模块清单（逗号分隔，空=全部）')
    max_users = db.Column(db.Integer, nullable=False, default=200, comment='授权最大并发用户数')
    payment_mode = db.Column(db.String(16), nullable=False, default='one_time',
                             comment='one_time/installment')
    total_amount = db.Column(db.Float, nullable=False, default=0, comment='合同总额')
    paid_amount = db.Column(db.Float, nullable=False, default=0, comment='已收金额')
    status = db.Column(db.String(16), nullable=False, default='active', comment='授权状态')
    signature = db.Column(db.String(128), nullable=False, comment='许可文件签名')
    max_seen_date = db.Column(db.Date, nullable=True, comment='已见最大日期，防时钟回拨')
    remark = db.Column(db.String(500), nullable=False, default='', comment='备注')
    created_at = db.Column(db.DateTime, nullable=False, default=now)

    payments = db.relationship('LicensePayment', backref='license', lazy='select')

    @property
    def type_label(self):
        return self.TYPE_LABELS.get(self.license_type, self.license_type)

    @property
    def status_label(self):
        return self.STATUS_LABELS.get(self.status, self.status)

    def __repr__(self):
        return '<License %s %s>' % (self.license_no, self.license_type)


class LicensePayment(db.Model):
    """分期付款流水：结清后可把按月授权替换为永久授权。"""

    __tablename__ = 'license_payments'

    id = db.Column(db.Integer, primary_key=True)
    license_id = db.Column(db.Integer, db.ForeignKey('license_records.id'), nullable=False)
    period = db.Column(db.String(16), nullable=False, comment='付款所属期，如 2026-12')
    amount = db.Column(db.Float, nullable=False, comment='本次金额')
    paid_at = db.Column(db.DateTime, nullable=False, default=now)
    operator_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    remark = db.Column(db.String(200), nullable=False, default='')

    def __repr__(self):
        return '<LicensePayment %s %s>' % (self.period, self.amount)
