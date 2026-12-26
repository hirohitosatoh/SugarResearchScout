import tempfile,unittest,sqlite3
from unittest.mock import patch,Mock
import core,app
from pathlib import Path
xml=b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
<id>https://arxiv.org/abs/2501.12345v2</id><title>Robot Motion</title>
<author><name>A B</name></author><published>2025-01-01</published>
<summary>demo</summary></entry></feed>"""
class Tests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home=Path(temp.name)
        p=patch.multiple(core,HOME=home,DB=home/'research.db')
        p.start()
        self.addCleanup(p.stop)
        self.c=core.connect()
        self.addCleanup(self.c.close)
        core.collect(self.c,'seed',lambda _:xml)
    def paper(self):
        return self.c.execute('select * from papers').fetchone()
    def approve(self):
        f=Mock(c=self.c)
        f.current.side_effect=self.paper
        f.dest.get.return_value=core.COLS[1]
        f.busy=False
        app.UI.change(f,2)
        return self.paper()
    def test_duplicate_and_schedule(self):
        f=Mock(return_value=xml)
        core.collect(self.c,'recent',f)
        core.collect(self.c,'tick',f)
        self.assertEqual(f.call_count,1)
        self.assertEqual(self.c.execute('select count(*) from papers').fetchone()[0],1)
        self.assertEqual(self.paper()['dest'],core.COLS[1])
    def test_failure(self):
        with self.assertRaises(TimeoutError):core.collect(self.c,'tick',Mock(side_effect=TimeoutError))
        self.assertIsNone(self.c.execute('select * from history').fetchone())
    def test_catchup(self):
        with self.c:self.c.execute('insert into history values(?,?)',(core.DEFAULT,1700000000))
        f=Mock(return_value=xml)
        core.collect(self.c,'tick',f)
        self.assertIn(core.stamp(1700000000-3*86400),f.call_args.args[0])
    def test_snapshot(self):
        c=sqlite3.connect(core.snapshot(self.c))
        self.addCleanup(c.close)
        self.assertEqual(c.execute('select id from papers').fetchone()[0],'2501.12345')
    @patch('core.zot')
    def test_no_send(self,z):
        with self.assertRaises(ValueError):core.register(self.c,self.paper(),('',core.COLS[1],1))
        with self.assertRaises(ValueError):core.register(self.c,self.approve(),('',core.COLS[0],1))
        z.assert_not_called()
    @patch('core.zot')
    def test_duplicate_in_zotero(self,z):
        z.return_value=[dict(data=dict(title='Robot motion!'),key='X')]
        core.register(self.c,self.approve(),('',core.COLS[1],1))
        self.assertEqual(z.call_count,1)
        self.assertEqual(self.paper()['state'],3)
    @patch('core.zot')
    def test_import(self,z):
        z.side_effect=[[],dict(name=core.COLS[1],id=1),None,[dict(data=dict(title='Robot motion'),key='X')]]
        core.register(self.c,self.approve(),('',core.COLS[1],1))
        self.assertIn(b'TI  - Robot Motion',z.call_args_list[2].args[1])
        self.assertEqual(self.paper()['state'],3)
    def test_limit(self):
        a=dict(primary=dict(windowDurationMins=300,usedPercent=30,resetsAt=123),secondary=dict(windowDurationMins=10080,usedPercent=60,resetsAt=604800))
        self.assertFalse(core.gate(a,0)[0])
        a['secondary']['resetsAt']=3600
        self.assertTrue(core.gate(a,0)[0])
        a['primary']['usedPercent']=80
        self.assertFalse(core.gate(a,0)[0])
        with self.assertRaises(ValueError):core.gate({},0)
    @patch('core.quota',return_value=(False,'low'))
    @patch('core.subprocess.run')
    def test_stop(self,run,q):
        with self.assertRaises(ValueError):core.summarize(self.c,self.paper())
        run.assert_not_called()

class DataHomeTests(unittest.TestCase):
    def test_upgrade(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(core.os.environ, {'LOCALAPPDATA':tmp}, clear=True):
            base=Path(tmp)
            new=base/'SugarResearchScout'
            old=base/'ResearchAgent'
            self.assertEqual(core.data_home(),new)
            old.mkdir()
            (old/'research.db').touch()
            self.assertEqual(core.data_home(),old)
            new.mkdir()
            (new/'research.db').touch()
            self.assertEqual(core.data_home(),new)
            core.os.environ['RESEARCH_AGENT_HOME']=str(base/'custom')
            self.assertEqual(core.data_home(),base/'custom')
            core.os.environ['SUGAR_RESEARCH_SCOUT_HOME']=str(base/'newcustom')
            self.assertEqual(core.data_home(),base/'newcustom')
