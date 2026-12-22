"""Validate evidence-backed batches and merge them into the SQLite model library."""

from contextlib import closing
import json
from model_research_sync import (COUNTS, DATES, FIELDS, LINKS, MULTI, count_value, date_value, dump,
                                 ensure_model_columns, is_empty, nominal_weight_bits, open_database,
                                 stored_weight_bits, strings, text_value, weight_bits_values)
from research_sources import LICENSES, channel_url, hosted_repo, https_url, hub_account, repo_page, site_key


MODALITIES = '文本 图像 音频 视频'
VOCABULARY = {field: set(values.split()) for field, values in {
    'channel_types': '官方 聚合 评测 论文', 'collection_targets': '原生模型 模型变体 Benchmark',
    'variant_type': '量化 微调 继续训练 偏好对齐 蒸馏 剪枝 权重编辑 适配器 合并 格式转换 镜像 后训练 组件组合 组件提取 随机初始化',
    'input_modalities': MODALITIES, 'output_modalities': MODALITIES + ' 向量 分数',
    'runtimes': ('Transformers PEFT llama.cpp Strata vLLM SGLang TensorRT-LLM MLX Diffusers '
                 'DiffSynth-Studio ComfyUI LiteRT PyTorch PaddlePaddle ESPnet Cactus'),
    'precisions': ('FP32 BF16 FP16 FP8 FP4 TF32 INT8 INT4 NF4 CQ4 Q8_0 Q6_K Q5_K_M Q4_K_M IQ4_XS NVFP4 MXFP4 '
                   'Q2_0 Q2_K Q3_K_S Q3_K_M Q3_K_L Q4_0 Q4_K_S IQ2_XXS IQ2_XS IQ2_S '
                   'IQ3_XXS IQ3_S IQ3_M IQ4_NL PQ2_0 PTQ1_0 TQ1_0 TQ2_0 EXL3 Q5_1 Q2_K_S IQ2_M IQ3_XS '
                   'Q1_0 IQ1_S IQ1_M Q3_K Q4_K Q5_K Q5_0 MXFP8 T3_2 P5_1 U27_1 U81_1 TQ9_128 TQ27_128 '
                   'AI65NL AIF25_V3 AIT3_U AIT3_U2_512 AIT4_U AIT4_U2_512 AIT5_U '
                   'FITQ_T2 FITQ_T2P5 FITQ_T3 FITQ_T3P5 FITQ_T4 FITQ_T5 PT3_0 SD4_256 MLX-Affine '
                   'Q4_1 INT16 RCO4 TRL2 TRL3 TRL4 TRL5 SHI4P SQ6 VQ12 VQ16 '
                   'C1_G16_K2048 C1_G16_K512 SQ4-G4A1S1 SQ5-G4A1S1 SQ6-G4A1S1 SIQ3.00 SIQ3.50 SIQ4.25 q4tp q8_2f '
                   'Q4_0_ROCMFP4 Q6_0_ROCMFPX Q8_0_ROCMFPX ROCMIQ2_XXS'),
    'task_types': ('基座 通用 专项问答 推理 代码 数学 Agent 环境模拟 翻译 文本续写 文本编辑 结构化生成 向量 重排序 分类与决策 评测与安全 '
                   'OCR 视觉感知 图像生成 图像编辑 视频生成 语音识别 语音合成 音乐与音效 音频处理'),
    'license': ('Apache-2.0 MIT BSD-2-Clause BSD-3-Clause GPL-3.0 CC-BY-4.0 CC-BY-NC-4.0 '
                'CC-BY-NC-SA-4.0 Llama-3.1 Llama-3.2 Llama-3.3 Gemma 专有 未声明'),
}.items()}
VOCABULARY['runtimes'].update({
    'ONNX Runtime', 'LM Studio', 'Core ML', 'Transformers.js', 'NeMo', 'sherpa-onnx',
    'Sentence Transformers', 'timm', 'Ollama', 'ExLlamaV3', 'transcribe.cpp', 'audio.cpp',
    'speech.cpp', 'stable-audio-tools', 'OpenVINO', 'WebLLM', 'diffgemma-mps',
    'CrispASR', 'Haas-ASR-Java', 'parakeet.cpp', 'RapidSpeech.cpp', 'Starling', 'onnx-asr', 'cortiq', 'NumPy',
    'OpenASR', 'NInfer', 'fni8-serve', 'ExecuTorch', 'SkyVision.cpp', 'CrispEmbed',
    'MercanRuntime', 'Candle', 'whisper.cpp', 'vLLM-Omni', 'Vibe', 'ATOM',
    'Kapitsa', 'Oasis', 'mistral.rs', 'fusor-ai', 'Orinfer', 'transformers-mblt', 'magenta-realtime', 'pocket-tts', 'Ixian Hexagon SDK', 'MediaPipe', 'arc-transcriber',
})
VOCABULARY['precisions'].update({'Core ML 3-bit Palettization', 'Core ML 6-bit Palettization', 'int6p'})
VOCABULARY['task_types'].update({'测试夹具', '权重组件', '推测解码'})
VOCABULARY['precisions'].add('Q5_K_S')
VOCABULARY['precisions'].update({'CQ2', 'Q8A64'})
VOCABULARY['precisions'].update({
    'UD-Q2_K_XL', 'UD-Q3_K_XL', 'UD-Q4_K_XL', 'UD-Q5_K_XL',
    'UD-Q8_K_XL', 'UD-IQ4_XS', 'Q1_0_S', 'Q1_0_XS',
    'Q2_K_XS', 'Q2_K_XXS', 'Q2_K_XL', 'Q4_K_XL',
    'CPTC_INT8', 'Gyro-L', 'Gyro-M', 'm3_trellis',
    'WV-v6.5',
})
VOCABULARY['precisions'].update({
    'IQ4_NT', 'IQ3_NT', 'IQ5_K', 'IQ4_KS', 'IQ3_KS', 'IQ4_K', 'IQ6_K',
    'RDNA_Q4A', 'RDNA_Q5A', 'RDNA_Q6I', 'RDNA_Q8I',
    'TURBOQUANT_TQ2_G32', 'TURBOQUANT_TQ3_G32', 'VQ3_64',
    'EM1D_Q3', 'EM1D_Q4', 'EM1D_Q6', 'EM1D_Q8', 'EM2D_K16', 'EM2D_K32', 'TQ2_T', 'TQP6', 'TQP7',
    'Q4_0_ROCMFP4_FAST', 'ROCMIQ1_S', 'CAN128', 'CAN128L', 'hVQ', 'UINT8',
    'E8P_Q4', 'q4_g64_fp16', 'q5_g64_fp16', 'q6_g64_fp16', 'q8_g32_fp16', 'FERMION_FIVE_VALUE', 'LB2_BIN', 'Q4T', 'INT2', 'NF4DQ', 'q7b32',
})
VOCABULARY['license'].update({
    'Apache-2.0 与 Gemma',
    'FLUX Kommunity License v1.0 与 Apache-2.0',
    'INF License (2024-07-16)', 'Qwen4-35B-A3B-Uncensored-ja 非商业使用条款',
    'Qwen4-35B-A3B-Humanlike-Chat 非商业研究条款', '按权重文件或组件分别授权',
    'LTX-2.x Community License Agreement', 'StyleTTS 2 预训练权重使用条款',
    'Qwen3.5-27B-WebNovel-Writer-zh 研究与个人使用条款',
    'Wicked-Stuff 个人非商业使用条款', 'XORTRON Restricted Access & Authorized-Use Agreement',
    'Mistral Modified MIT License',
    'Apache-2.0 与 CC-BY-4.0', 'Apache-2.0 与 OpenMDW-1.1', 'License Terms of ContextPilot-8B', 'License Terms of ContextPilot-E4B', 'License Terms of ContextPilot-14B', 'Milliwatt Labs Model License 1.0', 'MiniMax-Music3 Community License',
    'Qwen License Agreement', 'Swift Open License 1.0', 'Tencent Hunyuan Community License Agreement',
    'Tontaube Community Model License 1.0',
    'Modified AI Pubs OpenRAIL-M', 'Underdog Non-Commercial License 1.0',
    'DealignAI Community Model License v0.3', 'DeepSeek Model License',
    'RLWRLD Model License v1.0', 'Stellon Labs Community License Agreement', 'CreativeML Open RAIL++-M',
    'GLM-5.3 License', 'Dialogs OpenRAIL License', 'Omko Open Model License v1.0', 'Llama-3',
    'BreezeBlue Research and Non-Commercial License Agreement', 'OPT-175B License Agreement',
    'Kanana Open License Agreement', 'Mistral AI Research License',
    'Apple Machine Learning Research Model License Agreement', 'Zhiman Non-Commercial Research License v1.0',
    'Fish Audio Community License Agreement', 'Fish Audio Research License Agreement',
    'FLUX Non-Commercial License', 'Distil Labs R&D Model License', 'dots.mocr License Agreement',
    'OpenMDW-1.1',
    'LFM Open License v1.0',
    'PLaMo Community License',
    'Sapiens2 License',
    'Qwen Research License Agreement',
    'NVIDIA Nemotron Open Model License',
    'NVIDIA Open Models License', 'NVIDIA Open Model Agreement',
    'AGPL-3.0',
    'CC-BY-SA-3.0', 'CC-BY-SA-4.0',
    'Lyric Community License',
    'Qwen Community License 1.0',
    'Health AI Developer Foundations Terms of Use',
    'BigCode OpenRAIL-M',
    'NetEase Youdao Model Use License Agreement',
    'CC-BY-NC-ND-3.0',
    'Llama-2',
    'balbal Community License 1.1',
    'Fastino Community License',
    'MiniMax H3 Community License',
    'PolyForm Strict 1.0.0',
    'NVIDIA One-Way Noncommercial License',
    'Coqui Public Model License 1.0.0',
    'Tencent Hy License 1.0',
    'MiniMax Community License',
    'Stability AI Community License',
})
AUTOMATIC_MODEL_FACTS = ('input_modalities', 'output_modalities', 'runtimes', 'scale',
                         'precisions', 'task_types', 'license')


