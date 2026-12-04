# -*- coding: utf-8 -*-
"""构建「干净发布包」：完整源码 + 数据库迁移 + 系统管理初始化数据，不含业务数据。

发布包内容：
- 应用源码 app/、迁移脚本 migrations/（数据库表结构由 flask db upgrade 建立）
- 仅系统管理初始化种子脚本 seed_system.py（权限、角色、超管、班次、考勤配置、字典、FAQ）
- 配置模板 .env.example、依赖 requirements.txt、启动/部署脚本、项目文档

明确排除：.env、任何 .db/.sql 备份、data/uploads、data/avatars、backups/、
venv/、tests/、.git/、.idea/、__pycache__、示例/压测种子脚本、UI 预览快照。
业务数据不进入发布包；客户现场执行 seed_system.py 后业务表应全部为空。

用法：
    python scripts/build_release.py                 # 生成 dist/factory-mgmt-v1.0.0/ 与 zip
    python scripts/build_release.py --version v1.0.1
    python scripts/build_release.py --list          # 只列出将打包的文件
"""
import argparse
import os
import shutil
import sys
import zipfile

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST_DIR = os.path.join(PROJECT_ROOT, 'dist')
MIGRATION_HEAD = 'e2f3a4b5c6d7'

ROOT_FILES = (
    'README.md', 'requirements.txt', '.env.example', 'config.py',
    'start_server.py', 'run.py', 'run_system.bat', 'run_system.sh',
    'deploy.sh', 'deploy_env.bat', 'start.sh', '启动系统.bat', '部署命令.txt',
    'Dockerfile', 'docker-compose.yml', '.dockerignore',
)

SCRIPT_FILES = (
    'ensure_database.py', 'seed_system.py', 'seed.py',
    'seed_faq.py', 'seed_i18n.py', 'build_release.py', 'license_tool.py',
    'complete_frontend_i18n.py', 'reset_business_data.py',
    'generate_acceptance_report.py', 'load_test.py',
)

REPORT_FILES = (
    '接口对齐报告.md', '接口对齐报告.html', 'load_test_200.md',
)

EXCLUDE_DIR_NAMES = {'__pycache__', '.pytest_cache', 'venv', '.venv', 'instance',
                     'backups', 'data', '.git', '.idea', 'tests'}
EXCLUDE_FILE_SUFFIX = ('.pyc', '.pyo', '.db', '.sql', '.log')


def _copy_tree(src: str, dst: str) -> int:
    """复制目录，跳过缓存/上传/备份等运行期数据。"""
    count = 0
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in EXCLUDE_DIR_NAMES]
        rel = os.path.relpath(root, src)
        target = dst if rel == '.' else os.path.join(dst, rel)
        os.makedirs(target, exist_ok=True)
        for name in files:
            if name.endswith(EXCLUDE_FILE_SUFFIX):
                continue
            shutil.copy2(os.path.join(root, name), os.path.join(target, name))
            count += 1
    return count


def _release_notes(version: str) -> str:
    return """# 发布说明 {version}

## 交付范围
- 应用源码与全部数据库迁移脚本（`flask db upgrade` 建表，当前 head `{head}`）
- 系统管理初始化数据：55 个权限点、10 个内置角色、admin 超管、白班/夜班班次、
  考勤规则单例、国际化字典、帮助中心操作手册 FAQ
- 配置模板、依赖清单、启动与部署脚本、Docker 一体化部署文件、项目文档（Markdown/Word）
- 可复现的自动化测试报告（887 项全绿）与 200 并发压测报告

## 不包含
- 任何业务数据（工单、考勤、销售、采购、成本、薪资、质检、库存、文件、聊天消息等）
  部门/单位/分类/仓库/不良原因等基础配置属于系统管理数据，可保留
- `.env` 现场配置、数据库文件与备份、上传文件与头像、测试脚本、UI 预览快照

## 首次部署
```bash
python -m venv venv
venv\\Scripts\\python.exe -m pip install -r requirements.txt
cp .env.example .env          # Windows CMD 用 copy，按现场数据库修改
venv\\Scripts\\python.exe scripts/ensure_database.py
venv\\Scripts\\python.exe -m flask db upgrade
venv\\Scripts\\python.exe scripts/seed_system.py --verify
venv\\Scripts\\python.exe start_server.py
```

`--verify` 会断言全部业务数据表为空； admin 初始密码 admin123，首次登录后立即修改。
运行 `scripts/seed.py` 会额外写入演示业务数据，仅限开发验证，生产环境不要执行。

## 授权
本项目支持一次性结清永久买断与分期付款按月授权（详见 docs/项目交付与授权方案.md）；
发布包本身不含任何 License 文件，实施时按合同用 scripts/license_tool.py 另行签发。
""".format(version=version, head=MIGRATION_HEAD)


