# -*- coding: utf-8 -*-
"""软件授权服务：签发/校验/导入/续期/结清换永久 + 到期只读降级判定。

许可文件是带 HMAC-SHA256 签名的 JSON，完全离线校验，不访问外网。
永久授权不设到期日；按月授权到期后系统进入只读模式（可查、可导出、可打印，
禁止新增/编辑/确认），业务数据永不因授权到期被锁定或删除。
"""
import hashlib
import hmac
import json
import os
import platform
import socket
import uuid
from datetime import date, timedelta

from flask import current_app

from app import db
from app.models.license import LicenseRecord, LicensePayment
from app.utils.i18n_context import t
from app.utils.time_utils import now

# 参与签名的字段（顺序无关，json sort_keys 后统一计算）
PAYLOAD_FIELDS = (
    'license_no', 'customer_name', 'license_type', 'fingerprint',
    'issue_date', 'expire_date', 'modules', 'max_users',
    'payment_mode', 'total_amount',
)


class LicenseError(ValueError):
    """许可文件无效。"""


def signing_key() -> str:
    """签名密钥：优先独立环境变量，否则由 SECRET_KEY 派生。"""
    explicit = os.environ.get('LICENSE_SIGNING_KEY')
    if explicit:
        return explicit
    try:
        secret = current_app.config.get('SECRET_KEY')
    except RuntimeError:
        from config import Config
        secret = Config.SECRET_KEY
    return hashlib.sha256(('%s::factory-license' % secret).encode('utf-8')).hexdigest()


def stable_machine_id() -> str:
    """稳定的机器标识：Windows 用 MAC；Linux 优先 /etc/machine-id。

    部分 Linux/WSL 环境下 uuid.getnode() 每次进程启动都会返回随机 MAC，
    直接用它会导致机器码漂移、许可失效，因此 Linux 改读系统 machine-id。
    """
    if os.name != 'nt':
        for path in ('/etc/machine-id', '/var/lib/dbus/machine-id'):
            try:
                with open(path, 'r', encoding='ascii') as handle:
                    value = handle.read().strip()
                if value:
                    return value
            except OSError:
                continue
        try:
            for interface in sorted(os.listdir('/sys/class/net')):
                if interface == 'lo':
                    continue
                with open('/sys/class/net/%s/address' % interface,
                          'r', encoding='ascii') as handle:
                    mac = handle.read().strip()
                if mac and mac != '00:00:00:00:00:00':
                    return mac
        except OSError:
            pass
    return '%016x' % uuid.getnode()


def machine_fingerprint() -> str:
    """服务器机器码：稳定机器标识 + 主机名 + 平台标识的摘要。"""
    node = stable_machine_id()
    # Linux 内核升级不应让既有许可失效，因此不带内核版本。
    platform_tag = (platform.platform() if os.name == 'nt'
                    else '%s-%s' % (platform.system(), platform.machine()))
    raw = '%s|%s|%s|%s' % (node, socket.gethostname(),
                           platform_tag, platform.node())
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16].upper()


def _normalize(value):
    """JSON 可序列化归一化：日期转 ISO 字符串。"""
    if isinstance(value, (date,)) and not isinstance(value, str):
        return value.isoformat()
    return value


def make_signature(payload: dict) -> str:
    """对许可载荷计算 HMAC-SHA256 签名。"""
    normalized = {key: _normalize(payload.get(key)) for key in PAYLOAD_FIELDS}
    body = json.dumps(normalized, sort_keys=True, ensure_ascii=False).encode('utf-8')
    return hmac.new(signing_key().encode('utf-8'), body, hashlib.sha256).hexdigest()


