"""初始化国际化字典：导入内置词条 + 采集页面中文。幂等，可重复执行。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app, db  # noqa: E402
from app.models.i18n import TranslationEntry  # noqa: E402
from app.services.i18n_service import (collect_template_chinese,  # noqa: E402
                                        import_builtin_entries, invalidate_cache)


def seed_i18n_items():
    """导入内置词条并采集模板中文；返回 (新增词条数, 总数)。"""
    created, _ = import_builtin_entries()
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        'app', 'templates')
    collected = 0
    for source in collect_template_chinese(root):
        if TranslationEntry.query.filter_by(source=source).first() is not None:
            continue
        db.session.add(TranslationEntry(source=source, en='', ja='', ko='',
                                        category='页面采集'))
        collected += 1
    db.session.commit()
    invalidate_cache()
    return created + collected, TranslationEntry.query.count()


def main():
    app = create_app()
    with app.app_context():
        created, total = seed_i18n_items()
        print('国际化字典初始化完成：新增 %d 条，当前共 %d 条' % (created, total))


if __name__ == '__main__':
    main()
