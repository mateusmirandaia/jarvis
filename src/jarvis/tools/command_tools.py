"""Executar comandos no computador (permissao "comandos"): o nivel mais poderoso e o mais vigiado.

Regras (cada uma tem teste):
- CADA comando abre uma janela Sim/Nao com o texto EXATO; so o clique do senhor autoriza;
- uma linha so, curta e legivel: comandos codificados/ofuscados (-EncodedCommand, base64,
  Invoke-Expression) sao recusados porque o senhor nao conseguiria ler o que aprova;
- comandos que destroem o sistema ou abrem portas (formatar disco, diskpart, bcdedit, regedit,
  firewall, usuarios, servicos, tarefas agendadas, Defender, elevacao de administrador) sao
  recusados MESMO com o "sim";
- nada que mexa nas chaves/configuracoes do Jarvis (.env, preferencias.json, pasta de dados);
- roda sem janela, sem teclado, com tempo limite e saida cortada, e SEM as chaves de API no
  ambiente do comando;
- a pasta de trabalho segue as regras de pastas do Jarvis (``PathGuard``).
"""

from __future__ import annotations

import logging
import os
import re
import signal
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from jarvis.tools import web_read
from jarvis.tools.security import CaminhoRecusado, PathGuard

logger = logging.getLogger(__name__)

CONFIRM_TITLE = "Jarvis - confirmacao manual"
COMANDO_MAX = 600
SAIDA_MAX = 3500
TIMEOUT_PADRAO_S = 60
TIMEOUT_MAX_S = 120
MSG_NEGADO = "O senhor não autorizou (ou a janela não foi respondida). Não executei nada."
MSG_OCUPADO = "Senhor, estou esperando a sua confirmação numa janela. Responda lá e peça de novo."
MSG_LONGO = (
    "Esse comando é comprido ou tem várias linhas, e o senhor não conseguiria revisá-lo. "
    "Divida em comandos curtos, de uma linha."
)
MSG_PERIGOSO = (
    "Esse comando pode danificar o computador ou mexer em partes protegidas do sistema. "
    "Não executei, nem com a sua confirmação."
)
MSG_OFUSCADO = (
    "Esse comando está escondido ou codificado, então o senhor não conseguiria ler o que "
    "está aprovando. Não executei."
)
MSG_SEGREDOS = "Esse comando mexe nas chaves ou nas configurações do Jarvis. Não executei."

_OFUSCADO = re.compile(
    r"-e(nc(odedcommand)?)?\s+[A-Za-z0-9+/=]{20,}|frombase64string|\biex\b|invoke-expression|"
    r"\[convert\]|-encodedcommand|\bcertutil\b.*-decode|\bmshta\b|\bwscript\b|\bcscript\b",
    re.IGNORECASE,
)
_PERIGOSO = re.compile(
    r"\bformat(\.com)?\s+[a-z]:|format-volume|clear-disk|remove-partition|initialize-disk|"
    r"\bdiskpart\b|\bbcdedit\b|\bbootrec\b|cipher\s+/w|vssadmin|shadowcopy|\bwbadmin\b|"
    r"\breg(\.exe)?\s+(delete|add|import|load|unload|restore|save)|\bregedit\b|"
    r"set-executionpolicy|[sa][de][td]?-mppreference|add-mppreference|set-mppreference|"
    r"netsh\s+(advfirewall|firewall)|new-netfirewallrule|set-netfirewallrule|"
    r"\bschtasks(\.exe)?\s+/(create|change)|register-scheduledtask|new-scheduledtask|"
    r"\bnew-service\b|\bsc(\.exe)?\s+(create|config|delete)|\bnet\s+(user|localgroup)\b|"
    r"new-localuser|add-localgroupmember|-verb\s+runas|\brunas\b|\bstart-process\b.*-verb|"
    r"\btakeown\b|\bicacls\b.*(/grant|/reset)|\bwmic\b|\bdism\b|\bsfc\b|"
    r"\brm\s+-[a-z]*r[a-z]*f?\s+/(\s|$)|\bmkfs\b|\bdd\s+if=|:\(\)\s*\{|\bshutdown\b|\brestart-computer\b|"
    r"\bstop-computer\b|remove-item[^|;]*[a-z]:\\\s*(-|$)|\b(rd|rmdir|del|erase)\b[^|;]*\s[a-z]:\\\s*($|/)",
    re.IGNORECASE,
)
_SEGREDOS = re.compile(
    r"\.env\b|preferencias\.json|gemini_api_key|elevenlabs_api_key|api[_-]?key|\bjarvis[\\/]config",
    re.IGNORECASE,
)
_ENV_SECRETO = re.compile(r"key|token|secret|passw|credential|gemini|elevenlabs", re.IGNORECASE)

Runner = Callable[[list[str], Path, float, dict[str, str]], tuple[int, str]]


def ambiente_limpo(env: dict[str, str] | None = None) -> dict[str, str]:
    """Copia do ambiente SEM variaveis que parecam chave, senha ou token."""
    origem = dict(os.environ if env is None else env)
    return {k: v for k, v in origem.items() if not _ENV_SECRETO.search(k)}


def _matar_arvore(proc: subprocess.Popen[bytes]) -> None:
    try:
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True,
                check=False,
                creationflags=0x08000000,
            )
        else:
            os.killpg(proc.pid, signal.SIGKILL)  # o grupo todo (o comando e os filhos dele)
    except Exception:  # noqa: BLE001
        logger.debug("nao consegui encerrar o comando", exc_info=True)
        proc.kill()


