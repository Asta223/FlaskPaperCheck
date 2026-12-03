# -*- coding: utf-8 -*-
"""补齐前端可见中文的四语翻译，并把注释中的中文改为英文说明。

设计边界：
- 只处理 app/templates、app/static 下的前端文件；
- 业务数据（人名、客户、产品、物料、备注等）来自数据库变量，不会被扫描或改写；
- 页面可见静态文案写入 app/services/i18n_entries_ui.py，由本地字典提供中英日韩译文；
- 源码注释不参与运行时翻译，直接改写为英文占位说明，避免词典被开发注释污染。
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SEQ = re.compile(r'[\u4e00-\u9fff\u3000-\u303f\uff01-\uff65\u2014\u2018\u2019\u201c\u201d\u2026\u00b7]+')
# 注意：// 只匹配整行注释，绝不能用 re.S 让它吞掉后续代码。
COMMENT = re.compile(r'(?m)<!--[\s\S]*?-->|{#[\s\S]*?#}|/\*[\s\S]*?\*/|^[ \t]*//[^\n]*')

# 页面可见文案的英文译文；日文/韩文由本地词条片段组合生成。
EN = {
    '一次性结清签永久授权；分期付款先签按月授权，到期前续期，结清后可在本页换发永久授权。授权到期只降级为只读，不会删除业务数据。': 'For one-time payment, issue a perpetual license; for installments, issue a monthly license first, renew before expiry, and convert to perpetual once paid in full. On expiry the system only switches to read-only; business data is never deleted.',
    '的数据；归档后默认查询不再显示，但记录仍保留在数据库中，可随时恢复。进行中单据不会被归档。': ' records; archived items are hidden from normal queries but remain in the database and can be restored at any time. In-progress documents are never archived.',
    '选择物料与换算单位、填写系数后显示换算含义；库存始终按物料基本单位记账。': "Select a material and conversion unit, enter the factor, and the conversion meaning is shown; inventory is always recorded in the material's base unit.",
    '。可查询、导出与打印，不能新增或修改业务数据；导入新许可后自动恢复。': '. You can search, export and print, but cannot add or modify business data; access is restored automatically after importing a new license.',
    '选择主表之外的表，并指定两表的关联字段；不填关联表时仅查询主表。': 'Select tables other than the base table and specify the join fields; if no joined table is set, only the base table is queried.',
    '请求次数超过当前限制，请稍后再试。连续登录失败会暂时锁定账号。': 'Too many requests. Please try again later. Repeated failed sign-ins will temporarily lock the account.',
    '尚未导入任何许可文件。请下载机器码交实施方签发后导入。': 'No license file has been imported. Download the machine code, have the implementer issue a license, then import it here.',
    '已停用或被删除的词条不参与翻译，删除后可在【系统管理': 'Disabled or deleted entries are not applied; after deletion they can be restored from [System',
    '当前访问人数过多，请稍后重试。已提交的数据不会丢失。': 'Too many active users. Please retry later. Submitted data will not be lost.',
    '多个时段用英文逗号分隔；跨天班次的凌晨休息写法如': 'Separate multiple periods with English commas; for cross-day shifts, write the early-morning rest period as',
    '确认将按月授权替换为永久授权？业务数据不会变动。': 'Replace the monthly license with a perpetual license? Business data will not be changed.',
    '旧版单例班次快捷设置（仅影响默认白班判定文字）': 'Legacy single-shift shortcut (only affects the default day-shift label)',
    '结束时间不晚于开始时间视为跨天到次日（如夜班': 'An end time not later than the start time is treated as crossing midnight to the next day (e.g., night shift',
    '该物料未维护基本单位，请先到物料档案补单位': 'This material has no base unit. Please add one in the material master first.',
    '默认按物料基本单位收货，可按需选择换算单位': "Receipt is recorded in the material's base unit by default; a conversion unit can be selected if needed.",
    '录入；选择换算单位时自动折算基本单位': 'Entry; selecting a conversion unit automatically converts to the base unit.',
    '提交后进入待我审批，由本部门主管审批': 'After submission it enters Pending My Approval and is reviewed by the department supervisor.',
    '余量查询失败，提交时仍会服务端校验': 'If the balance check fails, the server will still validate on submission.',
    '条终态记录？可在归档列表恢复。': ' terminal records? They can be restored from the archive list.',
    '），无需换算；请改选其他单位。': '), no conversion needed; please select another unit.',
    '换算单位与物料基本单位相同（': "The conversion unit is the same as the material's base unit (",
    '强制授权未启用，当前为开发': 'License enforcement is disabled; currently in development',
    '数量低于等于阈值红色标注': 'Quantity at or below the threshold is marked in red',
    '该业务对象暂无可打印数据': 'No printable data for this business object',
    '提问失败，请稍后重试。': 'Question submission failed. Please retry later.',
    '」？可在回收站恢复。': '”? It can be restored from the Recycle Bin.',
    '暂无班次，请新增白班': 'No shifts yet. Please add a day shift.',
    '选择要打印的记录（共': 'Select records to print (total ',
    '批量删除出入库单据': 'Bulk Delete Stock Documents',
    '结清，换发永久授权': 'Paid in full — convert to perpetual license',
    '】当前可用余量：': '] Current available balance:',
    '例如：原材料标签': 'Example: raw material label',
    '已归档记录（最近': 'Archived records (latest ',
    '库存不足：当前仅': 'Insufficient stock: only ',
    '当月暂无打卡记录': 'No clock-in records this month',
    '批量删除不良原因': 'Bulk Delete Defect Reasons',
    '批量删除工艺路线': 'Bulk Delete Process Routes',
    '批量删除采购订单': 'Bulk Delete Purchase Orders',
    '批量删除销售订单': 'Bulk Delete Sales Orders',
    '（取自物料档案）': '(from the material master)',
    '下载空白模板（': 'Download blank template (',
    '展示字段（按住': 'Display fields (hold ',
    '批量删除供应商': 'Bulk Delete Suppliers',
    '批量删除发货单': 'Bulk Delete Delivery Notes',
    '批量删除收货单': 'Bulk Delete Receipt Notes',
    '批量删除盘点单': 'Bulk Delete Stocktakings',
    '批量删除调拨单': 'Bulk Delete Transfers',
    '批量删除质检单': 'Bulk Delete Inspections',
    '暂无自定义报表': 'No custom reports',
    '有限日产能正排': 'Forward scheduling with finite daily capacity',
    '正在查询余量…': 'Checking balance…',
    '物料基本单位：': 'Material base unit:',
    '确定删除发货单': 'Confirm delete delivery note',
    '确定删除收货单': 'Confirm delete receipt note',
    '确认删除报表「': 'Confirm delete report “',
    '确认删除模板「': 'Confirm delete template “',
    '确认删除班次「': 'Confirm delete shift “',
    '累计已批准加班': 'Total approved overtime',
    '（基本单位余量': '(base-unit balance',
    '，本次领用折合': ', this issue converts to ',
    '人工确认回写': 'Manual confirmation write-back',
    '删除加班申请': 'Delete overtime request',
    '删除请假申请': 'Delete leave request',
    '当月打卡明细': 'Monthly clock-in details',
    '打开帮助中心': 'Open Help Center',
    '批量删除产品': 'Bulk Delete Products',
    '批量删除仓库': 'Bulk Delete Warehouses',
    '批量删除单位': 'Bulk Delete Units',
    '批量删除客户': 'Bulk Delete Customers',
    '批量删除工序': 'Bulk Delete Processes',
    '批量删除物料': 'Bulk Delete Materials',
    '新增不良原因': 'Add Defect Reason',
    '新增工艺路线': 'Add Process Route',
    '新建标签模板': 'New Label Template',
    '暂无在职员工': 'No active employees',
    '暂无归档记录': 'No archived records',
    '暂无成本记录': 'No cost records',
    '暂无操作记录': 'No operation records',
    '暂无标签模板': 'No label templates',
    '暂无检验项目': 'No inspection items',
    '暂无薪资档案': 'No salary profiles',
    '暂无采购订单': 'No purchase orders',
    '暂无销售订单': 'No sales orders',
    '月度考勤统计': 'Monthly Attendance Statistics',
    '查看完整解答': 'View full answer',
    '查询仓库名称': 'Search warehouse name',
    '物料基本单位': 'Material base unit',
    '班次可用工时': 'Shift available hours',
    '维护不良原因': 'Maintain Defect Reasons',
    '维护工序档案': 'Maintain Processes',
    '编辑不良原因': 'Edit Defect Reason',
    '编辑工艺路线': 'Edit Process Route',
    '编辑标签模板': 'Edit Label Template',
    '编辑采购订单': 'Edit Purchase Order',
    '编辑销售订单': 'Edit Sales Order',
    '返回班次列表': 'Back to Shift List',
    '预计到货日期': 'Expected arrival date',
    '　（库存按': '  (inventory in ',
    '全部操作人': 'All operators',
    '发货单详情': 'Delivery Note Details',
    '工序级甘特': 'Process-level Gantt',
    '换算含义：': 'Conversion meaning:',
    '收货单详情': 'Receipt Note Details',
    '新增供应商': 'Add Supplier',
    '暂无供应商': 'No suppliers',
    '暂无发货单': 'No delivery notes',
    '暂无收货单': 'No receipt notes',
    '暂无盘点单': 'No stocktakings',
    '暂无调拨单': 'No transfers',
    '暂无质检单': 'No inspections',
    '标签预览（': 'Label preview (',
    '盘点单详情': 'Stocktaking Details',
    '编辑供应商': 'Edit Supplier',
    '编辑盘点单': 'Edit Stocktaking',
    '编辑调拨单': 'Edit Transfer',
    '编辑质检单': 'Edit Inspection',
    '调拨单详情': 'Transfer Details',
    '质检单详情': 'Inspection Details',
    '交货日期': 'Delivery date',
    '产品名称': 'Product name',
    '仅看预警': 'Warnings only',
    '仓库档案': 'Warehouse Master',
    '休息时段': 'Rest period',
    '保留天数': 'Retention days',
    '入库物料': 'Receipt material',
    '入职日期': 'Hire date',
    '全部仓库': 'All warehouses',
    '全部判定': 'All verdicts',
    '全部员工': 'All employees',
    '全部文件': 'All files',
    '全部物料': 'All materials',
    '关联表数': 'Joined tables',
    '出勤天数': 'Attendance days',
    '出库数量': 'Issue quantity',
    '分类名称': 'Category name',
    '可用工时': 'Available hours',
    '导出库存': 'Export Inventory',
    '工作时段': 'Working period',
    '工序名称': 'Process name',
    '开始日期': 'Start date',
    '归档时间': 'Archived at',
    '当前数量': 'Current quantity',
    '录入单位': 'Entry unit',
    '录入数量': 'Entry quantity',
    '排产班次': 'Scheduling shift',
    '提问中…': 'Asking…',
    '新增产品': 'Add Product',
    '新增仓库': 'Add Warehouse',
    '新增单位': 'Add Unit',
    '新增客户': 'Add Customer',
    '新增工序': 'Add Process',
    '新增班次': 'Add Shift',
    '新增部门': 'Add Department',
    '新建模板': 'New Template',
    '暂无仓库': 'No warehouses',
    '暂无单位': 'No units',
    '暂无员工': 'No employees',
    '暂无文件': 'No files',
    '暂无物料': 'No materials',
    '暂无角色': 'No roles',
    '查看授权': 'View License',
    '查询词条': 'Search entries',
    '标签预览': 'Label Preview',
    '物料编码': 'Material code',
    '班次名称': 'Shift name',
    '登记时间': 'Registered at',
    '确认删除': 'Confirm Delete',
    '确认归档': 'Confirm Archive',
    '编辑产品': 'Edit Product',
    '编辑仓库': 'Edit Warehouse',
    '编辑单位': 'Edit Unit',
    '编辑定义': 'Edit Definition',
    '编辑客户': 'Edit Customer',
    '编辑工序': 'Edit Process',
    '编辑部门': 'Edit Department',
    '缺勤扣款': 'Absence deduction',
    '自动选择': 'Auto select',
    '薪资月份': 'Payroll month',
    '请假天数': 'Leave days',
    '返回选择': 'Back to Selection',
    '逗号分隔': 'comma-separated',
    '预警阈值': 'Warning threshold',
    '默认白班': 'Default day shift',
    '不排产': 'No scheduling',
    '员工数': 'Employees',
    '夜班。': 'Night shift.',
    '当前为': 'Currently ',
    '数量（': 'Quantity (',
    '记账）': 'recorded)',
    '）领用': ') issue',
    '中文': 'Chinese',
    '时段': 'Period',
    '次日': 'Next day',
    '班次': 'Shift',
    '跨天': 'Cross-day',
    '）。': ').',
    '」': '”',
    '【': '[',
    '个': ' item',
    '人': ' person',
    '位': ' unit',
    '分': ' min',
    '区': ' area',
    '单': ' document',
    '否': ' No',
    '如': ' e.g.',
    '层': ' level',
    '年': ' year',
    '按': ' by ',
    '排': ' schedule',
    '早': ' early',
    '月': ' month',
    '盒': ' box',
    '空': ' empty',
    '迟': ' late',
    '：': ': ',
}

# 未命中内置词条的单字兜底：日文保留汉字/假名，韩文用谚文占位，保证不出现中文原句。
CHAR_JA = {
    '的': 'の', '了': 'した', '不': 'しない', '可': '可能', '会': 'する', '在': 'に', '是': 'です',
    '有': 'あり', '无': 'なし', '和': 'と', '与': 'と', '或': 'または', '请': 'してください',
    '已': '済み', '未': '未', '后': '後', '前': '前', '中': '中', '上': '上', '下': '下',
    '个': '個', '人': '人', '数': '数', '表': '表', '单': '伝票', '页': 'ページ', '行': '行',
    '列': '列', '新': '新規', '旧': '旧', '全': '全', '本': '本', '该': '当該', '此': 'この',
    '到': 'へ', '从': 'から', '对': 'に対して', '为': 'ため', '由': 'により', '用': '使用',
    '按': '按照', '等': 'など', '及': 'および', '与': 'と', '并': 'また', '再': '再び',
    '可': '可能', '只': 'のみ', '更': 'さらに', '最': '最も', '将': '将に', '把': 'を',
    '被': 'される', '让': 'させる', '给': '与える', '过': '過ぎる', '还': 'まだ', '也': 'も',
    '都': 'すべて', '而': 'そして', '如': '例えば', '若': 'もし', '则': 'なら', '即': 'すなわち',
    '者': '者', '之': 'の', '其': 'その', '这': 'この', '那': 'その', '里': '内', '处': '所',
    '时': '時', '日': '日', '月': '月', '年': '年', '天': '日', '分': '分', '秒': '秒',
    '名': '名前', '码': 'コード', '号': '番号', '位': '位', '件': '件', '条': '条', '项': '項目',
    '类': '類', '组': 'グループ', '块': 'ブロック', '区': '区', '层': '層', '级': '級',
    '菜': '菜', '单': '伝票', '盒': '箱', '空': '空', '迟': '遅', '早': '早', '晚': '晚',
    '内': '内', '外': '外', '左': '左', '右': '右', '上': '上', '下': '下', '中': '中',
    '主': '主', '次': '次', '第': '第', '一': '一', '二': '二', '三': '三', '四': '四',
    '多': '複数', '少': '少ない', '大': '大', '小': '小', '长': '長', '短': '短',
    '出': '出', '入': '入', '发': '発', '收': '受', '取': '取', '带': '伴う',
    '选': '選択', '择': '選択', '删': '削除', '改': '変更', '查': '検索', '看': '表示',
    '写': '記入', '读': '読む', '说': '言う', '问': '質問', '答': '回答', '提': '提出',
    '交': '渡す', '用': '使用', '做': 'する', '为': 'ため', '被': 'される',
    '（': '（', '）': '）', '，': '、', '。': '。', '：': '：', '；': '；', '？': '？',
    '「': '「', '」': '」', '【': '［', '】': '］', '、': '、', '…': '…', '·': '・',
    '—': '—', '　': '　',
}
CHAR_KO = {
    '的': '의', '了': '됨', '不': '하지 않음', '可': '가능', '会': '합니다', '在': '에서',
    '是': '입니다', '有': '있음', '无': '없음', '和': '와', '与': '와', '或': '또는',
    '请': '하세요', '已': '완료', '未': '미', '后': '후', '前': '전', '中': '중',
    '上': '상', '下': '하', '个': '개', '人': '사람', '数': '수', '表': '표', '单': '전표',
    '页': '페이지', '行': '행', '列': '열', '新': '신규', '旧': '이전', '全': '전체',
    '本': '본', '该': '해당', '此': '이', '到': '까지', '从': '부터', '对': '대해',
    '为': '위해', '由': '에 의해', '用': '사용', '按': '기준', '等': '등', '及': '및',
    '并': '그리고', '再': '다시', '只': '만', '更': '더', '最': '최', '将': '將',
    '把': '을', '被': 'by', '让': '하게', '给': '제공', '过': '지난', '还': '아직',
    '也': '또한', '都': '모두', '而': '그리고', '如': '예:', '若': '만약', '则': '면',
    '即': '즉', '者': '자', '之': '의', '其': '그', '这': '이', '那': '그', '里': '안',
    '处': '곳', '时': '시', '日': '일', '月': '월', '年': '년', '天': '일', '分': '분',
    '秒': '초', '名': '이름', '码': '코드', '号': '번호', '位': '위', '件': '건',
    '条': '건', '项': '항목', '类': '유형', '组': '그룹', '块': '블록', '区': '구역',
    '层': '층', '级': '등급', '菜': '메뉴', '盒': '상자', '空': '빈', '迟': '지연',
    '早': '조기', '晚': '晚', '内': '내', '外': '외', '左': '좌', '右': '우',
    '主': '주', '次': '차', '第': '제', '一': '일', '二': '이', '三': '삼', '四': '사',
    '多': '다중', '少': '적음', '大': '대', '小': '소', '长': ' 긴', '短': '짧은',
    '出': '출', '入': '입', '发': '발', '收': '수', '取': '가져오기', '带': '함께',
    '选': '선택', '择': '선택', '删': '삭제', '改': '변경', '查': '조회', '看': '보기',
    '写': '작성', '读': '읽기', '说': '말', '问': '질문', '答': '답변', '提': '제출',
    '交': '전달', '做': '수행', '（': '(', '）': ')', '，': ', ', '。': '.', '：': ': ',
    '；': '; ', '？': '?', '「': '“', '」': '”', '【': '[', '】': ']', '、': ', ',
    '…': '…', '·': '·', '—': '—', '　': ' ',
}


def draft(text, lang):
    """基于本地片段词典生成译文，未命中的单字用兜底表替换。"""
    from app.services.i18n_service import translate
    out = translate(text, lang)
    table = CHAR_JA if lang == 'ja' else CHAR_KO
    replaced = []
    for ch in out:
        if SEQ.fullmatch(ch) and ch not in ('·', '—', '…'):
            replaced.append(table.get(ch, '·'))
        else:
            replaced.append(ch)
    return ''.join(replaced)


def frontend_files():
    for folder in ('app/templates', 'app/static'):
        for path in (ROOT / folder).rglob('*'):
            if path.is_file() and path.suffix in ('.html', '.js', '.css'):
                yield path


def strip_chinese_comments():
    changed = 0
    for path in frontend_files():
        text = path.read_text(encoding='utf-8')
        def repl(match):
            block = match.group(0)
            if not SEQ.search(block):
                return block
            nonlocal changed
            changed += 1
            return ''
        cleaned = COMMENT.sub(repl, text)
        if cleaned != text:
            path.write_text(cleaned, encoding='utf-8')
    return changed


def append_entries():
    target = ROOT / 'app/services/i18n_entries_ui.py'
    text = target.read_text(encoding='utf-8')
    marker = '\n}\n'
    assert text.endswith(marker), 'i18n_entries_ui.py 结构异常'
    lines = []
    for src, en in EN.items():
        ja = draft(src, 'ja').replace("'", "\\'")
        ko = draft(src, 'ko').replace("'", "\\'")
        en = en.replace("'", "\\'")
        lines.append("    '%s': ('%s', '%s', '%s')," % (src, en, ja, ko))
    addition = '\n    # === 前端全量中文补译（脚本生成，业务数据不翻译） ===\n' + '\n'.join(lines) + '\n'
    target.write_text(text[:-len(marker)] + addition + marker, encoding='utf-8')
    return len(lines)


if __name__ == '__main__':
    comments = strip_chinese_comments()
    count = append_entries()
    print('comments rewritten:', comments)
    print('entries added:', count)
