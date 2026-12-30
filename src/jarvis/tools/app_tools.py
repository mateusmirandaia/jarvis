"""Ferramentas de aplicativos: listar, abrir e fechar apps do Windows.

Abrir: so os apps conhecidos (``APPS``) ou, pelo nome que aparece para o senhor:
- atalhos ``.lnk`` do Menu Iniciar e da Area de Trabalho (do usuario, Publica e do OneDrive),
  conferidos por ``shortcut_is_safe``;
- atalhos de internet ``.url`` de launcher de jogo (Steam, Epic, Ubisoft) com protocolo da
  lista fechada de ``atalhos_jogos.URLS_DE_JOGO`` (http, file e outros: recusados);
- jogos instalados na Steam (``libraryfolders.vdf`` + ``appmanifest_*.acf``), abertos pelo
  ``steam://rungameid/<appid>``.
Nunca um executavel do PATH, da pasta atual ou por caminho, e nunca ferramentas de sistema
perigosas (``BLOCKED_PROGRAMS``), mesmo que tenham atalho.

Fechar: nome com pelo menos 3 letras, casado por palavra inteira; fechar a forca so um
programa por vez; processos do sistema e do proprio Jarvis nunca.
"""

from __future__ import annotations

import logging
import os
import re
import struct
import webbrowser
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from jarvis.os_integration import windows
from jarvis.tools import atalhos_jogos
from jarvis.tools.atalhos_jogos import AtalhoUrl, JogoSteam
from jarvis.tools.security import PROTECTED_PROCESSES, normalize

logger = logging.getLogger(__name__)

# nome falado -> (comando para abrir, processos que representam o app)
APPS: dict[str, tuple[str | None, tuple[str, ...]]] = {
    "calculadora": ("calc.exe", ("calculatorapp.exe", "calc.exe")),
    "bloco de notas": ("notepad.exe", ("notepad.exe",)),
    "paint": ("mspaint.exe", ("mspaint.exe",)),
    "explorador de arquivos": ("explorer.exe", ()),
    "navegador": (None, ("chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe")),
    "chrome": ("chrome", ("chrome.exe",)),
    "edge": ("msedge", ("msedge.exe",)),
    "word": ("winword", ("winword.exe",)),
    "excel": ("excel", ("excel.exe",)),
    "powerpoint": ("powerpnt", ("powerpnt.exe",)),
    "vs code": ("code", ("code.exe",)),
    "spotify": ("spotify", ("spotify.exe",)),
    "whatsapp": ("whatsapp:", ("whatsapp.exe", "whatsapp.root.exe")),
}
APP_NAMES: tuple[str, ...] = tuple(APPS)