def build_license_file(customer_name: str, license_type: str, fingerprint: str,
                       days: int = 30, license_no: str = '',
                       modules: str = '', max_users: int = 200,
                       payment_mode: str = 'one_time', total_amount: float = 0,
                       issue_date: date = None) -> dict:
    """构造许可文件字典（含 payload 与 signature），供签发工具落盘。"""
    if license_type not in ('perpetual', 'monthly'):
        raise LicenseError(t('授权类型只能是 perpetual 或 monthly'))
    if payment_mode not in ('one_time', 'installment'):
        raise LicenseError(t('付款方式只能是 one_time 或 installment'))
    start = issue_date or date.today()
    payload = {
        'license_no': license_no or ('FL-%s-%s' % (
            start.strftime('%Y%m%d'), uuid.uuid4().hex[:8].upper())),
        'customer_name': customer_name,
        'license_type': license_type,
        'fingerprint': fingerprint.upper(),
        'issue_date': start.isoformat(),
        'expire_date': None if license_type == 'perpetual'
                       else (start + timedelta(days=int(days))).isoformat(),
        'modules': modules or '',
        'max_users': int(max_users),
        'payment_mode': payment_mode,
        'total_amount': float(total_amount or 0),
    }
    payload['signature'] = make_signature(payload)
    return payload


def verify_license_file(data: dict, expected_fingerprint: str = '') -> dict:
    """校验许可文件签名与机器码；返回归一化 payload。"""
    if not isinstance(data, dict) or not data.get('payload') or not data.get('signature'):
        raise LicenseError(t('许可文件格式不正确'))
    payload = dict(data['payload'])
    signature = data['signature']
    if make_signature(payload) != signature:
        raise LicenseError(t('许可文件签名校验失败，请联系实施方重新签发'))
    missing = [key for key in PAYLOAD_FIELDS if key not in payload]
    if missing:
        raise LicenseError(t('许可文件缺少字段：%s') % ', '.join(missing))
    if payload['license_type'] not in ('perpetual', 'monthly'):
        raise LicenseError(t('许可文件授权类型无效'))
    fp = str(payload['fingerprint']).upper()
    expected = expected_fingerprint or machine_fingerprint()
    if fp != expected.upper():
        raise LicenseError(t('机器码不匹配：本许可绑定 %s，当前服务器 %s') % (fp, expected))
    return payload


def _to_date(value):
    return date.fromisoformat(value) if value else None


def current_license():
    """当前生效许可（只保留一条 active）。"""
    return (LicenseRecord.query.filter_by(status='active')
            .order_by(LicenseRecord.id.desc()).first())


def import_license(data: dict, operator_id=None) -> LicenseRecord:
    """校验并导入许可文件；旧 active 许可置为 superseded。"""
    payload = verify_license_file(data)
    old = current_license()
    if old:
        old.status = 'superseded'
    expire = _to_date(payload['expire_date'])
    # 到期与否由 current_status() 按日期实时判定；状态字段只标记是否被替换/失效，
    # 这样到期许可能继续在后台展示与续期，不会被当成「未导入」。
    status = 'active'
    duplicate = LicenseRecord.query.filter_by(license_no=payload['license_no']).first()
    if duplicate:
        # 重放同一许可：恢复为 active，不重复插入
        duplicate.status = status
        rec = duplicate
    else:
        rec = LicenseRecord(
            license_no=payload['license_no'],
            customer_name=payload['customer_name'],
            license_type=payload['license_type'],
            fingerprint=payload['fingerprint'],
            issue_date=_to_date(payload['issue_date']),
            expire_date=expire,
            modules=payload['modules'] or '',
            max_users=int(payload['max_users'] or 200),
            payment_mode=payload['payment_mode'],
            total_amount=float(payload['total_amount'] or 0),
            paid_amount=float(payload['total_amount'] or 0)
                        if payload['payment_mode'] == 'one_time' else 0,
            status=status,
            signature=data['signature'],
            max_seen_date=date.today(),
        )
        db.session.add(rec)
    from app.services.log_service import log_operation
    log_operation(module='license', action='import', target_type='license',
                  target_id=rec.id if rec.id else None,
                  summary='导入%s：%s' % (
                      LicenseRecord.TYPE_LABELS.get(rec.license_type, rec.license_type),
                      rec.license_no),
                  operator_id=operator_id)
    db.session.commit()
    return rec


