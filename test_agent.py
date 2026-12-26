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
    @patch('core.open_pdf.download',return_value=b'%PDF-test')
    def test_import(self,download,z):
        z.side_effect=[[],dict(name=core.COLS[1],id=1),None,[dict(data=dict(title='Robot motion'),key='X')],
                       [],[],None,[dict(data=dict(contentType='application/pdf'))]]
        core.register(self.c,self.approve(),('',core.COLS[1],1))
        body=core.json.loads(z.call_args_list[2].args[1])
        self.assertEqual(body['items'][0]['title'],'Robot Motion')
        endpoint,data,metadata=z.call_args_list[6].args
        self.assertEqual(endpoint,'connector/saveAttachment')
        self.assertEqual(metadata['sessionID'],body['sessionID'])
        self.assertEqual(metadata['parentItemID'],body['items'][0]['id'])
        self.assertEqual(self.paper()['state'],3)

    def test_alex(self):
        work=dict(id='https://openalex.org/W123',title='Animation',doi='https://doi.org/10.1/demo',
                  abstract_inverted_index={'motion':[1],'Human':[0]},
                  locations=[dict(is_oa=False,pdf_url='https://example.com/paid.pdf')])
        fetch=Mock(return_value=core.json.dumps(dict(meta=dict(count=1),results=[work])))
        core.collect_alex(self.c,'recent',fetch)
        core.collect_alex(self.c,'tick',fetch)
        fetch.assert_called_once()
        p=self.c.execute("select * from papers where id='W123'").fetchone()
        self.assertEqual(p['abstract'],'Human motion')
        self.assertIn('https://doi.org/10.1/demo',core.ris(p))
        with patch('open_pdf.download') as get:
            self.assertFalse(core.attach_pdf(p,'s','k')[0])
            get.assert_not_called()
        self.assertEqual(core.ingest_alex(self.c,dict(work,id='W234',title='Another title')),0)
        self.assertEqual(core.ingest_alex(self.c,dict(work,id='W345',title='Robot Motion',doi=None)),0)
        self.assertIsNone(self.c.execute('select * from history where query=?',(core.DEFAULT,)).fetchone())

    @patch('core.zot')
    @patch('core.open_pdf.download',side_effect=[ValueError('403'),b'%PDF-doc'])
    def test_pdf_alternative(self,download,z):
        p=dict(self.paper(),id='W51',pdf='https://example.org/a\nhttps://example.org/b')
        z.side_effect=[[],[],None,[dict(data=dict(contentType='application/pdf'))]]
        self.assertTrue(core.attach_pdf(p,'session','key')[0])
        self.assertEqual(z.call_args_list[2].args[2]['url'],'https://example.org/b')

    @patch('core.zot')
    @patch('core.open_pdf.download',side_effect=TimeoutError())
    def test_pdf_failure(self,download,z):
        z.side_effect=[[],dict(name=core.COLS[1],id=1),None,[dict(data=dict(title='Robot motion'),key='X')],[]]
        msg=core.register(self.c,self.approve(),('',core.COLS[1],1))
        self.assertIn('手動',msg)
        self.assertEqual(self.paper()['state'],3)
        self.assertEqual(self.c.execute('select id from manual_pdf').fetchone()[0],self.paper()['id'])

    def test_pdf_rejections(self):
        for url in ['http://example.com/','https://127.0.0.1/','https://[::1]/']:
            with self.assertRaises((OSError,ValueError)):core.open_pdf.download(url)
        with patch('open_pdf.PublicHTTPS') as conn:
            response=conn.return_value.getresponse.return_value.__enter__.return_value
            response.status=200
            response.length=None
            response.read.return_value=b'<html>Login</html>'
            with self.assertRaises(ValueError):core.open_pdf.download('https://example.org/')
    @patch('app.existing',return_value='ABCDEFGH')
    @patch('app.zot')
    @patch('app.mb.askyesno',return_value=False)
    @patch('app.webbrowser.open')
    @patch('app.os.startfile',create=True)
    def test_plugin_opt_in(self,start,browser,ask,zot,existing):
        ui=Mock(busy=False)
        ui.work.side_effect=lambda fn,done:done(fn(self.c))
        paper=dict(self.paper())
        app.UI.plugin(ui,paper)
        existing.assert_not_called()
        paper['state']=3
        with self.c:self.c.execute('insert into manual_pdf values(?)',(paper['id'],))
        zot.return_value=[]
        app.UI.plugin(ui,paper)
        self.assertIn('PDF未添付',ask.call_args.args[1])
        start.assert_not_called()
        browser.assert_not_called()
        ask.return_value=True
        zot.return_value=[{'data':{'contentType':'application/pdf'}}]
        app.UI.plugin(ui,paper)
        start.assert_called_once_with('zotero://select/library/items/ABCDEFGH')
        self.assertIsNone(self.c.execute('select * from manual_pdf').fetchone())
        browser.assert_not_called()
        zot.return_value=[]
        app.UI.plugin(ui,paper)
        browser.assert_called_once_with('https://arxiv.org/pdf/2501.12345')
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
