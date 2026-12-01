import json
import math
from collections import Counter
from production_service import calculate_kpi


def number(value):
    if isinstance(value, bool):
        raise ValueError('Boolean is not a number')
    n = float(value)
    if not math.isfinite(n) or n < 0:
        raise ValueError('Invalid numeric value')
    return n


def validate_record(item):
    checks = []

    def check(label, expected, actual, numeric=False):
        try:
            if numeric:
                ok = (expected is None and actual is None) or (
                    expected is not None and actual is not None and
                    math.isclose(number(expected), number(actual), rel_tol=0, abs_tol=1e-8))
            else:
                ok = expected == actual
        except (ValueError, TypeError, OverflowError):
            ok = False
        checks.append({'Parameter': label, 'Historical': expected,
                       'Current / Recalculated': actual, 'Check': 'PASS' if ok else 'FAIL'})

    def result(status=None):
        return {'status': status or ('INVALID' if any(c['Check'] == 'FAIL' for c in checks) else 'VALID'), 'checks': checks}

    audits = [a for a in item['audits'] if str(a.get('action', '')).strip().upper() in ('CREATE', 'CREATE_TEST')]
    if len(audits) != 1:
        check('Creation audit count', 1, len(audits))
        return result('WARNING' if not audits else 'INVALID')
    try:
        snap = json.loads(audits[0]['after_json'])
        p = item['production']
        old = snap['production']
        standard = snap['standard_snapshot']
        for field in ('record_id', 'production_date', 'machine_id', 'product_id', 'standard_id', 'status', 'created_by', 'created_at', 'updated_at'):
            check(field, str(old[field]), str(p[field]))
        for field in ('shift', 'segment_no', 'available_min', 'planned_production_min', 'good_output_pcs'):
            check(field, old[field], p[field], True)
        check('Historical standard ID', str(old['standard_id']), str(standard['standard_id']))

        def details(rows, fields, numeric_field, id_field):
            ids = [str(row[id_field]).strip() for row in rows]
            if any(not i for i in ids) or len(ids) != len(set(ids)):
                raise ValueError('Missing or duplicate detail ID')
            return Counter(tuple(number(row[f]) if f == numeric_field else str(row.get(f, '')) for f in fields) for row in rows)

        for key, fields, numeric_field, id_field in (
            ('rejects', ('reject_record_id','record_id','reject_id','quantity_pcs','notes'), 'quantity_pcs','reject_record_id'),
            ('losses', ('loss_record_id','record_id','sbl_loss_id','ho_loss_id','duration_min','loss_kind','notes'), 'duration_min','loss_record_id')):
            expected = details(snap[key], fields, numeric_field, id_field)
            actual = details(item[key], fields, numeric_field, id_field)
            check(key.title() + ' detail rows', 'Original snapshot', 'Original snapshot' if expected == actual else 'Different rows')
            for row in item[key]:
                if str(row['record_id']) != str(p['record_id']):
                    raise ValueError('Detail record ID mismatch')
        rejects = [number(r['quantity_pcs']) for r in item['rejects']]
        if any(not v.is_integer() for v in rejects):
            raise ValueError('Reject quantities must be integers')
        planned = unplanned = 0.0
        for row in item['losses']:
            kind = str(row['loss_kind']).strip().upper()
            duration = number(row['duration_min'])
            if kind == 'PLANNED': planned += duration
            elif kind == 'UNPLANNED': unplanned += duration
            else: raise ValueError('Unknown loss kind')
        available = number(p['available_min'])
        planned_min = available - planned
        running = planned_min - unplanned
        check('Planned time balance', p['planned_production_min'], planned_min, True)
        times = {'available_min': available, 'planned_min': planned_min, 'running_min': running, 'planned_losses': planned, 'unplanned_losses': unplanned}
        for key, value in times.items():
            check('Time: ' + key, snap['time_summary'][key], value, True)
        kpi = calculate_kpi(available_min=available, planned_min=planned_min, downtime_min=unplanned, good_output=number(p['good_output_pcs']), reject_output=sum(rejects), cycle_time=number(standard['cycle_time']), cavity=number(standard['cavity']))
        for key, value in kpi.items():
            if key != 'warnings':
                check('KPI: ' + key, snap['kpi'][key], value, True)
        check('KPI warnings', snap['kpi']['warnings'], kpi['warnings'])
    except (KeyError, ValueError, TypeError, AttributeError, OverflowError) as exc:
        check('Snapshot / data structure', 'Complete and valid', 'Invalid: ' + type(exc).__name__)
    return result()