def current_status() -> dict:
    """返回当前授权状态：是否只读、剩余天数与原因。"""
    enforced = bool(current_app.config.get('LICENSE_ENFORCE', False))
    fp = machine_fingerprint()
    result = {
        'enforced': enforced, 'fingerprint': fp,
        'license': None, 'days_left': None, 'read_only': False, 'reason': '',
    }
    if not enforced:
        result['reason'] = t('未启用强制授权（开发/演示模式）')
        return result
    rec = current_license()
    if rec is None:
        result.update(read_only=True, reason=t('未导入许可文件，系统处于只读模式'))
        return result
    result['license'] = rec
    # 签名与机器码二次校验，防止数据库被直接改写
    payload = {key: getattr(rec, key) for key in PAYLOAD_FIELDS}
    if make_signature(payload) != rec.signature or rec.fingerprint.upper() != fp:
        result.update(read_only=True, reason=t('许可文件校验失败，请联系实施方'))
        return result
    today = date.today()
    if rec.max_seen_date and today < rec.max_seen_date:
        result.update(read_only=True, reason=t('检测到系统时间回拨，授权校验暂停'))
        return result
    if rec.license_type == 'perpetual':
        result['reason'] = t('永久授权生效中')
        return result
    if rec.expire_date is None or rec.expire_date < today:
        result.update(read_only=True, reason=t('按月授权已到期，续期后恢复写入'))
        return result
    result['days_left'] = (rec.expire_date - today).days
    result['reason'] = t('按月授权生效中')
    return result


def refresh_max_seen_date() -> None:
    """推进「已见最大日期」，防止改系统时间续命。"""
    try:
        rec = current_license()
        if rec is None:
            return
        today = date.today()
        if rec.max_seen_date is None or today > rec.max_seen_date:
            rec.max_seen_date = today
            db.session.commit()
    except Exception:
        db.session.rollback()


def record_payment(license_id: int, period: str, amount: float,
                   operator_id=None, remark: str = '') -> LicensePayment:
    """登记一期付款；只有分期授权的许可可登记。"""
    rec = db.session.get(LicenseRecord, license_id)
    if rec is None or rec.status != 'active':
        raise LicenseError(t('只能对当前生效的授权登记付款'))
    if rec.payment_mode != 'installment':
        raise LicenseError(t('一次性买断的授权无需分期付款'))
    if not period or amount <= 0:
        raise LicenseError(t('付款期间与金额必须有效'))
    payment = LicensePayment(license_id=rec.id, period=period.strip(),
                             amount=float(amount), operator_id=operator_id,
                             remark=(remark or '').strip())
    db.session.add(payment)
    rec.paid_amount = float(rec.paid_amount or 0) + float(amount)
    from app.services.log_service import log_operation
    log_operation(module='license', action='payment', target_type='license',
                  target_id=rec.id,
                  summary='%s 第 %s 期付款 ¥%s' % (rec.license_no, period, amount),
                  operator_id=operator_id)
    db.session.commit()
    return payment


def convert_to_perpetual(operator_id=None) -> LicenseRecord:
    """结清后把按月授权替换为永久授权（同一机器码，不重置业务数据）。"""
    rec = current_license()
    if rec is None or rec.status != 'active':
        raise LicenseError(t('没有生效中的授权'))
    if rec.license_type != 'monthly':
        raise LicenseError(t('当前已是永久授权'))
    if rec.payment_mode != 'installment' or rec.total_amount <= 0:
        raise LicenseError(t('仅分期付款授权支持结清换永久'))
    if float(rec.paid_amount or 0) + 0.001 < float(rec.total_amount):
        raise LicenseError(t('尚未结清，剩余 ¥%.2f') % (
            float(rec.total_amount) - float(rec.paid_amount or 0)))
    payload = {
        'license_no': 'FL-PERP-%s' % uuid.uuid4().hex[:10].upper(),
        'customer_name': rec.customer_name,
        'license_type': 'perpetual',
        'fingerprint': rec.fingerprint,
        'issue_date': date.today().isoformat(),
        'expire_date': None,
        'modules': rec.modules,
        'max_users': rec.max_users,
        'payment_mode': 'one_time',
        'total_amount': float(rec.total_amount),
    }
    payload['signature'] = make_signature(payload)
    return import_license({'payload': payload, 'signature': payload['signature']},
                          operator_id=operator_id)
