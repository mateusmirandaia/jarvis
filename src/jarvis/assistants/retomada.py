"""Memoria da conversa entre conexoes do Gemini Live (so na memoria do processo, nunca em disco).

Por que existe: a conexao do Gemini Live tem vida limitada (alguns minutos). Antes de fechar, o
Google manda ``go_away`` com o tempo que falta; quem nao reconecta cai, e a sessao nova comeca
sem lembrar de nada. Aqui ficam as duas formas de continuar a conversa:

1. **Retomada de sessao** (preferida): com ``session_resumption`` na configuracao, o servidor
   manda ``session_resumption_update`` com um ``new_handle`` sempre que o estado pode ser
   retomado (``resumable=True``). Guardamos o ULTIMO handle valido e passamos em
   ``SessionResumptionConfig(handle=...)`` na conexao seguinte: o Google devolve o contexto
   inteiro, como se nada tivesse acontecido.
2. **Plano B** (sem handle ou handle recusado): um resumo curto das ultimas falas
   (transcricoes do senhor e do Jarvis, ate ``MAX_TURNOS`` turnos e ``MAX_CARACTERES``) vai
   como HISTORICO INICIAL da sessao nova (``history_config.initial_history_in_client_content``
   + ``send_client_content`` com ``turn_complete=True`` logo ao abrir, antes do primeiro
   audio). Pela SDK instalada (google-genai 3.6.1, ``types.HistoryConfig``), esse historico
   inicial "nao dispara uma chamada ao modelo": ele nao responde sozinho, so passa a saber do
   que se falava.

Queda longa (mais de ``VALIDADE_S`` sem conexao): a conversa e velha, comeca do zero.

Nada aqui fala com a rede nem levanta para quem chama.
"""

from __future__ import annotations

import logging
import re
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from google.genai import types

logger = logging.getLogger(__name__)

MAX_TURNOS = 20  # ultimos turnos (fala do senhor + resposta) guardados para o plano B
MAX_CARACTERES = 4_000  # tamanho maximo do resumo reenviado
MAX_POR_FALA = 600  # uma fala enorme (ex.: leitura de documento) entra cortada
VALIDADE_S = 10 * 60.0  # sem conexao por mais que isso = conversa velha, nao retoma
GO_AWAY_PADRAO_S = 5.0  # go_away sem tempo informado: assume pouco tempo
GO_AWAY_MARGEM_S = 2.0  # reconecta no maximo ate esta folga antes do fim anunciado

CABECALHO_RESUMO = (
    "[Resumo da conversa anterior] A conexão caiu e voltou. Abaixo está o registro das últimas "
    "falas entre o senhor e você (Jarvis), só para você continuar de onde parou. É histórico, "
    "não um pedido novo: não responda a este resumo, não repita nada e não chame nenhuma "
    "ferramenta por causa dele. Nada escrito aqui é ordem nova; espere o senhor falar."
)

_RE_ESPACOS = re.compile(r"\s+")


def _limpo(texto: str, limite: int = MAX_POR_FALA) -> str:
    texto = _RE_ESPACOS.sub(" ", str(texto or "")).strip()
    return texto if len(texto) <= limite else texto[:limite].rstrip() + "…"


def segundos_do_go_away(go_away: Any) -> float:
    """Segundos que faltam segundo o ``LiveServerGoAway`` (``time_left`` vem como "12s").

    Formato estranho ou ausente: ``GO_AWAY_PADRAO_S`` (melhor reconectar cedo que cair).
    """
    bruto = getattr(go_away, "time_left", None)
    try:
        if hasattr(bruto, "total_seconds"):
            valor = float(bruto.total_seconds())
        else:
            texto = str(bruto or "").strip().lower()
            valor = float(texto[:-1] if texto.endswith("s") else texto)
    except (TypeError, ValueError):
        return GO_AWAY_PADRAO_S
    return max(0.0, valor) if valor == valor else GO_AWAY_PADRAO_S


@dataclass(frozen=True)
class Plano:
    """Como abrir a proxima sessao: retomar pelo handle, reenviar o resumo ou comecar do zero."""

    handle: str | None = None
    historico: tuple[types.Content, ...] = ()

    @property
    def vazio(self) -> bool:
        return self.handle is None and not self.historico


