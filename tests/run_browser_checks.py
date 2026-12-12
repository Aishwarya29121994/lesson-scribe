"""Run current browser checks against fresh, isolated synthetic libraries."""
import os,sys,subprocess,tempfile,time,urllib.request,socket
from pathlib import Path
root=Path(__file__).resolve().parents[1]
for script in sys.argv[1:] or ['workspace_browser.cjs','workspace_management_browser.cjs','protection_browser.cjs']:
    with tempfile.TemporaryDirectory(prefix='lesson-browser-') as data:
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        env={**os.environ,'TRANSCRIBER_DATA':data,'TRANSCRIBER_PORT':str(port),'TEST_URL':f'http://127.0.0.1:{port}'}
        subprocess.run([sys.executable,'tests/seed_workspace.py'],cwd=root,env=env,check=True)
        with open(Path(data)/'server.log','w+') as log:
            server=subprocess.Popen([sys.executable,'serve.py'],cwd=root,env=env,stdout=log,stderr=log)
            try:
                for _ in range(120):
                    try:
                        with urllib.request.urlopen(env['TEST_URL']+'/api/health',timeout=1):break
                    except OSError:
                        if server.poll() is not None:raise RuntimeError('Test server failed')
                        time.sleep(.25)
                else:raise RuntimeError('Test server readiness timed out')
                subprocess.run(['node','tests/'+script],cwd=root,env=env,check=True,timeout=180)
            except Exception:
                log.seek(0);print(log.read()[-8000:]);raise
            finally:
                server.terminate()
                try:server.wait(timeout=10)
                except subprocess.TimeoutExpired:server.kill();server.wait()
