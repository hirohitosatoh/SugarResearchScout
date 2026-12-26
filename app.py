import sys, threading, queue, webbrowser
import tkinter as tk
from tkinter import ttk, messagebox as mb, simpledialog as sd, filedialog as fd
from tkinter.scrolledtext import ScrolledText
from core import *

def job(fn):
    c=connect()
    try:
        result=fn(c)
        with c:c.execute('insert into logs(msg) values(?)',(result,))
        return result
    except Exception as e:
        with c:c.execute('insert into logs(msg) values(?)',('失敗 '+str(e)[:500],))
        raise
    finally:c.close()

class UI:
    def __init__(self,root):
        self.root=root
        self.c=connect()
        self.busy=False
        self.events=queue.Queue()
        root.title('SugarResearchScout   /   文献レビュー')
        root.geometry('1140x755')
        root.minsize(910,620)
        root.configure(bg='#edf2f4')
        root.protocol('WM_DELETE_WINDOW',self.quit)
        f=('Yu Gothic UI',10)
        root.option_add('*Font',f)
        st=ttk.Style()
        st.theme_use('clam')
        st.configure('.',font=f,background='#edf2f4',foreground='#203744')
        st.configure('TButton',padding=(9,7),background='#ffffff')
        st.map('TButton',background=[('active','#d9e9e8')])
        st.configure('Main.TButton',background='#057970',foreground='white')
        st.map('Main.TButton',background=[('active','#035f57')])
        st.configure('Treeview',rowheight=38,font=f)
        st.map('Treeview',background=[('selected','#c8eee6')],foreground=[('selected','#11534d')])
        head=tk.Frame(root,bg='#153240')
        head.pack(fill='x')
        tk.Label(head,text='  SugarResearchScout    /    文献レビュー',font=('Yu Gothic UI',15,'bold'),fg='white',bg='#153240',pady=13).pack(side='left')
        self.usage=tk.StringVar(value='Codex 利用枠  未取得')
        tk.Label(head,textvariable=self.usage,bg='#153240',fg='#a6e8d9',padx=15).pack(side='right')
        bar=ttk.Frame(root)
        bar.pack(fill='x',padx=13,pady=10)
        def btn(frame,name,action,main=False):
            ttk.Button(frame,text=name,command=action,style='Main.TButton' if main else 'TButton').pack(side='left',padx=3)
        btn(bar,'新着を調査',lambda:self.search('recent'),True)
        btn(bar,'過去研究',self.old)
        btn(bar,'候補11件を取得',lambda:self.search('seed'))
        btn(bar,'利用枠',self.limits)
        btn(bar,'調査設定',self.config)
        btn(bar,'履歴',self.log)
        btn(bar,'バックアップ',lambda:self.work(snapshot))
        btn(bar,'再読込',self.reload)
        self.status=tk.StringVar(value='arXiv・OpenAlex ／ 新規登録時に公開PDFを自動添付')
        ttk.Label(root,textvariable=self.status,wraplength=885).pack(side='bottom',fill='x',padx=18,pady=9)
        panels=ttk.Panedwindow(root,orient='horizontal')
        panels.pack(fill='both',expand=True,padx=15)
        left=ttk.Frame(panels)
        right=ttk.Frame(panels)
        panels.add(left,weight=2)
        panels.add(right,weight=3)
        row=ttk.Frame(left)
        row.pack(fill='x',pady=(0,9))
        self.state=ttk.Combobox(row,values=STATES+['すべて','PDF要確認'],state='readonly',width=13)
        self.state.current(0)
        self.state.pack(side='left')
        self.state.bind('<<ComboboxSelected>>',self.reload)
        ttk.Label(row,text='   検索 ').pack(side='left')
        self.query=ttk.Entry(row,width=15)
        self.query.pack(side='left',expand=True,fill='x')
        self.query.bind('<KeyRelease>',self.reload)
        self.tree=ttk.Treeview(left,columns=('title','year'),show='headings',selectmode='browse')
        self.tree.heading('title',text='候補')
        self.tree.heading('year',text='年')
        self.tree.column('title',width=315)
        self.tree.column('year',width=57,stretch=False)
        scroll=ttk.Scrollbar(left,command=self.tree.yview)
        scroll.pack(side='right',fill='y')
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(fill='both',expand=True)
        self.tree.bind('<<TreeviewSelect>>',self.show)
        self.box=ScrolledText(right,wrap='word',width=56,height=10,font=f,padx=17,pady=14,spacing2=5,relief='flat')
        self.box.pack(fill='both',expand=True,padx=(10,0))
        self.box.tag_config('title',font=('Segoe UI',16,'bold'),foreground='#153240')
        self.box.tag_config('label',font=('Yu Gothic UI',11,'bold'),foreground='#06776d')
        row=ttk.Frame(right)
        row.pack(fill='x',pady=7,padx=9)
        ttk.Label(row,text='保存先案  ').pack(side='left')
        self.dest=ttk.Combobox(row,values=COLS,width=30)
        self.dest.pack(side='left',expand=True,fill='x')
        btn(row,'原論文',self.open)
        btn(row,'抄録を要約',self.summary)
        self.plugin_btn=ttk.Button(right,text='Zotero プラグイン要約の準備…',command=self.plugin)
        self.plugin_btn.pack(fill='x',padx=9,pady=(0,6))
        row=ttk.Frame(right)
        row.pack(fill='x',padx=8)
        for n,i in [('戻す',0),('保留',1),('除外',4),('承認',2)]:
            btn(row,n,lambda i=i:self.change(i))
        btn(row,'RIS 出力',self.export)
        btn(row,'Zotero 登録',self.register,True)
        self.reload()
        root.after(100,self.poll)

    def quit(self):
        if self.busy:mb.showinfo('処理中','処理が終わるまでお待ちください。')
        else:self.c.close();self.root.destroy()

    def work(self,fn,after=None):
        if self.busy:return
        self.busy=True
        self.status.set('処理中…')
        def task():
            try:self.events.put((True,job(fn),after))
            except Exception as e:self.events.put((False,str(e),None))
        threading.Thread(target=task,daemon=True).start()

    def poll(self):
        self.root.after(130,self.poll)
        if self.events.empty():return
        ok,msg,after=self.events.get()
        self.busy=False
        self.status.set(msg[:350])
        if not ok:mb.showerror('処理できませんでした',msg[:650])
        elif after:after(msg)
        else:self.reload()

    def search(self,k):
        self.work(lambda c:survey(c,k))

    def old(self):
        page=sd.askinteger('過去研究','全年代の関連度順で取得するページ（各検索先100件ずつ）',initialvalue=1,minvalue=1,maxvalue=100)
        if page:self.search(str(100*(page-1)))

    def limits(self):
        def read(c):
            ok,msg=quota()
            return msg+(' ／ 実行可' if ok else ' ／ 延期')
        self.work(read,self.usage.set)

    def config(self):
        d=settings(self.c)
        q=sd.askstring('arXiv 検索式','空欄で無効　例  all:"character animation" OR all:"motion control"',initialvalue=d['query'])
        if q is None:return
        a=sd.askstring('OpenAlex 検索式','空欄で無効　例  "character animation" OR "motion control"',initialvalue=d['openalex'])
        if a is None:return
        if not (q.strip() or a.strip()):return mb.showinfo('調査設定','検索先を1つ以上指定してください')
        h=sd.askinteger('定期調査','前回成功からの間隔（時間）',initialvalue=int(d['interval']),minvalue=1,maxvalue=8760)
        if not h:return
        days=sd.askinteger('初回の期間','新しい検索式で何日前までさかのぼるか',initialvalue=int(d['days']),minvalue=1,maxvalue=365)
        if days:
            with self.c:self.c.executemany('insert or replace into settings values(?,?)',[('query',q.strip()),('openalex',a.strip()),('interval',str(h)),('days',str(days))])
            self.status.set('設定を保存。自動実行には別途 Windows のタスク登録が必要です。')

    def log(self):
        win=tk.Toplevel(self.root)
        win.title('実行履歴（UTC）')
        t=ScrolledText(win,width=85,height=25)
        t.pack(fill='both',expand=True)
        t.insert('end',str(DB)+'\n\n')
        for a,b in self.c.execute('select * from logs order by rowid desc limit 100'):t.insert('end',a+'   '+b+'\n')
        t.config(state='disabled')

    def current(self):
        sel=self.tree.selection()
        return self.c.execute('select * from papers where id=?',sel).fetchone() if sel else None

    def reload(self,*args):
        old=self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        n=self.state.current()
        q=self.query.get().casefold()
        self.manual={row[0] for row in self.c.execute('select id from manual_pdf')}
        for p in self.c.execute('select * from papers order by day desc,title'):
            if n==6 and p['id'] not in self.manual:continue
            if n<5 and p['state']!=n:continue
            source='OpenAlex' if is_alex(p) else 'arXiv'
            if q not in (source+' '+' '.join(str(v) for v in p)).casefold():continue
            self.tree.insert('','end',iid=p['id'],values=(p['title'],p['day'][:4]))
        ids=self.tree.get_children()
        self.tree.heading('title',text=f'論文タイトル  ·  {len(ids)} 件')
        if ids:
            key=old[0] if old and old[0] in ids else ids[0]
            self.tree.selection_set(key)
            self.tree.see(key)
        self.show()

    def show(self,*args):
        p=self.current()
        b=self.box
        b.config(state='normal')
        b.delete('1.0','end')
        self.dest.set(p['dest'] if p else '')
        self.plugin_btn.configure(state='normal' if p and p['state']==3 else 'disabled')
        self.plugin_btn.configure(text='PDFの添付を確認・Zoteroを開く…' if p and p['id'] in self.manual else 'Zotero プラグイン要約の準備…')
        if not p:
            b.insert('end','表示する候補がありません\n\n','title')
            b.insert('end','「候補11件を取得」で前回の文献リストを読み込むか、\n「調査設定」で検索式を編集して「新着を調査」を押してください。\n\n承認はローカルの記録です。「承認済み」から登録してください。')
        else:
            source='OpenAlex' if is_alex(p) else 'arXiv'
            b.insert('end',STATES[p['state']]+'    /    '+p['day']+'    /    '+source+' '+p['id']+'\n','label')
            if p['doi']:b.insert('end','DOI  '+p['doi']+'\n')
            if p['state']!=3:
                b.insert('end','公開PDF候補あり（新規登録時に取得）\n' if pdf_url(p) else '公開PDF候補なし（手動入手）\n','label')
            elif p['id'] in self.manual:
                b.insert('end','PDF要確認　手動添付の後に「PDFの添付を確認」を押してください。\n','label')
            b.insert('end',p['title']+'\n\n','title')
            b.insert('end',p['authors']+'\n\n')
            if p['note']:b.insert('end',p['note']+'\n\n','label')
            b.insert('end','Abstract\n','label')
            b.insert('end',p['abstract'] or '抄録なし。「原論文」で確認してください。')
        b.config(state='disabled')

    def open(self):
        p=self.current()
        if p:webbrowser.open(paper_url(p))

    def summary(self):
        p=self.current()
        if p and not p['abstract']:return mb.showinfo('抄録なし','この論文には要約できる抄録がありません。')
        if p and not self.busy and mb.askyesno('Codex','タイトルと抄録を既定の Codex に渡し、利用枠を消費して要約します。既存の要約は置き換えますか？'):
            self.work(lambda c:summarize(c,p))

    def change(self,n):
        p=self.current()
        if not p or self.busy:return
        if p['state']==3:return self.status.set('登録済みの項目は変更できません')
        dest=self.dest.get().strip()
        if not dest:return self.status.set('保存先を指定してください')
        with self.c:self.c.execute('update papers set state=?,dest=? where id=?',(n,dest,p['id']))
        self.status.set('承認済み一覧から登録してください。まだ送信されていません。' if n==2 else STATES[n]+' に変更')
        self.reload()

    def approved(self):
        p=self.current()
        if not p or p['state']!=2 or self.dest.get().strip()!=p['dest']:
            self.status.set('保存先を確認して「承認」を押し、左上の「承認済み」を選んでください。')
            return None
        return p

    def export(self):
        p=self.approved()
        if p:
            path=fd.asksaveasfilename(defaultextension='.ris',initialfile=p['id'].replace('/','-')+'.ris')
            if path:Path(path).write_text(ris(p),encoding='utf8')

    def register(self):
        p=self.approved()
        if not p or self.busy:return
        try:target=selected()
        except Exception as e:return mb.showerror('Zoteroに接続できません','Zoteroを起動し、ローカルAPIと保存先を確認してください。\n'+str(e))
        if target[1]!=p['dest']:return mb.showinfo('保存先が違います','Zoteroのマイライブラリで次を選択してください。\n'+p['dest']+'\n現在の選択: '+str(target[1]))
        if mb.askyesno('Zoteroへ登録',f"{p['title']}\n\n{target[0]} ／ {target[1]}\n\n書誌と作成済み要約を登録し、公開PDFが取得できれば自動添付します。別の公開版を使う場合があります。購入はしません。\nマイライブラリであることを確認し、処理中は選択を変更しないでください。"):
            def completed(msg):
                self.reload()
                if mb.askyesno('登録確認済み',f"{p['title']}\n{msg}\n\nZoteroで追加のプラグイン要約を準備しますか？\n添付本文が必要です。ここではAPI送信しません。\n後から「登録確認済み」でも選べます。"):
                    self.plugin(self.c.execute('select * from papers where id=?',(p['id'],)).fetchone())
            self.work(lambda c:register(c,p,target),completed)

    def plugin(self,p=None):
        if p is None:p=self.current()
        if self.busy or not p or p['state']!=3:return
        def inspect(c):
            key=existing(p)
            if not key or not re.fullmatch('[A-Z0-9]{8}',key):
                raise ValueError('Zoteroで対象の文献を確認できません')
            children=zot('api/users/0/items/'+key+'/children')
            pdf=any(x['data'].get('contentType')=='application/pdf' for x in children)
            if pdf:
                with c:c.execute('delete from manual_pdf where id=?',(p['id'],))
            return key+(' PDFあり' if pdf else ' PDF未添付')
        def guide(msg):
            key,status=msg.split()
            missing=status=='PDF未添付'
            if not missing:self.reload()
            intro='本文PDFを手動で入手し、Zoteroの対象項目にドラッグしてください。\n' if missing else ''
            action='Zoteroと原論文ページを開きますか？' if missing else 'Zoteroの対象項目を開きますか？'
            if mb.askyesno('プラグイン要約の準備',f"{p['title']}\n{status}\n\n{intro}対象項目を右クリック →「ChatGPTによる要約」で「汎用詳細」などを選びます。\n実行時は添付本文がOpenAIに送信され、API料金が発生する場合があります。\n\n{action}"):
                try:
                    os.startfile('zotero://select/library/items/'+key)
                    if missing:webbrowser.open(paper_url(p) if is_alex(p) else pdf_url(p))
                except OSError as e:mb.showerror('開けませんでした',str(e))
        self.work(inspect,guide)

if __name__=='__main__':
    if '--tick' in sys.argv:
        job(lambda c:survey(c,'tick'))
    else:
        root=tk.Tk()
        UI(root)
        root.mainloop()
