"""Onde mais procurar programas e JOGOS para o ``open_app`` (alem do Menu Iniciar).

O ``open_app`` so achava atalhos ``.lnk`` do Menu Iniciar; jogos quase nunca estao la como
``.lnk``: a Steam e a Epic criam atalhos de INTERNET (``.url``) na Area de Trabalho e no Menu
Iniciar, e muita gente nem cria atalho (o jogo so existe na biblioteca da Steam). Aqui ficam,
sem abrir nada:

- pastas da Area de Trabalho do usuario e a Publica (inclusive dentro do OneDrive);
- leitura de atalhos ``.url`` com uma LISTA FECHADA de protocolos de launcher de jogo
  (``URLS_DE_JOGO``). ``http``, ``https``, ``file``, ``ms-*`` ou qualquer outro protocolo e
  recusado: um ``.url`` e so texto e pode apontar para qualquer coisa;
- a biblioteca da Steam: ``libraryfolders.vdf`` (onde ficam as bibliotecas) e
  ``appmanifest_*.acf`` (nome e appid de cada jogo instalado). O jogo abre SEMPRE pelo
  ``steam://rungameid/<appid>`` (so digitos), nunca por um ``.exe``.

Nada aqui executa programa; quem abre (pelo shell do Windows) e o ``app_tools``.
"""

from __future__ import annotations

import configparser
import logging
import os
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

DESKTOP_MAX_DEPTH = 2  # Area de Trabalho e uma subpasta (ex.: "Jogos")
DESKTOP_MAX_FILES = 1500
URL_MAX_BYTES = 16_000  # .url de verdade tem poucas linhas
VDF_MAX_BYTES = 2_000_000
STEAM_MAX_JOGOS = 2000

# Protocolos de launcher aceitos num .url (lista fechada, conferida pela forma inteira):
# - Steam: steam://rungameid/<appid> e steam://run/<appid> (o que a Steam grava nos atalhos);
# - Epic Games: com.epicgames.launcher://apps/<id>?action=launch&silent=true;
# - Ubisoft Connect: uplay://launch/<id>/0.
URLS_DE_JOGO: tuple[re.Pattern[str], ...] = (
    re.compile(r"steam://rungameid/\d{1,12}", re.IGNORECASE),
    re.compile(r"steam://run/\d{1,12}", re.IGNORECASE),
    re.compile(
        r"com\.epicgames\.launcher://apps/[A-Za-z0-9%._\-]{1,200}"
        r"(?:\?action=launch(?:&silent=(?:true|false))?)?",
        re.IGNORECASE,
    ),
    re.compile(r"uplay://launch/\d{1,12}(?:/\d{1,3})?", re.IGNORECASE),
)
# Itens da biblioteca da Steam que nao sao jogos (ferramentas que a Steam instala sozinha).
_NAO_E_JOGO = re.compile(
    r"redistributable|steamworks|steam linux runtime|proton|steamvr|soundtrack|"
    r"dedicated server|sdk\b",
    re.IGNORECASE,
)
_RE_APPID = re.compile(r"\d{1,12}")


@dataclass(frozen=True)
class AtalhoUrl:
    """Atalho de internet (``.url``) de launcher de jogo, ja validado."""

    name: str
    url: str
    path: Path


@dataclass(frozen=True)
class JogoSteam:
    """Jogo instalado na biblioteca da Steam."""

    name: str
    appid: str

    @property
    def url(self) -> str:
        return f"steam://rungameid/{self.appid}"


