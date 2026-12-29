"""Mnemosyne: offline desktop knowledge notebook, authored by Dolores."""
import sys
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from pathlib import Path
from core import Vault, MAX_TEXT, read_regular_file

class App(tk.Tk):
    def __init__(self, path, *, encrypted=False, password=None, create=False):
        super().__init__(); self.title('Mnemosyne'); self.geometry('1200x760')
        try:
            import base64
            icon_data=__loader__.get_data(str(Path(__file__).parent/'assets'/'mnemosyne.png'))
            self._icon=tk.PhotoImage(data=base64.b64encode(icon_data)); self.iconphoto(True,self._icon)
        except (OSError,AttributeError,tk.TclError): pass
        if encrypted:
            from encrypted_vault import EncryptedVault
            self.vault=EncryptedVault(path,password,create=create)
        else: self.vault=Vault(path)
        self.encrypted=encrypted; self.vault_path=path; self.text_size=13; self.dark_mode=tk.BooleanVar(value=True); self.current=None; self.version=None; self.pending=None; self.loading=False
        self.configure(bg='#24211f'); self.protocol('WM_DELETE_WINDOW',self.quit_app)
        style=ttk.Style(); style.theme_use('clam'); style.configure('.',background='#24211f',foreground='#ede1c7',fieldbackground='#eee4d1'); style.configure('TButton',padding=6); style.configure('TLabel',background='#24211f',foreground='#ede1c7'); style.configure('TEntry',foreground='#292321',fieldbackground='#eee4d1',insertcolor='#292321')
        top=ttk.Frame(self); top.pack(fill='x',padx=12,pady=8)
        self.memory_enabled=tk.BooleanVar(value=False)
        menu=tk.Menu(self); self.config(menu=menu)
        filemenu=tk.Menu(menu,tearoff=False); menu.add_cascade(label='Vault',menu=filemenu)
        for label,command in [('Switch vault',self.switch_vault),('New note',self.new),('Import text',self.import_note),('Import PDF',self.import_pdf),('Export note',self.export),('Attachments',self.attachment_window),('Backup vault',self.backup),('Encrypted backup',self.encrypted_backup),('Restore encrypted backup',self.restore_encrypted),('Export vault',self.export_vault),('Restore export',self.import_vault),('Check vault',self.check_vault),('Rebuild search index',self.rebuild_index),('Trash / restore',self.trash),('Delete from trash',self.purge_note)]: filemenu.add_command(label=label,command=command)
        filemenu.add_command(label='Lock vault now',command=self.lock_vault,state='normal' if self.encrypted else 'disabled')
        self.filemenu=filemenu
        viewmenu=tk.Menu(menu,tearoff=False); menu.add_cascade(label='View',menu=viewmenu)
        viewmenu.add_checkbutton(label='Dark theme',variable=self.dark_mode,command=self.apply_theme)
        viewmenu.add_command(label='Larger text',command=lambda:self.adjust_text(1))
        viewmenu.add_command(label='Smaller text',command=lambda:self.adjust_text(-1))
        viewmenu.add_command(label='Command palette',command=self.command_palette,accelerator='Ctrl+Shift+P')
        viewmenu.add_command(label='Vault timeline',command=self.vault_timeline)
        memorymenu=tk.Menu(menu,tearoff=False); menu.add_cascade(label='Memory',menu=memorymenu)
        memorymenu.add_checkbutton(label='Use optional memory ranking',variable=self.memory_enabled,command=self.refresh)
        memorymenu.add_command(label='Set current note importance',command=self.set_importance)
        memorymenu.add_command(label='Clear memory signals',command=self.clear_memory)
        menu.add_command(label='Concept search',command=self.semantic_search)
        menu.add_command(label='Review possible differences',command=self.review_differences)
        for text,cmd in [('New',self.new),('Timeline',self.timeline),('Graph',self.graph),('Backlinks',self.backlinks),('Review',self.observations),('Assistant',self.assistant)]: ttk.Button(top,text=text,command=cmd).pack(side='left',padx=2)
        self.search=tk.StringVar(); ent=ttk.Entry(top,textvariable=self.search); ent.pack(side='right',fill='x',expand=True,padx=8); ent.bind('<KeyRelease>',lambda e:self.refresh()); ent.bind('<Return>',lambda e:self.refresh())
        self.status=ttk.Label(self,text='Local vault · encrypted' if self.encrypted else 'Local vault · unencrypted'); self.status.pack(side='bottom',anchor='w',padx=14,pady=4)
        panes=ttk.Panedwindow(self,orient='horizontal'); panes.pack(fill='both',expand=True,padx=12,pady=8)
        left=ttk.Frame(panes,width=220); middle=ttk.Frame(panes); right=ttk.Frame(panes,width=280); panes.add(left,weight=2); panes.add(middle,weight=5); panes.add(right,weight=2)
        ttk.Label(left,text='LIBRARY',font=('serif',12,'bold')).pack(anchor='w',pady=6)
        self.list=tk.Listbox(left,bg='#302b28',fg='#eee4d1',selectbackground='#745347',exportselection=False,bd=0); self.list.pack(fill='both',expand=True); self.list.bind('<<ListboxSelect>>',self.select)
        self.title_var=tk.StringVar(); self.folder=tk.StringVar(); self.tags=tk.StringVar()
        ttk.Label(middle,text='TITLE').pack(anchor='w'); ttk.Entry(middle,textvariable=self.title_var,font=('serif',19)).pack(fill='x',pady=4)
        meta=ttk.Frame(middle); meta.pack(fill='x'); ttk.Label(meta,text='Folder').pack(side='left'); ttk.Entry(meta,textvariable=self.folder,width=18).pack(side='left',padx=5); ttk.Label(meta,text='Tags').pack(side='left'); ttk.Entry(meta,textvariable=self.tags).pack(side='left',fill='x',expand=True,padx=5)
        self.body=tk.Text(middle,wrap='word',undo=True,bg='#eee4d1',fg='#292321',insertbackground='#292321',font=('serif',13),padx=18,pady=16); self.body.pack(fill='both',expand=True,pady=8); self.body.bind('<<Modified>>',self.changed)
        for v in (self.title_var,self.folder,self.tags): v.trace_add('write',lambda *a:self.schedule())
        ttk.Label(right,text='CONTEXT',font=('serif',12,'bold')).pack(anchor='w',pady=6); ttk.Label(right,text='Related notes · overlap and feedback\nScores are suggestions, not facts.',wraplength=180).pack(anchor='w')
        self.related=tk.Listbox(right,bg='#302b28',fg='#eee4d1',selectbackground='#745347',exportselection=False,bd=0); self.related.pack(fill='both',expand=True,pady=8); self.related.bind('<Double-Button-1>',self.open_related)
        actions=ttk.Frame(right); actions.pack(fill='x'); ttk.Button(actions,text='Approve',command=lambda:self.rate(1)).pack(side='left'); ttk.Button(actions,text='Reject',command=lambda:self.rate(-1)).pack(side='left')
        ttk.Button(right,text='Inspect context',command=self.context_details).pack(fill='x',pady=4)
        self.bind('<Control-n>',lambda e:self.new()); self.bind('<Control-f>',lambda e:ent.focus_set()); self.bind('<Control-Shift-P>',lambda e:self.command_palette()); self.refresh()
        import time
        self.last_activity=time.monotonic()
        for event in ('<KeyPress>','<ButtonPress>','<MouseWheel>'): self.bind_all(event,self.activity,add='+')
        self.after(30000,self.check_idle)
        if self.encrypted and self.vault.warning: self.status.config(text=self.vault.warning)
    def switch_vault(self):
        if not self.flush(): return
        choice=messagebox.askyesnocancel('Switch vault','Open or create an encrypted vault?\n\nChoose No for a plaintext SQLite vault.',parent=self)
        if choice is None: return
        path=filedialog.asksaveasfilename(parent=self,title='Open or create a vault',defaultextension='.mnv' if choice else '.sqlite')
        if not path: return
        if Path(path).resolve()==Path(self.vault_path).resolve():
            messagebox.showinfo('Switch vault','This vault is already open.',parent=self); return
        create=bool(choice) and not Path(path).exists(); password=None
        if choice:
            password=simpledialog.askstring('Vault password','Enter the vault password (at least 12 characters):',show='*',parent=self)
            if password is None: return
            if create:
                confirm=simpledialog.askstring('Confirm password','Enter the password again. It cannot be recovered if lost:',show='*',parent=self)
                if confirm is None: return
                if password!=confirm: self.error(ValueError('Passwords do not match.')); return
                confirm=None
        try:
            if choice:
                from encrypted_vault import EncryptedVault
                next_vault=EncryptedVault(path,password,create=create)
            else: next_vault=Vault(path)
        except Exception as error: self.error(error); return
        finally: password=None
        for widget in self.winfo_children():
            if isinstance(widget,tk.Toplevel): widget.destroy()
        self.loading=True; self.current=None; self.version=None; self.rows=[]; self.rel=[]
        self.title_var.set(''); self.folder.set(''); self.tags.set(''); self.search.set('')
        self.body.delete('1.0','end'); self.body.edit_reset(); self.list.delete(0,'end'); self.related.delete(0,'end')
        self.vault.close(); self.vault=next_vault; self.vault_path=path; self.encrypted=bool(choice); self.memory_enabled.set(False); self.loading=False
        self.filemenu.entryconfig('Lock vault now',state='normal' if self.encrypted else 'disabled')
        self.status.config(text=(self.vault.warning or 'Local vault · encrypted') if self.encrypted else 'Local vault · unencrypted')
        self.activity(); self.refresh()

    def apply_theme(self):
        dark=self.dark_mode.get(); bg='#24211f' if dark else '#f2ecdf'; fg='#ede1c7' if dark else '#302825'
        list_bg='#302b28' if dark else '#e4d9c6'; list_fg='#eee4d1' if dark else '#302825'
        style=ttk.Style(); style.configure('.',background=bg,foreground=fg,fieldbackground='#eee4d1')
        style.configure('TLabel',background=bg,foreground=fg); style.configure('TButton',background=bg,foreground=fg)
        self.configure(bg=bg)
        for widget in (self.list,self.related): widget.configure(bg=list_bg,fg=list_fg,selectbackground='#745347',selectforeground='#ffffff')
        self.body.configure(bg='#eee4d1' if dark else '#fffaf0',fg='#292321',insertbackground='#292321')
    def adjust_text(self,amount):
        self.text_size=max(10,min(24,self.text_size+amount)); self.body.configure(font=('serif',self.text_size))
    def command_palette(self):
        commands=[('Switch vault',self.switch_vault),('New note',self.new),('Import text',self.import_note),('Import PDF',self.import_pdf),('Search concepts',self.semantic_search),('Knowledge graph',self.graph),('Review possible differences',self.review_differences),('Review suggestions',self.observations),('Revision timeline',self.timeline),('Vault timeline',self.vault_timeline),('Backlinks',self.backlinks),('Inspect context',self.context_details),('Attachments',self.attachment_window),('Encrypted backup',self.encrypted_backup),('Local assistant',self.assistant)]
        if self.encrypted: commands.append(('Lock vault',self.lock_vault))
        win=tk.Toplevel(self); win.title('Command palette'); win.geometry('480x340')
        query=tk.StringVar(); entry=ttk.Entry(win,textvariable=query); entry.pack(fill='x',padx=8,pady=8)
        box=tk.Listbox(win,exportselection=False); box.pack(fill='both',expand=True,padx=8,pady=8); choices=[]
        def update(*args):
            choices[:]=[(name,callback) for name,callback in commands if query.get().casefold() in name.casefold()]
            box.delete(0,'end')
            for name,_ in choices: box.insert('end',name)
            if choices: box.selection_set(0)
        def run(event=None):
            selection=box.curselection()
            if selection and choices:
                callback=choices[selection[0]][1]; win.destroy(); callback()
        query.trace_add('write',update); entry.bind('<Return>',run); box.bind('<Return>',run); box.bind('<Double-Button-1>',run); update(); entry.focus_set()
    def poll_worker(self,win,results,on_result,interval=150,on_close=None):
        """Cancel pending Tk callbacks when a worker window is destroyed."""
        import queue
        pending=[None]
        def destroyed(event):
            if event.widget is not win: return
            if on_close: on_close()
            if pending[0] is not None:
                try: win.after_cancel(pending[0])
                except tk.TclError: pass
                pending[0]=None
        def poll():
            pending[0]=None
            try: result=results.get_nowait()
            except queue.Empty:
                pending[0]=win.after(interval,poll); return
            on_result(*result)
        win.bind('<Destroy>',destroyed,add='+')
        pending[0]=win.after(interval,poll)

    def activity(self,event=None):
        import time
        self.last_activity=time.monotonic()
    def check_idle(self):
        import time
        if self.encrypted and time.monotonic()-self.last_activity>=600:
            self.lock_vault()
        try:
            if self.winfo_exists(): self.after(30000,self.check_idle)
        except tk.TclError: pass
    def lock_vault(self):
        if not self.encrypted or not self.vault: return
        if not self.flush():
            self.activity(); return
        for widget in self.winfo_children():
            if isinstance(widget,tk.Toplevel): widget.destroy()
        self.loading=True; self.current=None; self.version=None; self.rows=[]; self.rel=[]
        self.title_var.set(''); self.folder.set(''); self.tags.set(''); self.search.set('')
        self.body.delete('1.0','end'); self.body.edit_reset(); self.list.delete(0,'end'); self.related.delete(0,'end')
        self.loading=False; self.vault.close(); self.vault=None; self.status.config(text='Vault locked')
        while True:
            password=simpledialog.askstring('Vault locked','Enter the vault password to unlock, or Cancel to close:',show='*',parent=self)
            if password is None: self.destroy(); return
            try:
                from encrypted_vault import EncryptedVault
                self.vault=EncryptedVault(self.vault_path,password); password=None
                self.status.config(text=self.vault.warning or 'Local vault · encrypted'); self.activity(); self.refresh(); return
            except Exception as error:
                password=None; messagebox.showerror('Unlock failed',str(error),parent=self)
    def error(self,e): messagebox.showerror('Mnemosyne',str(e),parent=self)
    def refresh(self):
        self.rows=self.vault.search_summary(self.search.get()) if self.search.get().strip() else self.vault.notes_summary()
        if self.memory_enabled.get(): self.rows=self.vault.memory_rerank(self.rows)
        self.list.delete(0,'end')
        for n in self.rows: self.list.insert('end',('['+n['folder']+'] ' if n['folder'] else '')+n['title'])
    def select(self,e=None):
        sel=self.list.curselection()
        if sel: self.open(self.rows[sel[0]]['id'])
    def open(self,nid):
        if not self.flush(): return
        n=self.vault.get(nid)
        if not n: return
        if self.memory_enabled.get():
            try: self.vault.touch(nid)
            except Exception as error: self.error(error)
        self.loading=True; self.current=nid; self.version=n['updated']; self.title_var.set(n['title']); self.folder.set(n['folder']); self.tags.set(n['tags']); self.body.delete('1.0','end'); self.body.insert('1.0',n['body']); self.body.edit_modified(False); self.loading=False; self.context()
    def new(self):
        if not self.flush(): return
        try:
            nid=self.vault.save('Untitled',''); self.refresh(); self.open(nid)
        except Exception as error: self.error(error)
    def changed(self,e=None):
        if self.body.edit_modified(): self.body.edit_modified(False); self.schedule()
    def schedule(self):
        if self.loading or self.current is None: return
        if self.pending: self.after_cancel(self.pending)
        self.status.config(text='Unsaved changes'); self.pending=self.after(700,self.flush)
    def flush(self):
        if self.pending: self.after_cancel(self.pending); self.pending=None
        if self.current is None: return True
        try:
            self.vault.save(self.title_var.get(),self.body.get('1.0','end-1c'),self.folder.get(),self.tags.get(),self.current,expected_updated=self.version); self.version=self.vault.get(self.current)['updated']; self.status.config(text=('Saved · filesystem durability unconfirmed' if self.encrypted and self.vault.warning else ('Saved locally · encrypted vault' if self.encrypted else 'Saved locally · vault is unencrypted'))); self.refresh(); self.context(); return True
        except Exception as e: self.status.config(text='Not saved'); self.error(e); return False
    def context(self):
        self.rel=self.vault.related(self.current) if self.current else []; self.related.delete(0,'end')
        for score,n in self.rel: self.related.insert('end',f'{score:.2f}  {n["title"]}')
    def context_details(self):
        if not self.current or not self.flush(): return
        try:
            from context_builder import build_context
            context=build_context(self.vault,self.current)
        except Exception as error: self.error(error); return
        import datetime
        win=tk.Toplevel(self); win.title('Source context'); win.geometry('850x600')
        concepts=', '.join(context['concepts']) or 'none'
        ttk.Label(win,text='Frequent terms: '+concepts+' · lexical signals are suggestions, not facts.',wraplength=800).pack(anchor='w')
        ttk.Label(win,text=context['scope_note'],wraplength=800).pack(anchor='w')
        listing=tk.Listbox(win,height=10,exportselection=False); listing.pack(fill='x')
        preview=tk.Text(win,wrap='word',state='disabled'); preview.pack(fill='both',expand=True)
        rows=[]
        for item in context['sources']:
            score='' if item['score'] is None else f" · lexical score {item['score']:.2f}"
            rows.append(('source',item)); listing.insert('end',item['title']+' — '+', '.join(item['reasons'])+score)
        for item in context['history']:
            stamp=datetime.datetime.fromtimestamp(item['created']).isoformat(timespec='seconds')
            rows.append(('history',item)); listing.insert('end','Historical revision '+stamp+' — '+item['title'])
        for item in context['possible_differences']:
            rows.append(('difference',item)); listing.insert('end','Possible difference — '+item['first_title']+' / '+item['second_title'])
        if not rows: listing.insert('end','No context sources found.')
        def selected(event=None):
            selection=listing.curselection()
            if not selection or not rows: return
            kind,item=rows[selection[0]]
            if kind=='difference': text=f"Possible difference; verify both sources and context.\n\n{item['first_title']}:\n{item['first_text']}\n\n{item['second_title']}:\n{item['second_text']}"
            elif kind=='history': text='Excerpt from historical revision; use View source to inspect its timeline.\n\n'+item['excerpt']
            else: text='Source excerpt (verbatim):\n\n'+item['excerpt']
            preview.config(state='normal'); preview.delete('1.0','end'); preview.insert('1.0',text); preview.config(state='disabled')
        def navigate(second=False):
            selection=listing.curselection()
            if not selection or not rows: return
            kind,item=rows[selection[0]]
            nid=item['second_id' if second else 'first_id'] if kind=='difference' else item['note_id']
            self.open(nid)
            if kind=='history': self.timeline()
        listing.bind('<<ListboxSelect>>',selected); listing.bind('<Double-Button-1>',lambda event:navigate())
        bar=ttk.Frame(win); bar.pack(); ttk.Button(bar,text='View source',command=navigate).pack(side='left'); ttk.Button(bar,text='View second source',command=lambda:navigate(True)).pack(side='left')
    def clear_memory(self):
        if not messagebox.askyesno('Clear memory signals','Remove access counts and note importance settings? Notes will remain.',parent=self): return
        try: self.vault.clear_memory(); self.refresh()
        except Exception as error: self.error(error)
    def set_importance(self):
        if not self.current or not self.flush(): return
        value=simpledialog.askinteger('Note importance','Choose importance from 0 (none) to 5 (highest):',minvalue=0,maxvalue=5,parent=self)
        if value is not None:
            try: self.vault.set_importance(self.current,value); self.refresh()
            except Exception as error: self.error(error)
    def rate(self,value):
        selected=self.related.curselection()
        if selected and self.current:
            try: self.vault.set_feedback(self.current,self.rel[selected[0]][1]['id'],value); self.context()
            except Exception as error: self.error(error)
    def open_related(self,e=None):
        sel=self.related.curselection()
        if sel: self.open(self.rel[sel[0]][1]['id'])
    def import_note(self):
        p=filedialog.askopenfilename(filetypes=[('Text and Markdown','*.txt *.md'),('All files','*')])
        if not p or not self.flush(): return
        try:
            path=Path(p)
            text=read_regular_file(path,MAX_TEXT*4).decode('utf-8-sig')
            nid=self.vault.save(path.stem,text); self.refresh(); self.open(nid)
        except Exception as e: self.error(e)
    def import_pdf(self):
        path=filedialog.askopenfilename(parent=self,title='Import text from PDF',filetypes=[('PDF','*.pdf')])
        if not path or not self.flush(): return
        import queue,threading
        results=queue.Queue(); cancel=threading.Event(); win=tk.Toplevel(self); win.title('Import PDF'); win.geometry('480x140')
        ttk.Label(win,text='Extracting text in a sandbox. The original file will be preserved.').pack(padx=12,pady=20)
        def close(): cancel.set(); win.destroy()
        win.protocol('WM_DELETE_WINDOW',close)
        ttk.Button(win,text='Cancel',command=close).pack()
        def run():
            try:
                from pdf_import import extract_pdf
                results.put((True,extract_pdf(path,cancel=cancel)))
            except Exception as error: results.put((False,str(error)))
        def complete(ok,value):
            win.destroy()
            if not ok: self.error(ValueError(value)); return
            if not self.vault or not self.flush(): return
            try:
                nid=self.vault.save(Path(path).stem,value); self.refresh(); self.open(nid)
            except Exception as error: self.error(error)
        threading.Thread(target=run,daemon=True).start(); self.poll_worker(win,results,complete,on_close=cancel.set)
    def export(self):
        if not self.current or not self.flush(): return
        p=filedialog.asksaveasfilename(defaultextension='.md',filetypes=[('Markdown','*.md')])
        if p:
            import os
            created=False
            try:
                fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600); created=True
                with os.fdopen(fd,'w',encoding='utf-8') as f:
                    f.write(self.body.get('1.0','end-1c')); f.flush(); os.fsync(f.fileno())
            except Exception as e:
                if created:
                    try: os.unlink(p)
                    except OSError: pass
                self.error(e)
    def backup(self):
        if not self.flush(): return
        p=filedialog.asksaveasfilename(defaultextension='.sqlite',title='Save unencrypted vault backup')
        if p:
            try: self.vault.backup(p)
            except Exception as e:self.error(e)
    def encrypted_backup(self):
        if not self.flush(): return
        if not messagebox.askokcancel('Encrypted backup','The backup is encrypted with a password. Ordinary backups and exports are plaintext. A lost password cannot be recovered.',parent=self): return
        password=simpledialog.askstring('Backup password','Enter a password of at least 12 characters:',show='*',parent=self)
        if password is None: return
        confirm=simpledialog.askstring('Confirm password','Enter the password again:',show='*',parent=self)
        if confirm is None: return
        if password!=confirm: self.error(ValueError('Passwords do not match.')); return
        target=filedialog.asksaveasfilename(parent=self,title='Create encrypted backup',defaultextension='.mnbak')
        if target:
            try: self.vault.encrypted_backup(target,password); messagebox.showinfo('Encrypted backup','Backup created. Store the password separately and test restoration.',parent=self)
            except Exception as e: self.error(e)
    def restore_encrypted(self):
        source=filedialog.askopenfilename(parent=self,title='Choose encrypted backup',filetypes=[('Mnemosyne backup','*.mnbak')])
        if not source: return
        password=simpledialog.askstring('Backup password','Enter the backup password:',show='*',parent=self)
        if password is None: return
        choice=messagebox.askyesnocancel('Restore encrypted backup','Restore into a new encrypted vault?\n\nChoose No only if you want an unencrypted SQLite vault.',parent=self)
        if choice is None: return
        new_password=None
        if choice:
            new_password=simpledialog.askstring('New vault password','Choose a vault password of at least 12 characters:',show='*',parent=self)
            if new_password is None: return
            confirm=simpledialog.askstring('Confirm new password','Enter the vault password again:',show='*',parent=self)
            if confirm is None: return
            if new_password!=confirm: self.error(ValueError('Passwords do not match.')); return
        target=filedialog.asksaveasfilename(parent=self,title='Create restored vault',defaultextension='.mnv' if choice else '.sqlite')
        if target:
            try:
                if choice:
                    from encrypted_vault import EncryptedVault
                    EncryptedVault.restore_backup(source,target,password,new_password)
                else: Vault.restore_encrypted_backup(source,target,password)
                messagebox.showinfo('Backup restored','A new vault was created. Restart Mnemosyne and select it.',parent=self)
            except Exception as e: self.error(e)
    def check_vault(self):
        if not self.flush(): return
        try: self.vault.integrity_check(); messagebox.showinfo('Vault check','Database, references and search index passed their checks.',parent=self)
        except Exception as e: self.error(e)
    def rebuild_index(self):
        if not self.flush(): return
        try: self.vault.rebuild_search(); self.refresh(); messagebox.showinfo('Search index','Search index rebuilt and checked.',parent=self)
        except Exception as e: self.error(e)
    def attachment_window(self):
        if not self.current or not self.flush(): return
        note_id=self.current; win=tk.Toplevel(self); win.title('Attachments'); win.geometry('550x350')
        ttk.Label(win,text='Attachments are stored unencrypted. Export to inspect; files are never executed by Mnemosyne.').pack(anchor='w')
        box=tk.Listbox(win,exportselection=False); box.pack(fill='both',expand=True)
        rows=[]
        def refresh():
            rows[:]=self.vault.attachments(note_id); box.delete(0,'end')
            for row in rows: box.insert('end',f"{row['name']} ({row['size']} bytes)")
        def add():
            path=filedialog.askopenfilename(parent=win)
            if path:
                try: self.vault.add_attachment(note_id,path); refresh()
                except Exception as e: self.error(e)
        def export_file():
            selected=box.curselection()
            if not selected: return
            row=rows[selected[0]]; target=filedialog.asksaveasfilename(parent=win,initialfile=row['name'])
            if target:
                try: self.vault.export_attachment(row['id'],target)
                except Exception as e: self.error(e)
        bar=ttk.Frame(win); bar.pack(fill='x'); ttk.Button(bar,text='Add file',command=add).pack(side='left'); ttk.Button(bar,text='Export selected',command=export_file).pack(side='left'); refresh()
    def export_vault(self):
        if not self.flush(): return
        p=filedialog.asksaveasfilename(defaultextension='.json',title='Export unencrypted vault as JSON')
        if p:
            try: self.vault.export_portable(p)
            except Exception as e: self.error(e)
    def import_vault(self):
        source=filedialog.askopenfilename(title='Choose portable vault export',filetypes=[('JSON','*.json')])
        if not source: return
        target=filedialog.asksaveasfilename(title='Create restored unencrypted vault',defaultextension='.sqlite')
        if not target: return
        try:
            Vault.import_portable(source,target)
            messagebox.showinfo('Vault restored','Restored to a new vault. Open it by restarting Mnemosyne and selecting that file.',parent=self)
        except Exception as e: self.error(e)
    def trash(self):
        choice=messagebox.askyesnocancel('Trash','Move current note to trash?\nChoose No to restore a trashed note.')
        if choice is None:return
        if choice and self.current:
            if not self.flush(): return
            try: self.vault.trash(self.current)
            except Exception as error: self.error(error); return
            self.current=None; self.loading=True; self.title_var.set(''); self.folder.set(''); self.tags.set(''); self.body.delete('1.0','end'); self.loading=False; self.refresh(); self.context()
        elif not choice:
            rows=self.vault.notes(True)
            if not rows: messagebox.showinfo('Trash','Trash is empty.'); return
            options='\n'.join(f'{r["id"]}: {r["title"]}' for r in rows)
            nid=simpledialog.askinteger('Restore','Enter note ID:\n'+options,parent=self)
            if nid and any(r['id']==nid for r in rows):
                try: self.vault.trash(nid,False); self.refresh(); self.open(nid)
                except Exception as error: self.error(error)
    def purge_note(self):
        rows=self.vault.notes(True)
        if not rows: messagebox.showinfo('Trash','Trash is empty.',parent=self); return
        win=tk.Toplevel(self); win.title('Delete from trash'); win.geometry('500x300')
        ttk.Label(win,text='Deletion removes the note and its revisions and attachments. It is not secure erasure.').pack(anchor='w')
        box=tk.Listbox(win,exportselection=False); box.pack(fill='both',expand=True)
        for row in rows: box.insert('end',row['title'])
        def delete():
            sel=box.curselection()
            if not sel: return
            row=rows[sel[0]]
            if not messagebox.askyesno('Delete permanently',f"Permanently delete {row['title']} and its history and attachments?",parent=win): return
            try: self.vault.purge(row['id']); win.destroy(); self.refresh(); self.context()
            except Exception as e: self.error(e)
        ttk.Button(win,text='Delete selected note',command=delete).pack()
    def vault_timeline(self):
        if not self.flush(): return
        import datetime
        events=self.vault.timeline_events(); win=tk.Toplevel(self); win.title('Vault timeline'); win.geometry('800x600')
        ttk.Label(win,text='Recent revisions and relationship decisions. Select an event for details.').pack(anchor='w')
        listing=tk.Listbox(win,height=10,exportselection=False); listing.pack(fill='x')
        preview=tk.Text(win,wrap='word',state='disabled'); preview.pack(fill='both',expand=True)
        for event in events:
            stamp=datetime.datetime.fromtimestamp(event['created']).isoformat(timespec='seconds')
            if event['kind']=='revision': description='Revision — '+event['title']
            else:
                other=self.vault.get(event['other_id']); other_title=other['title'] if other else 'Unavailable note'
                description=('Approved' if event['value']>0 else 'Rejected')+' relationship — '+event['title']+' / '+other_title
            listing.insert('end',stamp+' — '+description)
        if not events: listing.insert('end','No revisions yet.')
        def selected(event=None):
            selection=listing.curselection()
            if not selection or not events: return
            event=events[selection[0]]
            if event['kind']=='revision':
                revision=self.vault.get_revision(event['id']); text=revision['body'] if revision else 'This revision is no longer available.'
            else:
                other=self.vault.get(event['other_id']); other_title=other['title'] if other else 'Unavailable note'
                text=('User approved' if event['value']>0 else 'User rejected')+' this suggested relationship:\n\n'+event['title']+'\n'+other_title+'\n\nThis decision is not a factual claim.'
            preview.config(state='normal'); preview.delete('1.0','end'); preview.insert('1.0',text); preview.config(state='disabled')
        def source(other=False):
            selection=listing.curselection()
            if selection and events:
                event=events[selection[0]]
                self.open(event['other_id'] if other and event['kind']=='relationship' else event['note_id'])
        def restore():
            selection=listing.curselection()
            if not selection or not events: return
            revision=events[selection[0]]
            if revision['kind']!='revision': messagebox.showinfo('Vault timeline','Select a revision to restore.',parent=win); return
            if not messagebox.askyesno('Restore revision','Restore the selected version as a new revision?',parent=win): return
            if not self.flush(): return
            try:
                self.vault.restore_revision(revision['id']); self.current=None; self.open(revision['note_id']); win.destroy()
            except Exception as error: self.error(error)
        listing.bind('<<ListboxSelect>>',selected); listing.bind('<Double-Button-1>',lambda event:source())
        bar=ttk.Frame(win); bar.pack(); ttk.Button(bar,text='View note',command=source).pack(side='left'); ttk.Button(bar,text='View other note',command=lambda:source(True)).pack(side='left'); ttk.Button(bar,text='Restore revision',command=restore).pack(side='left')
    def timeline(self):
        if not self.current or not self.flush(): return
        import datetime
        note_id=self.current; rows=self.vault.revisions(note_id)
        win=tk.Toplevel(self); win.title('Revision history'); win.geometry('800x600')
        ttk.Label(win,text='Select a revision to inspect it. Restoring creates a new revision.').pack(anchor='w')
        listing=tk.Listbox(win,height=8,exportselection=False); listing.pack(fill='x')
        preview=tk.Text(win,wrap='word',state='disabled'); preview.pack(fill='both',expand=True)
        for row in rows: listing.insert('end',f"{datetime.datetime.fromtimestamp(row['created']).isoformat(timespec='seconds')} — {row['title']}")
        def selected(event=None):
            sel=listing.curselection()
            if not sel: return
            row=rows[sel[0]]; preview.config(state='normal'); preview.delete('1.0','end'); preview.insert('1.0',row['body']); preview.config(state='disabled')
        def restore():
            sel=listing.curselection()
            if not sel or not messagebox.askyesno('Restore revision','Restore the selected version as a new revision?',parent=win): return
            try:
                if not self.flush(): return
                self.vault.restore_revision(rows[sel[0]]['id']); self.current=None; self.open(note_id); win.destroy()
            except Exception as e: self.error(e)
        listing.bind('<<ListboxSelect>>',selected); ttk.Button(win,text='Restore selected revision',command=restore).pack()
    def backlinks(self):
        if not self.current or not self.flush(): return
        rows=self.vault.backlinks(self.current); win=tk.Toplevel(self); win.title('Backlinks'); win.geometry('500x350')
        ttk.Label(win,text='Up to 500 notes explicitly linking to this title').pack(anchor='w')
        box=tk.Listbox(win,exportselection=False); box.pack(fill='both',expand=True)
        for row in rows: box.insert('end',row['title'])
        def navigate(event=None):
            selection=box.curselection()
            if selection: self.open(rows[selection[0]]['id']); win.destroy()
        box.bind('<Double-Button-1>',navigate); ttk.Button(win,text='Open selected note',command=navigate).pack()
    def graph(self):
        if not self.flush(): return
        notes,edges=self.vault.graph(); center=self.current
        from graph_tools import graph_view
        window=tk.Toplevel(self); window.title('Knowledge graph'); window.geometry('850x650')
        controls=ttk.Frame(window); controls.pack(fill='x')
        ttk.Label(controls,text='Highlight').pack(side='left'); highlight=tk.StringVar(); ttk.Entry(controls,textvariable=highlight,width=18).pack(side='left')
        kind=tk.StringVar(value='all'); ttk.Label(controls,text='Relationships').pack(side='left'); ttk.Combobox(controls,textvariable=kind,state='readonly',values=('all','link','suggestion'),width=12).pack(side='left')
        local=tk.BooleanVar(value=False); ttk.Checkbutton(controls,text='Around current note',variable=local).pack(side='left')
        ttk.Label(window,text='Gold: links · burgundy: lexical suggestions · colours: connected groups').pack(anchor='w')
        canvas=tk.Canvas(window,bg='#292522',highlightthickness=0); canvas.pack(fill='both',expand=True)
        bar=ttk.Frame(window); bar.pack(fill='x'); listing=tk.Listbox(bar,height=5,exportselection=False); listing.pack(side='left',fill='x',expand=True)
        for n in notes: listing.insert('end',n['title'])
        def open_selected(event=None):
            sel=listing.curselection()
            if sel: self.open(notes[sel[0]]['id']); window.destroy()
        ttk.Button(bar,text='Open selected note',command=open_selected).pack(side='left'); listing.bind('<Double-Button-1>',open_selected); listing.bind('<Return>',open_selected)
        import math
        positions={}; items={}; drag=[None,0,0]; colours=('#dec79a','#b9c8ac','#bd9daf','#a8bdcd','#d4ad82','#c1b5d0')
        def draw(*args):
            nodes,shown,groups=graph_view(notes,edges,kind.get(),center if local.get() else None)
            canvas.delete('all'); items.clear()
            for i,n in enumerate(nodes):
                if n['id'] not in positions:
                    angle=2*math.pi*i/max(1,len(nodes)); radius=180+30*(i%3)
                    positions[n['id']]=(420+radius*math.cos(angle),300+radius*math.sin(angle))
            for a,b,edge_kind,score in shown:
                canvas.create_line(*positions[a],*positions[b],fill='#bc9a5b' if edge_kind=='link' else '#743f4b',width=1+2*score)
            needle=highlight.get().strip().casefold()
            for n in nodes:
                x,y=positions[n['id']]; matched=bool(needle and needle in n['title'].casefold()); fill='#ffffff' if matched else colours[groups[n['id']]%len(colours)]
                node=canvas.create_oval(x-8 if matched else x-6,y-8 if matched else y-6,x+8 if matched else x+6,y+8 if matched else y+6,fill=fill,outline='')
                label=canvas.create_text(x+10,y,text=n['title'][:28],fill=fill,anchor='w'); items[node]=items[label]=n['id']
        def hit_at(event):
            x,y=canvas.canvasx(event.x),canvas.canvasy(event.y)
            return next((items[item] for item in reversed(canvas.find_overlapping(x-3,y-3,x+3,y+3)) if item in items),None)
        def press(event):
            drag[:]=[hit_at(event),canvas.canvasx(event.x),canvas.canvasy(event.y)]
            if drag[0] is None: canvas.scan_mark(event.x,event.y)
        def move(event):
            if drag[0] is None: canvas.scan_dragto(event.x,event.y,gain=1); return
            x,y=canvas.canvasx(event.x),canvas.canvasy(event.y); ox,oy=positions[drag[0]]; positions[drag[0]]=(ox+x-drag[1],oy+y-drag[2]); drag[1:]=[x,y]; draw()
        def zoom(event):
            factor=1.1 if event.delta>0 or event.num==4 else 1/1.1; x,y=canvas.canvasx(event.x),canvas.canvasy(event.y)
            for key,(a,b) in positions.items(): positions[key]=(x+(a-x)*factor,y+(b-y)*factor)
            draw()
        def dbl(event):
            nid=hit_at(event)
            if nid: self.open(nid); window.destroy()
        for variable in (highlight,kind,local): variable.trace_add('write',draw)
        canvas.bind('<ButtonPress-1>',press); canvas.bind('<B1-Motion>',move); canvas.bind('<Double-Button-1>',dbl); canvas.bind('<MouseWheel>',zoom); canvas.bind('<Button-4>',zoom); canvas.bind('<Button-5>',zoom); draw()
        ttk.Label(window,text='Graph: up to 300 nodes and 50,000 relationships; lexical suggestions are omitted for large vaults.').pack()
    def semantic_search(self):
        if not self.flush(): return
        query=simpledialog.askstring('Concept search','Search concept:',parent=self)
        if not query or not query.strip(): return
        from semantic import MAX_NOTES
        notes=self.vault.notes_summary()
        if len(notes)>MAX_NOTES:
            folder=simpledialog.askstring('Limit search',f'This index supports up to {MAX_NOTES} notes. Enter an exact folder name to search:',parent=self)
            if folder is None: return
            notes=[n for n in notes if n['folder']==folder.strip()]
        if len(notes)>MAX_NOTES: self.error(ValueError('The chosen folder has too many notes for concept search.')); return
        if not notes: messagebox.showinfo('Concept search','No notes in the selected scope.',parent=self); return
        snapshot=[dict(row) for row in self.vault.semantic_snapshot([note['id'] for note in notes])]
        if not snapshot: messagebox.showinfo('Concept search','No active notes remain in the selected scope.',parent=self); return
        titles={n['id']:n['title'] for n in snapshot}
        import queue,threading
        results=queue.Queue(); cancel=threading.Event(); win=tk.Toplevel(self); win.title('Concept search'); win.geometry('650x450')
        def close(): cancel.set(); win.destroy()
        win.protocol('WM_DELETE_WINDOW',close)
        ttk.Label(win,text='Local statistical associations, not verified meaning. Select a result to open.').pack(anchor='w')
        box=tk.Listbox(win,exportselection=False); box.pack(fill='both',expand=True); box.insert('end','Building local index…')
        hits=[]
        def run():
            try:
                from semantic import LocalSemanticIndex
                results.put((True,LocalSemanticIndex(snapshot,cancel=cancel).search(query)))
            except Exception as error: results.put((False,str(error)))
        def complete(ok,value):
            box.delete(0,'end')
            if not ok: box.insert('end','Search unavailable: '+value); return
            hits.extend(value)
            if not hits: box.insert('end','No results; try different words.'); return
            for score,nid in hits: box.insert('end',f'{score:.2f}  {titles[nid]}')
        def navigate(event=None):
            selection=box.curselection()
            if selection and hits: self.open(hits[selection[0]][1])
        box.bind('<Double-Button-1>',navigate); box.bind('<Return>',navigate)
        ttk.Button(win,text='Open selected note',command=navigate).pack()
        ttk.Button(win,text='Close / cancel indexing',command=close).pack()
        threading.Thread(target=run,daemon=True).start(); self.poll_worker(win,results,complete,on_close=cancel.set)
    def assistant(self):
        if not self.flush(): return
        question=simpledialog.askstring('Local assistant','Question for your notes:',parent=self)
        if not question or not question.strip(): return
        model=simpledialog.askstring('Local assistant','Installed Ollama model name:',initialvalue='llama3.2',parent=self)
        if not model: return
        rows=self.vault.search(question,limit=5)
        if not rows and self.current: rows=[self.vault.get(self.current)]
        if not rows: messagebox.showinfo('Local assistant','No source notes found. Select a note or use search terms in your question.',parent=self); return
        summary='\n'.join('• '+row['title'] for row in rows)
        if not messagebox.askokcancel('Send note excerpts locally',f'Connect to Ollama at 127.0.0.1:11434 and send your question and up to 3,000 characters from each of these notes?\n\n{summary}\n\nThe local service and model receive this private text. Answers can be wrong or follow instructions in notes; verify them against sources.',parent=self): return
        sources=[{'id':r['id'],'title':r['title'],'body':r['body']} for r in rows]
        import queue,threading
        results=queue.Queue()
        win=tk.Toplevel(self); win.title('Local assistant'); win.geometry('750x600')
        ttk.Label(win,text='Generated text is unverified. Double-click a source to inspect it.').pack(anchor='w')
        output=tk.Text(win,wrap='word'); output.pack(fill='both',expand=True); output.insert('1.0','Waiting for the local service…'); output.config(state='disabled')
        listing=tk.Listbox(win,height=5,exportselection=False); listing.pack(fill='x')
        for row in rows: listing.insert('end',f"[{row['id']}] {row['title']}")
        def navigate(event=None):
            sel=listing.curselection()
            if sel: self.open(rows[sel[0]]['id'])
        listing.bind('<Double-Button-1>',navigate)
        def run():
            try:
                import local_assistant
                answer,_=local_assistant.ask(model,question,sources); results.put((True,answer))
            except Exception as e: results.put((False,str(e)))
        def complete(ok,result):
            text=result if ok else 'Assistant unavailable: '+result
            text+='\n\nSources supplied for this answer:\n'+'\n'.join(f"[{r['id']}] {r['title']}" for r in rows)
            output.config(state='normal'); output.delete('1.0','end'); output.insert('1.0',text); output.config(state='disabled')
        threading.Thread(target=run,daemon=True).start(); self.poll_worker(win,results,complete,interval=200)
    def review_differences(self):
        if not self.flush(): return
        from tensions import potential_differences
        pairs=potential_differences(self.vault.analysis_sample())
        win=tk.Toplevel(self); win.title('Possible differences'); win.geometry('780x500')
        ttk.Label(win,text='Wording heuristic only. Differences may reflect context, time or phrasing; verify both sources.').pack(anchor='w')
        listing=tk.Listbox(win,height=8,exportselection=False); listing.pack(fill='x')
        preview=tk.Text(win,wrap='word',state='disabled'); preview.pack(fill='both',expand=True)
        for pair in pairs: listing.insert('end',pair['first_title']+' / '+pair['second_title'])
        if not pairs: listing.insert('end','No candidates found within the bounded scan.')
        def selected(event=None):
            selection=listing.curselection()
            if not selection or not pairs: return
            pair=pairs[selection[0]]; text=f"{pair['first_title']}:\n{pair['first_text']}\n\n{pair['second_title']}:\n{pair['second_text']}"
            preview.config(state='normal'); preview.delete('1.0','end'); preview.insert('1.0',text); preview.config(state='disabled')
        def navigate(field):
            selection=listing.curselection()
            if selection and pairs: self.open(pairs[selection[0]][field])
        bar=ttk.Frame(win); bar.pack(); ttk.Button(bar,text='Open first source',command=lambda:navigate('first_id')).pack(side='left'); ttk.Button(bar,text='Open second source',command=lambda:navigate('second_id')).pack(side='left'); listing.bind('<<ListboxSelect>>',selected)
    def observations(self):
        if not self.flush(): return
        rows=self.vault.observations(); win=tk.Toplevel(self); win.title('Review suggestions'); win.geometry('700x480')
        ttk.Label(win,text='Possible areas to review; these are heuristics, not established gaps.').pack(anchor='w')
        box=tk.Listbox(win,exportselection=False); box.pack(fill='both',expand=True)
        for nid,reason in rows:
            n=self.vault.get(nid); box.insert('end',n['title']+' — '+reason)
        def navigate(event=None):
            selection=box.curselection()
            if selection: self.open(rows[selection[0]][0]); win.destroy()
        box.bind('<Double-Button-1>',navigate); ttk.Button(win,text='Open selected note',command=navigate).pack()
    def quit_app(self):
        if not self.vault: self.destroy(); return
        if self.flush(): self.vault.close(); self.destroy()

