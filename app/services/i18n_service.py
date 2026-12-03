"""本地化翻译服务。

设计要点：
- 语言：zh / en / ja / ko 四种，默认 zh（中文原样输出，保证既有页面与测试不变）。
- 翻译数据完全来自本地：内置常用词条 + 管理员在字典翻译页维护的数据库词条；
  不联网、不调用任何外部翻译 API、零新增依赖。
- 数据库词条优先级高于内置词条；进程内缓存按语言缓存合并结果，字典变更后调用
  invalidate_cache() 失效。
- Jinja 编译期把模板里的中文文本包成 t('中文')，运行时由 t() 查本服务翻译成当前语言。
"""
import re

from app import db
from app.models.i18n import TranslationEntry, LANGUAGES

_ZH_SEQ = re.compile(r'[\u4e00-\u9fff\u3000-\u303f]+')

# 内置词条：覆盖菜单、按钮、表头、状态等高频文案。
# 结构：中文原文 -> {'en': ..., 'ja': ..., 'ko': ...}
# 管理员可在字典翻译页覆盖任意词条；内置词条作为开箱即用的基线。
BUILTIN_ENTRIES = {
    # 菜单与全局
    '工厂管理系统': {'en': 'Factory Management System', 'ja': '工場管理システム', 'ko': '공장 관리 시스템'},
    '工作台': {'en': 'Dashboard', 'ja': 'ダッシュボード', 'ko': '대시보드'},
    '销售管理': {'en': 'Sales', 'ja': '販売管理', 'ko': '판매 관리'},
    '采购管理': {'en': 'Purchasing', 'ja': '購買管理', 'ko': '구매 관리'},
    '物料仓库': {'en': 'Materials & Warehouse', 'ja': '資材・倉庫', 'ko': '자재·창고'},
    '生产资料': {'en': 'Production Master Data', 'ja': '生産マスタ', 'ko': '생산 기준데이터'},
    '生产管理': {'en': 'Production', 'ja': '生産管理', 'ko': '생산 관리'},
    '生产排程': {'en': 'Production Scheduling', 'ja': '生産スケジュール', 'ko': '생산 일정'},
    '产能排程': {'en': 'Capacity Scheduling', 'ja': '生产能力スケジュール', 'ko': '생산능력 일정'},
    '质量管理': {'en': 'Quality', 'ja': '品質管理', 'ko': '품질 관리'},
    '成本核算': {'en': 'Cost Accounting', 'ja': '原価計算', 'ko': '원가 계산'},
    '组织人事': {'en': 'Organization & HR', 'ja': '組織・人事', 'ko': '조직·인사'},
    '考勤管理': {'en': 'Attendance', 'ja': '勤怠管理', 'ko': '근태 관리'},
    '薪资管理': {'en': 'Payroll', 'ja': '給与管理', 'ko': '급여 관리'},
    '文件管理': {'en': 'Documents', 'ja': 'ファイル管理', 'ko': '파일 관리'},
    '系统管理': {'en': 'System', 'ja': 'システム管理', 'ko': '시스템 관리'},
    '标签打印': {'en': 'Label Printing', 'ja': 'ラベル印刷', 'ko': '라벨 인쇄'},
    '打印标签': {'en': 'Print Labels', 'ja': 'ラベル印刷', 'ko': '라벨 인쇄'},
    '标签模板': {'en': 'Label Templates', 'ja': 'ラベルテンプレート', 'ko': '라벨 템플릿'},
    '自定义报表': {'en': 'Custom Reports', 'ja': 'カスタムレポート', 'ko': '사용자 정의 보고서'},
    '报表管理': {'en': 'Report Management', 'ja': 'レポート管理', 'ko': '보고서 관리'},
    '新建报表': {'en': 'New Report', 'ja': 'レポート新規作成', 'ko': '보고서新建'},
    '编辑报表': {'en': 'Edit Report', 'ja': 'レポート編集', 'ko': '보고서 편집'},
    '关联表': {'en': 'Joined Tables', 'ja': '結合テーブル', 'ko': '조인 테이블'},
    '展示字段': {'en': 'Display Fields', 'ja': '表示項目', 'ko': '표시 필드'},
    '数据归档': {'en': 'Data Archiving', 'ja': 'データアーカイブ', 'ko': '데이터 보관'},
    '归档总览': {'en': 'Archive Overview', 'ja': 'アーカイブ概要', 'ko': '보관 개요'},
    '归档全部': {'en': 'Archive All', 'ja': 'すべてアーカイブ', 'ko': '전체 보관'},
    '授权管理': {'en': 'License Management', 'ja': 'ライセンス管理', 'ko': '라이선스 관리'},
    '当前授权': {'en': 'Current License', 'ja': '現在のライセンス', 'ko': '현재 라이선스'},
    '导入许可文件': {'en': 'Import License File', 'ja': 'ライセンスファイル読込', 'ko': '라이선스 파일 가져오기'},
    '下载机器码': {'en': 'Download Machine Code', 'ja': 'マシンコードをダウンロード', 'ko': '머신 코드 다운로드'},
    '永久授权': {'en': 'Perpetual License', 'ja': '永久ライセンス', 'ko': '영구 라이선스'},
    '按月授权': {'en': 'Monthly License', 'ja': '月額ライセンス', 'ko': '월별 라이선스'},
    '分期付款': {'en': 'Installments', 'ja': '分割払い', 'ko': '할부'},
    '只读模式': {'en': 'Read-Only Mode', 'ja': '読み取り専用モード', 'ko': '읽기 전용 모드'},
    '帮助中心': {'en': 'Help Center', 'ja': 'ヘルプセンター', 'ko': '도움말 센터'},
    '角色权限': {'en': 'Roles & Permissions', 'ja': '役割と権限', 'ko': '역할 및 권한'},
    '权限点总览': {'en': 'Permission Overview', 'ja': '権限一覧', 'ko': '권한 개요'},
    '操作日志': {'en': 'Operation Logs', 'ja': '操作ログ', 'ko': '작업 로그'},
    '回收站': {'en': 'Recycle Bin', 'ja': 'ごみ箱', 'ko': '휴지통'},
    '字典翻译': {'en': 'Translation Dictionary', 'ja': '翻訳辞書', 'ko': '번역 사전'},
    '咨询问答': {'en': 'Ask Help', 'ja': 'ヘルプ質問', 'ko': '도움말 문의'},
    'FAQ维护': {'en': 'FAQ Management', 'ja': 'FAQ管理', 'ko': 'FAQ 관리'},
    '站内聊天': {'en': 'Chat', 'ja': 'チャット', 'ko': '채팅'},
    '站内消息': {'en': 'Messages', 'ja': 'メッセージ', 'ko': '메시지'},
    '个人信息': {'en': 'Profile', 'ja': '個人情報', 'ko': '개인 정보'},
    '退出登录': {'en': 'Sign Out', 'ja': 'ログアウト', 'ko': '로그아웃'},
    '首页': {'en': 'Home', 'ja': 'ホーム', 'ko': '홈'},
    '打开菜单': {'en': 'Open menu', 'ja': 'メニューを開く', 'ko': '메뉴 열기'},
    '关闭': {'en': 'Close', 'ja': '閉じる', 'ko': '닫기'},

    # 通用操作
    '查询': {'en': 'Search', 'ja': '検索', 'ko': '조회'},
    '重置': {'en': 'Reset', 'ja': 'リセット', 'ko': '초기화'},
    '新增': {'en': 'Add', 'ja': '追加', 'ko': '추가'},
    '编辑': {'en': 'Edit', 'ja': '編集', 'ko': '편집'},
    '删除': {'en': 'Delete', 'ja': '削除', 'ko': '삭제'},
    '保存': {'en': 'Save', 'ja': '保存', 'ko': '저장'},
    '提交': {'en': 'Submit', 'ja': '送信', 'ko': '제출'},
    '取消': {'en': 'Cancel', 'ja': 'キャンセル', 'ko': '취소'},
    '确认': {'en': 'Confirm', 'ja': '確認', 'ko': '확인'},
    '返回': {'en': 'Back', 'ja': '戻る', 'ko': '뒤로'},
    '详情': {'en': 'Details', 'ja': '詳細', 'ko': '상세'},
    '批量删除': {'en': 'Bulk Delete', 'ja': '一括削除', 'ko': '일괄 삭제'},
    '批量移除': {'en': 'Bulk Remove', 'ja': '一括削除', 'ko': '일괄 제거'},
    '批量撤回': {'en': 'Bulk Recall', 'ja': '一括取り消し', 'ko': '일괄 철회'},
    '全选': {'en': 'Select All', 'ja': 'すべて選択', 'ko': '전체 선택'},
    '全选本页': {'en': 'Select This Page', 'ja': 'このページを選択', 'ko': '현재 페이지 선택'},
    '导出': {'en': 'Export', 'ja': 'エクスポート', 'ko': '내보내기'},
    '导入': {'en': 'Import', 'ja': 'インポート', 'ko': '가져오기'},
    '启用': {'en': 'Enable', 'ja': '有効', 'ko': '활성화'},
    '停用': {'en': 'Disable', 'ja': '無効', 'ko': '비활성화'},
    '恢复': {'en': 'Restore', 'ja': '復元', 'ko': '복원'},
    '彻底删除': {'en': 'Purge', 'ja': '完全削除', 'ko': '영구 삭제'},
    '一键导入操作手册': {'en': 'Import Handbook', 'ja': 'マニュアルをインポート', 'ko': '매뉴얼 가져오기'},
    '采集页面中文': {'en': 'Collect Chinese from Pages', 'ja': 'ページから中国語を収集', 'ko': '페이지에서 중국어 수집'},
    '导入内置词条': {'en': 'Import Built-in Terms', 'ja': '組み込み用語をインポート', 'ko': '기본 용어 가져오기'},

    # 表头与字段
    '操作': {'en': 'Actions', 'ja': '操作', 'ko': '작업'},
    '状态': {'en': 'Status', 'ja': 'ステータス', 'ko': '상태'},
    '名称': {'en': 'Name', 'ja': '名前', 'ko': '이름'},
    '编号': {'en': 'No.', 'ja': '番号', 'ko': '번호'},
    '类型': {'en': 'Type', 'ja': '種類', 'ko': '유형'},
    '说明': {'en': 'Description', 'ja': '説明', 'ko': '설명'},
    '备注': {'en': 'Remark', 'ja': '備考', 'ko': '비고'},
    '时间': {'en': 'Time', 'ja': '時間', 'ko': '시간'},
    '创建时间': {'en': 'Created At', 'ja': '作成日時', 'ko': '생성 시간'},
    '更新时间': {'en': 'Updated At', 'ja': '更新日時', 'ko': '수정 시간'},
    '操作人': {'en': 'Operator', 'ja': '操作者', 'ko': '작업자'},
    '中文原文': {'en': 'Chinese Source', 'ja': '中国語原文', 'ko': '중국어 원문'},
    '英文': {'en': 'English', 'ja': '英語', 'ko': '영어'},
    '日文': {'en': 'Japanese', 'ja': '日本語', 'ko': '일본어'},
    '韩文': {'en': 'Korean', 'ja': '韓国語', 'ko': '한국어'},
    '分类': {'en': 'Category', 'ja': '分類', 'ko': '분류'},
    '语言': {'en': 'Language', 'ja': '言語', 'ko': '언어'},
    '每页': {'en': 'Per page', 'ja': '表示件数', 'ko': '페이지당'},
    '共': {'en': 'Total', 'ja': '合計', 'ko': '총'},
    '条': {'en': 'records', 'ja': '件', 'ko': '건'},
    '页': {'en': 'page', 'ja': 'ページ', 'ko': '페이지'},
    '上一页': {'en': 'Previous', 'ja': '前へ', 'ko': '이전'},
    '下一页': {'en': 'Next', 'ja': '次へ', 'ko': '다음'},
    '暂无数据': {'en': 'No data yet', 'ja': 'データがありません', 'ko': '데이터가 없습니다'},
    '暂无记录': {'en': 'No records', 'ja': '記録がありません', 'ko': '기록이 없습니다'},

    # 常见状态
    '已批准': {'en': 'Approved', 'ja': '承認済み', 'ko': '승인됨'},
    '已驳回': {'en': 'Rejected', 'ja': '却下済み', 'ko': '반려됨'},
    '待审批': {'en': 'Pending', 'ja': '承認待ち', 'ko': '승인 대기'},
    '进行中': {'en': 'In Progress', 'ja': '進行中', 'ko': '진행 중'},
    '已完成': {'en': 'Completed', 'ja': '完了', 'ko': '완료'},
    '待开始': {'en': 'Not Started', 'ja': '未開始', 'ko': '시작 전'},
    '已取消': {'en': 'Cancelled', 'ja': 'キャンセル済み', 'ko': '취소됨'},
    '已超期': {'en': 'Overdue', 'ja': '期限超過', 'ko': '기한 초과'},

    # 登录与表单
    '登录名': {'en': 'Username', 'ja': 'ログイン名', 'ko': '로그인 이름'},
    '用户名': {'en': 'Username', 'ja': 'ユーザー名', 'ko': '사용자 이름'},
    '密码': {'en': 'Password', 'ja': 'パスワード', 'ko': '비밀번호'},
    '登录': {'en': 'Sign In', 'ja': 'ログイン', 'ko': '로그인'},
    '请先登录': {'en': 'Please sign in first', 'ja': 'まずログインしてください', 'ko': '먼저 로그인하세요'},
    '提交中…': {'en': 'Submitting…', 'ja': '送信中…', 'ko': '제출 중…'},
    '账号由管理员统一创建，如无账号请联系管理员': {
        'en': 'Accounts are created by an administrator; contact your admin if you need one.',
        'ja': 'アカウントは管理者が作成します。アカウントがない場合は管理者に連絡してください。',
        'ko': '계정은 관리자가 생성합니다. 계정이 없으면 관리자에게 문의하세요.'},
    '原密码': {'en': 'Current Password', 'ja': '現在のパスワード', 'ko': '현재 비밀번호'},
    '新密码': {'en': 'New Password', 'ja': '新しいパスワード', 'ko': '새 비밀번호'},
    '确认新密码': {'en': 'Confirm New Password', 'ja': '新しいパスワード（確認）', 'ko': '새 비밀번호 확인'},
    '姓名': {'en': 'Name', 'ja': '氏名', 'ko': '이름'},
    '部门': {'en': 'Department', 'ja': '部門', 'ko': '부서'},
    '角色': {'en': 'Role', 'ja': '役割', 'ko': '역할'},
    '工号': {'en': 'Employee No.', 'ja': '社員番号', 'ko': '사원 번호'},
    '手机': {'en': 'Phone', 'ja': '電話番号', 'ko': '전화번호'},
    '邮箱': {'en': 'Email', 'ja': 'メール', 'ko': '이메일'},
    '人员管理': {'en': 'Employees', 'ja': '従業員管理', 'ko': '직원 관리'},
    '部门管理': {'en': 'Departments', 'ja': '部門管理', 'ko': '부서 관리'},
    '生产工单': {'en': 'Work Orders', 'ja': '生産オーダー', 'ko': '작업 지시'},
    '工序管理': {'en': 'Processes', 'ja': '工程管理', 'ko': '공정 관리'},
    '工艺路线': {'en': 'Process Routes', 'ja': '工程ルート', 'ko': '공정 경로'},
    '产品管理': {'en': 'Products', 'ja': '製品管理', 'ko': '제품 관리'},
    '物料档案': {'en': 'Materials', 'ja': '資材マスタ', 'ko': '자재 마스터'},
    '单位换算': {'en': 'Unit Conversion', 'ja': '単位換算', 'ko': '단위 변환'},
    '仓库管理': {'en': 'Warehouses', 'ja': '倉庫管理', 'ko': '창고 관리'},
    '库存': {'en': 'Inventory', 'ja': '在庫', 'ko': '재고'},
    '销售订单': {'en': 'Sales Orders', 'ja': '販売注文', 'ko': '판매 주문'},
    '采购订单': {'en': 'Purchase Orders', 'ja': '購買注文', 'ko': '구매 주문'},
    '客户管理': {'en': 'Customers', 'ja': '顧客管理', 'ko': '고객 관리'},
    '供应商': {'en': 'Suppliers', 'ja': '仕入先', 'ko': '공급업체'},
    '质检单': {'en': 'Inspections', 'ja': '検査証', 'ko': '검사 지시'},
    '打卡': {'en': 'Clock In/Out', 'ja': '打刻', 'ko': '출퇴근 기록'},
    '请假': {'en': 'Leave', 'ja': '休暇', 'ko': '휴가'},
    '考勤': {'en': 'Attendance', 'ja': '勤怠', 'ko': '근태'},
    '薪资': {'en': 'Payroll', 'ja': '給与', 'ko': '급여'},
    '成本': {'en': 'Cost', 'ja': '原価', 'ko': '원가'},
    '文件': {'en': 'Files', 'ja': 'ファイル', 'ko': '파일'},
    '聊天': {'en': 'Chat', 'ja': 'チャット', 'ko': '채팅'},
    '消息': {'en': 'Messages', 'ja': 'メッセージ', 'ko': '메시지'},
    '通知': {'en': 'Notifications', 'ja': '通知', 'ko': '알림'},
    '语言切换': {'en': 'Switch Language', 'ja': '言語切り替え', 'ko': '언어 전환'},
}