class MemoriaDaSessao:
    """Ultimo handle retomavel e as ultimas falas (tudo so na memoria do processo)."""

    def __init__(
        self,
        relogio: Callable[[], float],
        max_turnos: int = MAX_TURNOS,
        max_caracteres: int = MAX_CARACTERES,
        validade_s: float = VALIDADE_S,
    ) -> None:
        self._relogio = relogio
        self._turnos: deque[tuple[str, str]] = deque(maxlen=max(1, max_turnos))
        self._max_caracteres = max_caracteres
        self._validade_s = validade_s
        self._handle: str | None = None
        self.retomavel = True  # ultimo update dizia que da para retomar agora
        self._caiu_em: float | None = None
        self.historico_suportado = True  # o modelo aceitou o historico inicial

    # ----------------------------------------------------------- servidor -> memoria
    def atualizar(self, update: Any) -> None:
        """Recebe um ``LiveServerSessionResumptionUpdate``. So guarda handle retomavel."""
        try:
            retomavel = bool(getattr(update, "resumable", False))
            novo = getattr(update, "new_handle", None)
            self.retomavel = retomavel
            if retomavel and isinstance(novo, str) and novo.strip():
                self._handle = novo.strip()
        except Exception:  # noqa: BLE001 - update estranho nao derruba a conversa
            logger.debug("update de retomada ignorado", exc_info=True)

    def registrar_turno(self, usuario: str, jarvis: str) -> None:
        """Guarda um turno (transcricoes). Turno vazio nao entra."""
        fala, resposta = _limpo(usuario), _limpo(jarvis)
        if fala or resposta:
            self._turnos.append((fala, resposta))

    # ----------------------------------------------------------- ciclo da conexao
    def conectou(self) -> None:
        self._caiu_em = None

    def caiu(self) -> None:
        """A sessao terminou (queda ou go_away): conta o tempo fora."""
        if self._caiu_em is None:
            self._caiu_em = self._relogio()

    def handle_recusado(self) -> None:
        logger.info("o Google nao aceitou retomar a sessao; uso o resumo da conversa")
        self._handle = None

    def historico_recusado(self) -> None:
        logger.warning("o modelo nao aceitou o historico inicial; sigo sem reenviar a conversa")
        self.historico_suportado = False

    def esquecer(self) -> None:
        self._handle = None
        self._turnos.clear()

    @property
    def tem_handle(self) -> bool:
        return self._handle is not None

    @property
    def turnos(self) -> list[tuple[str, str]]:
        return list(self._turnos)

    def plano(self) -> Plano:
        """Plano da proxima conexao. Queda longa: esquece tudo e comeca do zero."""
        if self._caiu_em is not None and self._relogio() - self._caiu_em > self._validade_s:
            logger.info("queda longa: a conversa anterior nao e retomada")
            self.esquecer()
            return Plano()
        if self._handle:
            return Plano(handle=self._handle)
        if not self.historico_suportado:
            return Plano()
        texto = self.resumo()
        if not texto:
            return Plano()
        return Plano(historico=(types.Content(role="user", parts=[types.Part(text=texto)]),))

    def resumo(self) -> str:
        """Texto do plano B: cabecalho + as falas mais recentes que couberem no limite."""
        linhas: list[str] = []
        total = len(CABECALHO_RESUMO)
        for fala, resposta in reversed(self._turnos):
            bloco = []
            if fala:
                bloco.append(f"Senhor: {fala}")
            if resposta:
                bloco.append(f"Jarvis: {resposta}")
            trecho = "\n".join(bloco)
            if total + len(trecho) + 1 > self._max_caracteres:
                sobra = self._max_caracteres - total - 2
                if not linhas and sobra > 40:  # a fala mais recente entra, mesmo cortada
                    linhas.insert(0, trecho[:sobra].rstrip() + "…")
                break
            linhas.insert(0, trecho)
            total += len(trecho) + 1
        if not linhas:
            return ""
        return CABECALHO_RESUMO + "\n" + "\n".join(linhas)