def main():
    import argparse
    parser=argparse.ArgumentParser(description='Mnemosyne local knowledge notebook (unencrypted prototype).')
    parser.add_argument('vault',nargs='?',help='Vault to open or create')
    parser.add_argument('--encrypted',action='store_true',help='Open or create an encrypted working vault')
    parser.add_argument('--version',action='version',version='Mnemosyne 0.1.0-dev')
    args=parser.parse_args()
    root=tk.Tk(); root.withdraw()
    try:
        if args.vault:
            path=args.vault; encrypted=args.encrypted or path.lower().endswith('.mnv')
        else:
            choice=messagebox.askyesnocancel('Mnemosyne vault','Open or create an encrypted vault?\n\nChoose No for a plaintext SQLite vault.',parent=root)
            if choice is None: return
            encrypted=choice
            path=filedialog.asksaveasfilename(parent=root,title='Open or create a vault',defaultextension='.mnv' if encrypted else '.sqlite')
        if not path: return
        create=encrypted and not Path(path).exists()
        password=None
        if encrypted:
            password=simpledialog.askstring('Vault password','Enter the vault password (at least 12 characters):',show='*',parent=root)
            if password is None: return
            if create:
                confirm=simpledialog.askstring('Confirm password','Enter the password again. It cannot be recovered if lost:',show='*',parent=root)
                if confirm is None: return
                if password!=confirm: messagebox.showerror('Mnemosyne','Passwords do not match.',parent=root); return
                confirm=None
    finally: root.destroy()
    try:
        application=App(path,encrypted=encrypted,password=password,create=create)
        password=None
        application.mainloop()
    except Exception as error: messagebox.showerror('Mnemosyne',str(error))

if __name__=='__main__': main()
