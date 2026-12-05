"""Offline regression tests: never call Instagram or GitHub."""
import unittest, tempfile, json, os, sys, fcntl
from pathlib import Path
from unittest.mock import patch
from datetime import datetime, timedelta
import gb_schedule as s
import gb_reel_dispatch as d
import gb_post_reel_standalone as p
import gb_manifest as m

class RepairTests(unittest.TestCase):
    def test_expired_unpublished_container_and_ambiguity(self):
        from unittest.mock import Mock
        response=Mock();response.json.return_value={'status_code':'EXPIRED'}
        with patch.object(p,'read_state',return_value=None), patch.object(p.requests,'get',return_value=response):
            self.assertIsNone(p.resumable_container('expired','token'))
        with patch.object(p,'read_state',return_value='started'), patch.object(p.requests,'get') as get:
            self.assertEqual(p.resumable_container('ambiguous','token'),'ambiguous')
            get.assert_not_called()

    def test_real_graph_timestamp_python310(self):
        self.assertEqual(s.iso('2026-11-24T23:08:59+0000'), s.iso('2026-11-24T23:08:59Z'))
        self.assertEqual(s.iso('2026-11-24T15:08:59-0800'), s.iso('2026-11-24T23:08:59+00:00'))
        with self.assertRaises(ValueError): s.iso('2026-11-24T23:08:59')
        post={'status':'approved','proposed_schedule':'Fri, Dec 4, 2026 · 5:00 PM PT'}
        self.assertTrue(s.publish_allowed(post,[{'timestamp':'2026-11-24T23:08:59+0000'}],s.iso('2026-12-05T01:00Z')))

    def test_dispatch_midnight_sunday(self):
        self.assertFalse(d.is_due('Fri, Dec 4, 2026 · 5:00 PM PT',s.iso('2026-12-05T17:00Z')))
        self.assertTrue(d.is_due('Sat, Dec 5, 2026 · 12:00 PM PT',s.iso('2026-12-05T20:00Z')))
        self.assertFalse(d.is_due('Sun, Dec 6, 2026 · 12:00 PM PT',s.iso('2026-12-06T20:00Z')))

    def test_failure_backoff_and_bounded_stop(self):
        post={'id':'a','status':'approved','approved_at':'unchanged','caption':'unchanged'}
        manifest={'posts':[post]}
        with patch.object(p,'update_manifest',side_effect=lambda apply,msg:apply(manifest)), patch.object(p,'read_state',return_value=None):
            p.record_failure('a',RuntimeError('test'))
            self.assertFalse(d.retry_ready(post,datetime.now(s.PT)))
            self.assertTrue(d.retry_ready({'id':'b'},datetime.now(s.PT)))
            for _ in range(3): p.record_failure('a',RuntimeError('test'))
        self.assertEqual(post['attempt_count'],4)
        self.assertTrue(post['stuck'])
        self.assertEqual(post['caption'],'unchanged')
        self.assertEqual(post['approved_at'],'unchanged')

    def test_ambiguous_publish_stops_first_failure(self):
        post={'id':'a','status':'approved'}
        with patch.object(p,'update_manifest',side_effect=lambda apply,msg:apply({'posts':[post]})), patch.object(p,'read_state',return_value='started'):
            p.record_failure('a',RuntimeError('network'))
        self.assertTrue(post['stuck'])

    def test_same_post_manual_cron_lock(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'lock'
            with open(path,'a') as held:
                fcntl.flock(held,fcntl.LOCK_EX|fcntl.LOCK_NB)
                with patch.object(sys,'argv',['poster','a']), patch.object(p.os.path,'expanduser',return_value=str(path)), patch.object(p,'main') as main:
                    p.run_locked()
                    main.assert_not_called()

    def test_git_failure_keeps_sanitized_stderr(self):
        import subprocess
        r=subprocess.CompletedProcess([],128,'','fatal: lock contention https://ghp_FAKE@github.com')
        with patch.object(m.subprocess,'run',return_value=r):
            with self.assertRaisesRegex(RuntimeError,'lock contention') as caught: m.git_sync('.')
        self.assertNotIn('ghp_FAKE',str(caught.exception))

    def test_sync_does_not_consume_shared_fetch_head(self):
        from unittest.mock import Mock
        with patch.object(m.subprocess,'run',return_value=Mock(returncode=0)) as run:
            m.git_sync('.')
        self.assertIn('--no-write-fetch-head',run.call_args_list[0].args[0])
        self.assertEqual(run.call_args_list[1].args[0],['git','merge','--ff-only','refs/remotes/origin/main'])

    def test_combined_cadence(self):
        post={'status':'approved','proposed_schedule':'Sat, Dec 5, 2026 · 9:00 AM PT'}
        now=s.iso('2026-12-05T17:00Z')
        self.assertTrue(s.publish_allowed(post,[],now))
        self.assertFalse(s.publish_allowed(post,[{'timestamp':'2026-12-05T16:00:00+0000','media_type':'CAROUSEL_ALBUM'}],now))
        self.assertFalse(s.publish_allowed(post,[{'timestamp':'2026-12-05T08:00:00+0000'},{'timestamp':'2026-12-05T12:00:00+0000'}],now))

if __name__=='__main__': unittest.main()