def required_text(row, key):
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{key} 应为非空文本。')
    return value.strip()


def url_lines(value):
    if value is None or value == '':
        return []
    if isinstance(value, str):
        parts = value.splitlines()
    elif isinstance(value, list):
        parts = value
    else:
        raise ValueError('链接应为文本或字符串数组。')
    lines = []
    for part in parts:
        if not isinstance(part, str) or not part.strip():
            continue
        lines.append(https_url(part))
    return lines


def merge_urls(current, proposed):
    merged = []
    seen = set()
    for line in url_lines(current) + url_lines(proposed):
        key = channel_url(line)
        if key not in seen:
            seen.add(key)
            merged.append(line)
    return '\n'.join(merged)


def account_entries(value):
    if not value:
        return []
    if isinstance(value, str):
        entries = []
        for line in value.splitlines():
            channel, separator, url = line.partition('｜')
            if separator and channel.strip() and url.strip():
                entries.append((channel.strip(), https_url(url)))
        return entries
    if not isinstance(value, list):
        raise ValueError('渠道账号应为文本或对象数组。')
    entries = []
    for item in value:
        validate_object(item, {'channel', 'url'})
        entries.append((required_text(item, 'channel'), https_url(required_text(item, 'url'))))
    return entries


def format_accounts(entries):
    return '\n'.join(f'{channel}｜{url}' for channel, url in entries)


