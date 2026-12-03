import json
import unittest
from copy import deepcopy
from revision_history_service import (build_revision_history, get_revision_detail, get_revision_summary)

RID = 'PRD-UNIT-TEST'

def fixture():
    rows = []
    previous = None
    for i, (good, reject, planned_loss, downtime) in enumerate([(250000,1500,30,5),(255000,1500,30,10),(255000,2000,40,10)]):
        stamp = f'2026-12-01T10:0{i}:00+07:00'
        planned = 480-planned_loss
        running = planned-downtime
        total = good+reject
        snapshot = dict(production=dict(record_id=RID, production_date='2026-12-01', shift=1, machine_id='CCM-03', product_id='P006', standard_id='S011', segment_no=1, status='TEST', created_by='creator@example.test', created_at='2026-12-01T10:00:00+07:00', updated_at=stamp, available_min=480, planned_production_min=planned, good_output_pcs=good), rejects=[dict(reject_record_id='REJ-TEST',record_id=RID,reject_id='R017',quantity_pcs=reject,notes='')], losses=[dict(loss_record_id='LOS-P',record_id=RID,ho_loss_id='L008',loss_kind='PLANNED',duration_min=planned_loss),dict(loss_record_id='LOS-U',record_id=RID,ho_loss_id='L016',loss_kind='UNPLANNED',duration_min=downtime)], time_summary=dict(planned_min=planned,running_min=running), kpi=dict(oee=good/(planned*60*24/2.16),availability=running/planned,performance=total/(running*60*24/2.16),quality=good/total),standard_snapshot=dict(standard_id='S011',cycle_time=2.16,cavity=24,ho_oee_target=.91))
        if i: snapshot['correction_reason']=f'Correction {i}'
        rows.append(dict(audit_id=f'AUD-{i}',record_id=RID,action='CORRECT_TEST' if i else 'CREATE_TEST',actor='editor@example.test' if i else 'creator@example.test',timestamp=stamp,before_json=json.dumps(previous) if i else '',after_json=json.dumps(snapshot)))
        previous=snapshot
    return rows

class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.rows=fixture()
    def build(self): return build_revision_history(self.rows,RID)
    def test_creation_only(self):
        h=build_revision_history(self.rows[:1],RID)
        self.assertEqual((h['current_revision'],h['total_revisions'],h['total_corrections']),(0,1,0))
        self.assertIsNone(h['revisions'][0]['before_snapshot'])
        self.assertIsNone(h['revisions'][0]['kpi_before'])
    def test_three_revisions(self):
        h=self.build(); self.assertEqual((h['current_revision'],h['total_revisions'],h['total_corrections']),(2,3,2)); self.assertEqual(h['chain_status'],'VALID')
    def test_order(self): self.assertEqual([r['revision'] for r in self.build()['revisions']],[0,1,2])
    def test_latest(self):
        h=self.build(); self.assertEqual([r['is_latest'] for r in h['revisions']],[False,False,True]); self.assertEqual(h['latest_audit_id'],'AUD-2')
    def test_snapshots(self):
        h=self.build(); self.assertEqual(h['original_snapshot'],json.loads(self.rows[0]['after_json'])); self.assertEqual(h['current_snapshot'],json.loads(self.rows[2]['after_json']))
    def test_reason_actor(self):
        r=get_revision_detail(self.build(),1); self.assertEqual(r['correction_reason'],'Correction 1'); self.assertEqual(r['actor'],'editor@example.test'); self.assertEqual(r['timestamp'],self.rows[1]['timestamp'])
    def test_summary_oee(self):
        s=get_revision_summary(self.build()); self.assertIsNone(s[0]['oee_delta_pp']); self.assertIsNone(s[0]['oee_before']); self.assertEqual(s[0]['correction_reason'],'Original production entry')
        for row, expected in zip(s,[83.3333333333,85,86.9318181818]): self.assertAlmostEqual(row['oee_after']*100,expected,places=7)
        self.assertAlmostEqual(s[1]['oee_delta_pp'],1.6666666667); self.assertAlmostEqual(s[2]['oee_delta_pp'],1.9318181818)
    def test_detail_copy(self):
        h=self.build(); r=get_revision_detail(h,1); r['after_snapshot']['production']['good_output_pcs']=0; self.assertEqual(h['revisions'][1]['after_snapshot']['production']['good_output_pcs'],255000)
    def test_input_unchanged(self):
        old=deepcopy(self.rows); self.build(); self.assertEqual(old,self.rows)
    def test_invalid_revision(self):
        for n in [-1,True,1.0,'1',3]:
            with self.subTest(n=n), self.assertRaises(ValueError): get_revision_detail(self.build(),n)
    def test_invalid_history_status(self):
        for fn in [lambda h:get_revision_detail(h,0),get_revision_summary]:
            with self.assertRaises(ValueError): fn({'chain_status':'INVALID'})
    def test_empty_chain(self):
        with self.assertRaises(ValueError): build_revision_history([],RID)
    def test_wrong_order(self):
        self.rows.reverse()
        with self.assertRaises(ValueError): self.build()
    def test_duplicate_audit(self):
        self.rows[2]['audit_id']='AUD-1'
        with self.assertRaises(ValueError): self.build()
    def test_broken_chain(self):
        self.rows[2]['before_json']=self.rows[0]['after_json']
        with self.assertRaises(ValueError): self.build()
    def test_invalid_json(self):
        self.rows[1]['after_json']='{broken'
        with self.assertRaises(ValueError): self.build()
    def test_missing_reason(self):
        s=json.loads(self.rows[2]['after_json']); s.pop('correction_reason'); self.rows[2]['after_json']=json.dumps(s)
        with self.assertRaises(ValueError): self.build()
    def test_changed_standard(self):
        s=json.loads(self.rows[2]['after_json']); s['standard_snapshot']['cavity']=25; self.rows[2]['after_json']=json.dumps(s)
        with self.assertRaises(ValueError): self.build()
    def test_wrong_record(self):
        self.rows[2]['record_id']='OTHER'
        with self.assertRaises(ValueError): self.build()
    def test_invalid_timestamp(self):
        self.rows[2]['timestamp']=self.rows[1]['timestamp']
        with self.assertRaises(ValueError): self.build()

if __name__=='__main__': unittest.main()
