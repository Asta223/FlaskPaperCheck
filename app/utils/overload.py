# -*- coding: utf-8 -*-
"""过载保护：并发请求闸门 + 按 IP/端点滑动窗口限流。

目标是在 200 并发用户场景下保留余量：默认同时处理 180 个请求，超出的请求快速
返回 503；每个 IP 每分钟 300 次普通请求，登录 20 次，报表/导出/打印等重操作
30 次。计数器仅内存、单实例有效，适合本项目单体部署。
"""
import threading
import time
from collections import defaultdict, deque

HEAVY_ENDPOINTS = {
    'report.report_run', 'report.report_export', 'label.print_labels',
    'data_import.import_form', 'hr.employee_export_csv',
    'attendance.export_csv', 'warehouse.export_inventory_csv',
}


class OverloadGuard:
    """线程安全的并发与频率闸门。"""

    def __init__(self):
        self._lock = threading.Lock()
        self._active = 0
        self._max_concurrent = 180
        self._limits = {'normal': 300, 'login': 20, 'heavy': 30}
        self._hits = defaultdict(deque)
        self._stats = {'accepted': 0, 'rejected_concurrent': 0, 'rejected_rate': 0}

    def configure(self, max_concurrent=180, normal=300, login=20, heavy=30):
        with self._lock:
            self._max_concurrent = max(1, int(max_concurrent))
            self._limits = {'normal': max(1, int(normal)),
                            'login': max(1, int(login)),
                            'heavy': max(1, int(heavy))}

    def acquire(self) -> bool:
        with self._lock:
            if self._active >= self._max_concurrent:
                self._stats['rejected_concurrent'] += 1
                return False
            self._active += 1
            self._stats['accepted'] += 1
            return True

    def release(self) -> None:
        with self._lock:
            if self._active > 0:
                self._active -= 1

    def allow(self, ip: str, endpoint: str) -> bool:
        bucket = ('login' if endpoint == 'auth.login'
                  else 'heavy' if endpoint in HEAVY_ENDPOINTS else 'normal')
        limit = self._limits[bucket]
        key = (ip or 'unknown', bucket)
        now = time.monotonic()
        with self._lock:
            queue = self._hits[key]
            while queue and queue[0] <= now - 60:
                queue.popleft()
            # 防止 IP 字典无限增长（极端扫描场景）
            if len(self._hits) > 2000:
                for stale in [k for k, v in self._hits.items() if not v]:
                    self._hits.pop(stale, None)
            if len(queue) >= limit:
                self._stats['rejected_rate'] += 1
                return False
            queue.append(now)
            return True

    def metrics(self) -> dict:
        with self._lock:
            return {
                'active_requests': self._active,
                'max_concurrent': self._max_concurrent,
                'limits_per_minute': dict(self._limits),
                'accepted': self._stats['accepted'],
                'rejected_concurrent': self._stats['rejected_concurrent'],
                'rejected_rate': self._stats['rejected_rate'],
            }


guard = OverloadGuard()