def _entries(en, ja, ko):
    """把三语译文组装成词条值，减少下面的重复结构。"""
    return {'en': en, 'ja': ja, 'ko': ko}


# 补充词条：覆盖工作台、侧栏菜单、常用按钮/表头/提示等高频界面文案。
# 全部为本地静态词条，管理员仍可在字典翻译页覆盖任意一条。
_EXTRA_ENTRIES = {
    # 工作台与顶栏
    '您好，': ('Hello, ', 'こんにちは、', '안녕하세요, '),
    '，欢迎回来': (', welcome back', '、おかえりなさい', ', 다시 오신 것을 환영합니다'),
    '集中查看待办工单、库存预警与消息，让车间进展一目了然。': (
        'Overview of open work orders, stock alerts and messages — keep shop floor progress in view.',
        '未完了オーダー、在庫アラート、メッセージをまとめて確認し、現場の進捗をひと目で把握できます。',
        '미완료 작업 지시, 재고 경고, 메시지를 한눈에 확인하여 현장 진행 상황을 파악하세요.'),
    '进入进度看板': ('Go to Progress Board', '進捗ボードへ', '진행 보드로 이동'),
    '进度看板': ('Progress Board', '進捗ボード', '진행 보드'),
    '我的工单': ('My Work Orders', '自分のオーダー', '내 작업 지시'),
    '进行中/待开始': ('In Progress / Not Started', '進行中/未開始', '진행 중/시작 전'),
    '库存预警': ('Stock Alerts', '在庫アラート', '재고 경고'),
    '预警': ('Alerts', 'アラート', '경고'),
    '未读消息': ('Unread Messages', '未読メッセージ', '읽지 않은 메시지'),
    '聊天': ('Chat', 'チャット', '채팅'),
    '待我审批请假': ('Leave Requests for Approval', '承認待ち休暇申請', '승인 대기 휴가 신청'),
    '待我审批': ('Pending My Approval', '承認待ち', '승인 대기'),
    '最新待办工单': ('Latest Open Work Orders', '最新の未完了オーダー', '최신 미완료 작업 지시'),
    '单号': ('Order No.', '伝票番号', '전표 번호'),
    '产品': ('Product', '製品', '제품'),
    '数量': ('Quantity', '数量', '수량'),
    '负责人': ('Owner', '担当者', '담당자'),
    '快捷入口': ('Quick Links', 'クイックアクセス', '빠른 링크'),
    '系统概况': ('System Overview', 'システム概要', '시스템 개요'),
    '在职员工': ('Active Employees', '在籍社員', '재직 직원'),
    '暂无待办工单': ('No open work orders', '未完了オーダーはありません', '미완료 작업 지시가 없습니다'),

    # 侧栏菜单补齐
    '发货单': ('Delivery Notes', '納品書', '납품서'),
    '收货单': ('Receipt Notes', '入庫伝票', '입고 전표'),
    '物料分类': ('Material Categories', '資材分類', '자재 분류'),
    '单位档案': ('Units', '単位マスタ', '단위 마스터'),
    '供应商档案': ('Suppliers', '仕入先マスタ', '공급업체 마스터'),
    '出入库单据': ('Stock Documents', '入出庫伝票', '입출고 전표'),
    '库存查询': ('Inventory', '在庫照会', '재고 조회'),
    '库存流水': ('Stock Ledger', '在庫移動履歴', '재고 이동 내역'),
    '盘点单': ('Stocktaking', '棚卸し', '재고 실사'),
    '调拨单': ('Transfers', '移動伝票', '이동 전표'),
    '产品档案': ('Products', '製品マスタ', '제품 마스터'),
    '客户档案': ('Customers', '顧客マスタ', '고객 마스터'),
    '工序档案': ('Processes', '工程マスタ', '공정 마스터'),
    '不良原因': ('Defect Reasons', '不良原因', '불량 원인'),
    '成本参数': ('Cost Parameters', '原価パラメータ', '원가 매개변수'),
    '成本重算': ('Recalculate Cost', '原価再計算', '원가 재계산'),
    '成本记录': ('Cost Records', '原価履歴', '원가 기록'),
    '考勤打卡': ('Clock In/Out', '打刻', '출퇴근 기록'),
    '打卡记录': ('Clock Records', '打刻履歴', '출퇴근 기록'),
    '月度统计': ('Monthly Summary', '月次集計', '월간 집계'),
    '我的请假': ('My Leave Requests', '自分の休暇申請', '내 휴가 신청'),
    '我的单据': ('My Documents', '自分の伝票', '내 문서'),
    '薪资档案': ('Salary Profiles', '給与マスタ', '급여 마스터'),
    '月度薪资': ('Monthly Payroll', '月次給与', '월급여'),
    '文件资料': ('Documents', 'ファイル資料', '파일 자료'),

    # 通用字段与操作
    '物料': ('Material', '資材', '자재'),
    '单位': ('Unit', '単位', '단위'),
    '编码': ('Code', 'コード', '코드'),
    '基本单位': ('Base Unit', '基本単位', '기본 단위'),
    '取自单位档案': ('From unit master', '単位マスタから取得', '단위 마스터에서 가져옴'),
    '个工作日': ('working days', '営業日', '근무일'),
    '仓库': ('Warehouse', '倉庫', '창고'),
    '单价': ('Unit Price', '単価', '단가'),
    '删除此行': ('Remove row', 'この行を削除', '이 행 삭제'),
    '预览': ('Preview', 'プレビュー', '미리보기'),
    '上传文件': ('Upload File', 'ファイルをアップロード', '파일 업로드'),
    '生成薪资单': ('Generate Payroll', '給与明細を生成', '급여 명세서 생성'),
    '关联工单': ('Related Work Order', '関連オーダー', '관련 작업 지시'),
    '不合格': ('Fail', '不合格', '불합격'),
    '出勤': ('Attendance', '出勤', '출근'),
    '新增分类': ('Add Category', '分類を追加', '분류 추가'),
    '全部分类': ('All Categories', 'すべての分類', '전체 분류'),
    '按分类浏览': ('Browse by Category', '分類で見る', '분류별 보기'),
    '通用': ('General', '一般', '일반'),
    '热门问题': ('Popular Questions', 'よくある質問', '인기 질문'),
    '暂无热门问题': ('No popular questions', 'よくある質問はありません', '인기 질문이 없습니다'),
    '规格': ('Specification', '仕様', '사양'),
    '员工': ('Employee', '従業員', '직원'),
    '补贴': ('Allowance', '手当', '수당'),
    '人工指定': ('Manual Assignment', '手動指定', '수동 지정'),
    '客户名称': ('Customer Name', '顧客名', '고객명'),
    '重新倒排': ('Recalculate Plan', '計画を再算定', '계산 다시'),
    '客户': ('Customer', '顧客', '고객'),
    '单据号': ('Document No.', '伝票番号', '전표 번호'),
    '折合': ('Converted', '換算', '환산'),
    '供应商名称': ('Supplier Name', '仕入先名', '공급업체명'),
    '下单日期': ('Order Date', '注文日', '주문일'),
    '保存后作为订单快照': ('Saved as order snapshot', '保存後は注文スナップショットとして使用', '저장 후 주문 스냅샷으로 사용'),
    '新建订单': ('New Order', '新規注文', '주문 생성'),
    '订单号': ('Order No.', '注文番号', '주문 번호'),
    '确定继续': ('Confirm to Continue', '続行するには確認', '계속하려면 확인'),
    '新建收货单': ('New Receipt', '新規入庫伝票', '입고 전표 생성'),
    '检验项目': ('Inspection Item', '検査項目', '검사 항목'),
    '合格': ('Pass', '合格', '합격'),
    '新建质检单': ('New Inspection', '新規検査証', '검사 지시 생성'),
    '新建发货单': ('New Delivery Note', '新規納品書', '납품서 생성'),
    '新建盘点单': ('New Stocktaking', '新規棚卸し', '실사 전표 생성'),
    '新建调拨单': ('New Transfer', '新規移動伝票', '이동 전표 생성'),
    '入库': ('Stock In', '入庫', '입고'),
    '出库': ('Stock Out', '出庫', '출고'),
    '支持': ('Support', 'サポート', '지원'),
    '日期': ('Date', '日付', '날짜'),
    '人工成本': ('Labor Cost', '人件費', '인건비'),
    '小时': ('Hours', '時間', '시간'),
    '点击': ('Click', 'クリック', '클릭'),
    '仅展示前': ('Showing first', '最初の', '처음'),
    '是否继续': ('Continue?', '続けますか？', '계속하시겠습니까?'),
    '提问': ('Ask', '質問する', '질문하기'),
    '复用': ('Reuse', '再利用', '재사용'),
    '存放位置': ('Location', '保管場所', '보관 위치'),
    '新增薪资档案': ('New Salary Profile', '給与マスタを追加', '급여 마스터 추가'),
    '基本工资': ('Base Salary', '基本給', '기본급'),
    '其他扣款': ('Other Deductions', 'その他の控除', '기타 공제'),
    '实发': ('Net Pay', '支給額', '실지급액'),
    '暂无工单': ('No work orders', 'オーダーがありません', '작업 지시가 없습니다'),
    '优先级': ('Priority', '優先度', '우선순위'),
    '交期': ('Due Date', '納期', '납기일'),
    '还剩': ('Remaining', '残り', '남음'),
    '今天最晚开工': ('Latest start today', '本日最遅開始', '오늘 최신 시작'),
    '已过': ('Elapsed', '経過', '경과'),
    '人工': ('Manual', '手動', '수동'),
    '工序': ('Process', '工程', '공정'),
    '按交期自动倒排': ('Auto schedule by due date', '納期から自動逆算', '납기일 기준 자동 역산'),
    '物料名称': ('Material Name', '資材名', '자재명'),
    '单件用量': ('Usage per Unit', '単位当たり使用量', '단위당 사용량'),
    '合格数量': ('Passed Quantity', '合格数量', '합격 수량'),
    '经手人': ('Handler', '担当者', '담당자'),
    '开始': ('Start', '開始', '시작'),
    '无需填写': ('Optional', '入力不要', '입력 불필요'),
    '历史单位': ('Historical Unit', '旧単位', '이전 단위'),
    '收货仓库': ('Receiving Warehouse', '入庫倉庫', '입고 창고'),
    '收货日期': ('Receiving Date', '入庫日', '입고일'),
    '可按需选择换算单位': ('Choose conversion unit as needed', '必要に応じて換算単位を選択', '필요에 따라 환산 단위 선택'),
    '检验日期': ('Inspection Date', '検査日', '검사일'),
    '检验员': ('Inspector', '検査担当者', '검사자'),
    '判定': ('Verdict', '判定', '판정'),
    '全部类型': ('All Types', 'すべての種類', '전체 유형'),
    '发货仓库': ('Shipping Warehouse', '出庫倉庫', '출고 창고'),
    '发货日期': ('Shipping Date', '出庫日', '출고일'),
    '出库物料': ('Materials to Issue', '出庫資材', '출고 자재'),
    '盘点日期': ('Stocktaking Date', '棚卸し日', '실사일'),
    '调拨日期': ('Transfer Date', '移動日', '이동일'),
    '可抓取': ('Collectable', '収集可能', '수집 가능'),
    '服务端路由零改动': ('No server route changes', 'サーバールート変更不要', '서버 라우트 변경 없음'),
    '参数': ('Parameters', 'パラメータ', '매개변수'),
    '返回列表': ('Back to List', '一覧へ戻る', '목록으로 돌아가기'),
    '岗位': ('Position', '役職', '직책'),
    '关联外层批量表单': ('Linked to outer bulk form', '外側の一括フォームに関連', '외부 일괄 양식에 연결'),
    '自定义': ('Custom', 'カスタム', '사용자 정의'),
    '查询页面名称': ('Search page name', 'ページ名を検索', '페이지 이름 검색'),
    '清空查询': ('Clear search', '検索をクリア', '검색 지우기'),
    '未找到相关页面': ('No matching page', '該当ページがありません', '해당 페이지가 없습니다'),
    '签到时间': ('Check-in Time', '出勤時刻', '출근 시간'),
    '签退时间': ('Check-out Time', '退勤時刻', '퇴근 시간'),
    '暂无打卡记录': ('No clock records', '打刻履歴がありません', '출퇴근 기록이 없습니다'),
    # 考勤打卡页整句（短词「签到/打卡」会误伤长句，必须整句命中优先）
    '今天是': ('Today is', '今日は', '오늘은'),
    '今日签到：': ('Checked in today: ', '本日チェックイン：', '오늘 출근: '),
    '今日尚未签到': ('Not checked in yet today', '本日はまだチェックインしていません', '오늘 아직 출근하지 않았습니다'),
    '今日签退：': ('Checked out today: ', '本日チェックアウト：', '오늘 퇴근: '),
    '今日尚未签退': ('Not checked out yet today', '本日はまだチェックアウトしていません', '오늘 아직 퇴근하지 않았습니다'),
    '我的近期打卡': ('My Recent Clock Records', '最近の打刻履歴', '최근 출퇴근 기록'),
    '签 到': ('Check In', 'チェックイン', '출근'),
    '签 退': ('Check Out', 'チェックアウト', '퇴근'),
    '签到成功：': ('Checked in at ', 'チェックインしました：', '출근 완료: '),
    '签退成功：': ('Checked out at ', 'チェックアウトしました：', '퇴근 완료: '),
    '今日已签到，无需重复操作': ('Already checked in today', '本日は既にチェックイン済みです', '오늘 이미 출근했습니다'),
    '今日已签退': ('Already checked out today', '本日は既にチェックアウト済みです', '오늘 이미 퇴근했습니다'),
    '请先签到再签退': ('Please check in before checking out', 'チェックインしてからチェックアウトしてください', '출근 후 퇴근해 주세요'),
    # 请假/月度/记录页整句，避免短词误伤
    '请假管理': ('Leave Management', '休暇管理', '휴가 관리'),
    '申请人': ('Applicant', '申請者', '신청자'),
    '起止时间': ('Start / End Time', '開始・終了時間', '시작/종료 시간'),
    '事由': ('Reason', '事由', '사유'),
    '批准': ('Approve', '承認', '승인'),
    '驳回': ('Reject', '却下', '기각'),
    '审批意见（可选）': ('Approval Comment (Optional)', '承認コメント（任意）', '승인 의견(선택)'),
    '按部门汇总…': ('Group by Department…', '部門別集計…', '부서별 집계…'),
    '主管视角：部门汇总（含子部门）': ('Supervisor View: By Department (incl. sub-departments)',
                                 '管理者視点：部門別集計（下位部門を含む）', '관리자 관점: 부서별 집계(하위 부서 포함)'),
    '部门成员汇总（': ('Department Members (', '部門メンバー（', '부서 구성원('),
    '缺卡': ('Missing Punch', '打刻なし', '미기록'),
    '查看': ('View', '表示', '보기'),
    '该部门暂无在职员工': ('No active employees in this department', 'この部門に在職社員はいません', '이 부서에 재직 직원이 없습니다'),
    '的打卡记录？可在回收站恢复。': ("'s clock records? Can be restored from the Recycle Bin.",
                                 'の打刻記録？ごみ箱から復元できます。', '의 출퇴근 기록? 휴지통에서 복원할 수 있습니다.'),
    '审批意见': ('Approval Comment', '承認コメント', '승인 의견'),
    '可选': ('Optional', '任意', '선택'),
    '迟到': ('Late', '遅刻', '지각'),
    '早退': ('Early Leave', '早退', '조퇴'),
    '明细': ('Details', '明細', '상세'),
    '星期': ('Day', '曜日', '요일'),
    '周一': ('Mon', '月', '월'),
    '周二': ('Tue', '火', '화'),
    '周三': ('Wed', '水', '수'),
    '周四': ('Thu', '木', '목'),
    '周五': ('Fri', '金', '금'),
    '周六': ('Sat', '土', '토'),
    '周日': ('Sun', '日', '일'),
    '聊天记录会保留。': ('Chat history is kept.', 'チャット履歴は保持されます。', '채팅 기록은 유지됩니다.'),
    '清除': ('Clear', 'クリア', '지우기'),
    '加载更早消息': ('Load earlier messages', '以前のメッセージを読み込む', '이전 메시지 불러오기'),
    '选择该消息': ('Select this message', 'このメッセージを選択', '이 메시지 선택'),
    '撤回消息': ('Recall message', 'メッセージを取り消す', '메시지 철회'),
    '发送': ('Send', '送信', '보내기'),
    '换行': ('New line', '改行', '줄바꿈'),
    '忽略': ('Ignore', '無視', '무시'),
    '删除失败': ('Delete failed', '削除に失敗しました', '삭제 실패'),
    '核算对象': ('Cost Object', '原価対象', '원가 대상'),
    '物料成本': ('Material Cost', '資材コスト', '자재 원가'),
    '总成本': ('Total Cost', '総コスト', '총 원가'),
    '单位成本': ('Unit Cost', '単位コスト', '단위 원가'),
    '确认后保存。': ('Save after confirmation.', '確認してから保存してください。', '확인 후 저장하세요.'),
    '返回工作台': ('Back to Dashboard', 'ダッシュボードへ戻る', '대시보드로 돌아가기'),
    '分类树': ('Category Tree', '分類ツリー', '분류 트리'),
    '批量删除分类': ('Bulk Delete Categories', '分類を一括削除', '분류 일괄 삭제'),
    '下载原文件': ('Download original', '元ファイルをダウンロード', '원본 파일 다운로드'),
    '完整内容请下载原文件': ('Download the original for full content', '全文は元ファイルをダウンロードしてください', '전체 내용은 원본 파일을 다운로드하세요'),
    '首行按表头展示': ('First row shown as header', '最初の行をヘッダーとして表示', '첫 행을 헤더로 표시'),
    '内容预览': ('Content Preview', '内容プレビュー', '내용 미리보기'),
    '维护': ('Maintain', 'メンテナンス', '유지보수'),
    '启用状态': ('Enabled', '有効状態', '활성 상태'),
    '全部状态': ('All Statuses', 'すべての状態', '전체 상태'),

    # 帮助中心与提示
    '抱歉': ('Sorry', '申し訳ありません', '죄송합니다'),
    '知识库暂未收录该问题。建议': ('This question is not in the knowledge base. Try', 'この質問はナレッジベースにありません。', '지식베이스에 해당 질문이 없습니다. 추천:'),
    '换一种说法或输入关键词': ('rephrase or enter keywords', '言い換えるかキーワードを入力', '다른 표현이나 키워드를 입력하세요'),
    '如「迟到」「领料」': ('e.g. "late", "material issue"', '例：「遅刻」「資材受取」', '예: "지각", "자재 수령"'),
    '联系管理员补充': ('Contact your admin to add it', '管理者に追加を依頼してください', '관리자에게 문의하세요'),
    '前往对应业务模块查看。': ('Go to the relevant module.', '該当モジュールで確認してください。', '해당 업무 모듈에서 확인하세요.'),
    '可在回收站恢复。': ('Can be restored from the Recycle Bin.', 'ごみ箱から復元できます。', '휴지통에서 복원할 수 있습니다.'),
    '可在回收站恢复': ('Can be restored from the Recycle Bin', 'ごみ箱から復元できます', '휴지통에서 복원 가능'),
    '确定': ('OK', '確定', '확인'),
    '提示': ('Tip', 'ヒント', '팁'),
    '已创建': ('Created', '作成しました', '생성됨'),
    '已保存': ('Saved', '保存しました', '저장됨'),
    '已删除': ('Deleted', '削除しました', '삭제됨'),
    '已更新': ('Updated', '更新しました', '업데이트됨'),
    '操作成功': ('Operation succeeded', '操作に成功しました', '작업 성공'),
    '操作失败': ('Operation failed', '操作に失敗しました', '작업 실패'),
    '库存不足': ('Insufficient stock', '在庫不足', '재고 부족'),
    '没有权限': ('Permission denied', '権限がありません', '권한이 없습니다'),

    # 考勤班次设置
    '考勤班次设置': ('Shift Settings', '勤務シフト設定', '근무 시간 설정'),
    '班次设置': ('Shift Settings', 'シフト設定', '근무 시간 설정'),
    '上班时间': ('Start Time', '開始時刻', '출근 시간'),
    '下班时间': ('End Time', '終了時刻', '퇴근 시간'),
    '迟到宽限': ('Late Grace', '遅刻猶予', '지각 유예'),
    '早退宽限': ('Early Leave Grace', '早退猶予', '조퇴 유예'),
    '迟到宽限（分钟）': ('Late Grace (min)', '遅刻猶予（分）', '지각 유예(분)'),
    '早退宽限（分钟）': ('Early Leave Grace (min)', '早退猶予（分）', '조퇴 유예(분)'),
    '保存设置': ('Save Settings', '設定を保存', '설정 저장'),
    '当前判定口径': ('Current Rules', '現在の判定基準', '현재 판정 기준'),
    '迟到判定起点': ('Late Cutoff', '遅刻判定時刻', '지각 판정 시각'),
    '早退判定起点': ('Early Cutoff', '早退判定時刻', '조퇴 판정 시각'),
    '考勤班次已保存，迟到早退判定与知识库说明已同步更新。': (
        'Shift settings saved; late/early rules and the knowledge base are updated.',
        'シフト設定を保存しました。遅刻・早退判定とナレッジベースも更新されました。',
        '근무 시간 설정이 저장되었으며, 지각·조퇴 판정과 지식베이스도 갱신되었습니다.'),

    # 单据/排产/人事/薪资等高频状态与提示
    '应用': ('Apply', '適用', '적용'),
    '记录': ('Records', '記録', '기록'),
    '暂无': ('None', 'なし', '없음'),
    '全部': ('All', 'すべて', '전체'),
    '打开': ('Open', '開く', '열기'),
    '录入': ('Entry', '入力', '입력'),
    '档案': ('Master', 'マスタ', '마스터'),
    '申请': ('Application', '申請', '신청'),
    '订单金额': ('Order Amount', '注文金額', '주문 금액'),
    '交货': ('Delivery', '納品', '납품'),
    '右上角': ('top right', '右上', '오른쪽 위'),
    '预计到货': ('Expected Arrival', '到着予定', '도착 예정'),
    '仅看': ('Only', 'のみ', '만'),
    '阈值': ('Threshold', 'しきい値', '임계값'),
    '低于等于阈值红色标注': ('Values at or below the threshold are marked red', 'しきい値以下は赤色で表示', '임계값 이하는 빨간색으로 표시'),
    '低于阈值': ('Below threshold', 'しきい値未満', '임계값 미만'),
    '当前': ('Current', '現在', '현재'),
    '倒排剩余天数': ('Days Remaining', '逆算残日数', '역산 잔여 일수'),
    '计划开工日': ('Planned Start', '計画開始日', '계획 시작일'),
    '普通': ('Normal', '普通', '보통'),
    '已验收': ('Accepted', '検収済み', '검수 완료'),
    '开工预警': ('Start Warning', '開始警告', '시작 경고'),
    '入职': ('Hire Date', '入社日', '입사일'),
    '在职': ('Active', '在籍', '재직'),
    '离职': ('Left', '退職', '퇴직'),
    '全部月份': ('All Months', 'すべての月', '전체 월'),
    '加班费': ('Overtime Pay', '残業手当', '초과근무 수당'),
    '扣款': ('Deduction', '控除', '공제'),
    '按月生成': ('Generate Monthly', '月次生成', '월별 생성'),
    '月份': ('Month', '月', '월'),
    '新建工单': ('New Work Order', '新規オーダー', '작업 지시 생성'),
    '出入库录入': ('Stock In/Out Entry', '入出庫入力', '입출고 입력'),
    '部分发货': ('Partially Shipped', '一部出荷', '부분 출고'),
    '已发货': ('Shipped', '出荷済み', '출고 완료'),
    '部分收货': ('Partially Received', '一部入庫', '부분 입고'),
    '已收货': ('Received', '入庫済み', '입고 완료'),
    '已确认': ('Confirmed', '確認済み', '확인됨'),
    '草稿': ('Draft', '下書き', '초안'),
    '正常': ('Normal', '正常', '정상'),
    '缺勤': ('Absent', '欠席', '결근'),
    '月度': ('Monthly', '月次', '월간'),
    '按月': ('Monthly', '月ごと', '월별'),
    '当月': ('Current Month', '当月', '당월'),
    '天数': ('Days', '日数', '일수'),
    '汇总': ('Summary', '集計', '집계'),
    '统计': ('Statistics', '統計', '통계'),
    '签到': ('Check-in', '出勤', '출근'),
    '签退': ('Check-out', '退勤', '퇴근'),
    '我自己': ('Only Mine', '自分のみ', '내 것만'),
    '缺卡天数': ('Missing Punch Days', '未打刻日数', '출퇴근 누락일수'),
    '工单号': ('Work Order No.', 'オーダー番号', '작업 지시 번호'),
    '页面不存在': ('Page Not Found', 'ページが見つかりません', '페이지를 찾을 수 없습니다'),
    '您访问的页面不存在或已被移除。': (
        'The page you requested does not exist or has been removed.',
        'お探しのページは存在しないか、削除されました。',
        '요청한 페이지가 없거나 삭제되었습니다.'),

    # 字典翻译页
    '新增词条': ('Add Entry', '用語を追加', '항목 추가'),
    '编辑词条': ('Edit Entry', '用語を編集', '항목 편집'),
    '查询中文原文或译文': ('Search source or translation', '原文または訳文を検索', '원문 또는 번역 검색'),
    '词条': ('Entry', '用語', '항목'),
    '系统页面中的中文由本字典翻译成英文 / 日文 / 韩文。顶部状态栏右侧可切换语言，默认中文。': (
        'Chinese text on system pages is translated by this dictionary. Use the language menu at the top right; default is Chinese.',
        'システム画面の中国語はこの辞書で英/日/韓に翻訳されます。右上の言語メニューで切り替えできます。',
        '시스템 화면의 중국어는 이 사전으로 영/일/한어로 번역됩니다. 오른쪽 상단 언어 메뉴에서 전환하세요.'),
    '系统页面中的中文由本字典翻译成英文': (
        'Chinese text on system pages is translated by this dictionary into',
        'システム画面の中国語はこの辞書で次に翻訳されます：',
        '시스템 화면의 중국어는 이 사전으로 다음 언어로 번역됩니다:'),
    '韩文。顶部状态栏右侧可切换语言，默认中文。': (
        'Korean. Use the language menu at the top right; default is Chinese.',
        '韓国語。右上の言語メニューで切り替えられます。既定は中国語です。',
        '한국어. 오른쪽 상단 언어 메뉴에서 전환할 수 있으며 기본은 중국어입니다.'),
    '内置词条开箱即用；点【导入内置词条】把常用文案写入本表后可逐条修改；点【采集页面中文】自动发现模板里尚未收录的文案。': (
        'Built-in entries work out of the box; import them to edit individually, or collect page text to discover new phrases.',
        '組み込み用語はそのまま利用できます。インポートして個別編集するか、ページから収集して新しい文言を追加できます。',
        '내장 항목은 바로 사용할 수 있습니다. 가져와서 개별 수정하거나 페이지에서 수집해 새 문구를 추가하세요.'),
    '已停用或被删除的词条不参与翻译，删除后可在【系统管理 → 回收站】恢复。': (
        'Disabled or deleted entries are not applied; deleted entries can be restored from System → Recycle Bin.',
        '無効または削除された用語は翻訳に使われません。削除後はシステム → ごみ箱で復元できます。',
        '비활성화 또는 삭제된 항목은 번역에 사용되지 않으며, 시스템 → 휴지통에서 복원할 수 있습니다.'),
    '已停用或被删除的词条不参与翻译，删除后可在': (
        'Disabled or deleted entries are not applied; deleted entries can be restored from',
        '無効または削除された用語は翻訳に使われません。削除後は次から復元できます：',
        '비활성화 또는 삭제된 항목은 번역에 사용되지 않으며, 삭제한 항목은 다음에서 복원할 수 있습니다:'),
    '译文留空的语种会保留中文原文；数据库词条优先于内置词条。': (
        'Languages left blank keep the Chinese source; database entries override built-in ones.',
        '訳文が空の言語は中国語原文のままになります。データベース用語は内蔵用語より優先されます。',
        '번역이 비어 있는 언어는 중국어 원문을 유지하며, 데이터베이스 항목이 내장 항목보다 우선합니다.'),
}
BUILTIN_ENTRIES.update({key: _entries(*values) for key, values in _EXTRA_ENTRIES.items()})