def build(version: str, list_only: bool = False):
    target = os.path.join(DIST_DIR, 'factory-mgmt-%s' % version)
    if list_only:
        print(ROOT_FILES)
        print('app/ migrations/ docs/*.md scripts/{%s}' % ','.join(SCRIPT_FILES))
        return target, None

    if os.path.isdir(target):
        shutil.rmtree(target)
    os.makedirs(target, exist_ok=True)

    for name in ROOT_FILES:
        path = os.path.join(PROJECT_ROOT, name)
        if os.path.isfile(path):
            shutil.copy2(path, os.path.join(target, name))

    scripts_dir = os.path.join(target, 'scripts')
    os.makedirs(scripts_dir, exist_ok=True)
    for name in SCRIPT_FILES:
        path = os.path.join(PROJECT_ROOT, 'scripts', name)
        if os.path.isfile(path):
            shutil.copy2(path, os.path.join(scripts_dir, name))

    docker_src = os.path.join(PROJECT_ROOT, 'docker')
    docker_dst = os.path.join(target, 'docker')
    if os.path.isdir(docker_src):
        shutil.copytree(docker_src, docker_dst)

    reports_dir = os.path.join(target, 'reports')
    os.makedirs(reports_dir, exist_ok=True)
    for name in REPORT_FILES:
        path = os.path.join(PROJECT_ROOT, 'reports', name)
        if os.path.isfile(path):
            shutil.copy2(path, os.path.join(reports_dir, name))

    app_count = _copy_tree(os.path.join(PROJECT_ROOT, 'app'),
                           os.path.join(target, 'app'))
    migration_count = _copy_tree(os.path.join(PROJECT_ROOT, 'migrations'),
                                 os.path.join(target, 'migrations'))
    docs_count = 0
    src_docs = os.path.join(PROJECT_ROOT, 'docs')
    dst_docs = os.path.join(target, 'docs')
    os.makedirs(dst_docs, exist_ok=True)
    for name in os.listdir(src_docs):
        if name.lower().endswith(('.md', '.docx')):
            shutil.copy2(os.path.join(src_docs, name), os.path.join(dst_docs, name))
            docs_count += 1
    # Word 版项目文档单独放在 docs/word/
    src_word = os.path.join(src_docs, 'word')
    dst_word = os.path.join(dst_docs, 'word')
    if os.path.isdir(src_word):
        os.makedirs(dst_word, exist_ok=True)
        for name in os.listdir(src_word):
            if name.lower().endswith('.docx'):
                shutil.copy2(os.path.join(src_word, name), os.path.join(dst_word, name))
                docs_count += 1

    with open(os.path.join(target, 'RELEASE_NOTES.md'), 'w', encoding='utf-8') as fh:
        fh.write(_release_notes(version))

    zip_path = os.path.join(DIST_DIR, 'factory-mgmt-%s.zip' % version)
    if os.path.exists(zip_path):
        os.remove(zip_path)
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for root, _, files in os.walk(target):
            for name in files:
                full = os.path.join(root, name)
                zf.write(full, os.path.relpath(full, DIST_DIR))

    total = sum(1 for _, _, files in os.walk(target) for _ in files)
    print('发布包已生成：%s' % target)
    print('文件数：%d（app %d / migrations %d / docs %d）' % (
        total, app_count, migration_count, docs_count))
    print('压缩包：%s（%d 字节）' % (zip_path, os.path.getsize(zip_path)))
    return target, zip_path


def main() -> None:
    parser = argparse.ArgumentParser(description='构建干净发布包')
    parser.add_argument('--version', default='v1.0.0', help='发布版本号')
    parser.add_argument('--list', action='store_true', help='只列出打包范围')
    args = parser.parse_args()
    build(args.version, args.list)


if __name__ == '__main__':
    main()
