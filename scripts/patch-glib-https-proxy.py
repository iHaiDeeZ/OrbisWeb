#!/usr/bin/env python3
"""GLib 2.86: what OrbisWeb's chrome.proxy needs from GIO's proxies. Each patch is idempotent.

1. (v1.06) gio/ghttpproxy.c: an HTTPS proxy gets the proxy's hostname as its TLS server identity.
   g_http_proxy_connect handed g_tls_client_connection_new the GProxyAddress, an IP socket address, so
   the handshake sent no SNI and had no hostname to check: every HTTPS proxy's certificate failed
   ("Unacceptable TLS certificate"). Use the proxy URI's host (port 443 by default), the old identity
   as the fallback.

2. (v1.07) gio/gsimpleproxyresolver.c: fallback proxies. WebKit's custom proxy is one URI (a
   GSimpleProxyResolver default proxy), but a PAC answer is a list ("HTTPS a:443; HTTPS b:443") and the
   browser tries the next when one fails. OrbisWeb puts the others in the URI's query,
   "https://a:443/?wisp-fallback=https://b:443,https://c:443", and the resolver returns them all, in
   order; GSocketClient already moves on to the next proxy when one fails to connect or negotiate.

    python3 patch-glib-https-proxy.py <glib source dir>
"""
import sys
from pathlib import Path

root = Path(sys.argv[1]) / "gio"


def patch(name, marker, edits):
    p = root / name
    s = p.read_text()
    if marker in s:
        return
    for old, new in edits:
        if s.count(old) != 1:
            sys.exit(f"patch-glib-https-proxy: {p} is not the expected GLib source")
        s = s.replace(old, new)
    p.write_text(s)


patch("ghttpproxy.c", "Wisp: the proxy address", [
    ('#include "gproxyaddress.h"\n', '#include "gproxyaddress.h"\n#include "gnetworkaddress.h"\n'),
    ("""      tlsconn = g_tls_client_connection_new (io_stream,
                                             G_SOCKET_CONNECTABLE (proxy_address),
                                             error);""",
     """      /* Wisp: the proxy address is the proxy's IP, so TLS had no hostname (no SNI, and every
       * certificate failed its identity check); check the certificate against the proxy URI's host */
      GSocketConnectable *tls_identity =
          g_network_address_parse_uri (g_proxy_address_get_uri (proxy_address), 443, NULL);
      tlsconn = g_tls_client_connection_new (io_stream,
                                             tls_identity ? tls_identity : G_SOCKET_CONNECTABLE (proxy_address),
                                             error);
      g_clear_object (&tls_identity);"""),
])

patch("gsimpleproxyresolver.c", "wisp-fallback", [
    ("""  else
    {
      proxies = g_new0 (gchar *, 2);
      proxies[0] = g_strdup (proxy);
    }

  return proxies;""",
     """  else if (strstr (proxy, "/?wisp-fallback="))
    {
      /* Wisp: "first/?wisp-fallback=second,third": every proxy, in order, tried in turn */
      const gchar *query = strstr (proxy, "/?wisp-fallback=");
      gchar **rest = g_strsplit (query + strlen ("/?wisp-fallback="), ",", -1);
      guint n = g_strv_length (rest), i;

      proxies = g_new0 (gchar *, n + 2);
      proxies[0] = g_strndup (proxy, query - proxy);
      for (i = 0; i < n; i++)
        proxies[i + 1] = rest[i];
      g_free (rest);
    }
  else
    {
      proxies = g_new0 (gchar *, 2);
      proxies[0] = g_strdup (proxy);
    }

  return proxies;"""),
])
