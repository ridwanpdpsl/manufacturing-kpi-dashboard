import json
from collections import defaultdict
from database import read_master_data
from auth import has_role


def require_history_access(user):
    if not has_role(user, ['SUPER_ADMIN']):
        raise PermissionError('Access denied.')


def group_by_record_id(rows):
    grouped = defaultdict(list)
    for row in rows:
        record_id = str(row.get('record_id', '')).strip()
        if record_id:
            grouped[record_id].append(row)
    return grouped


def get_creation_snapshot(audit_rows):
    creation_rows = [row for row in audit_rows if str(row.get('action', '')).strip().upper() in ('CREATE', 'CREATE_TEST')]
    if len(creation_rows) != 1:
        return {}
    try:
        snapshot = json.loads(creation_rows[0].get('after_json', ''))
        return snapshot if isinstance(snapshot, dict) else {}
    except (ValueError, TypeError):
        return {}


def load_production_history(user):
    require_history_access(user)
    production_rows = read_master_data('PRODUCTION_LOG')
    reject_map = group_by_record_id(read_master_data('REJECT_LOG'))
    loss_map = group_by_record_id(read_master_data('LOSSES_LOG'))
    audit_map = group_by_record_id(read_master_data('AUDIT_LOG'))
    history = []
    for production in production_rows:
        record_id = str(production.get('record_id', '')).strip()
        if not record_id:
            continue
        audits = audit_map.get(record_id, [])
        snapshot = get_creation_snapshot(audits)
        parent = snapshot.get('production')
        if not isinstance(parent, dict) or parent.get('record_id') != record_id:
            snapshot = {}
        history.append({'production': production, 'rejects': reject_map.get(record_id, []), 'losses': loss_map.get(record_id, []), 'audits': audits, 'time_summary': snapshot.get('time_summary', {}), 'kpi': snapshot.get('kpi', {}), 'standard_snapshot': snapshot.get('standard_snapshot', {}), 'snapshot_available': bool(snapshot)})
    history.sort(key=lambda row: str(row['production'].get('created_at', '')), reverse=True)
    return history


def get_production_record(user, record_id):
    matches = [row for row in load_production_history(user) if str(row['production'].get('record_id', '')).strip() == str(record_id).strip()]
    if len(matches) > 1:
        raise ValueError('Duplicate record ID detected.')
    return matches[0] if matches else None


def load_category_maps(user):
    require_history_access(user)
    def build(rows, id_key, name_key):
        names = defaultdict(set)
        for row in rows:
            ident = str(row.get(id_key) or '').strip()
            name = str(row.get(name_key) or '').strip()
            if ident and name:
                names[ident].add(name)
        return {ident: next(iter(values)) for ident, values in names.items() if len(values) == 1}
    return (
        build(read_master_data('MASTER_REJECT'), 'reject_id', 'reject_name'),
        build(read_master_data('MASTER_LOSSES'), 'loss_id', 'ho_category')
    )
