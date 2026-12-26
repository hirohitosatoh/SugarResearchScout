"""Fetch a bounded public PDF without cookies, credentials or browser sessions."""
import http.client
import ipaddress
import socket
import ssl
from urllib.parse import urljoin, urlsplit

MAX_SIZE = 64 * 1024 * 1024


class PublicHTTPS(http.client.HTTPSConnection):
    def connect(self):
        # Connect to the checked address, keeping the original host for TLS.
        for family, kind, proto, _, address in socket.getaddrinfo(
                self.host, 443, type=socket.SOCK_STREAM):
            ip = ipaddress.ip_address(address[0])
            if not ip.is_global or ip.is_multicast:
                continue
            sock = socket.socket(family, kind, proto)
            try:
                sock.settimeout(self.timeout)
                sock.connect(address)
                self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
                return
            except OSError:
                sock.close()
        raise OSError('公開サイトに接続できません')


def download(url):
    for _ in range(5):
        parts = urlsplit(url)
        if (parts.scheme != 'https' or not parts.hostname or parts.username is not None
                or parts.port not in (None, 443) or '\\' in url):
            raise ValueError('公開HTTPSリンク以外は取得できません')
        conn = PublicHTTPS(parts.hostname, timeout=25, context=ssl.create_default_context())
        try:
            path = parts.path or '/'
            if parts.query:
                path += '?' + parts.query
            conn.request('GET', path, headers={'User-Agent': 'SugarResearchScout/0.1'})
            with conn.getresponse() as response:
                if response.status in (301, 302, 303, 307, 308) and response.getheader('Location'):
                    url = urljoin(url, response.getheader('Location'))
                    continue
                if response.status != 200:
                    raise ValueError(f'HTTP {response.status}')
                if response.length and response.length > MAX_SIZE:
                    raise ValueError('64 MiB 超')
                data = response.read(MAX_SIZE + 1)
                if len(data) > MAX_SIZE or not data.startswith(b'%PDF-') or b'%%EOF' not in data[-4096:]:
                    raise ValueError('PDFを確認できません')
                return data
        finally:
            conn.close()
    raise ValueError('転送回数超過')