# 加班申请单（菜单/表单/审批页整句词条，业务事由字段不翻译）
_OVERTIME_ENTRIES = {
    '加班申请单': ('Overtime Request', '残業申請書', '초과근무 신청서'),
    '加班申请': ('Overtime Application', '残業申請', '초과근무 신청'),
    '加班审批': ('Overtime Approval', '残業承認', '초과근무 승인'),
    '我的加班': ('My Overtime', '自分の残業', '내 초과근무'),
    '加班日期': ('Overtime Date', '残業日', '초과근무 일자'),
    '加班类型': ('Overtime Type', '残業種別', '초과근무 유형'),
    '加班事由': ('Overtime Reason', '残業理由', '초과근무 사유'),
    '加班时长': ('Overtime Hours', '残業時間', '초과근무 시간'),
    '加班小时数': ('Overtime Hours', '残業時間', '초과근무 시간'),
    '周末': ('Weekend', '週末', '주말'),
    '法定节假日': ('Public Holiday', '法定休日', '법정 공휴일'),
    '时长（小时）': ('Hours', '時間', '시간'),
    '开始时间': ('Start Time', '開始時間', '시작 시간'),
    '暂无加班申请': ('No overtime requests', '残業申請はありません', '초과근무 신청이 없습니다'),
    '暂无待审批加班申请': ('No pending overtime requests', '承認待ちの残業申請はありません', '승인 대기 중인 초과근무 신청이 없습니다'),
    '加班申请已提交，等待审批': ('Overtime request submitted, awaiting approval', '残業申請を送信しました。承認をお待ちください', '초과근무 신청이 제출되었습니다. 승인을 기다려 주세요'),
}
BUILTIN_ENTRIES.update({key: _entries(*values) for key, values in _OVERTIME_ENTRIES.items()})

