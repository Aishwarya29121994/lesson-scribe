"""Optional local speaker separation. Run only inside .speaker-venv."""
import json
import os
import sys
import wave
from pathlib import Path
# Model setup happens separately; inference must not contact model services.
os.environ['HF_HUB_OFFLINE']='1'
os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
os.environ['PYANNOTE_METRICS_ENABLED']='0'

def main():
    import numpy as np
    import torch
    from pyannote.audio import Pipeline
    source, destination, model = map(Path, sys.argv[1:4])
    with wave.open(str(source),'rb') as w:
        if w.getnchannels()!=1 or w.getsampwidth()!=2 or w.getframerate()!=16000:
            raise RuntimeError('Speaker input must be mono 16-kHz PCM16 audio.')
        samples=np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').astype(np.float32)/32768
    pipeline=Pipeline.from_pretrained(str(model))
    # CPU is the portable Mac baseline; avoid assuming CUDA/MPS pipeline support.
    result=pipeline({'waveform':torch.from_numpy(samples).unsqueeze(0),'sample_rate':16000})
    turns=[{'start':float(turn.start),'end':float(turn.end),'speaker':speaker}
           for turn,speaker in result.exclusive_speaker_diarization]
    destination.write_text(json.dumps(turns))
if __name__=='__main__': main()