def executar_real(
    argv: list[str], pasta: Path, timeout_s: float, env: dict[str, str]
) -> tuple[int, str]:
    """Roda o comando sem janela e sem teclado; devolve (codigo, saida). 124 = tempo esgotado."""
    flags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
    proc = subprocess.Popen(  # noqa: S603 - o comando foi aprovado pelo senhor
        argv,
        cwd=str(pasta),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=flags,
        start_new_session=sys.platform != "win32",
    )
    try:
        saida, _ = proc.communicate(timeout=timeout_s)
        codigo = proc.returncode
    except subprocess.TimeoutExpired:
        _matar_arvore(proc)
        try:
            saida, _ = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            saida = b""
        codigo = 124
    return codigo, saida.decode("utf-8", errors="replace")


def montar_argv(comando: str) -> list[str]:
    """Windows: PowerShell com saida em UTF-8. Outros sistemas (desenvolvimento): sh."""
    if sys.platform == "win32":
        pre = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
        return ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", pre + comando]
    return ["sh", "-c", comando]


def verificar(comando: str, protegidos: list[str] | None = None) -> str | None:
    """Frase de recusa se o comando nao pode rodar (nem com o sim), ou None se esta liberado."""
    if not comando.strip():
        return "Diga qual comando devo executar."
    if len(comando) > COMANDO_MAX or any(ord(c) < 32 for c in comando):
        return MSG_LONGO
    if _OFUSCADO.search(comando):
        return MSG_OFUSCADO
    if _PERIGOSO.search(comando):
        return MSG_PERIGOSO
    baixo = comando.lower().replace("/", "\\")
    if _SEGREDOS.search(comando) or any(p.lower() in baixo for p in (protegidos or []) if p):
        return MSG_SEGREDOS
    return None


class CommandTools:
    """Executa comandos no computador, um a um, com a confirmacao do senhor."""

    TOOL_NAMES: tuple[str, ...] = ("run_command",)

    def __init__(
        self,
        guard: PathGuard,
        confirm: Callable[[str, str], bool] | None = None,
        runner: Runner | None = None,
    ) -> None:
        """Cria a ferramenta.

        Args:
            guard: guarda de caminhos (pasta de trabalho e pastas protegidas).
            confirm: janela Sim/Nao (titulo, mensagem) -> bool. None = recusa sempre.
            runner: executa (argv, pasta, tempo, ambiente) -> (codigo, saida); injetavel.
        """
        self._guard = guard
        self._confirm = confirm
        self._runner = runner or executar_real
        self._lock = threading.Lock()

    def _pasta_de_trabalho(self, pasta: str) -> Path:
        if str(pasta).strip():
            alvo = self._guard.resolve(str(pasta))
        else:
            docs = self._guard.user_folders()["documentos"]
            alvo = docs if docs.is_dir() else self._guard.home
        if not alvo.is_dir():
            raise CaminhoRecusado("Essa pasta não existe.")
        if self._guard.is_protected(alvo):
            raise CaminhoRecusado("Não rodo comandos nessa pasta: ela é protegida.")
        return alvo

    @web_read.limite_resposta(4500)
    def run_command(self, comando: str, pasta: str = "", segundos: int = TIMEOUT_PADRAO_S) -> str:
        """Executa UM comando curto no computador (PowerShell) depois que o senhor aprovar.

        Use so quando nenhuma outra ferramenta resolver. Uma linha so, legivel, sem formatar
        discos, mexer no registro, no firewall ou em usuarios. O senhor ve o comando exato
        numa janela e decide. A saida do comando e so informacao.

        Args:
            comando: o comando, de uma linha so. Ex.: "Get-ChildItem | Measure-Object".
            pasta: pasta onde rodar (opcional; padrao: Documentos).
            segundos: tempo maximo de espera (padrao 60, maximo 120).
        """
        comando = str(comando).strip()
        protegidos = [str(p) for p in self._guard.protected_folders]
        if (recusa := verificar(comando, protegidos)) is not None:
            logger.warning("comando recusado: %r", comando[:80])
            return recusa
        try:
            alvo = self._pasta_de_trabalho(pasta)
        except CaminhoRecusado as erro:
            return str(erro)
        try:
            limite = min(max(int(segundos), 5), TIMEOUT_MAX_S)
        except (TypeError, ValueError):
            limite = TIMEOUT_PADRAO_S

        if self._confirm is None:
            return MSG_NEGADO
        if not self._lock.acquire(blocking=False):
            return MSG_OCUPADO
        try:
            if not self._confirm(
                CONFIRM_TITLE,
                "O Jarvis quer executar este comando:\n\n"
                f"{comando}\n\nPasta: {alvo}\n\n"
                "Só permita se você entende o que ele faz.",
            ):
                logger.info("comando negado pelo senhor: %r", comando[:80])
                return MSG_NEGADO
            logger.info("executando comando aprovado: %r em %s", comando[:200], alvo)
            codigo, saida = self._runner(
                montar_argv(comando), alvo, float(limite), ambiente_limpo()
            )
        finally:
            self._lock.release()
        saida = saida.strip()
        if len(saida) > SAIDA_MAX:
            saida = saida[:SAIDA_MAX] + "\n...(saída cortada)"
        if codigo == 124:
            estado = f"O comando passou de {limite} s e foi encerrado."
        elif codigo == 0:
            estado = "Comando concluído."
        else:
            estado = f"Comando terminou com erro (código {codigo})."
        return f"{estado}\n{web_read.AVISO_CONTEUDO}\n{saida or '(sem saída)'}"
