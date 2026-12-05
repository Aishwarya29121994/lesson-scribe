"""Download an official whisper.cpp model and verify the repository SHA-256."""
import hashlib, json, os, shutil, sys, time, urllib.request
import fcntl
from pathlib import Path

MODELS = ('large-v3-turbo-q5_0', 'large-v3-turbo', 'small', 'medium')
DEFAULT_MODEL = 'large-v3-turbo-q5_0'

def checksum(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        while chunk:=f.read(1024*1024): h.update(chunk)
    return h.hexdigest()

def _download(model, data_dir=None, progress=None, cancel=None):
    def check_cancel():
        if cancel is not None and cancel.is_set():raise RuntimeError("Model download stopped safely.")
    check_cancel()
    if model not in MODELS:
        raise ValueError(f'Unsupported model: {model}')
    root = Path(data_dir) if data_dir else Path(os.environ.get('TRANSCRIBER_DATA', Path.home()/'Library/Application Support/Playlist Transcriber'))
    destination = root/'models'
    destination.mkdir(parents=True, exist_ok=True)
    filename = f'ggml-{model}.bin'
    target = destination/filename
    if progress: progress(0, f'Checking {model} on Hugging Face…')
    with urllib.request.urlopen('https://huggingface.co/api/models/ggerganov/whisper.cpp/tree/main', timeout=15) as r:
        files = json.load(r)
    entry = next((f for f in files if f['path']==filename), None)
    if not entry: raise RuntimeError(f'Model {filename} was not found in repository.')
    digest = (entry.get('lfs') or {}).get('oid')
    size = int(entry['size'])
    if not digest: raise RuntimeError(f'Missing SHA-256 digest for {filename}.')
    if target.exists() and checksum(target)==digest:
        if progress: progress(100, f'{model} is already installed and verified.')
        return target
    if shutil.disk_usage(destination).free < size+2*1024**3:
        raise RuntimeError('Insufficient free disk space for model and working audio.')
    partial = destination/f'.{filename}.part'
    try:
        if progress: progress(0, f'Downloading {model} ({size/1024**2:.0f} MB)…')
        h = hashlib.sha256()
        received = 0
        last_report = 0.0
        with urllib.request.urlopen(f'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/{filename}', timeout=15) as response, partial.open('wb') as f:
            while chunk := response.read(1024*1024):
                check_cancel()
                f.write(chunk); h.update(chunk); received += len(chunk)
                now = time.monotonic()
                if progress and (now-last_report >= 0.4 or received >= size):
                    last_report = now
                    pct = min(99.0, 100.0*received/size) if size else 0.0
                    progress(pct, f'Downloading {model} · {received/1024**2:.0f} / {size/1024**2:.0f} MB ({pct:.0f}%)')
        if received != size or h.hexdigest() != digest:
            raise RuntimeError('Model checksum mismatch; try downloading again.')
        check_cancel()
        partial.replace(target)
        if progress: progress(100, f'{model} verified and installed.')
        return target
    finally:
        partial.unlink(missing_ok=True)

def download(model,data_dir=None,progress=None,cancel=None):
    if model not in MODELS:raise ValueError('Unsupported model.')
    root=Path(data_dir) if data_dir else Path(os.environ.get('TRANSCRIBER_DATA',Path.home()/'Library/Application Support/Playlist Transcriber'))
    folder=root/'models';folder.mkdir(parents=True,exist_ok=True)
    with (folder/('.'+model+'.lock')).open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('This model is already being downloaded by another process.')
        return _download(model,root,progress,cancel)

def main():
    model = sys.argv[1] if len(sys.argv)>1 else DEFAULT_MODEL
    if model not in MODELS: raise SystemExit('Choose ' + ', '.join(MODELS))
    def log(pct, msg):
        if pct in (0, 100): print(msg, flush=True)
    download(model, progress=log)

if __name__=='__main__': main()
