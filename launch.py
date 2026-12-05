"""Open the existing service; on Mac start it without keeping Terminal alive."""
import sys
import threading
import webbrowser
import service
if __name__=='__main__':
    if service.health(): webbrowser.open(service.URL)
    elif sys.platform=='darwin':
        service.ensure(); webbrowser.open(service.URL)
    else:
        import uvicorn
        threading.Timer(1.5,lambda:webbrowser.open(service.URL)).start()
        uvicorn.run('app:app',host='127.0.0.1',port=service.PORT,access_log=False)
