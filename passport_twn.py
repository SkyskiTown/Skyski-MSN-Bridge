"""Experimental Passport 1.4/TWN HTTPS ticket provider.

Only a locally configured exact HTTPS endpoint is used. No nexus discovery,
redirects, automatic credential forwarding or insecure TLS fallback.
"""
import http.client
import re
import ssl
from urllib.parse import quote, urlsplit

class TicketError(RuntimeError):
    pass

# Known legacy challenge fields. Unknown fields fail closed until reviewed.
CHALLENGE_KEYS=frozenset({"lc","id","tw","fs","ru","ct","kpp","kv","ver","tpf"})

def challenge_header(challenge):
    if not isinstance(challenge,str) or len(challenge)>2048:
        raise TicketError("Invalid challenge")
    seen=set()
    for part in challenge.split(","):
        key,sep,value=part.partition("=")
        if not sep or key not in CHALLENGE_KEYS or key in seen or not re.fullmatch(r"[A-Za-z0-9._~%:/?&+!*()-]{1,1024}",value):
            raise TicketError("Unsupported challenge")
        seen.add(key)
    if not {"lc","id"}.issubset(seen):
        raise TicketError("Incomplete challenge")
    return challenge

def parse_ticket(header):
    if not isinstance(header,str) or len(header)>8192 or not header.startswith("Passport1.4 "):
        raise TicketError("Invalid authentication response")
    if not re.search(r"(?:^|,)\s*da-status=success(?:,|$)",header[len("Passport1.4 "):]):
        raise TicketError("Authentication not successful")
    tickets=re.findall(r"(?:^|,)\s*from-PP='([^']+)'(?=,|$)",header[len("Passport1.4 "):])
    if len(tickets)!=1 or not re.fullmatch(r"t=[!-~]{1,2046}",tickets[0]) or any(x in tickets[0] for x in ("'",'"',",")):
        raise TicketError("Invalid authentication ticket")
    return tickets[0]

class PassportTicketProvider:
    def __init__(self, endpoint, *, approved_host, request=None, timeout=15):
        if not isinstance(endpoint,str) or not isinstance(approved_host,str) or not re.fullmatch(r"[a-z0-9.-]+",approved_host):
            raise ValueError("Invalid configured authentication host")
        try:
            url=urlsplit(endpoint)
            valid=(url.scheme=="https" and url.netloc==approved_host and url.hostname==approved_host
                   and not url.query and not url.fragment and re.fullmatch(r"/[A-Za-z0-9._/-]+",url.path)
                   and not any(p in (".","..") for p in url.path.split("/")))
        except ValueError:
            valid=False
        if not valid or not 0<timeout<=30:
            raise ValueError("Exact approved HTTPS endpoint required")
        self.host=approved_host
        self.path=url.path
        self.timeout=timeout
        self._request=request or self._https

    @staticmethod
    def _https(host,path,authorization,timeout):
        conn=http.client.HTTPSConnection(host,443,timeout=timeout,context=ssl.create_default_context())
        try:
            conn.request("GET",path,headers={"Authorization":authorization,"Accept":"*/*","Connection":"close"})
            response=conn.getresponse()
            return response.status,response.headers.get_all("Authentication-Info") or []
        finally:
            conn.close()

    def get_ticket(self, account, password, challenge):
        if not isinstance(account,str) or not isinstance(password,str) or not account or not password or len(account)>254 or len(password)>1024:
            raise TicketError("Invalid credentials")
        auth="Passport1.4 OrgVerb=GET,OrgURL=http%3A%2F%2Fmessenger.msn.com,sign-in="+quote(account,safe="")+",pwd="+quote(password,safe="")+","+challenge_header(challenge)
        try:
            status,headers=self._request(self.host,self.path,auth,self.timeout)
        except Exception:
            # Never expose request headers, password or exception strings.
            raise TicketError("HTTPS authentication request failed") from None
        if status!=200 or not isinstance(headers,list) or len(headers)!=1:
            raise TicketError("Authentication rejected or redirect blocked")
        return parse_ticket(headers[0])