def official_site(url):
    checked = https_url(url)
    return None if hub_account(checked) else checked


def values_for(table, row):
    values = {}
    for column in FIELDS[table]:
        if column not in row or column in LINKS or row[column] is None:
            continue
        if column == 'variant_type' and row[column] == '主体':
            continue
        if column == 'url':
            joined = merge_urls(None, row[column])
            if joined:
                values[column] = joined
            continue
        if column == 'weight_bits':
            value = weight_bits_values(row[column])
            options = set()
        elif column in MULTI:
            value = strings(row[column])
            options = set(value)
        elif column in DATES:
            value = date_value(column, row[column])
            options = set()
        elif column in COUNTS:
            value = count_value(column, row[column])
            options = set()
        else:
            value = text_value(column, row[column])
            options = {value} if value else set()
        if column in VOCABULARY and options - VOCABULARY[column]:
            raise ValueError(f'{FIELDS[table][column]} 有词表外取值：{sorted(options - VOCABULARY[column])}')
        if not is_empty(value):
            values[column] = value
    return values


def find(db, table, key):
    if table == 'models':
        publisher_id, name = key
        return db.execute(
            'SELECT * FROM models WHERE publisher_id IS ? AND name = ? COLLATE NOCASE',
            (publisher_id, name)).fetchone()
    return db.execute(f'SELECT * FROM {table} WHERE name = ?', key).fetchone()


