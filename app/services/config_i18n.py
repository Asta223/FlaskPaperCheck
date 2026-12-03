"""系统配置数据国际化。

口径：角色、部门、分类、单位、仓库、工序、不良原因、文件分类等主数据，
以及权限点/回收站/操作日志等系统标签，均由管理员在中文界面**配置一次**；
译文统一维护在「系统管理 → 字典翻译」，类别为「配置数据」。
各页面按当前语言读取译文，不需要为每种语言重复建一套配置。

- 业务数据（订单、客户、供应商、员工姓名、备注、文件名等）仍保留原文，不在本服务范围。
- 同步是幂等的：只新增缺失词条，不覆盖管理员已填写的译文；
  字典里空译文的语种按既有规则保留中文原文。
"""
import re

from app.services.i18n_service import BUILTIN_ENTRIES, invalidate_cache
from app.utils.i18n_context import current_lang

CATEGORY = '配置数据'
_ZH_RE = re.compile(r'[\u4e00-\u9fff]')

# 开箱即用的配置译文（仅整条精确匹配，不做片段替换，避免「质检」这类短词误伤长句）。
# 管理员可在字典翻译页覆盖任意一条，实际展示以数据库词条为准。
CONFIG_TRANSLATIONS = {
    # 示例部门
    '生产部': ('Production Dept', '生産部', '생산부'),
    '仓储部': ('Warehousing Dept', '倉庫部', '창고부'),
    '综合部': ('General Affairs Dept', '総務部', '총무부'),
    # 班次
    '白班': ('Day Shift', '日勤', '주간 근무'),
    '夜班': ('Night Shift', '夜勤', '야간 근무'),
    '中班': ('Middle Shift', '中勤', '중간 근무'),
    # 物料分类与计量单位
    '五金件': ('Hardware Parts', '金具類', '철물 부품'),
    '包装耗材': ('Packaging Consumables', '梱包資材', '포장 소모품'),
    '个': ('pcs', '個', '개'),
    '盒': ('box', '箱', '상자'),
    '箱': ('carton', '段ボール箱', '상자'),
    '千克': ('kg', 'キログラム', '킬로그램'),
    '米': ('m', 'メートル', '미터'),
    # 仓库与库位
    '原材料仓': ('Raw Material Warehouse', '原材料倉庫', '원자재 창고'),
    '成品仓': ('Finished Goods Warehouse', '完成品倉庫', '완제품 창고'),
    '1号厂房东侧': ('East side of Building 1', '1号棟東側', '1호동 동쪽'),
    '2号厂房': ('Building 2', '2号棟', '2호동'),
    # 标准工序
    '下料': ('Cutting', '切断', '절단'),
    '机加工': ('Machining', '機械加工', '기계 가공'),
    '组装': ('Assembly', '組立', '조립'),
    '质检': ('Quality Inspection', '品質検査', '품질 검사'),
    '包装': ('Packaging', '梱包', '포장'),
    # 字典分类
    '内置词条': ('Built-in Terms', '組み込み用語', '기본 용어'),
    '页面采集': ('Page Collection', 'ページ収集', '페이지 수집'),
    CATEGORY: ('Configuration Data', '設定データ', '설정 데이터'),
    '自定义': ('Custom', 'カスタム', '사용자 정의'),
    '同步配置数据': ('Sync Config Data', '設定データを同期', '설정 데이터 동기화'),
    # 内置角色的完整备注（短句词条已有拆分段，这里补整条精确匹配）
    '内置角色：本部门人员/考勤、打卡、工单调度、请假审批、导入导出、经营闭环各模块': (
        'Built-in role: department staff/attendance, clock in/out, work order scheduling, '
        'leave approval, import/export, business modules',
        '組み込み役割：部門 personnel/勤怠、打刻、作業指示調整、休暇承認、インポート/エクスポート、経営モジュール',
        '기본 역할: 부서 직원/근태, 출근, 작업 지시 조정, 휴가 승인, 가져오기/내보내기, 경영 모듈'),
    '内置角色：打卡/出入库/库存/物料/流水/领料/盘点调拨/库存导入': (
        'Built-in role: clock in/out, stock documents, inventory, materials, ledger, '
        'material issue, stocktaking/transfer, inventory import',
        '組み込み役割：打刻/入出庫/在庫/資材/流水/出庫/棚卸・移動/在庫インポート',
        '기본 역할: 출근/입출고/재고/자재/원장/자재 출고/실사·이동/재고 가져오기'),
    '内置角色：打卡/工单创建与流转、领料、质检': (
        'Built-in role: clock in/out, work order creation & transition, material issue, quality inspection',
        '組み込み役割：打刻/作業指示作成と遷移/資材出庫/品質検査',
        '기본 역할: 출근/작업 지시 생성·전환/자재 출고/품질 검사'),
    '内置角色：销售订单/发货、查看工单进度': (
        'Built-in role: sales orders/delivery, view work order progress',
        '組み込み役割：販売注文/出荷、作業指示進捗表示',
        '기본 역할: 판매 주문/출고, 작업 지시 진행 보기'),
    '内置角色：采购订单/收货、供应商、库存查看': (
        'Built-in role: purchase orders/receipt, suppliers, view inventory',
        '組み込み役割：購買注文/入庫、供給者、在庫表示',
        '기본 역할: 구매 주문/입고, 공급처, 재고 보기'),
    '内置角色：成本核算、薪资核算、查看销售采购与考勤': (
        'Built-in role: cost accounting, payroll, view sales/purchasing/attendance',
        '組み込み役割：原価計算、給与計算、販売・購買・勤怠表示',
        '기본 역할: 원가 계산, 급여 계산, 판매/구매/근태 보기'),
    '内置角色：IQC/IPQC/OQC 质检单维护、查看工单与库存': (
        'Built-in role: IQC/IPQC/OQC inspection maintenance, view work orders and inventory',
        '組み込み役割：IQC/IPQC/OQC 検査伝票管理、作業指示と在庫表示',
        '기본 역할: IQC/IPQC/OQC 검사 관리, 작업 지시 및 재고 보기'),
    '内置角色：打卡/查考勤/看文件/请假': (
        'Built-in role: clock in/out, view attendance, view files, leave request',
        '組み込み役割：打刻/勤怠表示/ファイル表示/休暇申請',
        '기본 역할: 출근/근태 조회/파일 보기/휴가 신청'),
    '内置角色：打卡/文件上传/分类/可见范围': (
        'Built-in role: clock in/out, file upload, categories, visibility',
        '組み込み役割：打刻/ファイルアップロード/分類/表示範囲',
        '기본 역할: 출근/파일 업로드/분류/공개 범위'),
    # 回收站类型名补齐
    'FAQ条目': ('FAQ Item', 'FAQ項目', 'FAQ 항목'),
}


