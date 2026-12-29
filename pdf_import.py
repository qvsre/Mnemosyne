"""Bounded text-PDF extraction inside an explicitly isolated Linux sandbox."""
import os
import signal
import subprocess
import threading
from pathlib import Path
from core import MAX_TEXT, read_regular_file

MAX_PDF_BYTES=20_000_000
MAX_OUTPUT_BYTES=MAX_TEXT*4
TIMEOUT_SECONDS=20


def extract_pdf(path, *, cancel=None):
    """Extract UTF-8 text; fail closed when bubblewrap isolation is unavailable.

    The parser receives file bytes via stdin, not the user's original path.
    Sandboxing is defense in depth, not a guarantee against parser exploits.
    """
    if os.name!='posix' or not Path('/usr/bin/bwrap').is_file() or not Path('/usr/bin/pdftotext').is_file() or not Path('/usr/bin/prlimit').is_file():
        raise RuntimeError('PDF import requires Linux bubblewrap, prlimit and pdftotext at their standard system paths.')
    if cancel is not None and cancel.is_set(): raise RuntimeError('PDF import cancelled.')
    data=read_regular_file(path,MAX_PDF_BYTES)
    if cancel is not None and cancel.is_set(): raise RuntimeError('PDF import cancelled.')
    if b'%PDF-' not in data[:1024]: raise ValueError('The selected file does not appear to be a PDF.')
    argv=['/usr/bin/prlimit','--as=536870912','--cpu=15','--nofile=64','--fsize=8388608','--','/usr/bin/bwrap','--unshare-all','--die-with-parent','--new-session','--clearenv',
          '--setenv','LANG','C.UTF-8','--ro-bind','/usr','/usr']
    for pathpart in ('/lib','/lib64'):
        if os.path.exists(pathpart): argv.extend(('--ro-bind',pathpart,pathpart))
    argv+=['--dev','/dev','--proc','/proc','--size','16777216','--tmpfs','/tmp','--chdir','/tmp','--',
           '/usr/bin/pdftotext','-enc','UTF-8','-nopgbrk','-','-']
    try:
        proc=subprocess.Popen(argv,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,start_new_session=True)
    except OSError as error: raise RuntimeError('Could not start the isolated PDF parser.') from error
    timed_out=threading.Event(); finished=threading.Event()
    def stop():
        if proc.poll() is None:
            timed_out.set()
            try: os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError: pass
    timer=threading.Timer(TIMEOUT_SECONDS,stop); timer.daemon=True; timer.start()
    def watch_cancel():
        while not finished.wait(.1):
            if cancel is not None and cancel.is_set(): stop(); return
    watcher=threading.Thread(target=watch_cancel,daemon=True); watcher.start()
    def feed():
        try: proc.stdin.write(data); proc.stdin.close()
        except (BrokenPipeError,OSError,ValueError): pass
    feeder=threading.Thread(target=feed,daemon=True); feeder.start()
    chunks=[]; size=0
    try:
        while True:
            chunk=proc.stdout.read(65536)
            if not chunk: break
            size+=len(chunk)
            if size>MAX_OUTPUT_BYTES:
                stop(); raise ValueError('Extracted PDF text exceeds the import limit.')
            chunks.append(chunk)
        status=proc.wait()
        if cancel is not None and cancel.is_set(): raise RuntimeError('PDF import cancelled.')
        if timed_out.is_set(): raise RuntimeError('PDF extraction timed out or exceeded a resource limit.')
        if status: raise RuntimeError('PDF parser or its sandbox failed. Check bubblewrap and pdftotext support.')
        try: text=b''.join(chunks).decode('utf-8')
        except UnicodeError as error: raise ValueError('PDF parser returned invalid text.') from error
        if not text.strip(): raise ValueError('No text found; scanned and image-only PDFs are not supported.')
        if len(text)>MAX_TEXT: raise ValueError('Extracted PDF text exceeds the note size limit.')
        return text
    finally:
        finished.set(); timer.cancel()
        if proc.poll() is None: stop()
        proc.wait()
        if proc.stdout: proc.stdout.close()
        feeder.join(timeout=1)