def key_for(table, row):
    return (required_text(row, 'name'),)


def insert(db, table, values):
    placeholders = ', '.join('?' for _ in values)
    data = [dump(value) if column in MULTI else value for column, value in values.items()]
    return db.execute(f'INSERT INTO {table} ({", ".join(values)}) VALUES ({placeholders})', data).lastrowid


def report_issue(report, table, key, source, **details):
    report['issues'].append({'table': table, 'key': key, 'source_url': source, **details})


def resolved_limitations(existing, patch):
    labels = {FIELDS['models'][column] for column in patch if column in FIELDS['models']}
    lines = []
    for line in existing.splitlines():
        fields, separator, reason = line.partition('｜')
        if separator:
            remaining = [field for field in fields.split('、') if field not in labels]
            if remaining:
                lines.append('、'.join(remaining) + separator + reason)
        else:
            lines.append(line)
    return '\n'.join(lines) or None


def merge_row(db, table, key, values, source, report):
    existing = find(db, table, key)
    if table == 'models':
        incoming = values.get('precisions')
        stored = strings(json.loads(existing['precisions'])) if existing and existing['precisions'] else None
        previous_widths = stored_weight_bits(existing['weight_bits']) if existing else []
        if stored and incoming and incoming != stored:
            additions = set(stored) < set(incoming) and set(previous_widths) <= set(values.get('weight_bits', []))
            if 'weight_bits' in values and not additions:
                report_issue(report, table, key, source, field='weight_bits',
                             stored=previous_widths, proposed=values.pop('weight_bits'),
                             reason='本批精度与已有记录冲突。')
        else:
            limitations = values.get('limitations')
            if stored and existing['limitations']:
                limitations = '\n'.join(filter(None, (existing['limitations'], limitations)))
            inferred = nominal_weight_bits(incoming or stored, limitations)
            if inferred is not None:
                if inferred not in values.get('weight_bits', [inferred]):
                    raise ValueError('位宽与已核实的精度不一致。')
                if not previous_widths:
                    values.setdefault('weight_bits', [inferred])
    if not existing:
        row_id = insert(db, table, values)
        report['created'][table] += 1
        return row_id
    patch = {}
    for column, value in values.items():
        current = existing[column]
        if column == 'weight_bits':
            current = stored_weight_bits(current)
        elif column in MULTI and current:
            current = strings(json.loads(current))
        if column == 'url':
            merged = merge_urls(current, value)
            if merged and merged != (current or ''):
                patch[column] = merged
            continue
        if column in COUNTS:
            if is_empty(current) or value > current:
                patch[column] = value
            continue
        if is_empty(current) or column == 'weight_bits' and set(current) < set(value):
            patch[column] = value
        elif current != value:
            report_issue(report, table, key, source, field=column, stored=current, proposed=value)
    if table == 'models' and existing['limitations'] and patch:
        shortened = resolved_limitations(existing['limitations'], patch)
        if shortened != existing['limitations']:
            patch['limitations'] = shortened
    if patch:
        arguments = [dump(value) if column in MULTI else value for column, value in patch.items()]
        db.execute(f'UPDATE {table} SET ' + ', '.join(f'{column} = ?' for column in patch)
                   + ' WHERE id = ?', (*arguments, existing['id']))
        report['updated'][table] += 1
    return existing['id']