def config_text(value, lang=None) -> str:
    """按当前语言翻译配置文本：数据库词条 → 内置配置词条 → 通用整句词条 → 原文。

    全程只做整条精确匹配，绝不对配置值做片段替换，避免人名/业务数据被拆词误伤。
    """
    lang = lang or current_lang()
    if not isinstance(value, str) or not value or lang not in ('en', 'ja', 'ko'):
        return value
    # 同一请求内同一配置值只查一次字典（表单下拉可能有上百个选项）
    from flask import g, has_request_context
    cache = None
    if has_request_context():
        cache = getattr(g, '_config_i18n_cache', None)
        if cache is None:
            cache = {}
            g._config_i18n_cache = cache
        key = (lang, value)
        if key in cache:
            return cache[key]
    from app.models.i18n import TranslationEntry
    result = value
    row = (TranslationEntry.query.execution_options(include_deleted=True)
           .filter_by(source=value, is_active=True).first())
    if row is not None:
        translated = getattr(row, lang, '')
        if translated:
            result = translated
    if result == value:
        builtin = CONFIG_TRANSLATIONS.get(value)
        if builtin and builtin[('en', 'ja', 'ko').index(lang)]:
            result = builtin[('en', 'ja', 'ko').index(lang)]
    if result == value:
        entry = BUILTIN_ENTRIES.get(value)
        if entry and entry.get(lang):
            result = entry[lang]
    if cache is not None:
        cache[key] = result
    return result

