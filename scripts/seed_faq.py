# -*- coding: utf-8 -*-
"""帮助中心 FAQ 种子脚本（按问题幂等，不覆盖管理员后续编辑）。

问答数据统一来自 app.services.faq_handbook，与帮助中心后台的
「一键导入操作手册」共用同一份内容，避免两处重复维护。
首次部署在基础种子之后单独执行，也可直接在后台点按钮导入。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app, db  # noqa: E402
from app.models.help import FaqItem  # noqa: E402
from app.services.faq_handbook import HANDBOOK_ITEMS, import_handbook  # noqa: E402


def seed_faq_items() -> tuple:
    """兼容旧调用名：实际委托给手册导入服务。"""
    return import_handbook()


def main() -> None:
    """在应用上下文中导入手册并打印新增与跳过数量。"""
    application = create_app()
    with application.app_context():
        created, skipped = import_handbook()
        print('FAQ 手册导入完成：新增 %d 条，跳过 %d 条（现共 %d 条）' % (
            created, skipped, FaqItem.query.count()))


if __name__ == '__main__':
    main()