def resolve_publisher(db, publisher, source, report, create=True):
    if isinstance(publisher, str):
        name = required_text({'name': publisher}, 'name')
        existing = find(db, 'publishers', (name,))
        if not existing:
            raise ValueError(f'发布方「{name}」未入库。可使用包含 name 和可选 url 的发布方对象。')
        return existing['id']
    validate_object(publisher, {'name', 'url', 'accounts'})
    name = required_text(publisher, 'name')
    incoming = account_entries(publisher.get('accounts'))
    supplied = publisher.get('url')
    if supplied:
        account = hub_account(supplied)
        if account:
            incoming.append(account)
            supplied = None
        else:
            supplied = https_url(supplied)
    site = site_key(supplied) if supplied else None
    by_account, by_site = {}, {}
    for row in db.execute('SELECT id, url, accounts FROM publishers'):
        for _channel, url in account_entries(row['accounts']):
            by_account.setdefault(site_key(url), row['id'])
        if row['url'] and not hub_account(row['url']):
            by_site.setdefault(site_key(row['url']), row['id'])
    found = next((by_account[site_key(url)] for _channel, url in incoming if site_key(url) in by_account), None)
    if found is None and site:
        found = by_site.get(site)
    if found is None:
        existing = find(db, 'publishers', (name,))
        found = existing['id'] if existing else None
    if not create:
        return found
    if found is None:
        values = {'name': name}
        if supplied:
            values['url'] = supplied
        text = format_accounts(incoming)
        if text:
            values['accounts'] = text
        report['created']['publishers'] += 1
        return insert(db, 'publishers', values)
    row = db.execute('SELECT * FROM publishers WHERE id = ?', (found,)).fetchone()
    entries = account_entries(row['accounts'])
    known = {site_key(url) for _channel, url in entries}
    for entry in incoming:
        if site_key(entry[1]) not in known:
            entries.append(entry)
            known.add(site_key(entry[1]))
    patch = {}
    text = format_accounts(entries)
    if text and text != (row['accounts'] or ''):
        patch['accounts'] = text
    if supplied:
        if not row['url'] or hub_account(row['url']):
            patch['url'] = supplied
        elif site_key(row['url']) != site_key(supplied):
            report_issue(report, 'publishers', (row['name'],), source, field='url',
                         stored=row['url'], proposed=supplied)
    if patch:
        db.execute('UPDATE publishers SET ' + ', '.join(f'{column} = ?' for column in patch)
                   + ' WHERE id = ?', (*patch.values(), found))
        report['updated']['publishers'] += 1
    return found


def validate_object(row, allowed):
    if not isinstance(row, dict):
        raise ValueError('入库批次的每条记录应为 JSON 对象。')
    if row.keys() - allowed:
        raise ValueError(f'批次含未知字段：{sorted(row.keys() - allowed)}')


def batch_records(batch, table):
    validate_object(batch, {'channels', 'models'})
    rows = batch.get(table, [])
    if not isinstance(rows, list):
        raise ValueError(f'{table} 应为数组。')
    for row in rows:
        allowed = set(FIELDS[table]) - LINKS.keys() | {'source_url'}
        if table == 'models':
            allowed |= {'channel', 'channels', 'publisher', 'parents'}
        validate_object(row, allowed)
        yield key_for(table, row), https_url(required_text(row, 'source_url')), row


def notes_missing_parent(limitations):
    if not limitations:
        return False
    for line in limitations.splitlines():
        fields, separator, _reason = line.partition('｜')
        if separator and '主模型' in [part.strip() for part in fields.split('、')]:
            return True
    return False


def mark_self_as_root(db, model_id, report):
    row = db.execute('SELECT variant_type, limitations FROM models WHERE id = ?', (model_id,)).fetchone()
    parents = db.execute('SELECT 1 FROM model_parents WHERE model_id = ?', (model_id,)).fetchone()
    if parents or row['variant_type'] not in (None, '主体') or notes_missing_parent(row['limitations']):
        return
    if row['variant_type'] == '主体':
        db.execute('UPDATE models SET variant_type = NULL WHERE id = ?', (model_id,))
        report['updated']['models'] += 1