# (模块, 模型导入路径, 模型名, 需要翻译的字段)
CONFIG_MODELS = (
    ('rbac', 'app.models.rbac', 'Role', ('name', 'remark')),
    ('org', 'app.models.org', 'Department', ('name',)),
    ('material', 'app.models.material', 'MaterialCategory', ('name',)),
    ('unit', 'app.models.unit', 'Unit', ('name',)),
    ('warehouse', 'app.models.warehouse', 'Warehouse', ('name', 'location')),
    ('production', 'app.models.production', 'Process', ('name',)),
    ('production', 'app.models.production', 'DefectReason', ('name', 'remark')),
    ('files', 'app.models.file', 'FileCategory', ('name',)),
    ('system', 'app.models.shift', 'Shift', ('name',)),
)

# 字典页自带的分类也属于配置项，切语言后应显示译文
DEFAULT_CATEGORIES = ('内置词条', '页面采集', CATEGORY, '自定义')


def _import(path, name):
    import importlib
    return getattr(importlib.import_module(path), name)


def _static_labels():
    """系统内置、不存业务表的配置标签（按当前注册表实时读取）。"""
    texts = []
    from app.models.i18n import LANGUAGE_LABELS
    from app.models.system import OperationLog
    from app.utils.permissions import PERMISSION_REGISTRY

    for module, perms in PERMISSION_REGISTRY.items():
        texts.append(module)
        texts.extend(perms.values())
    texts.extend(OperationLog.MODULE_LABELS.values())
    texts.extend(OperationLog.ACTION_LABELS.values())
    texts.extend(LANGUAGE_LABELS.values())
    texts.extend(DEFAULT_CATEGORIES)

    # 回收站类型名在 system 路由注册表里（延迟导入，避免路由与服务的循环依赖）
    from app.routes.system import RECYCLE_REGISTRY
    texts.extend(cfg[1] for cfg in RECYCLE_REGISTRY.values())
    return texts


def collect_config_texts() -> list:
    """收集当前所有需要翻译的配置文本，去重并按中文排序。"""
    from app import db
    from app.models.i18n import TranslationEntry

    found = set()
    for _module, path, model_name, fields in CONFIG_MODELS:
        model = _import(path, model_name)
        for obj in model.query.all():
            for field in fields:
                value = getattr(obj, field, None)
                if isinstance(value, str) and _ZH_RE.search(value):
                    found.add(value.strip())
    # 字典里管理员自定义的分类也一并纳入（中文原文保持原样）
    for row in (TranslationEntry.query.execution_options(include_deleted=True)
                .with_entities(TranslationEntry.category).distinct().all()):
        if row[0] and _ZH_RE.search(row[0]):
            found.add(row[0])
    found.update(t for t in _static_labels() if isinstance(t, str) and _ZH_RE.search(t))
    return sorted(found)


def sync_config_entries() -> tuple:
    """同步配置文本到字典，返回 (本次新增数, 当前配置文本总数)。

    只补缺失项；已存在的 source 一律不动，避免覆盖译文中已维护好的语种。
    """
    from app import db
    from app.models.i18n import TranslationEntry

    texts = collect_config_texts()
    if not texts:
        return 0, 0
    existing = {row[0] for row in (TranslationEntry.query
                                   .execution_options(include_deleted=True)
                                   .with_entities(TranslationEntry.source).all())}
    created = 0
    for text in texts:
        if text in existing:
            continue
        db.session.add(TranslationEntry(source=text, en='', ja='', ko='', category=CATEGORY))
        existing.add(text)
        created += 1
    db.session.commit()
    if created:
        invalidate_cache()
    return created, len(texts)
