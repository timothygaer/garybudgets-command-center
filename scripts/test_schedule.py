import unittest
from datetime import datetime, timezone
from gb_schedule import *
class ScheduleTests(unittest.TestCase):
    def test_batch(self):
        now=iso('2026-12-04T16:00Z'); posts=[]
        for i in range(70):
            p={'id':str(i),'status':'approved','media_type':'reel' if i%2 else 'carousel'}
            p['proposed_schedule']=fmt_schedule(next_slot(posts,now,p));posts.append(p)
        times=sorted(occupied(posts))
        for t in times:
            self.assertGreater(t,now);self.assertNotEqual(t.weekday(),6)
            self.assertLessEqual(sum(d.date()==t.date() for d in times),2)
        self.assertTrue(all((b-a).total_seconds()>=14400 for a,b in zip(times,times[1:])))
        self.assertEqual(times[-1].year,2027)
    def test_final_gate(self):
        p={'id':'a','status':'approved','proposed_schedule':'Fri, Dec 4, 2026 · 5:00 PM PT'}
        now=iso('2026-12-05T01:00Z')
        self.assertTrue(publish_allowed(p,[],now))
        self.assertFalse(publish_allowed(p,[{'timestamp':'2026-12-04T22:00Z'}],now))
        self.assertFalse(publish_allowed(p,[{'timestamp':'2026-12-04T16:00Z'},{'timestamp':'2026-12-04T20:00Z'}],now))
        self.assertFalse(publish_allowed(p,[],iso('2026-12-05T00:59Z')))
        self.assertFalse(publish_allowed(p,[],iso('2026-12-06T01:00Z')))
    def test_dispatch_timezone(self):
        from gb_reel_dispatch import is_due
        s='Fri, Dec 4, 2026 · 5:00 PM PT'
        self.assertFalse(is_due(s,iso('2026-12-04T17:00Z')))
        self.assertTrue(is_due(s,iso('2026-12-05T01:00Z')))
    def test_dst(self):
        self.assertEqual(parse_schedule('Mon, Mar 9, 2026 · 12:00 PM PT').astimezone(timezone.utc).hour,19)
        self.assertEqual(parse_schedule('Mon, Nov 2, 2026 · 12:00 PM PT').astimezone(timezone.utc).hour,20)
if __name__=='__main__': unittest.main()