BROWSERS: frozenset[str] = frozenset(
    {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe"}
)

# Programas que o Jarvis nunca abre (nem por nome, nem por atalho do Menu Iniciar).
BLOCKED_PROGRAMS: frozenset[str] = frozenset(
    {
        "cmd",
        "powershell",
        "powershell_ise",
        "pwsh",
        "wt",
        "windowsterminal",
        "regedit",
        "regedt32",
        "mshta",
        "wscript",
        "cscript",
        "rundll32",
        "certutil",
        "bitsadmin",
        "msiexec",
        "logoff",
        "shutdown",
        "taskkill",
        "reg",
        "schtasks",
        "sc",
        "net",
        "net1",
        "diskpart",
        "format",
        "bcdedit",
        "wmic",
        "mmc",
        "control",
        "msconfig",
        "gpedit",
        "secpol",
        "compmgmt",
        "taskschd",
        "services",
        "bash",
        "wsl",
        "python",
        "pythonw",
        "py",
        "conhost",
        "runas",
    }
)
# Nomes exibidos de atalhos que abrem um terminal ou o registro (em ingles e portugues).
BLOCKED_SHORTCUT_WORDS: tuple[str, ...] = (
    "prompt de comando",
    "command prompt",
    "terminal",
    "powershell",
    "editor do registro",
    "registry editor",
    "executar",
    "prompt",
    "uninstall",
    "uninstaller",
    "desinstalar",
)
# Pastas do Menu Iniciar com ferramentas de sistema: atalhos dali nao sao abertos.
BLOCKED_START_FOLDERS: frozenset[str] = frozenset(
    {
        "administrative tools",
        "ferramentas administrativas",
        "windows tools",
        "ferramentas do windows",
        "windows powershell",
        "system tools",
        "ferramentas do sistema",
        "windows system",
        "sistema do windows",
    }
)
# Atalho do Menu Iniciar so abre se o alvo (quando da para ler) for um .exe.
_SHORTCUT_TARGETS_OK: frozenset[str] = frozenset({".exe", ""})

MIN_NAME_CHARS = 3
START_MENU_MAX_DEPTH = 4
START_MENU_MAX_FILES = 3000

ONLY_WINDOWS = "Esta acao so funciona no Windows."
# As frases abaixo sao faladas: diretas, sem soar travadas.
MSG_BLOQUEADO = (
    "Senhor, esse eu não abro por segurança: é ferramenta de sistema (terminal, registro ou "
    "instalador). Se precisar mesmo, o senhor abre pelo menu."
)
MSG_CAMINHO = (
    "Senhor, me diga só o nome do programa ou do jogo, como aparece no Menu Iniciar ou na "
    "Área de Trabalho. Por caminho eu não abro."
)
MSG_NOME_CURTO = "Senhor, diga o nome do programa ou do jogo, com pelo menos 3 letras."
MSG_NAO_ACHEI = (
    "Senhor, não encontrei '{nome}' no Menu Iniciar, na Área de Trabalho nem nos jogos da "
    "Steam. Se ele tiver outro nome no menu, me diga qual."
)
MSG_FORCA_VARIOS = (
    "Senhor, isso fecharia a forca mais de um programa ({nomes}). Diga qual deles, por favor."
)
MSG_VARIOS = "Senhor, achei janelas de mais de um programa: {nomes}. Qual delas devo fechar?"


def _palavras(texto: str) -> list[str]:
    return [p for p in re.split(r"[^0-9a-z+#]+", normalize(texto)) if p]


def _contem_frase(texto: str, frase: str) -> bool:
    """True se ``frase`` aparece em ``texto`` como palavras inteiras (sem acento/caixa)."""
    alvo, palavras = _palavras(frase), _palavras(texto)
    if not alvo:
        return False
    n = len(alvo)
    return any(palavras[i : i + n] == alvo for i in range(len(palavras) - n + 1))


def _stem(nome: str) -> str:
    return normalize(PureWindowsPath(nome).stem if nome.lower().endswith(".exe") else nome)


def is_blocked_name(nome: str) -> bool:
    """True se o nome pedido/exibido e de um programa perigoso (cmd, regedit, logoff...)."""
    norm = normalize(nome).removesuffix(".exe")
    if norm in BLOCKED_PROGRAMS:
        return True
    if any(p.removesuffix(".exe") in BLOCKED_PROGRAMS for p in _palavras(nome)):
        return True
    return any(_contem_frase(nome, frase) for frase in BLOCKED_SHORTCUT_WORDS)


# ------------------------------------------------------------------ atalhos .lnk
def start_menu_folders() -> list[Path]:
    """Pastas "Programas" do Menu Iniciar do usuario e de todos os usuarios."""
    pastas: list[Path] = []
    for var in ("APPDATA", "ProgramData"):
        base = os.environ.get(var)
        if base:
            pastas.append(Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    return pastas


@dataclass(frozen=True)
class Shortcut:
    """Um atalho .lnk do Menu Iniciar."""

    name: str
    path: Path
    folder: str


def list_shortcuts(
    folders: list[Path] | None = None, max_depth: int = START_MENU_MAX_DEPTH
) -> list[Shortcut]:
    """Atalhos .lnk do Menu Iniciar (ou outra pasta), sem seguir links de pasta."""
    atalhos: list[Shortcut] = []
    for raiz in folders if folders is not None else start_menu_folders():
        try:
            if not raiz.is_dir():
                continue
        except OSError:
            continue
        for dirpath, dirnames, filenames in os.walk(raiz, followlinks=False):
            atual = Path(dirpath)
            if len(atual.relative_to(raiz).parts) >= max_depth:
                dirnames[:] = []
            for nome in filenames:
                if nome.lower().endswith(".lnk"):
                    pasta = atual.relative_to(raiz).as_posix()
                    atalhos.append(Shortcut(nome[:-4], atual / nome, pasta))
            if len(atalhos) >= START_MENU_MAX_FILES:
                return atalhos
    return atalhos


def _ler_texto(dados: bytes, pos: int, unicode: bool) -> tuple[str, int]:
    (quantos,) = struct.unpack_from("<H", dados, pos)
    pos += 2
    tamanho = quantos * (2 if unicode else 1)
    bruto = dados[pos : pos + tamanho]
    texto = bruto.decode("utf-16-le" if unicode else "cp1252", errors="replace")
    return texto, pos + tamanho


def _ler_c_string(dados: bytes, pos: int, unicode: bool) -> str:
    if unicode:
        fim = pos
        while fim + 1 < len(dados) and dados[fim : fim + 2] != b"\x00\x00":
            fim += 2
        return dados[pos:fim].decode("utf-16-le", errors="replace")
    fim = dados.find(b"\x00", pos)
    return dados[pos : fim if fim >= 0 else len(dados)].decode("cp1252", errors="replace")


@dataclass(frozen=True)
class ShortcutInfo:
    """O que um .lnk executa: caminhos (local, relativo, variavel de ambiente) e argumentos."""

    paths: tuple[str, ...]
    arguments: str


def read_shortcut(lnk: Path) -> ShortcutInfo:
    """Le um atalho .lnk (formato MS-SHLLINK) sem abrir nada.

    Pega o caminho local (LinkInfo), o caminho relativo, os argumentos e o bloco de variaveis
    de ambiente (ex.: ``%windir%\\system32\\cmd.exe``). Atalhos de apps da Loja ou
    "anunciados" (MSI) nao tem esses campos: ``paths`` volta vazio.

    Raises:
        ValueError: se o arquivo nao for um atalho valido.
    """
    dados = lnk.read_bytes()[:1_000_000]
    if len(dados) < 0x4C or struct.unpack_from("<I", dados, 0)[0] != 0x4C:
        raise ValueError("nao e um atalho .lnk")
    (flags,) = struct.unpack_from("<I", dados, 0x14)
    unicode = bool(flags & 0x80)
    pos = 0x4C
    paths: list[str] = []
    arguments = ""
    if flags & 0x01:  # HasLinkTargetIDList
        (tamanho,) = struct.unpack_from("<H", dados, pos)
        pos += 2 + tamanho
    if flags & 0x02:  # HasLinkInfo
        inicio = pos
        (info_tam, cab_tam, _info_flags, _vol, base_off) = struct.unpack_from("<5I", dados, pos)
        if base_off:
            paths.append(_ler_c_string(dados, inicio + base_off, False))
        if cab_tam >= 0x24:
            (base_uni,) = struct.unpack_from("<I", dados, inicio + 0x1C)
            if base_uni:
                paths.append(_ler_c_string(dados, inicio + base_uni, True))
        pos = inicio + info_tam
    for bit in (0x04, 0x08, 0x10, 0x20, 0x40):  # nome, relativo, pasta, argumentos, icone
        if flags & bit:
            texto, pos = _ler_texto(dados, pos, unicode)
            if bit == 0x08:
                paths.append(texto)
            elif bit == 0x20:
                arguments = texto
    while pos + 8 <= len(dados):  # ExtraData
        (tamanho, assinatura) = struct.unpack_from("<II", dados, pos)
        if tamanho < 4:
            break
        if assinatura == 0xA0000001 and tamanho >= 0x314:  # EnvironmentVariableDataBlock
            paths.append(_ler_c_string(dados, pos + 8, False))
            paths.append(_ler_c_string(dados, pos + 8 + 260, True))
        pos += tamanho
    return ShortcutInfo(tuple(p.strip().strip('"') for p in paths if p.strip()), arguments)


def shortcut_is_safe(atalho: Shortcut) -> bool:
    """True se o atalho pode ser aberto (nem pasta de sistema, nem alvo perigoso)."""
    pastas = {normalize(p) for p in atalho.folder.split("/") if p and p != "."}
    if pastas & BLOCKED_START_FOLDERS:
        return False
    if is_blocked_name(atalho.name):
        return False
    try:
        info = read_shortcut(atalho.path)
    except (OSError, ValueError, struct.error):
        logger.warning("atalho ilegivel recusado: %s", atalho.path)
        return False
    for caminho in info.paths:
        nome = PureWindowsPath(caminho).name
        if _stem(nome) in BLOCKED_PROGRAMS or is_blocked_name(PureWindowsPath(nome).stem):
            return False
        if PureWindowsPath(nome).suffix.lower() not in _SHORTCUT_TARGETS_OK:
            return False
    for token in re.split(r"[\s\"',;=]+", info.arguments):
        if token and _stem(PureWindowsPath(token).name) in BLOCKED_PROGRAMS:
            return False
    return True


def find_shortcut(nome: str, atalhos: list[Shortcut]) -> Shortcut | list[Shortcut] | None:
    """Melhor atalho para ``nome``: exato > comeca com > contem (palavras inteiras).

    Returns:
        O atalho, uma lista (empate entre programas diferentes) ou None.
    """
    chave = normalize(nome)
    exatos = [a for a in atalhos if normalize(a.name) == chave]
    if exatos:
        return exatos[0]
    comeca = [a for a in atalhos if _palavras(a.name)[: len(_palavras(chave))] == _palavras(chave)]
    contem = [a for a in atalhos if _contem_frase(a.name, chave)]
    for grupo in (comeca, contem):
        if not grupo:
            continue
        nomes = {normalize(a.name) for a in grupo}
        if len(nomes) == 1:
            return grupo[0]
        return sorted(grupo, key=lambda a: (len(a.name), a.name))[:5]
    return None


class AppTools:
    """Abre e fecha aplicativos pelo nome, nunca por caminho, nunca processos do sistema."""

    TOOL_NAMES: tuple[str, ...] = ("list_open_apps", "open_app", "close_app")

    def __init__(
        self,
        start_menu: list[Path] | None = None,
        desktop: list[Path] | None = None,
        steam: list[Path] | None = None,
    ) -> None:
        """Cria as ferramentas de apps.

        Args:
            start_menu: pastas do Menu Iniciar (testes); None usa as do Windows.
            desktop: pastas da Area de Trabalho (testes); None usa as do Windows.
            steam: pastas de instalacao da Steam (testes); None procura no Windows.
        """
        self._start_menu = start_menu
        self._desktop = desktop
        self._steam = steam

    @property
    def app_names(self) -> list[str]:
        """Nomes de apps conhecidos (usados no prompt do sistema)."""
        return list(APP_NAMES)

    def _windows(self) -> list[windows.Window]:
        return windows.list_windows(PROTECTED_PROCESSES)

    def list_open_apps(self) -> str:
        """Lista os aplicativos abertos na tela (processo e titulo da janela)."""
        apps = self._windows()
        if not apps:
            return "Nao encontrei janelas abertas (ou nao estou no Windows)."
        return " | ".join(f"{w.process}: {w.title[:60]}" for w in apps[:25])

    def open_app(self, nome: str) -> str:
        """Abre um aplicativo ou JOGO pelo nome (ex.: calculadora, chrome, word, excel,
        spotify) ou pelo nome que aparece no Menu Iniciar, na Area de Trabalho ou na
        biblioteca da Steam (jogos da Steam, Epic e Ubisoft abrem pelo launcher).

        Args:
            nome: nome do app.
        """
        if not windows.IS_WINDOWS:
            return ONLY_WINDOWS
        texto = str(nome).strip()
        key = normalize(texto)
        if any(sep in texto for sep in ("\\", "/", ":")):
            logger.warning("abertura por caminho recusada: %s", texto)
            return MSG_CAMINHO
        key = key.removesuffix(".exe").strip()
        if is_blocked_name(key):
            logger.warning("app bloqueado recusado: %s", texto)
            return MSG_BLOQUEADO
        if len(key.replace(" ", "")) < MIN_NAME_CHARS:
            return MSG_NOME_CURTO
        if key == "navegador":
            webbrowser.open("about:blank")
            return "Navegador aberto."
        command = APPS.get(key, (None, ()))[0]
        if command is not None:
            try:
                windows.open_with_shell(command)
                return f"{texto} aberto."
            except OSError:
                logger.info("app conhecido %s nao abriu pelo nome; tentando o Menu Iniciar", key)
        return self._abrir_atalho(texto, key)

    def _candidatos(self) -> list[Shortcut | AtalhoUrl | JogoSteam]:
        """Tudo o que pode ser aberto pelo nome, na ordem de preferencia (em empate exato
        vale o primeiro): Menu Iniciar, Area de Trabalho e jogos da Steam."""
        menu = self._start_menu if self._start_menu is not None else start_menu_folders()
        desktop = (
            self._desktop if self._desktop is not None else atalhos_jogos.pastas_area_de_trabalho()
        )
        candidatos: list[Shortcut | AtalhoUrl | JogoSteam] = []
        candidatos += list_shortcuts(menu)
        candidatos += list_shortcuts(desktop, max_depth=atalhos_jogos.DESKTOP_MAX_DEPTH)
        try:
            candidatos += atalhos_jogos.atalhos_url(menu, max_depth=START_MENU_MAX_DEPTH)
            candidatos += atalhos_jogos.atalhos_url(desktop)
            steam = self._steam if self._steam is not None else atalhos_jogos.pastas_steam()
            candidatos += atalhos_jogos.jogos_steam(atalhos_jogos.bibliotecas_steam(steam))
        except Exception:  # noqa: BLE001 - procurar jogos nunca impede abrir pelo menu
            logger.warning("falha ao procurar jogos e atalhos de internet", exc_info=True)
        return candidatos

    def _abrir_atalho(self, texto: str, key: str) -> str:
        achado = find_shortcut(key, self._candidatos())
        if achado is None:
            return MSG_NAO_ACHEI.format(nome=texto)
        if isinstance(achado, list):
            nomes = ", ".join(dict.fromkeys(a.name for a in achado))
            return f"Senhor, achei mais de um: {nomes}. Qual deles?"
        if is_blocked_name(achado.name):
            logger.warning("atalho com nome bloqueado recusado: %s", achado.name)
            return MSG_BLOQUEADO
        if isinstance(achado, AtalhoUrl | JogoSteam):
            return self._abrir_jogo(achado)
        if not shortcut_is_safe(achado):
            logger.warning("atalho perigoso recusado: %s", achado.path)
            return MSG_BLOQUEADO
        try:
            windows.open_with_shell(achado.path)
        except OSError:
            return f"Senhor, o Windows não conseguiu abrir '{achado.name}'."
        logger.info("atalho aberto: %s", achado.path)
        return f"{achado.name} aberto."

    @staticmethod
    def _abrir_jogo(jogo: AtalhoUrl | JogoSteam) -> str:
        """Abre pelo protocolo do launcher, conferido de novo na hora (nunca um .exe)."""
        url = jogo.url
        if not atalhos_jogos.url_de_jogo_valida(url):
            logger.warning("atalho de internet fora da lista recusado: %s", jogo.name)
            return MSG_BLOQUEADO
        try:
            windows.open_with_shell(url)
        except OSError:
            return (
                f"Senhor, o Windows não conseguiu abrir '{jogo.name}'. Confira se o launcher "
                "(Steam, Epic ou Ubisoft) está instalado."
            )
        logger.info("jogo aberto pelo launcher: %s", jogo.name)
        return f"{jogo.name} aberto."

    def close_app(self, nome: str, forcar: bool = False) -> str:
        """Fecha um aplicativo aberto (pelo nome do app ou por uma palavra do titulo da janela).
        Fecha a janela do jeito normal (o app pode perguntar se quer salvar).

        Args:
            nome: ex.: "navegador", "calculadora", "firefox", ou parte do titulo da janela.
            forcar: True so se o senhor pedir para fechar a forca (perde o que nao foi salvo).
        """
        if not windows.IS_WINDOWS:
            return ONLY_WINDOWS
        key = normalize(str(nome)).removesuffix(".exe").strip()
        if len(key.replace(" ", "")) < MIN_NAME_CHARS:
            return MSG_NOME_CURTO
        open_windows = [w for w in self._windows() if w.process.lower() not in PROTECTED_PROCESSES]
        conhecido = key in APPS
        known = {p.lower() for p in APPS.get(key, (None, ()))[1]}
        targets = [w for w in open_windows if w.process.lower() in known]
        if not targets and (known & BROWSERS or key == "navegador"):
            targets = [w for w in open_windows if w.process.lower() in BROWSERS]
        if not targets:
            compact = key.replace(" ", "")
            targets = [
                w
                for w in open_windows
                if _stem(w.process).replace(" ", "") == compact or _contem_frase(w.title, key)
            ]
        if not targets:
            logger.info("close_app: '%s' nao encontrado entre %d janelas", key, len(open_windows))
            return f"Nao achei '{nome}' aberto. Abertos agora: {self.list_open_apps()}"
        processes = sorted({w.process for w in targets}, key=str.lower)
        if forcar and windows.APP_MODERNO in processes:
            forcar = False  # app moderno sem processo conhecido: so da para fechar a janela
        if forcar:
            if len({p.lower() for p in processes}) > 1:
                return MSG_FORCA_VARIOS.format(nomes=", ".join(processes))
            windows.kill_process(processes[0])
            return "Fechado a forca: " + processes[0]
        if not conhecido and len({p.lower() for p in processes}) > 1:
            return MSG_VARIOS.format(nomes=", ".join(processes))
        for w in targets:
            windows.close_window(w.hwnd)
        return "Fechei: " + " | ".join(f"{w.process} ({w.title[:40]})" for w in targets)
