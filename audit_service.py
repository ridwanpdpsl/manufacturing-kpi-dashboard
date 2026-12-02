"""Read-only validation of TEST audit chains in physical worksheet order."""
import json
from copy import deepcopy
from datetime import datetime

IMMUTABLE_FIELDS = (
    'record_id', 'production_date', 'shift', 'machine_id', 'product_id',
    'standard_id', 'segment_no', 'status', 'created_by', 'created_at',
)


def require_text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'Missing or invalid {label}.')
    return value


def parse_timestamp(value):
    require_text(value, 'audit timestamp')
    try:
        result = datetime.fromisoformat(value)
        if result.utcoffset() is None:
            raise ValueError('Timezone required')
        return result
    except ValueError as exc:
        raise ValueError('Invalid audit timestamp; timezone required.') from exc


def parse_snapshot(value, label):
    def reject_constant(value):
        raise ValueError(f'Invalid JSON constant: {value}')
    def unique_object(pairs):
        result = {}
        for key, val in pairs:
            if key in result:
                raise ValueError(f'Duplicate JSON key: {key}')
            result[key] = val
        return result
    try:
        return json.loads(value, parse_constant=reject_constant,
                          object_pairs_hook=unique_object)
    except (TypeError, ValueError) as exc:
        raise ValueError(f'Invalid {label} JSON: {exc}') from exc


def validate_snapshot(snapshot, record_id):
    require_text(record_id, 'record ID')
    if not isinstance(snapshot, dict):
        raise ValueError('Invalid audit snapshot.')
    required = {'production': dict, 'rejects': list, 'losses': list,
                'time_summary': dict, 'kpi': dict, 'standard_snapshot': dict}
    for field, kind in required.items():
        if not isinstance(snapshot.get(field), kind):
            raise ValueError(f'Invalid snapshot field: {field}')
    production = snapshot['production']
    if production.get('record_id') != record_id:
        raise ValueError('Snapshot record ID mismatch.')
    if production.get('status') != 'TEST':
        raise ValueError('Only TEST records can be corrected.')
    for field in IMMUTABLE_FIELDS:
        if field not in production or production[field] is None or production[field] == '':
            raise ValueError(f'Missing production field: {field}')
    require_text(production['created_by'], 'creation actor')
    parse_timestamp(production['created_at'])
    parse_timestamp(production.get('updated_at'))
    standard = snapshot['standard_snapshot']
    if standard.get('standard_id') != production['standard_id']:
        raise ValueError('Historical standard mismatch.')
    for field, id_field, category in (
        ('rejects', 'reject_record_id', 'reject_id'),
        ('losses', 'loss_record_id', 'ho_loss_id'),
    ):
        ids, categories = set(), set()
        for row in snapshot[field]:
            if not isinstance(row, dict) or row.get('record_id') != record_id:
                raise ValueError('Invalid snapshot detail or detail record ID mismatch.')
            ident = require_text(row.get(id_field), id_field).strip()
            cat = require_text(row.get(category), category).strip()
            if ident in ids or cat in categories:
                raise ValueError(f'Duplicate detail ID or category in {field}.')
            ids.add(ident)
            categories.add(cat)
            if field == 'losses' and row.get('loss_kind') not in ('PLANNED', 'UNPLANNED'):
                raise ValueError('Invalid historical loss classification.')
    return snapshot


def get_authorized_snapshot(audit_rows, record_id):
    require_text(record_id, 'record ID')
    if not isinstance(audit_rows, (list, tuple)) or not audit_rows:
        raise ValueError('Audit history not found.')
    if any(not isinstance(row, dict) for row in audit_rows):
        raise ValueError('Invalid audit row.')
    if sum(row.get('action') == 'CREATE_TEST' for row in audit_rows) != 1:
        raise ValueError('Missing or duplicate creation audit.')
    used_ids = set()
    original = current = previous_time = None
    for index, audit in enumerate(audit_rows):
        ident = require_text(audit.get('audit_id'), 'audit ID').strip()
        if ident in used_ids:
            raise ValueError('Duplicate audit ID.')
        used_ids.add(ident)
        if audit.get('record_id') != record_id:
            raise ValueError('Audit record ID mismatch.')
        actor = require_text(audit.get('actor'), 'audit actor')
        expected_action = 'CREATE_TEST' if index == 0 else 'CORRECT_TEST'
        if audit.get('action') != expected_action:
            raise ValueError('Invalid audit sequence or action.')
        timestamp = parse_timestamp(audit.get('timestamp'))
        if previous_time is not None and timestamp <= previous_time:
            raise ValueError('Audit timestamps must increase strictly.')
        after = validate_snapshot(parse_snapshot(audit.get('after_json'), 'after'), record_id)
        if audit['timestamp'] != after['production']['updated_at']:
            raise ValueError('Audit timestamp mismatch.')
        if index == 0:
            if audit.get('before_json') not in ('', None):
                raise ValueError('Invalid creation audit.')
            if actor != after['production']['created_by']:
                raise ValueError('Creation actor mismatch.')
            if parse_timestamp(after['production']['created_at']) != timestamp:
                raise ValueError('Creation timestamp mismatch.')
            original = deepcopy(after)
        else:
            before = validate_snapshot(parse_snapshot(audit.get('before_json'), 'before'), record_id)
            if before != current:
                raise ValueError('Broken audit chain.')
            require_text(after.get('correction_reason'), 'correction reason')
            for field in IMMUTABLE_FIELDS:
                if after['production'][field] != original['production'][field]:
                    raise ValueError(f'Modified immutable field: {field}')
            if after['standard_snapshot'] != original['standard_snapshot']:
                raise ValueError('Historical standard was modified.')
        current = deepcopy(after)
        previous_time = timestamp
    return {'original_snapshot': original, 'current_snapshot': current,
            'revision': len(audit_rows)-1, 'latest_audit_id': audit_rows[-1]['audit_id']}
