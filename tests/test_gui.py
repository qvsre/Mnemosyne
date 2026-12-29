"""Opt-in desktop integration tests. Require a reachable Tk display."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

@unittest.skipUnless(os.environ.get('MNEMOSYNE_GUI_TEST')=='1','GUI tests require explicit display opt-in')
class DesktopTests(unittest.TestCase):
    def setUp(self):
        import app
        self.module=app; self.temp=tempfile.TemporaryDirectory(); self.path=Path(self.temp.name)/'desktop.mnv'
        self.app=app.App(str(self.path),encrypted=True,password='test vault password',create=True)
        self.app.withdraw(); self.app.update(); self.assertTrue(hasattr(self.app,'_icon'))
    def tearDown(self):
        try:
            if self.app.winfo_exists(): self.app.quit_app()
        finally: self.temp.cleanup()
    def test_edit_search_graph_and_lock(self):
        self.app.new(); note=self.app.current
        self.app.title_var.set('Stars'); self.app.body.insert('1.0','Galaxies and stars')
        self.assertTrue(self.app.flush()); self.app.update()
        self.assertEqual(self.app.vault.get(note)['body'],'Galaxies and stars')
        self.app.search.set('galaxies'); self.app.refresh(); self.assertEqual(self.app.rows[0]['id'],note)
        self.app.memory_enabled.set(True); self.app.open(note)
        self.app.graph(); self.app.update()
        windows=[child for child in self.app.winfo_children() if isinstance(child,self.module.tk.Toplevel)]
        self.assertTrue(windows)
        with patch('app.simpledialog.askstring',return_value='test vault password'):
            self.app.last_activity=time.monotonic()-601; self.app.check_idle()
        self.assertIsNone(self.app.current); self.assertEqual(self.app.vault.get(note)['body'],'Galaxies and stars')
        self.assertEqual(self.app.body.get('1.0','end-1c'),'')
    def test_pdf_import_desktop_callback(self):
        source=Path(self.temp.name)/'paper.pdf'; source.write_bytes(b'%PDF synthetic')
        with patch('app.filedialog.askopenfilename',return_value=str(source)), patch('pdf_import.extract_pdf',return_value='Synthetic document content'):
            self.app.import_pdf()
            deadline=time.monotonic()+3
            while not self.app.vault.notes() and time.monotonic()<deadline:
                self.app.update(); time.sleep(.02)
        self.assertEqual(self.app.vault.notes()[0]['body'],'Synthetic document content')
    def test_pdf_cancel_notifies_background_extraction(self):
        import threading
        started=threading.Event(); stopped=threading.Event()
        source=Path(self.temp.name)/'paper.pdf'; source.write_bytes(b'%PDF synthetic')
        def extract(path,*,cancel):
            started.set(); cancel.wait(3); stopped.set(); raise RuntimeError('cancelled')
        with patch('app.filedialog.askopenfilename',return_value=str(source)), patch('pdf_import.extract_pdf',side_effect=extract):
            self.app.import_pdf(); self.assertTrue(started.wait(1)); self.app.update()
            win=next(child for child in self.app.winfo_children() if isinstance(child,self.module.tk.Toplevel) and child.title()=='Import PDF')
            button=next(child for child in win.winfo_children() if isinstance(child,self.module.ttk.Button) and child.cget('text')=='Cancel')
            button.invoke(); self.assertTrue(stopped.wait(1)); self.app.update()
        self.assertFalse(self.app.vault.notes())
    @unittest.skipUnless(sys.platform.startswith('linux') and all(Path(path).is_file() for path in ('/usr/bin/bwrap','/usr/bin/pdftotext','/usr/bin/prlimit')),'Linux sandbox tools unavailable')
    def test_pdf_import_end_to_end(self):
        objects=[b'<< /Type /Catalog /Pages 2 0 R >>',b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
        stream=b'BT /F1 14 Tf 30 130 Td (End to end synthetic PDF) Tj ET'
        objects.append(b'<< /Length %d >>\nstream\n'%len(stream)+stream+b'\nendstream')
        data=bytearray(b'%PDF-1.4\n'); offsets=[0]
        for number,obj in enumerate(objects,1): offsets.append(len(data)); data.extend(f'{number} 0 obj\n'.encode()+obj+b'\nendobj\n')
        xref=len(data); data.extend(f'xref\n0 {len(offsets)}\n'.encode()+b'0000000000 65535 f \n')
        for offset in offsets[1:]: data.extend(f'{offset:010} 00000 n \n'.encode())
        data.extend(f'trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode())
        source=Path(self.temp.name)/'real.pdf'; source.write_bytes(data); failures=[]
        with patch('app.filedialog.askopenfilename',return_value=str(source)), patch.object(self.app,'error',side_effect=lambda error:failures.append(str(error))):
            self.app.import_pdf(); deadline=time.monotonic()+15
            while not self.app.vault.notes() and not failures and time.monotonic()<deadline:
                self.app.update(); time.sleep(.02)
        self.assertFalse(failures,failures); self.assertTrue(self.app.vault.notes())
        self.assertIn('End to end synthetic PDF',self.app.vault.notes()[0]['body']); self.assertEqual(source.read_bytes(),data)
    def test_graph_controls_and_review_sources(self):
        self.app.vault.save('First','The system supports offline document access.')
        self.app.vault.save('Second','The system does not support offline document access.')
        self.app.review_differences(); self.app.graph(); self.app.update()
        errors=[]; self.app.report_callback_exception=lambda *args:errors.append(args)
        windows=[child for child in self.app.winfo_children() if isinstance(child,self.module.tk.Toplevel)]
        review=next(window for window in windows if window.title()=='Possible differences')
        listing=next(child for child in review.winfo_children() if isinstance(child,self.module.tk.Listbox))
        self.assertIn('First',listing.get(0)); self.assertIn('Second',listing.get(0))
        graph=next(window for window in windows if window.title()=='Knowledge graph')
        controls=next(child for child in graph.winfo_children() if isinstance(child,self.module.ttk.Frame))
        dropdown=next(child for child in controls.winfo_children() if isinstance(child,self.module.ttk.Combobox)); dropdown.set('link')
        field=next(child for child in controls.winfo_children() if isinstance(child,self.module.ttk.Entry)); field.insert(0,'First')
        self.app.update(); self.assertFalse(errors)
    def test_export_note_does_not_overwrite_and_is_private_on_posix(self):
        self.app.new(); self.app.title_var.set('Export'); self.app.body.insert('1.0','original content'); self.assertTrue(self.app.flush())
        target=Path(self.temp.name)/'note.md'
        with patch('app.filedialog.asksaveasfilename',return_value=str(target)): self.app.export()
        self.assertEqual(target.read_text(),'original content')
        if os.name=='posix': self.assertEqual(target.stat().st_mode & 0o777,0o600)
        with patch('app.filedialog.asksaveasfilename',return_value=str(target)), patch.object(self.app,'error') as error: self.app.export()
        error.assert_called_once(); self.assertEqual(target.read_text(),'original content')
    def test_context_details_shows_and_opens_source(self):
        origin=self.app.vault.save('Atlas','A reference to [[Manual]] and offline information.')
        source=self.app.vault.save('Manual','The manual contains offline information for readers.')
        self.app.open(origin); self.app.context_details(); self.app.update()
        windows=[child for child in self.app.winfo_children() if isinstance(child,self.module.tk.Toplevel)]
        win=next(window for window in windows if window.title()=='Source context')
        listing=next(child for child in win.winfo_children() if isinstance(child,self.module.tk.Listbox))
        self.assertIn('Manual',listing.get(0)); listing.selection_set(0); listing.event_generate('<<ListboxSelect>>'); self.app.update()
        preview=next(child for child in win.winfo_children() if isinstance(child,self.module.tk.Text))
        self.assertIn('The manual contains offline information',preview.get('1.0','end'))
        bar=next(child for child in win.winfo_children() if isinstance(child,self.module.ttk.Frame))
        button=next(child for child in bar.winfo_children() if child.cget('text')=='View source'); button.invoke(); self.app.update()
        self.assertEqual(self.app.current,source)
    def test_vault_timeline_previews_and_restores_revision(self):
        a=self.app.vault.save('First','historical body'); self.app.vault.save('First','latest body',note_id=a)
        self.app.vault_timeline(); self.app.update()
        win=next(child for child in self.app.winfo_children() if isinstance(child,self.module.tk.Toplevel) and child.title()=='Vault timeline')
        listing=next(child for child in win.winfo_children() if isinstance(child,self.module.tk.Listbox))
        self.assertEqual(listing.size(),2); listing.selection_set(1); listing.event_generate('<<ListboxSelect>>'); self.app.update()
        preview=next(child for child in win.winfo_children() if isinstance(child,self.module.tk.Text))
        self.assertIn('historical body',preview.get('1.0','end'))
        bar=next(child for child in win.winfo_children() if isinstance(child,self.module.ttk.Frame))
        button=next(child for child in bar.winfo_children() if child.cget('text')=='Restore revision')
        with patch('app.messagebox.askyesno',return_value=True): button.invoke()
        self.assertEqual(self.app.vault.get(a)['body'],'historical body'); self.assertEqual(len(self.app.vault.revisions(a)),3)
    def test_vault_timeline_relationship_event_links_both_notes(self):
        a=self.app.vault.save('First','shared word'); b=self.app.vault.save('Second','shared word'); self.app.vault.set_feedback(a,b,1)
        self.app.vault_timeline(); self.app.update()
        win=next(child for child in self.app.winfo_children() if isinstance(child,self.module.tk.Toplevel) and child.title()=='Vault timeline')
        listing=next(child for child in win.winfo_children() if isinstance(child,self.module.tk.Listbox))
        self.assertIn('Approved relationship',listing.get(0)); listing.selection_set(0); listing.event_generate('<<ListboxSelect>>'); self.app.update()
        preview=next(child for child in win.winfo_children() if isinstance(child,self.module.tk.Text))
        self.assertIn('not a factual claim',preview.get('1.0','end'))
        bar=next(child for child in win.winfo_children() if isinstance(child,self.module.ttk.Frame))
        button=next(child for child in bar.winfo_children() if child.cget('text')=='View other note'); button.invoke(); self.app.update()
        self.assertEqual(self.app.current,b)
    def test_switch_vault_preserves_saved_data_and_resets_memory(self):
        self.app.new(); original=self.app.current; self.app.title_var.set('Saved note'); self.app.body.insert('1.0','private content'); self.assertTrue(self.app.flush())
        self.app.memory_enabled.set(True); other=Path(self.temp.name)/'other.sqlite'
        with patch('app.messagebox.askyesnocancel',return_value=False), patch('app.filedialog.asksaveasfilename',return_value=str(other)):
            self.app.switch_vault()
        self.assertFalse(self.app.encrypted); self.assertFalse(self.app.memory_enabled.get()); self.assertFalse(self.app.vault.notes())
        self.assertEqual(self.app.filemenu.entrycget('Lock vault now','state'),'disabled')
        with patch('app.messagebox.askyesnocancel',return_value=True), patch('app.filedialog.asksaveasfilename',return_value=str(self.path)), patch('app.simpledialog.askstring',return_value='test vault password'):
            self.app.switch_vault()
        self.assertTrue(self.app.encrypted); self.assertEqual(self.app.vault.get(original)['body'],'private content')
        self.assertEqual(self.app.filemenu.entrycget('Lock vault now','state'),'normal')
    def test_failed_vault_switch_keeps_current_vault(self):
        self.app.new(); original=self.app.current; target=Path(self.temp.name)/'missing.mnv'; target.write_bytes(b'not an encrypted vault')
        with patch('app.messagebox.askyesnocancel',return_value=True), patch('app.filedialog.asksaveasfilename',return_value=str(target)), patch('app.simpledialog.askstring',return_value='test vault password'), patch.object(self.app,'error') as error:
            self.app.switch_vault()
        error.assert_called_once(); self.assertEqual(self.app.current,original); self.assertIsNotNone(self.app.vault.get(original))
    def test_concept_search_builds_and_opens_result(self):
        a=self.app.vault.save('Orchard','apple fruit trees')
        self.app.vault.save('Garden','apple orchard flowers')
        self.app.vault.save('Ocean','fish coral water')
        with patch('app.simpledialog.askstring',return_value='apple'):
            self.app.semantic_search(); deadline=time.monotonic()+4; box=None
            while time.monotonic()<deadline:
                self.app.update(); time.sleep(.02)
                windows=[child for child in self.app.winfo_children() if isinstance(child,self.module.tk.Toplevel) and child.title()=='Concept search']
                if windows:
                    box=next(child for child in windows[0].winfo_children() if isinstance(child,self.module.tk.Listbox))
                    if box.size() and 'Building' not in box.get(0): break
        self.assertIsNotNone(box); self.assertNotIn('unavailable',box.get(0).lower())
        listing=[box.get(i) for i in range(box.size())]; self.assertTrue(any('Orchard' in item for item in listing))
        index=next(i for i,item in enumerate(listing) if 'Orchard' in item); box.selection_set(index)
        button=next(child for child in windows[0].winfo_children() if isinstance(child,self.module.ttk.Button) and child.cget('text')=='Open selected note')
        button.invoke(); self.app.update(); self.assertEqual(self.app.current,a)
    def test_theme_font_and_command_palette(self):
        self.app.dark_mode.set(False); self.app.apply_theme(); self.app.adjust_text(2); self.app.update()
        self.assertEqual(self.app.body.cget('background'),'#fffaf0'); self.assertEqual(self.app.text_size,15)
        self.app.command_palette(); self.app.update()
        windows=[child for child in self.app.winfo_children() if isinstance(child,self.module.tk.Toplevel)]
        palette=next(window for window in windows if window.title()=='Command palette')
        entry=next(child for child in palette.winfo_children() if isinstance(child,self.module.ttk.Entry)); entry.insert(0,'graph'); self.app.update()
        listing=next(child for child in palette.winfo_children() if isinstance(child,self.module.tk.Listbox))
        self.assertEqual(listing.size(),1); self.assertIn('graph',listing.get(0).lower())
    def test_assistant_sources_are_visible(self):
        self.app.new(); self.app.title_var.set('Source'); self.app.body.insert('1.0','unusual-astronomy evidence'); self.assertTrue(self.app.flush())
        with patch('app.simpledialog.askstring',side_effect=['astronomy','test-model']), patch('app.messagebox.askokcancel',return_value=True), patch('local_assistant.ask',return_value=('An answer',[])):
            self.app.assistant(); deadline=time.monotonic()+3; found=False
            while time.monotonic()<deadline:
                self.app.update(); time.sleep(.02)
                for window in self.app.winfo_children():
                    if isinstance(window,self.module.tk.Toplevel):
                        for child in window.winfo_children():
                            if isinstance(child,self.module.tk.Text) and 'An answer' in child.get('1.0','end'):
                                found='Sources supplied' in child.get('1.0','end')
                if found: break
        self.assertTrue(found)

if __name__=='__main__': unittest.main()
