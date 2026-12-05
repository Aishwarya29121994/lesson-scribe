"""Own a tool process group and stop it when the server's lifetime pipe closes."""
import os
import select
import signal
import subprocess
import sys
import time


def supervise(lifetime_fd, lock_fd, args):
    stopping=False
    def requested(*_):
        nonlocal stopping
        stopping=True
    signal.signal(signal.SIGTERM,requested)
    signal.signal(signal.SIGINT,requested)
    child=None
    try:
        child=subprocess.Popen(args,start_new_session=True,pass_fds=(() if lock_fd<0 else (lock_fd,)))
        while child.poll() is None and not stopping:
            readable,_,_=select.select([lifetime_fd],[],[],.1)
            if readable and not os.read(lifetime_fd,1): stopping=True
        return child.returncode if child.returncode is not None else 143
    finally:
        if child:
            # Also clean up descendants if the direct child has already exited.
            try: os.killpg(child.pid,signal.SIGTERM)
            except ProcessLookupError: pass
            until=time.monotonic()+1.5
            while child.poll() is None and time.monotonic()<until: time.sleep(.05)
            try: os.killpg(child.pid,signal.SIGKILL)
            except ProcessLookupError: pass
            child.wait()
        os.close(lifetime_fd)

if __name__=='__main__':
    sys.exit(supervise(int(sys.argv[1]),int(sys.argv[2]),sys.argv[3:]))
