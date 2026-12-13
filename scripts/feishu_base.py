"""Read and write the three model-research tables through lark-cli."""

import json
from pathlib import Path
import re
import shutil
import subprocess
from urllib.parse import urlsplit


def lark_executable():
    path = shutil.which('lark-cli.exe') or shutil.which('lark-cli')
    if path and Path(path).suffix.lower() in ('', '.exe'):
        return path
    shim = shutil.which('lark-cli.cmd')
    if shim:
        binary = Path(shim).parent / 'node_modules/@larksuite/cli/bin/lark-cli.exe'
        if binary.is_file():
            return str(binary)
    raise ValueError('找不到 lark-cli。请确认飞书 CLI 已安装并加入 PATH。')


class FeishuBase:
    def __init__(self, base, work_dir):
        self.executable = lark_executable()
        self.work_dir = work_dir
        self.file_number = 0
        if urlsplit(base).scheme == 'https':
            result = self._run('+url-resolve', '--url', base)
            if result['resource_type'] != 'bitable':
                raise ValueError('目标必须是飞书多维表格。')
            base = result['base_token']
        if not re.fullmatch(r'[A-Za-z0-9]+', base):
            raise ValueError('请传入飞书多维表格入口或 Base token。')
        self.token = base

    def _run(self, command, *args):
        argv = [self.executable, 'base', command, '--as', 'user', *args]
        result = subprocess.run(argv, cwd=self.work_dir, capture_output=True,
                                encoding='utf-8', timeout=120, check=False)
        if result.returncode:
            message = (result.stderr or result.stdout).strip()
            raise ValueError(f'{command} 失败，请重新读取状态后再处理。{message[-3000:]}')
        response = json.loads(result.stdout)
        if 'ok' not in response and command == '+record-list':
            return response  # NDJSON 的标准输出是 manifest。
        if response.get('ok') is not True:
            raise ValueError(f'{command} 返回异常结果。')
        return response['data']

    def tables(self):
        return self._run('+table-list', '--base-token', self.token)['tables']

    def fields(self, table_id):
        fields = self._run('+field-list', '--base-token', self.token, '--table-id', table_id)['fields']
        return [self._expand_field_options(table_id, field) if field.get('truncated') else field
                for field in fields]

    def _expand_field_options(self, table_id, field):
        field_id = field['id']
        preview = field['options']
        expected = len(preview) + field['remaining_options_count']
        options = []
        while len(options) < expected:
            page = self._run('+field-search-options', '--base-token', self.token, '--table-id', table_id,
                             '--field-id', field_id, '--offset', str(len(options)), '--limit', '200')
            if page['field_id'] != field_id or page['total'] != expected or not page['options']:
                raise ValueError(f'字段 {field_id} 的选项在读取期间有变更。')
            options.extend(page['options'])
        if (len(options) != expected or options[:len(preview)] != preview
                or len({option['name'] for option in options}) != expected):
            raise ValueError(f'字段 {field_id} 的选项顺序或数量在读取期间有变更。')
        summary_keys = {'truncated', 'truncated_options_count', 'remaining_options_count'}
        return {k: v for k, v in field.items() if k not in summary_keys} | {'options': options}

    def records(self, table_id, revision, fields):
        project = [arg for field in fields for arg in ('--field-id', field['id'])]
        expected_fields = {field['name']: field['id'] for field in fields}
        offset = 0
        while True:
            self.file_number += 1
            filename = f'records-{self.file_number}.ndjson'
            page = self._run('+record-list', '--base-token', self.token, '--table-id', table_id,
                             '--format', 'ndjson', '--limit', '1000', '--offset', str(offset),
                             '--output', filename, *project)
            actual_fields = {name: col['field_id'] for name, col in page['columns'].items()
                             if name != 'record_id'}
            if (page['rev'] != revision or page['table_id'] != table_id
                    or page['base_token'] != self.token or actual_fields != expected_fields):
                raise ValueError(f'表 {table_id} 在读取期间有变更，请刷新后重试。')
            path = self.work_dir / filename
            rows = path.read_text(encoding='utf-8-sig').splitlines()
            if len(rows) != page['records_count']:
                raise ValueError(f'表 {table_id} 的记录文件不完整。')
            yield from (json.loads(row) for row in rows)
            if not page['has_more']:
                return
            next_offset = page['next_offset']
            if not isinstance(next_offset, int) or next_offset <= offset:
                raise ValueError(f'表 {table_id} 的分页未向前推进。')
            offset = next_offset

    def _write(self, command, table_id, data):
        path = self.work_dir / 'payload.json'
        path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        return self._run(command, '--base-token', self.token, '--table-id', table_id,
                         '--json', f'@{path.name}')

    def create(self, table_id, rows):
        result = self._write('+record-batch-create', table_id, {'create_records': rows})
        ids = result['record_id_list']
        if len(ids) != len(rows) or len(set(ids)) != len(ids):
            raise ValueError('飞书返回的新增记录 ID 不完整，请先重新预览。')

    def update(self, table_id, updates):
        self._write('+record-batch-update', table_id, {'update_records': updates})