# 全站 UI 整句词条（独立文件维护，消除短词误伤导致的中英拼接）
from app.services.i18n_entries_ui import UI_ENTRIES as _UI_ENTRIES
BUILTIN_ENTRIES.update({key: _entries(*values) for key, values in _UI_ENTRIES.items()})

# WTForms 校验错误提示（field.gettext 拦截后按当前语言翻译）
# 占位符 %(min)s/%(max)s/%(values)s/%(other_name)s 保留在译文里，交给 WTForms 后续格式化；
# 整句命中避免短词条把中文正文切碎（项目国际化约定）。
_FORM_VALIDATION_ENTRIES = {
    '此项为必填': ('This field is required', 'この項目は必須です', '이 항목은 필수입니다'),
    '输入无效': ('Invalid input', '入力が無効です', '입력값이 잘못되었습니다'),
    '邮箱地址无效': ('Invalid email address', 'メールアドレスが無効です', '이메일 주소가 잘못되었습니다'),
    'IP 地址无效': ('Invalid IP address', 'IP アドレスが無効です', 'IP 주소가 잘못되었습니다'),
    'URL 无效': ('Invalid URL', 'URL が無効です', 'URL이 잘못되었습니다'),
    '值无效，必须是以下之一：%(values)s': (
        'Invalid value; must be one of: %(values)s',
        '値が無効です。次のいずれか: %(values)s',
        '값이 잘못되었습니다. 다음 중 하나: %(values)s'),
    '数值不能小于 %(min)s': (
        'Number must be at least %(min)s',
        '数値は %(min)s 以上である必要があります',
        '숫자는 %(min)s 이상이어야 합니다'),
    '数值不能大于 %(max)s': (
        'Number must be at most %(max)s',
        '数値は %(max)s 以下である必要があります',
        '숫자는 %(max)s 이하여야 합니다'),
    '数值必须在 %(min)s 与 %(max)s 之间': (
        'Number must be between %(min)s and %(max)s',
        '数値は %(min)s と %(max)s の間である必要があります',
        '숫자는 %(min)s과 %(max)s 사이여야 합니다'),
    '必须与 %(other_name)s 一致': (
        'Must be equal to %(other_name)s',
        '%(other_name)s と一致する必要があります',
        '%(other_name)s과 같아야 합니다'),
    '不能与 %(other_name)s 一致': (
        'Must not be equal to %(other_name)s',
        '%(other_name)s と一致してはいけません',
        '%(other_name)s과 같으면 안 됩니다'),
    '请输入迟到宽限分钟数': ('Enter late grace minutes', '遅刻許容分数を入力してください', '지각 유예 시간(분)을 입력하세요'),
    '请输入早退宽限分钟数': ('Enter early-leave grace minutes', '早退許容分数を入力してください', '조퇴 유예 시간(분)을 입력하세요'),
}
BUILTIN_ENTRIES.update({key: _entries(*values) for key, values in _FORM_VALIDATION_ENTRIES.items()})