# ----------------------------------------------------------------------------- pastas
def pastas_area_de_trabalho(env: dict[str, str] | None = None) -> list[Path]:
    """Area de Trabalho do usuario (local e no OneDrive) e a Area de Trabalho Publica."""
    env = dict(os.environ) if env is None else env
    pastas: list[Path] = []
    perfil = env.get("USERPROFILE")
    onedrives = [env.get(v) for v in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")]
    if perfil:
        pastas.append(Path(perfil) / "Desktop")
        onedrives.append(str(Path(perfil) / "OneDrive"))
    for base in onedrives:
        if base:
            pastas += [Path(base) / "Desktop", Path(base) / "Área de Trabalho"]
    publica = env.get("PUBLIC")
    if publica:
        pastas.append(Path(publica) / "Desktop")
    vistas: list[Path] = []
    for pasta in pastas:
        if pasta not in vistas:
            vistas.append(pasta)
    return vistas


def arquivos_com_extensao(
    raizes: Iterable[Path], extensao: str, max_depth: int, max_files: int
) -> Iterator[tuple[Path, str]]:
    """(arquivo, subpasta relativa) com a extensao, sem seguir links de pasta."""
    extensao = extensao.lower()
    achados = 0
    for raiz in raizes:
        try:
            if not raiz.is_dir():
                continue
        except OSError:
            continue
        for dirpath, dirnames, filenames in os.walk(raiz, followlinks=False):
            atual = Path(dirpath)
            if len(atual.relative_to(raiz).parts) >= max_depth - 1:
                dirnames[:] = []
            for nome in filenames:
                if nome.lower().endswith(extensao):
                    achados += 1
                    yield atual / nome, atual.relative_to(raiz).as_posix()
                    if achados >= max_files:
                        return


# ----------------------------------------------------------------------------- .url
def url_de_jogo_valida(url: str) -> bool:
    """True so para os protocolos de launcher da lista fechada (forma inteira conferida)."""
    texto = str(url or "").strip()
    if not texto or len(texto) > 300 or any(c.isspace() for c in texto):
        return False
    return any(padrao.fullmatch(texto) for padrao in URLS_DE_JOGO)


def ler_url(arquivo: Path) -> str | None:
    """URL de um atalho ``.url`` (secao ``[InternetShortcut]``), ou None se ilegivel."""
    try:
        if arquivo.stat().st_size > URL_MAX_BYTES:
            return None
        bruto = arquivo.read_bytes()
    except OSError:
        return None
    for codificacao in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            texto = bruto.decode(codificacao)
        except UnicodeDecodeError:
            continue
        if "[internetshortcut]" in texto.lower():
            break
    else:
        return None
    leitor = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        leitor.read_string(texto)
    except configparser.Error:
        return None
    for secao in leitor.sections():
        if secao.lower() == "internetshortcut":
            valor = leitor[secao].get("URL")
            return valor.strip() if valor else None
    return None


def atalhos_url(raizes: Iterable[Path], max_depth: int = DESKTOP_MAX_DEPTH) -> list[AtalhoUrl]:
    """Atalhos ``.url`` de launcher de jogo (os outros sao ignorados e ficam no log)."""
    achados: list[AtalhoUrl] = []
    for arquivo, _pasta in arquivos_com_extensao(raizes, ".url", max_depth, DESKTOP_MAX_FILES):
        url = ler_url(arquivo)
        if url is None:
            continue
        if not url_de_jogo_valida(url):
            logger.debug("atalho .url ignorado (protocolo fora da lista): %s", arquivo.name)
            continue
        achados.append(AtalhoUrl(arquivo.stem, url, arquivo))
    return achados


# ----------------------------------------------------------------------------- Steam
def _tokens_vdf(texto: str) -> Iterator[str]:
    i, n = 0, len(texto)
    while i < n:
        c = texto[i]
        if c.isspace():
            i += 1
        elif c == "/" and texto.startswith("//", i):
            fim = texto.find("\n", i)
            i = n if fim < 0 else fim + 1
        elif c in "{}":
            yield c
            i += 1
        elif c == '"':
            j, partes = i + 1, []
            while j < n and texto[j] != '"':
                if texto[j] == "\\" and j + 1 < n:
                    partes.append(texto[j + 1])
                    j += 2
                    continue
                partes.append(texto[j])
                j += 1
            yield "".join(partes)
            i = j + 1
        else:
            j = i
            while j < n and not texto[j].isspace() and texto[j] not in '{}"':
                j += 1
            yield texto[i:j]
            i = j


def ler_vdf(texto: str) -> dict[str, object]:
    """Le o formato KeyValues da Steam (``.vdf``/``.acf``) num dicionario. Nunca levanta."""
    raiz: dict[str, object] = {}
    pilha: list[dict[str, object]] = [raiz]
    chave: str | None = None
    try:
        for token in _tokens_vdf(texto):
            if token == "{":
                novo: dict[str, object] = {}
                if chave is not None:
                    pilha[-1][chave] = novo
                pilha.append(novo)
                chave = None
            elif token == "}":
                if len(pilha) > 1:
                    pilha.pop()
                chave = None
            elif chave is None:
                chave = token
            else:
                pilha[-1][chave] = token
                chave = None
    except Exception:  # noqa: BLE001 - arquivo estranho: o que deu para ler
        logger.debug("vdf estranho", exc_info=True)
    return raiz


def _ler_texto(arquivo: Path) -> str | None:
    try:
        if arquivo.stat().st_size > VDF_MAX_BYTES:
            return None
        return arquivo.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _sem_caixa(dados: object, chave: str) -> object:
    if not isinstance(dados, dict):
        return None
    for k, v in dados.items():
        if k.lower() == chave.lower():
            return v
    return None


def pastas_steam(env: dict[str, str] | None = None) -> list[Path]:
    """Onde a Steam pode estar instalada (registro do Windows e pastas padrao)."""
    env = dict(os.environ) if env is None else env
    candidatas: list[Path] = []
    try:  # pragma: no cover - so no Windows
        import winreg  # type: ignore[import-not-found]

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as chave:
            valor, _ = winreg.QueryValueEx(chave, "SteamPath")
            if isinstance(valor, str) and valor:
                candidatas.append(Path(valor))
    except Exception:  # noqa: BLE001 - sem registro (ou sem Steam): segue nas pastas padrao
        pass
    for var in ("ProgramFiles(x86)", "ProgramFiles"):
        base = env.get(var)
        if base:
            candidatas.append(Path(base) / "Steam")
    vistas: list[Path] = []
    for pasta in candidatas:
        if pasta not in vistas:
            vistas.append(pasta)
    return vistas


def bibliotecas_steam(instalacoes: Iterable[Path]) -> list[Path]:
    """Pastas ``steamapps`` de todas as bibliotecas (``libraryfolders.vdf``)."""
    bibliotecas: list[Path] = []
    for steam in instalacoes:
        steamapps = steam / "steamapps"
        if steamapps not in bibliotecas:
            bibliotecas.append(steamapps)
        texto = _ler_texto(steamapps / "libraryfolders.vdf")
        if not texto:
            continue
        pastas = _sem_caixa(ler_vdf(texto), "libraryfolders")
        if not isinstance(pastas, dict):
            continue
        for item in pastas.values():
            caminho = _sem_caixa(item, "path") if isinstance(item, dict) else item
            if isinstance(caminho, str) and caminho.strip():
                biblioteca = Path(caminho.strip()) / "steamapps"
                if biblioteca not in bibliotecas:
                    bibliotecas.append(biblioteca)
    return bibliotecas


def jogos_steam(bibliotecas: Iterable[Path]) -> list[JogoSteam]:
    """Jogos instalados (``appmanifest_*.acf``): nome e appid (so digitos)."""
    jogos: dict[str, JogoSteam] = {}
    for biblioteca in bibliotecas:
        try:
            if not biblioteca.is_dir():
                continue
            manifestos = sorted(biblioteca.glob("appmanifest_*.acf"))
        except OSError:
            continue
        for manifesto in manifestos:
            texto = _ler_texto(manifesto)
            if not texto:
                continue
            estado = _sem_caixa(ler_vdf(texto), "AppState")
            appid = _sem_caixa(estado, "appid")
            nome = _sem_caixa(estado, "name")
            if not isinstance(appid, str) or not _RE_APPID.fullmatch(appid.strip()):
                continue
            if not isinstance(nome, str) or not nome.strip() or _NAO_E_JOGO.search(nome):
                continue
            jogos.setdefault(appid.strip(), JogoSteam(" ".join(nome.split()), appid.strip()))
            if len(jogos) >= STEAM_MAX_JOGOS:
                return list(jogos.values())
    return list(jogos.values())
