"""Bounded health telemetry for Watari via Docker inspect, not a public endpoint."""
import json
import os
import re
import sys
from urllib.request import Request, urlopen

def collect(get):
    if get("/health") != {"status":"ok"}:
        raise ValueError("worker unavailable")
    model=get("/models").get("model")
    queue=get("/metrics")
    depth,capacity=queue.get("queue_depth"),queue.get("queue_capacity")
    if not isinstance(model,str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}",model) or type(depth) is not int or type(capacity) is not int or not 0<=depth<=capacity<=65536:
        raise ValueError("invalid observations")
    return {"kind":"misa-eyes-health-v1","model":model,"queue_depth":depth,"queue_capacity":capacity}

def main():
    try:
        token=os.environ["MISA_EYES_TOKEN"]
        if len(token)<32: return 1
        def get(path):
            request=Request("http://127.0.0.1:8000"+path,headers={"Authorization":"Bearer "+token})
            # Explicit fixed loopback endpoint; don't proxy or follow external links.
            from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler
            class NoRedirect(HTTPRedirectHandler):
                def redirect_request(self,*args,**kwargs): return None
            with build_opener(ProxyHandler({}),NoRedirect()).open(request,timeout=1) as response:
                data=response.read(4097)
                if len(data)>4096: raise ValueError("oversized response")
                return json.loads(data)
        print(json.dumps(collect(get),separators=(",",":")))
        return 0
    except Exception:
        # No raw response, model path, token, or exception is printed.
        return 1

if __name__=="__main__":
    sys.exit(main())