# 按语言缓存译文表与排序键；未翻译的空词条不参与匹配，避免遮挡短词
_CACHE = {}


def _all_entries(lang):
    """合并内置词条与数据库词条（数据库优先），返回中文->译文 dict。"""
    if lang not in LANGUAGES or lang == 'zh':
        return {}
    merged = {src: vals.get(lang, '') for src, vals in BUILTIN_ENTRIES.items()}
    try:
        rows = TranslationEntry.query.filter_by(is_active=True).all()
        for row in rows:
            val = getattr(row, lang, None)
            if val:
                merged[row.source] = val
    except Exception:
        # 表尚未迁移时用内置词条兜底，避免启动期报错
        pass
    return merged


def invalidate_cache():
    """字典内容变更后调用，清除全部语言缓存。"""
    _CACHE.clear()


def _translation_table(lang):
    if lang not in _CACHE:
        _CACHE[lang] = _all_entries(lang)
    return _CACHE[lang]


def _sorted_keys(lang):
    """返回当前语言已翻译词条的长键优先列表。

    只包含真正有译文的词条：采集时生成但尚未翻译的空词条不能挡住短词匹配，
    否则「库存预警」这类长句会整段落空、里面的「预警」也翻不出来。
    """
    cache_key = 'sorted:' + lang
    if cache_key not in _CACHE:
        table = _translation_table(lang)
        # 单字词条只用于整句精确命中，不参与长句切分，避免「的/无/个」把未知文本切碎。
        _CACHE[cache_key] = sorted((k for k, v in table.items() if v and len(k) > 1),
                                   key=len, reverse=True)
    return _CACHE[cache_key]