def parent_identity(db, parent):
    validate_object(parent, {'publisher', 'name'})
    publisher = find(db, 'publishers', (required_text(parent, 'publisher'),))
    if not publisher:
        return None
    return (publisher['id'], required_text(parent, 'name'))


def model_channel_names(row):
    if 'channel' in row and 'channels' in row:
        raise ValueError('channel 和 channels 只填一个。')
    names = row.get('channels', row.get('channel'))
    if isinstance(names, str):
        names = [names]
    if not isinstance(names, list) or not names or any(not isinstance(item, str) or not item.strip() for item in names):
        raise ValueError('模型需要至少一个渠道名称。')
    return [item.strip() for item in names]


def add_parents(db, key, model_id, parent_keys, source, report):
    current = {row['parent_model_id'] for row in db.execute(
        'SELECT parent_model_id FROM model_parents WHERE model_id = ?', (model_id,))}
    parent_ids = set()
    for parent_key in parent_keys:
        parent = find(db, 'models', parent_key) if parent_key else None
        if not parent:
            report_issue(report, 'models', key, source, field='parents', unresolved=parent_key)
            return
        parent_ids.add(parent['id'])
    if current and current != parent_ids:
        report_issue(report, 'models', key, source, field='parents', stored=sorted(current), proposed=parent_keys)
    elif not current:
        db.executemany('INSERT INTO model_parents VALUES (?, ?)', ((model_id, parent_id) for parent_id in parent_ids))
        report['links']['parents'] += len(parent_ids)


def merge_batches(db, reviewed, automatic):
    ensure_model_columns(db)
    report = {'created': dict.fromkeys(FIELDS, 0), 'updated': dict.fromkeys(FIELDS, 0),
              'links': {'channels': 0, 'parents': 0}, 'issues': []}
    for key, source, row in batch_records(reviewed, 'channels'):
        url_key = channel_url(row.get('url'))
        existing = find(db, 'channels', key)
        if not existing and url_key and any(channel_url(other['url']) == url_key for other in db.execute(
                'SELECT url FROM channels')):
            report_issue(report, 'channels', key, source, field='url', reason='该入口已在渠道表登记，请核对名称。')
            continue
        merge_row(db, 'channels', key, values_for('channels', row), source, report)

    model_urls = {}
    for stored in db.execute('SELECT publisher_id, name, url FROM models WHERE url IS NOT NULL'):
        identity = (stored['publisher_id'], stored['name'].casefold())
        for line in url_lines(stored['url']):
            model_urls.setdefault(channel_url(line), set()).add(identity)
    pending_parents = []
    root_models = set()
    claimed_parent = set()
    for batch, auto in ((reviewed, False), (automatic, True)):
        for _key, source, row in batch_records(batch, 'models'):
            channel_records = []
            for channel in model_channel_names(row):
                channel_record = find(db, 'channels', (channel,))
                if not channel_record:
                    raise ValueError(f'渠道「{channel}」未入库。')
                channel_records.append(channel_record)
            publisher_id = None if row.get('publisher') is None else resolve_publisher(
                db, row['publisher'], source, report, create=False)
            key = (publisher_id, required_text(row, 'name'))
            identity = (publisher_id, key[1].casefold())
            url_keys = [channel_url(line) for line in url_lines(row.get('url'))]
            conflicts = [sorted(model_urls.get(url_key, set()) - {identity}) for url_key in url_keys]
            conflicts = [items for items in conflicts if items]
            if auto and conflicts:
                report_issue(report, 'models', key, source, field='url', stored=conflicts[0],
                             reason='同一模型链接在库内已有其他发布方或名称，请核对。')
                continue
            existing = find(db, 'models', key)
            if auto and existing is None:
                missing = [FIELDS['models'][column] for column in AUTOMATIC_MODEL_FACTS
                           if not row.get(column) or (column == 'license' and row[column] == '未声明')]
                if not row.get('weight_bits') and nominal_weight_bits(row.get('precisions'), row.get('limitations')) is None:
                    missing.append(FIELDS['models']['weight_bits'])
                if missing:
                    report_issue(report, 'models', key, source, fields=missing,
                                 reason='自动采集只得到部分字段，已保留为待核验候选。')
                    continue
            if row.get('publisher') is not None:
                publisher_id = resolve_publisher(db, row['publisher'], source, report)
                key = (publisher_id, key[1])
                identity = (publisher_id, key[1].casefold())
            values = values_for('models', row)
            if publisher_id is not None:
                values['publisher_id'] = publisher_id
            if auto and existing and values.get('limitations'):
                filled = {column for column in FIELDS['models'] if column not in ('channels', 'parents')
                          and (not is_empty(existing[column]) or not is_empty(values.get(column)))}
                remaining = resolved_limitations(values.pop('limitations'), filled)
                if remaining:
                    values['limitations'] = remaining
            model_id = merge_row(db, 'models', key, values, source, report)
            if row.get('variant_type') == '主体':
                db.execute("UPDATE models SET variant_type = NULL WHERE id = ? AND variant_type = '主体'", (model_id,))
            if row.get('variant_type') in (None, '主体') or (auto and existing is None):
                root_models.add(model_id)
            for url_key in url_keys:
                model_urls.setdefault(url_key, set()).add(identity)
            for channel_record in channel_records:
                report['links']['channels'] += db.execute(
                    'INSERT INTO model_channels VALUES (?, ?) ON CONFLICT DO NOTHING',
                    (model_id, channel_record['id'])).rowcount
            if row.get('parents'):
                if not isinstance(row['parents'], list):
                    raise ValueError('parents 应为发布方和仓库名组成的记录数组。')
                claimed_parent.add(model_id)
                pending_parents.append((key, model_id, [parent_identity(db, parent) for parent in row['parents']], source))
    for args in pending_parents:
        add_parents(db, *args, report)
    for model_id in sorted(root_models):
        if model_id not in claimed_parent:
            mark_self_as_root(db, model_id, report)
    return report


