import os
import uvicorn
if __name__=='__main__':
    uvicorn.run('app:app',host='127.0.0.1',port=int(os.environ.get('TRANSCRIBER_PORT','8765')),access_log=False,timeout_graceful_shutdown=15)
