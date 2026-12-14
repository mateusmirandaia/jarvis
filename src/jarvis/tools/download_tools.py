"""Baixar arquivos da internet para a pasta Downloads (permissao "downloads").

Regras (cada uma tem teste):
- so sites PUBLICOS, inclusive nos redirecionamentos (``net_guard``);
- o senhor aprova numa janela Sim/Nao ANTES de baixar (mostra o nome e o site);
- nunca baixa programas, scripts ou atalhos (``EXECUTABLE_EXTENSIONS``) nem arquivos de
  senha/chave; nunca sobrescreve: se o nome existir, vira "nome (1).ext";
- limite de tamanho; o arquivo so aparece com o nome final quando terminou de baixar.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from pathlib import Path, PureWindowsPath
from urllib.parse import unquote, urljoin, urlsplit

from jarvis.tools import net_guard, web_read
from jarvis.tools.security import (
    EXECUTABLE_EXTENSIONS,
    CaminhoRecusado,
    PathGuard,
    is_secret,
    suffix_of,
)

logger = logging.getLogger(__name__)

CONFIRM_TITLE = "Jarvis - confirmacao manual"
MAX_BYTES = 100 * 1024 * 1024
MAX_REDIRECTS = 5
TIMEOUT_S = 30.0
MSG_ENDERECO = "Esse endereço não é um site público da internet. Não baixei."
MSG_NEGADO = "O senhor não autorizou (ou a janela não foi respondida). Não baixei nada."
MSG_PERIGOSO = (
    "Não baixo programas, scripts nem atalhos (como .exe, .bat, .ps1, .msi). "
    "Se o senhor realmente quiser, baixe pelo navegador."
)
_INVALIDOS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def nome_do_arquivo(url: str, content_disposition: str = "", sugerido: str = "") -> str:
    """Nome seguro para o arquivo: o pedido, o do servidor ou o final do endereco."""
    bruto = sugerido.strip()
    if not bruto and content_disposition:
        achado = re.search(
            r"filename\*?=(?:UTF-8'')?\"?([^\";]+)\"?", content_disposition, re.IGNORECASE
        )
        if achado:
            bruto = unquote(achado.group(1))
    if not bruto:
        bruto = unquote(PureWindowsPath(urlsplit(url).path).name)
    bruto = PureWindowsPath(bruto.replace("/", "\\")).name  # sem pastas no nome
    limpo = _INVALIDOS.sub("_", bruto).lstrip().rstrip(" .")
    return limpo[:120] or "arquivo-baixado"


def nome_livre(pasta: Path, nome: str) -> Path:
    """Caminho que ainda nao existe na pasta (nunca sobrescreve)."""
    base = Path(nome)
    candidato = pasta / nome
    n = 1
    while candidato.exists():
        candidato = pasta / f"{base.stem} ({n}){base.suffix}"
        n += 1
    return candidato


class DownloadTools:
    """Baixa arquivos para a pasta Downloads, com a confirmacao do senhor."""

    TOOL_NAMES: tuple[str, ...] = ("download_file",)

    def __init__(
        self,
        guard: PathGuard,
        confirm: Callable[[str, str], bool] | None = None,
        cliente_fabrica: Callable[[], object] | None = None,
        resolver: net_guard.Resolvedor | None = None,
    ) -> None:
        """Cria a ferramenta.

        Args:
            guard: guarda de caminhos (pasta Downloads e regras de seguranca).
            confirm: janela Sim/Nao (titulo, mensagem) -> bool. None = recusa sempre.
            cliente_fabrica: cria o cliente httpx (injetavel em testes).
            resolver: resolve nomes de site (injetavel em testes).
        """
        self._guard = guard
        self._confirm = confirm
        self._cliente_fabrica = cliente_fabrica
        self._resolver = resolver

    def _cliente(self):  # noqa: ANN202
        if self._cliente_fabrica is not None:
            return self._cliente_fabrica()
        import httpx

        return httpx.Client(
            follow_redirects=False,
            timeout=TIMEOUT_S,
            headers={"User-Agent": web_read.USER_AGENT},
        )

    def download_file(self, endereco: str, nome: str = "") -> str:
        """Baixa um arquivo da internet (PDF, imagem, planilha...) para a pasta Downloads.

        O senhor confirma numa janela antes. Nao baixa programas nem scripts.

        Args:
            endereco: endereco do arquivo, ex.: "https://site.com/relatorio.pdf".
            nome: nome para salvar (opcional; senao usa o do site).
        """
        url = net_guard.url_publica(endereco, self._resolver)
        if url is None:
            logger.warning("download recusado: %r", str(endereco)[:80])
            return MSG_ENDERECO
        nome_final = nome_do_arquivo(url, sugerido=str(nome))
        if suffix_of(nome_final) in EXECUTABLE_EXTENSIONS or is_secret(nome_final):
            return MSG_PERIGOSO
        pasta = self._guard.user_folders()["downloads"]
        try:
            self._guard.resolve(str(pasta))
        except CaminhoRecusado as erro:
            return str(erro)

        site = urlsplit(url).hostname or "o site"
        if self._confirm is None or not self._confirm(
            CONFIRM_TITLE, f"Baixar «{nome_final}» de {site} para a pasta Downloads?"
        ):
            return MSG_NEGADO

        with self._cliente() as cliente:  # type: ignore[attr-defined]
            atual = url
            for _ in range(MAX_REDIRECTS + 1):
                seguro = net_guard.url_publica(atual, self._resolver)
                if seguro is None:
                    return MSG_ENDERECO
                with cliente.stream("GET", seguro) as resp:
                    if resp.is_redirect and resp.headers.get("location"):
                        atual = urljoin(seguro, resp.headers["location"])
                        continue
                    if resp.status_code >= 400:
                        return f"O site respondeu com erro {resp.status_code}. Não baixei."
                    if not nome:  # com o nome do servidor, confere de novo a extensao
                        nome_final = nome_do_arquivo(
                            seguro, resp.headers.get("content-disposition", "")
                        )
                        if suffix_of(nome_final) in EXECUTABLE_EXTENSIONS or is_secret(nome_final):
                            return MSG_PERIGOSO
                    tamanho = int(resp.headers.get("content-length") or 0)
                    if tamanho > MAX_BYTES:
                        return "Esse arquivo é grande demais (mais de 100 MB). Não baixei."
                    pasta.mkdir(parents=True, exist_ok=True)
                    destino = nome_livre(pasta, nome_final)
                    parcial = destino.with_name(destino.name + ".parte")
                    total = 0
                    try:
                        with parcial.open("wb") as saida:
                            for pedaco in resp.iter_bytes():
                                total += len(pedaco)
                                if total > MAX_BYTES:
                                    return "Esse arquivo passou de 100 MB. Parei e não baixei."
                                saida.write(pedaco)
                        parcial.replace(destino)
                    finally:
                        parcial.unlink(missing_ok=True)
                    logger.info("arquivo baixado: %s (%d bytes)", destino, total)
                    return f"Baixado em Downloads: {destino.name} ({total / 1024 / 1024:.1f} MB)"
        return "O site me mandou de um endereço para outro vezes demais. Não baixei."
