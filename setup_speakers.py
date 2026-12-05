"""Explicit optional model provisioning; the access token is not saved."""
import getpass
import os
from pathlib import Path
os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
os.environ['PYANNOTE_METRICS_ENABLED']='0'

def main():
    from huggingface_hub import snapshot_download
    from pyannote.audio import Pipeline
    print('First review and accept the model conditions at:')
    print('https://huggingface.co/pyannote/speaker-diarization-community-1')
    print('Create a read token at https://huggingface.co/settings/tokens . It will not be saved by this app.')
    token=getpass.getpass('Hugging Face read token (hidden): ').strip()
    if not token: raise SystemExit('No token entered. Speaker setup cancelled; other app features still work.')
    root=Path(os.environ.get('TRANSCRIBER_DATA',Path.home()/'Library/Application Support/Playlist Transcriber'))
    target=root/'models/speakers'
    (target/'ready.json').unlink(missing_ok=True)
    print('Downloading the speaker model…',flush=True)
    snapshot_download('pyannote/speaker-diarization-community-1',token=token,local_dir=target)
    del token
    print('Checking that the local model can load…',flush=True)
    pipeline=Pipeline.from_pretrained(str(target))
    # A load check confirms dependency compatibility without processing any user audio.
    if pipeline is None: raise RuntimeError('Could not load the downloaded speaker model.')
    (target/'ready.json').write_text('{"model":"pyannote/speaker-diarization-community-1","loaded":true}')
    print('Speaker detection is ready. Reload the Lesson Scribe page.')
if __name__=='__main__': main()