def translate(text, lang='zh'):
    """把中文文本翻译成目标语言；未命中的片段保留原文。"""
    if not text or lang == 'zh' or lang not in LANGUAGES:
        return text
    table = _translation_table(lang)
    if text in table:
        return table[text]
    # 长句按词条最大匹配替换：先整句命中，再逐片段替换
    result = []
    last = 0
    i = 0
    while i < len(text):
        matched = None
        for key in _sorted_keys(lang):
            if key and text.startswith(key, i):
                matched = key
                break
        if matched and matched in table:
            if last < i:
                result.append(text[last:i])
            result.append(table[matched])
            i += len(matched)
            last = i
        else:
            i += 1
    if last < len(text):
        result.append(text[last:])
    return ''.join(result) if result else text


def collect_template_chinese(template_root):
    """扫描模板目录，返回去重的中文文案列表（用于字典采集）。"""
    from pathlib import Path
    found = set()
    for path in Path(template_root).rglob('*.html'):
        try:
            content = path.read_text(encoding='utf-8')
        except OSError:
            continue
        for seg in _ZH_SEQ.findall(content):
            if len(seg) >= 2:
                found.add(seg)
    return sorted(found)


def import_builtin_entries():
    """把内置词条写入数据库（幂等），返回 (新增数, 跳过数)。"""
    created = skipped = 0
    for source, vals in BUILTIN_ENTRIES.items():
        if TranslationEntry.query.filter_by(source=source).first() is not None:
            skipped += 1
            continue
        db.session.add(TranslationEntry(
            source=source, en=vals.get('en', ''), ja=vals.get('ja', ''),
            ko=vals.get('ko', ''), category='内置词条'))
        created += 1
    db.session.commit()
    invalidate_cache()
    return created, skipped