def publisher_directory(db):
    accounts, sites, rows = {}, {}, {}
    for row in db.execute('SELECT id, name, url, accounts FROM publishers'):
        rows[row['id']] = row
        for _channel, url in account_entries(row['accounts']):
            accounts.setdefault(site_key(url), row['id'])
        if row['url'] and not hub_account(row['url']):
            sites.setdefault(site_key(row['url']), row['id'])
    return accounts, sites, rows


def verified_matches(entry, publisher_id, accounts, sites, notes):
    """其他渠道上同名仓库里，能证明归同一发布方的那些。证据规则见 Agent 工作流程须知第四节。"""
    kept, new_accounts = [], []
    pointed = {site_key(link) for link in (entry.get('org') or {}).get('links', [])}
    for match in entry.get('matches', []):
        org = match.get('org') or {}
        owner = accounts.get(site_key(match['account']))
        record = {'source_url': entry['source_url'], 'url': match['url']}
        if org.get('mirror'):
            notes['mirrors'].append(record)
        elif owner is not None:
            if owner == publisher_id:
                kept.append(match)
            else:
                notes['other_publisher'].append(record)
        elif publisher_id is not None and (
                site_key(match['account']) in pointed
                or any(publisher_id in (accounts.get(site_key(link)), sites.get(site_key(link)))
                       for link in org.get('links', []))):
            kept.append(match)
            new_accounts.append({'channel': match['channel'], 'url': match['account']})
        else:
            notes['unverified'].append(record)
    return kept, new_accounts


def with_matches(model, kept, new_accounts):
    model = dict(model)
    urls = url_lines(model.get('url')) or [model['source_url']]
    channels = model_channel_names(model)
    model.pop('channel', None)
    for match in kept:
        if channel_url(match['url']) not in {channel_url(url) for url in urls}:
            urls.append(match['url'])
        if match['channel'] not in channels:
            channels.append(match['channel'])
        for column in ('downloads', 'likes'):
            if match.get(column) is not None and (model.get(column) is None or match[column] > model[column]):
                model[column] = match[column]
    model['url'], model['channels'] = urls, channels
    if new_accounts:
        publisher = model['publisher']
        publisher = dict(publisher) if isinstance(publisher, dict) else {'name': publisher}
        publisher['accounts'] = [dict(item) for item in publisher.get('accounts') or []] + new_accounts
        model['publisher'] = publisher
    return model


