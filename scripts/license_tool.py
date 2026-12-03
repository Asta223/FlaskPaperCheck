# -*- coding: utf-8 -*-
"""软件授权签发/续期工具（实施方离线使用，不访问客户数据库）。

用法示例：
    python scripts/license_tool.py machine-code
    # 一次性结清：永久授权
    python scripts/license_tool.py issue --type perpetual --customer "某某工厂" \
        --fingerprint <机器码> --payment-mode one_time --total-amount 28000 -o perpetual.json
    # 分期付款：先签 30 天按月授权
    python scripts/license_tool.py issue --type monthly --customer "某某工厂" \
        --fingerprint <机器码> --days 30 --payment-mode installment \
        --total-amount 28000 -o monthly.json
    # 续期：基于原许可延长 30 天
    python scripts/license_tool.py renew --file monthly.json --days 30 -o renewed.json
    # 校验文件
    python scripts/license_tool.py verify --file renewed.json
"""
import argparse
import json
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.license_service import (LicenseError, build_license_file,  # noqa: E402
                                          machine_fingerprint, make_signature,
                                          verify_license_file)


def _write(data, path):
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    print('已生成许可文件：%s' % path)


def _read(path):
    with open(path, 'r', encoding='utf-8-sig') as fh:
        return json.load(fh)


def cmd_machine_code(_args):
    print(machine_fingerprint())


def cmd_issue(args):
    data = build_license_file(
        customer_name=args.customer,
        license_type=args.type,
        fingerprint=args.fingerprint or machine_fingerprint(),
        days=args.days,
        license_no=args.license_no or '',
        modules=args.modules or '',
        max_users=args.max_users,
        payment_mode=args.payment_mode,
        total_amount=args.total_amount,
    )
    _write({'payload': {k: v for k, v in data.items() if k != 'signature'},
            'signature': data['signature']}, args.output)


def cmd_renew(args):
    source = _read(args.file)
    payload = verify_license_file(source)
    # 续期只延长到期日，不重新发整套系统、不动业务数据
    if payload['license_type'] != 'monthly':
        raise LicenseError('只有按月授权支持续期；永久授权无需续期')
    start = date.today()
    payload['issue_date'] = start.isoformat()
    payload['expire_date'] = (start + timedelta(days=args.days)).isoformat()
    payload['signature'] = make_signature(payload)
    _write({'payload': {k: v for k, v in payload.items() if k != 'signature'},
            'signature': payload['signature']}, args.output)


def cmd_verify(args):
    source = _read(args.file)
    payload = verify_license_file(source)
    print('许可校验通过')
    print('  编号   : %s' % payload['license_no'])
    print('  客户   : %s' % payload['customer_name'])
    print('  类型   : %s' % ('永久授权' if payload['license_type'] == 'perpetual'
                             else '按月授权'))
    print('  到期   : %s' % (payload['expire_date'] or '永久有效'))
    print('  机器码 : %s' % payload['fingerprint'])


def main():
    parser = argparse.ArgumentParser(description='工厂管理系统 License 签发工具')
    sub = parser.add_subparsers(dest='command', required=True)

    sub.add_parser('machine-code', help='打印本机机器码').set_defaults(func=cmd_machine_code)

    issue = sub.add_parser('issue', help='签发许可文件')
    issue.add_argument('--type', choices=('perpetual', 'monthly'), default='monthly')
    issue.add_argument('--customer', required=True, help='被授权客户名称')
    issue.add_argument('--fingerprint', default='', help='目标服务器机器码，默认本机')
    issue.add_argument('--days', type=int, default=30, help='按月授权天数，永久授权忽略')
    issue.add_argument('--license-no', default='')
    issue.add_argument('--modules', default='', help='授权模块清单，逗号分隔；空=全部')
    issue.add_argument('--max-users', type=int, default=200)
    issue.add_argument('--payment-mode', choices=('one_time', 'installment'), default='one_time')
    issue.add_argument('--total-amount', type=float, default=0)
    issue.add_argument('-o', '--output', required=True)
    issue.set_defaults(func=cmd_issue)

    renew = sub.add_parser('renew', help='按月授权续期')
    renew.add_argument('--file', required=True)
    renew.add_argument('--days', type=int, default=30)
    renew.add_argument('-o', '--output', required=True)
    renew.set_defaults(func=cmd_renew)

    verify = sub.add_parser('verify', help='校验许可文件')
    verify.add_argument('--file', required=True)
    verify.set_defaults(func=cmd_verify)

    args = parser.parse_args()
    try:
        args.func(args)
    except (LicenseError, OSError, ValueError, json.JSONDecodeError) as exc:
        raise SystemExit('[错误] %s' % exc)


if __name__ == '__main__':
    main()
