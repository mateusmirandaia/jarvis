"""Guarda de rede: so deixa o Jarvis falar com a internet PUBLICA.

Uma pagina (ou um texto lido) pode tentar fazer a IA abrir enderecos da rede do senhor:
o roteador, a impressora, um servico local, o "metadata" de uma nuvem. Por isso, antes de
qualquer download ou navegacao, o endereco passa por aqui:

- so http e https, sem "usuario@" e sem caracteres estranhos;
- o nome do site e resolvido e TODOS os IPs precisam ser publicos (nada de 127.x, 10.x,
  192.168.x, 172.16-31.x, 169.254.x, localhost, ::1, fc00::/7...);
- cada redirecionamento e conferido de novo.

Nada aqui levanta excecao para quem chama: o resultado e ``None`` (recusado) ou a URL.
"""

from __future__ import annotations

import ipaddress
import logging
import re
import socket
from collections.abc import Callable
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

URL_MAX_CHARS = 2000
_PROIBIDOS = re.compile(r"[\x00-\x20\x7f\\]")
_NOMES_LOCAIS = frozenset({"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"})
_SUFIXOS_LOCAIS = (".local", ".localhost", ".internal", ".lan", ".home", ".corp", ".intranet")

Resolvedor = Callable[[str], list[str]]


def _resolver(host: str) -> list[str]:
    """Todos os IPs do nome (vazio se nao resolver)."""
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return []
    return sorted({str(info[4][0]) for info in infos})


def ip_publico(texto: str) -> bool:
    """True se o IP e da internet publica (nao e local, privado, reservado nem multicast)."""
    try:
        ip = ipaddress.ip_address(texto.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def url_publica(endereco: str, resolver: Resolvedor | None = None) -> str | None:
    """Devolve a URL pronta (com https:// se faltar) ou None se nao for site publico.

    Args:
        endereco: o que a IA pediu (ex.: "g1.globo.com" ou "https://exemplo.com/a").
        resolver: funcao nome -> lista de IPs (injetavel em testes).
    """
    url = str(endereco).strip()
    if not url or len(url) > URL_MAX_CHARS or _PROIBIDOS.search(url):
        return None
    if not url.lower().startswith(("http://", "https://")):
        if re.match(r"^[a-z][a-z0-9+.\-]*:", url, re.IGNORECASE) and not re.match(
            r"^[^:/]+:\d+(/|$)", url
        ):
            return None  # javascript:, file:, ms-settings: ...
        url = "https://" + url
    try:
        partes = urlsplit(url)
        host = (partes.hostname or "").rstrip(".").lower()
        porta = partes.port
    except ValueError:
        return None
    if not host or "@" in partes.netloc:
        return None
    if porta is not None and porta not in (80, 443, 8080, 8443):
        return None
    if host in _NOMES_LOCAIS or host.endswith(_SUFIXOS_LOCAIS):
        return None
    # IP escrito direto (inclui formatos estranhos como 0x7f.1 ou 2130706433).
    try:
        ipaddress.ip_address(host)
        literal = True
    except ValueError:
        literal = False
    if literal:
        return url if ip_publico(host) else None
    if re.fullmatch(r"[0-9a-fx.]+", host) or "." not in host:
        return None  # numero disfarçado de IP ou nome sem ponto (rede interna)
    ips = (resolver or _resolver)(host)
    if not ips or not all(ip_publico(ip) for ip in ips):
        logger.warning("endereco recusado pela guarda de rede: %s -> %s", host, ips or "sem IP")
        return None
    return url