def promoted_model(lead, entry, publisher):
    name = hosted_repo(entry['source_url'])[2]
    model = {'name': name, 'channels': [entry['channel']], 'source_url': entry['source_url'],
             'url': [entry['source_url']],
             'publisher': {'name': publisher['name'], 'accounts': [{'channel': entry['channel'], 'url': entry['account']}]}}
    if lead.get('created_at'):
        model['published_at'] = lead['created_at'][:10]
    for column in ('downloads', 'likes'):
        if lead.get(column) is not None:
            model[column] = lead[column]
    gaps = ['输入、输出、运行框架、规模、精度、任务类型｜已读取渠道结构化元数据，字段待按正文或发布配置核实。']
    license_name = lead.get('license')
    if isinstance(license_name, str) and license_name.lower() in LICENSES:
        model['license'] = LICENSES[license_name.lower()]
    else:
        gaps.append('开放与许可｜渠道元数据未给出可直接匹配的许可证，发布条款待核。')
    model['limitations'] = '\n'.join(gaps)
    return model


def cross_channel_batch(db, collection):
    """按库里已登记的账号和官网，决定扫描时在其他渠道查到的同名仓库能否并入，并把已认出发布方的原生线索列为候选。"""
    accounts, sites, rows = publisher_directory(db)
    notes = {'merged': [], 'promoted': [], 'mirrors': [], 'other_publisher': [], 'unverified': [], 'errors': []}
    entries = {entry['source_url']: entry for entry in collection.get('cross_channel', [])}
    for entry in entries.values():
        if entry.get('errors'):
            notes['errors'].append({'source_url': entry['source_url'], 'errors': entry['errors']})
    models, taken = [], set()
    for model in collection.get('batch', {}).get('models', []):
        parsed = hosted_repo(model.get('source_url'))
        entry = entries.get(repo_page(*parsed)) if parsed else None
        if entry:
            taken.add(entry['source_url'].casefold())
            publisher = model.get('publisher')
            publisher_id = None if publisher is None else resolve_publisher(db, publisher, model['source_url'], None,
                                                                             create=False)
            kept, new_accounts = verified_matches(entry, publisher_id, accounts, sites, notes)
            taken.update(match['url'].casefold() for match in kept)
            if kept:
                model = with_matches(model, kept, new_accounts)
                notes['merged'].append({'source_url': entry['source_url'], 'urls': [match['url'] for match in kept]})
        models.append(model)
    for lead in collection.get('model_leads', []):
        parsed = hosted_repo(lead.get('url'))
        if not parsed or lead.get('variant') is not False:
            continue
        page = repo_page(*parsed)
        entry = entries.get(page) or {'source_url': page, 'channel': lead['channel'],
                                      'account': hub_account(page)[1], 'matches': []}
        if entry['source_url'].casefold() in taken:
            continue
        publisher_id = accounts.get(site_key(entry['account']))
        if publisher_id is None or (entry.get('org') or {}).get('mirror'):
            continue
        taken.add(entry['source_url'].casefold())
        kept, new_accounts = verified_matches(entry, publisher_id, accounts, sites, notes)
        taken.update(match['url'].casefold() for match in kept)
        model = with_matches(promoted_model(lead, entry, rows[publisher_id]), kept, new_accounts)
        notes['promoted'].append(entry['source_url'])
        if kept:
            notes['merged'].append({'source_url': entry['source_url'], 'urls': [match['url'] for match in kept]})
        models.append(model)
    batch = dict(collection.get('batch') or {})
    batch['models'] = models
    return batch, notes


def ingest(path, reviewed, automatic=None, dry_run=False):
    with closing(open_database(path, 'rw')) as db, db:
        db.execute('BEGIN IMMEDIATE')
        result = merge_batches(db, reviewed, automatic or {})
        if dry_run:
            db.rollback()
        return result
