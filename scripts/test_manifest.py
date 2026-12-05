"""Offline publisher concurrency regression tests; never calls live APIs."""
import base64,copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,Mock
import gb_manifest as g
class ManifestTests(unittest.TestCase):
    def test_fresh_sha_conflict(self):
        old={'posts':[{'id':'p','proposed_schedule':'old'}]}
        latest={'posts':[{'id':'p','proposed_schedule':'new','caption':'user edit'},{'id':'new-user-post'}]}
        r1=Mock(status_code=409);r2=Mock(status_code=200)
        reads=iter([(copy.deepcopy(old),'one'),(copy.deepcopy(latest),'two'),(latest,'three')])
        with patch.object(g,'fetch_manifest',side_effect=lambda:next(reads)),patch.object(g,'headers',return_value={}),patch.object(g.requests,'put',side_effect=[r1,r2]) as put:
            g.update_manifest(lambda m:m['posts'][0].update(last_error='test'),'test')
        payload=put.call_args.kwargs['json'];data=json.loads(base64.b64decode(payload['content']))
        self.assertEqual(payload['sha'],'two');self.assertEqual(data['posts'][0]['caption'],'user edit');self.assertEqual(data['posts'][0]['proposed_schedule'],'new');self.assertEqual(len(data['posts']),2)
    def test_publisher_delta_preserves_concurrent_schedule(self):
        old={'posts':[{'id':'p','status':'approved','approved_at':'same','caption':'original','proposed_schedule':'old'}]}
        local=copy.deepcopy(old);local['posts'][0].update(status='posted',posted_at='2026-12-04T20:00:00Z')
        remote=copy.deepcopy(old);remote['posts'][0].update(caption='new caption',proposed_schedule='new slot');remote['posts'].append({'id':'new'})
        def apply(fn,message):fn(remote);return remote
        with tempfile.TemporaryDirectory() as d:
            Path(d,'manifest.json').write_text(json.dumps(local))
            with patch.object(g.subprocess,'check_output',return_value=json.dumps(old).encode()),patch.object(g.subprocess,'run',return_value=Mock(returncode=0)), patch.object(g,'update_manifest',side_effect=apply):g.persist_local_delta(d,'test')
        self.assertEqual(remote['posts'][0]['status'],'posted');self.assertEqual(remote['posts'][0]['caption'],'new caption');self.assertEqual(remote['posts'][0]['proposed_schedule'],'new slot');self.assertEqual(len(remote['posts']),2)
if __name__=='__main__':unittest.main()
