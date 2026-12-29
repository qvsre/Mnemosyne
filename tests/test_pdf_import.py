import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pdf_import import extract_pdf

class FakeProcess:
    def __init__(self,argv,**kwargs):
        self.argv=argv; self.stdin=io.BytesIO(); self.stdout=io.BytesIO(b'Synthetic extracted text'); self.pid=99999; self.code=0
    def poll(self): return self.code
    def wait(self): return self.code

@unittest.skipUnless(os.name=='posix' and Path('/usr/bin/bwrap').is_file() and Path('/usr/bin/pdftotext').is_file() and Path('/usr/bin/prlimit').is_file(),'Linux PDF tools unavailable')
class PDFImportTests(unittest.TestCase):
    def test_rejects_non_pdf_before_starting_parser(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'bad.pdf'; path.write_bytes(b'not a pdf')
            with patch('pdf_import.subprocess.Popen',side_effect=AssertionError('parser started')):
                with self.assertRaises(ValueError): extract_pdf(path)
    def test_cancelled_request_does_not_start_parser(self):
        from threading import Event
        cancel=Event(); cancel.set()
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'sample.pdf'; path.write_bytes(b'%PDF-1.4 synthetic')
            with patch('pdf_import.subprocess.Popen',side_effect=AssertionError('parser started')):
                with self.assertRaisesRegex(RuntimeError,'cancelled'): extract_pdf(path,cancel=cancel)
    def test_cancel_stops_running_parser_process(self):
        import subprocess,threading,time
        cancel=threading.Event(); started=threading.Event(); errors=[]
        real_popen=subprocess.Popen
        def start(_argv,**kwargs):
            process=real_popen([sys.executable,'-c','import time; time.sleep(30)'],**kwargs)
            started.set(); return process
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'sample.pdf'; path.write_bytes(b'%PDF-1.4 synthetic')
            def extract():
                try: extract_pdf(path,cancel=cancel)
                except Exception as error: errors.append(str(error))
            with patch('pdf_import.subprocess.Popen',side_effect=start):
                worker=threading.Thread(target=extract); worker.start(); self.assertTrue(started.wait(2)); cancel.set(); worker.join(3)
            self.assertFalse(worker.is_alive()); self.assertTrue(errors); self.assertIn('cancelled',errors[0])
    def test_sandbox_command_and_text_extraction(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'sample.pdf'; path.write_bytes(b'%PDF-1.4 synthetic')
            processes=[]
            def start(argv,**kwargs):
                p=FakeProcess(argv,**kwargs); processes.append(p); return p
            with patch('pdf_import.subprocess.Popen',side_effect=start): self.assertEqual(extract_pdf(path),'Synthetic extracted text')
            argv=processes[0].argv
            self.assertIn('--unshare-all',argv); self.assertIn('--clearenv',argv); self.assertIn('--as=536870912',argv)
            self.assertNotIn(str(path),argv); self.assertEqual(argv[-2:],['-','-'])

if __name__=='__main__': unittest.main()
