"""List model fields that need evidence review without changing the library."""

from collections import Counter
import json

from model_research_sync import FIELDS, local_records


MODEL_FIELDS = FIELDS['models']
NOTES_FIELD = MODEL_FIELDS['limitations']
REVIEW_COLUMNS = tuple(column for column in MODEL_FIELDS if column not in {
    'name', 'version', 'description', 'limitations',
})
MODALITIES = {'input_modalities', 'output_modalities'}


def is_blank(value):
    return not value or isinstance(value, str) and not value.strip()


def review_reasons(values):
    reasons = {key: '缺少字段值' for key in REVIEW_COLUMNS if is_blank(values[key])}
    if values['license'] == '未声明':
        reasons['license'] = '核对权重发布条款'
    if values['weight_bits'] and is_blank(values['precisions']):
        reasons['precisions'] = '已有位宽，核对权重规格'
    return reasons


def review_priority(record):
    return (not (MODALITIES & record['review'].keys()), not record['source_url'],
            -len(record['review']), record['name'].casefold(), record['version'])


def audit_model_gaps(db, limit, field=None):
    if limit < 1:
        raise ValueError('复查条数应为正整数。')
    fields = {MODEL_FIELDS[column]: column for column in REVIEW_COLUMNS}
    if field and field not in fields and field != NOTES_FIELD:
        raise ValueError(f'未知复查字段：{field}')

    library = local_records(db)
    queue, missing, additional = [], Counter(), Counter()
    note_count = 0
    for record in library['models'].values():
        values = record.values
        reasons = review_reasons(values)
        missing.update(MODEL_FIELDS[column] for column in reasons if is_blank(values[column]))
        additional.update(MODEL_FIELDS[column] for column in reasons if not is_blank(values[column]))
        if values['limitations']:
            note_count += 1
        selected = bool(values['limitations']) if field == NOTES_FIELD else bool(reasons) and (
            field is None or fields[field] in reasons)
        if not selected:
            continue
        queue.append({
            'name': values['name'],
            'version': values['version'],
            'source_url': values['url'],
            'publisher': json.loads(values['publisher_id'][0])[0] if values['publisher_id'] else None,
            'channels': [json.loads(key)[0] for key in values['channels']],
            'parents': [json.loads(key) for key in values['parents']],
            'review': reasons,
            'limitations': values['limitations'],
        })
    queue.sort(key=review_priority)
    return {
        'total_models': len(library['models']),
        'records_with_notes': note_count,
        'missing_by_field': dict(missing.most_common()),
        'additional_review_by_field': dict(additional.most_common()),
        'selected_field': field,
        'matching_records': len(queue),
        'queue': queue[:limit],
        'has_more': len(queue) > limit,
    }
