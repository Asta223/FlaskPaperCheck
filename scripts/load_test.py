# -*- coding: utf-8 -*-
"""轻量并发压测脚本（标准库实现，不额外安装依赖）。

用法：
    venv\\Scripts\\python.exe scripts/load_test.py --url http://127.0.0.1:5000 \
        --users 200 --rounds 3

说明：脚本用真实 HTTP 会话登录一次后并发访问若干只读页面，用于验证 200 并发目标下
Waitress/连接池/过载闸门的协同表现。请在测试环境执行，不要对生产库长时间压测。
"""
import argparse
import http.cookiejar
import re
import statistics
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

PATHS = ('/', '/hr/employees', '/warehouse/inventory', '/production/orders',
         '/attendance/records', '/report/')


def build_opener(base_url, username, password):
    """登录一次，返回带会话 Cookie 的 opener。"""
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    html = opener.open(base_url + '/auth/login', timeout=10).read().decode('utf-8', 'replace')
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html)
    if not match:
        raise SystemExit('登录页未找到 CSRF 令牌')
    data = urllib.parse.urlencode({
        'username': username, 'password': password, 'csrf_token': match.group(1),
    }).encode('utf-8')
    opener.open(base_url + '/auth/login', data=data, timeout=10)
    return opener


def request_once(base_url, opener, path, index):
    started = time.perf_counter()
    try:
        with opener.open(base_url + path, timeout=30) as response:
            status = response.status
            response.read(1024)
        return status, time.perf_counter() - started, ''
    except Exception as exc:  # 压测脚本需要统计失败，不向上抛
        return 0, time.perf_counter() - started, str(exc)


def main():
    parser = argparse.ArgumentParser(description='工厂管理系统并发压测')
    parser.add_argument('--url', default='http://127.0.0.1:5000')
    parser.add_argument('--username', default='admin')
    parser.add_argument('--password', default='admin123')
    parser.add_argument('--users', type=int, default=200, help='并发线程数')
    parser.add_argument('--rounds', type=int, default=3, help='每线程请求轮数')
    args = parser.parse_args()

    base = args.url.rstrip('/')
    opener = build_opener(base, args.username, args.password)
    tasks = [(index % len(PATHS), round_index)
             for round_index in range(args.rounds)
             for index in range(args.users)]
    started = time.perf_counter()
    statuses, latencies, errors = [], [], []
    with ThreadPoolExecutor(max_workers=args.users) as pool:
        futures = [pool.submit(request_once, base, opener, PATHS[path], index)
                   for index, (path, _) in enumerate(tasks)]
        for future in as_completed(futures):
            status, latency, error = future.result()
            statuses.append(status)
            latencies.append(latency)
            if error:
                errors.append(error)
    elapsed = time.perf_counter() - started
    latencies.sort()
    def percentile(pct):
        return latencies[min(len(latencies) - 1, int(len(latencies) * pct))]
    ok = sum(1 for status in statuses if 200 <= status < 400)
    print('请求总数   : %d（%.1f 秒，%.1f req/s）' % (
        len(statuses), elapsed, len(statuses) / elapsed if elapsed else 0))
    print('成功       : %d，失败/限流 : %d' % (ok, len(statuses) - ok))
    print('响应时间   : 平均 %.3fs / P50 %.3fs / P95 %.3fs / 最大 %.3fs' % (
        statistics.mean(latencies), percentile(0.5), percentile(0.95), latencies[-1]))
    if errors:
        print('错误样例   : %s' % errors[0][:160])


if __name__ == '__main__':
    main()
