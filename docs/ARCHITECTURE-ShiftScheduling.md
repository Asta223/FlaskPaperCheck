# 架构设计：多班次与按时段排产

## 1. 模块与数据流

```
班次档案(Shift) ──> User.shift_id ──> 打卡判定(attendance_service)
      │                                      │
      └──> 排程工作时段(shift_service) ──> L2 build_suggestion(时段版)
```

- 班次是主数据，员工引用班次，考勤与排程都读同一份班次定义（单一口径）。
- 排程仍保持"无状态重算 + session 小参数"架构，时段信息在重算时按班次现算，不落库。

## 2. 数据模型变更

### 2.1 新表 `shifts`（软删除）
| 字段 | 类型 | 说明 |
|---|---|---|
| id | Integer PK | |
| name | String(32) | 班次名称，如"白班" |
| code | String(32) unique | 编码，如 day/night |
| start_time | String(5) | 上班 HH:MM |
| end_time | String(5) | 下班 HH:MM |
| late_grace_min / early_grace_min | Integer | 宽限 0–240 |
| rest_ranges | Text(JSON) | `[{"start":"12:00","end":"13:00"}]` |
| is_cross_day | Boolean | 下班 ≤ 上班时为 True |
| is_deleted | Boolean | 软删除（SoftDeleteMixin） |

### 2.2 `users` 加 `shift_id`（Integer, FK shifts.id, nullable）
空值按默认白班处理。

### 2.3 兼容
`attendance_configs` 单例表保留但不作为主数据源；迁移把值写入白班种子记录。

## 3. 服务层

### 3.1 `app/services/shift_service.py`（新增）
- `get_shift(user_or_id)`：取员工班次，空则默认白班；
- `work_windows(shift, day)`：返回当天工作时段列表 `[(datetime_start, datetime_end)]`，跨天班次拆为两段，扣除 rest_ranges；
- `capacity_hours(shift)`：Σ 工作时段时长（小时）；
- `judge_clock(shift, check_in, check_out, work_date)`：按班次判定迟到/早退分钟与 day_status，处理跨天归集；
- `all_shifts()`：班次下拉数据源（未删除）。

### 3.2 `attendance_service.evaluate_record` 改造
- 从 `_thresholds()`（单例）改为 `shift_service.judge_clock(user.shift, ...)`；
- 跨天：签到日 = work_date；签退若 now.time() ≤ end_time 且 < start_time，视为次日凌晨，归到 work_date 记录；
- 分钟差用完整 datetime（跨天退到次日），避免负值。

### 3.3 `scheduling_service.build_suggestion` 改造
- 新增参数 `shift_windows`（按班次的工作时段）；
- `day_load` 从"按天累计小时"升级为"按时间槽累计小时"；
- `alloc(earliest, hours)` 改为在时段序列上填充，返回具体开始/结束 datetime；
- 保持纯函数、duck typing、不 import models；
- 原 `suggest_start/end`（date）仍输出，新增 `suggest_start_at/end_at`。

## 4. 路由与视图

- `system.shift_list/shift_new/shift_edit/shift_delete` 复用 `system.attendance.manage` 权限；【系统管理 → 班次设置】指向班次列表；原单页设置并入班次编辑。
- `hr.employee_new/edit` 表单加 shift 下拉；`hr.employee_list` 展示班次列。
- `production.schedule` 传班次工作时段给 build_suggestion；模板甘特横轴按时段渲染。

## 5. 迁移（Alembic）
- revision `d5e6f7a8b9c0`（down `c4d5e6f7a8b9`）：建 shifts 表、users.shift_id 列、种子白班/夜班、回填 users.shift_id。
- MySQL 5.5 注意事项：唯一索引与外键并存时先建普通索引；软删除唯一性在应用层校验。

## 6. 权限与菜单
- 不新增权限点（复用 `system.attendance.manage`）。
- 菜单【系统管理 → 班次设置】endpoint 改为 shift_list，名称不变。

## 7. 测试策略
- shift_service 纯函数单测：work_windows 跨天/休息扣除、capacity、judge_clock 跨天归集；
- 路由集成：班次 CRUD 权限、员工指定班次、打卡判定、排程时段；
- 守卫测试 `test_feature_governance.py` 自动校验新增路由权限与 README 同步。
