"""Conexao do Gemini Live com vida limitada: go_away, retomada de sessao e resumo da conversa.

Usa a mesma sessao Live falsa da bateria de robustez (``test_robustez``), com um cliente que
guarda a configuracao de cada conexao e uma sessao que aceita ``send_client_content`` (so o
historico inicial usa).
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("google.genai")

from google.genai import types  # noqa: E402

from jarvis.assistants import live_assistant as live  # noqa: E402
from jarvis.assistants import retomada  # noqa: E402
from test_robustez import (  # noqa: E402, F401 - fixtures e ajudantes reaproveitados
    MARCA_INTERNET,
    Cena,
    ClienteFalso,
    SessaoFalsa,
    _api_error,
    _audio_msg,
    _esperar,
    _fala,
    _fim,
    _rodar,
    _texto_jarvis,
    pasta_avisos,
)


# =================================================================== dubles
class SessaoComHistorico(SessaoFalsa):
    """Sessao falsa que registra a ordem do que foi enviado (historico x tempo real)."""

    def __init__(self) -> None:
        super().__init__()
        self.ordem: list[str] = []
        self.historico: list[tuple[list[Any], bool]] = []

    async def send_client_content(self, turns: Any = None, turn_complete: bool = True) -> None:
        self.ordem.append("historico")
        self.historico.append((list(turns or []), turn_complete))

    async def send_realtime_input(
        self, audio: types.Blob | None = None, text: str | None = None
    ) -> None:
        if text is not None:
            self.ordem.append("texto")
        elif audio is not None and not self.ordem[-1:] == ["audio"]:
            self.ordem.append("audio")
        await super().send_realtime_input(audio=audio, text=text)


class ClienteQueGuarda(ClienteFalso):
    """Como o ClienteFalso, mas guarda a configuracao de cada conexao."""

    def __init__(self) -> None:
        super().__init__()
        self.configs: list[Any] = []
        self.vertexai = False  # a SDK consulta isto ao remontar a declaracao das ferramentas

    @contextlib.asynccontextmanager
    async def connect(self, model: str, config: Any) -> AsyncIterator[SessaoFalsa]:
        self.configs.append(config)
        if self.falhas_ao_conectar:
            falha = self.falhas_ao_conectar.pop(0)
            assert isinstance(falha, BaseException)
            raise falha
        sessao = SessaoComHistorico()
        self.sessoes.append(sessao)
        try:
            yield sessao
        finally:
            sessao.fechada = True


def _go_away(tempo: str | None = "30s") -> types.LiveServerMessage:
    return types.LiveServerMessage(go_away=types.LiveServerGoAway(time_left=tempo))


def _handle(novo: str, retomavel: bool = True) -> types.LiveServerMessage:
    return types.LiveServerMessage(
        session_resumption_update=types.LiveServerSessionResumptionUpdate(
            new_handle=novo if retomavel else "", resumable=retomavel
        )
    )


def _handle_de(config: Any) -> str | None:
    return config.session_resumption.handle if config.session_resumption else None


@pytest.fixture
def cena(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, pasta_avisos: Path):  # noqa: F811
    monkeypatch.setattr(live, "WATCHDOG_STEP_S", 0.02)

    def fabricar(**ajustes: Any) -> Cena:
        c = Cena(monkeypatch, tmp_path, pasta_avisos, **ajustes)
        c.cliente = ClienteQueGuarda()
        c.jarvis.client = c.cliente  # type: ignore[assignment]
        return c

    return fabricar


async def _conversa(sessao: SessaoFalsa, c: Cena, fala: str, resposta: str) -> None:
    sessao.por(_fala(fala), _audio_msg(), _texto_jarvis(resposta), _fim())
    await _esperar(lambda: ("jarvis", resposta) in c.observador.falas)


# =================================================================== configuracao
def test_config_pede_handles_de_retomada(cena: Callable[..., Cena]) -> None:
    c = cena()
    assert isinstance(c.jarvis.config.session_resumption, types.SessionResumptionConfig)
    assert c.jarvis.config.session_resumption.handle is None
    # "transparent" so existe no Vertex: na API do Gemini a SDK recusaria a conexao
    assert c.jarvis.config.session_resumption.transparent is None


# =================================================================== go_away
def test_go_away_reconecta_antes_de_cair_sem_aviso_e_com_handle(cena: Callable[..., Cena]) -> None:
    c = cena()

    async def cenario() -> None:
        await c.iniciar()
        s1 = c.cliente.atual
        await _conversa(s1, c, "Meu nome é Ana.", "Prazer, Ana.")
        s1.por(_handle("h-1"))
        s1.por(_go_away("30s"))
        s2 = await c.conectou(2)
        assert s1.fechada
        assert _handle_de(c.cliente.configs[1]) == "h-1"  # retoma a mesma conversa
        assert c.cliente.configs[1].history_config is None  # com handle, sem resumo
        assert s2.historico == []
        assert live.RECONNECT_NOTICE not in s2.textos  # nao diz "a conexao caiu"
        assert c.observador.sistema() == []  # nada na tela
        assert c.audio.tocou(MARCA_INTERNET) == 0  # nem o aviso de internet
        assert c.jarvis.failures == 0
        # a conversa segue normal na conexao nova
        await _conversa(s2, c, "Qual é o meu nome?", "Ana, senhor.")
        await c.parar()

    _rodar(cenario)


def test_go_away_espera_o_turno_terminar(cena: Callable[..., Cena]) -> None:
    c = cena(resposta_timeout_s=5.0)

    async def cenario() -> None:
        await c.iniciar()
        s1 = c.cliente.atual
        s1.por(_handle("h-1"), _fala("Me conta uma piada."))  # o senhor falou: espera resposta
        await _esperar(lambda: c.jarvis._reply_deadline is not None)
        s1.por(_go_away("30s"))
        await _esperar(lambda: c.jarvis._go_away_prazo is not None)
        await asyncio.sleep(0.3)
        assert len(c.cliente.sessoes) == 1  # nao corta a resposta que vem chegando
        s1.por(_audio_msg(), _texto_jarvis("Era uma vez..."), _fim())
        await c.conectou(2)
        assert ("jarvis", "Era uma vez...") in c.observador.falas
        await c.parar()

    _rodar(cenario)


def test_go_away_no_limite_reconecta_mesmo_ocupado(cena: Callable[..., Cena]) -> None:
    c = cena(resposta_timeout_s=5.0)

    async def cenario() -> None:
        await c.iniciar()
        s1 = c.cliente.atual
        s1.por(_fala("Uma pergunta longa"))
        await _esperar(lambda: c.jarvis._reply_deadline is not None)
        s1.por(_go_away("1s"))  # menos que a margem: troca ja
        await c.conectou(2)
        assert c.observador.sistema() == []
        await c.parar()

    _rodar(cenario)


def test_update_nao_retomavel_nao_troca_o_handle() -> None:
    memoria = retomada.MemoriaDaSessao(lambda: 0.0)
    memoria.atualizar(types.LiveServerSessionResumptionUpdate(new_handle="a", resumable=True))
    memoria.atualizar(types.LiveServerSessionResumptionUpdate(new_handle="", resumable=False))
    assert memoria.plano().handle == "a"
    assert memoria.retomavel is False


@pytest.mark.parametrize(
    ("bruto", "esperado"),
    [("12s", 12.0), ("0.5s", 0.5), ("7", 7.0), (None, retomada.GO_AWAY_PADRAO_S), ("x", 5.0)],
)
def test_tempo_do_go_away(bruto: Any, esperado: float) -> None:
    assert retomada.segundos_do_go_away(types.LiveServerGoAway(time_left=bruto)) == esperado


# =================================================================== quedas
def test_queda_com_handle_retoma_a_sessao(cena: Callable[..., Cena]) -> None:
    c = cena()

    async def cenario() -> None:
        await c.iniciar()
        s1 = c.cliente.atual
        await _conversa(s1, c, "Anota que a reunião é às 15h.", "Anotado, senhor.")
        s1.por(_handle("h-9"), _api_error(1006, "abnormal closure"))
        s2 = await c.conectou(2)
        assert _handle_de(c.cliente.configs[1]) == "h-9"
        assert s2.historico == []
        await c.parar()

    _rodar(cenario)


def test_queda_sem_handle_reenvia_o_resumo_antes_do_audio(cena: Callable[..., Cena]) -> None:
    c = cena()

    async def cenario() -> None:
        await c.iniciar()
        s1 = c.cliente.atual
        await _conversa(s1, c, "Meu carro é um Tiggo.", "Belo carro, senhor.")
        s1.por(_api_error(1006, "abnormal closure"))
        s2 = await c.conectou(2)
        config = c.cliente.configs[1]
        assert _handle_de(config) is None
        assert config.history_config.initial_history_in_client_content is True
        assert len(s2.historico) == 1
        turnos, completo = s2.historico[0]
        assert completo is True  # encerra o historico inicial (nao dispara resposta)
        texto = turnos[0].parts[0].text
        assert texto.startswith("[Resumo da conversa anterior]")
        assert "Senhor: Meu carro é um Tiggo." in texto
        assert "Jarvis: Belo carro, senhor." in texto
        assert s2.ordem[0] == "historico"  # antes de qualquer audio ou texto
        await _esperar(lambda: live.RECONNECT_NOTICE in s2.textos)
        await c.parar()

    _rodar(cenario)


def test_queda_no_meio_da_fala_guarda_o_pedaco_ouvido(cena: Callable[..., Cena]) -> None:
    c = cena(resposta_timeout_s=5.0)

    async def cenario() -> None:
        await c.iniciar()
        s1 = c.cliente.atual
        s1.por(_fala("Compra pão e leite"))
        await _esperar(lambda: c.jarvis._reply_deadline is not None)
        s1.por(_api_error(1006, "abnormal closure"))
        s2 = await c.conectou(2)
        assert "Compra pão e leite" in s2.historico[0][0][0].parts[0].text
        await c.parar()

    _rodar(cenario)


def test_handle_recusado_cai_para_o_resumo(cena: Callable[..., Cena]) -> None:
    c = cena()

    async def cenario() -> None:
        await c.iniciar()
        s1 = c.cliente.atual
        await _conversa(s1, c, "Oi", "Olá, senhor.")
        s1.por(_handle("velho"), _api_error(1006, "abnormal closure"))
        s2 = await c.conectou(2)
        assert _handle_de(c.cliente.configs[1]) == "velho"
        s2.por(_api_error(1007, "invalid session handle"))  # recusado na hora, sem mensagem
        s3 = await c.conectou(3)
        assert _handle_de(c.cliente.configs[2]) is None
        assert s3.historico and "Senhor: Oi" in s3.historico[0][0][0].parts[0].text
        await c.parar()

    _rodar(cenario)


def test_go_away_depois_de_queda_antiga_continua_calado(
    cena: Callable[..., Cena], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Queda de verdade e, bem depois, um go_away: ele nao repete "a conexao caiu"."""
    c = cena(resposta_timeout_s=5.0)

    async def cenario() -> None:
        await c.iniciar()
        c.cliente.atual.por(_api_error(1006, "abnormal closure"))
        s2 = await c.conectou(2)
        await _esperar(lambda: live.RECONNECT_NOTICE in s2.textos)  # esta caiu mesmo
        await _conversa(s2, c, "Oi", "Voltei, senhor.")
        avisos_antes = len(c.observador.sistema())
        monkeypatch.setattr(live, "SESSAO_ESTAVEL_S", 0.0)  # a sessao ja se firmou
        s2.por(_handle("h-3"), _go_away("30s"))
        s3 = await c.conectou(3)
        assert _handle_de(c.cliente.configs[2]) == "h-3"
        assert c.jarvis.failures == 0
        await asyncio.sleep(0.1)
        assert live.RECONNECT_NOTICE not in s3.textos
        assert len(c.observador.sistema()) == avisos_antes
        await c.parar()

    _rodar(cenario)


def test_go_away_logo_ao_conectar_nao_vira_laco_rapido(
    cena: Callable[..., Cena], monkeypatch: pytest.MonkeyPatch
) -> None:
    c = cena()
    monkeypatch.setattr(live, "MAX_BACKOFF_S", 15)

    async def cenario() -> None:
        await c.iniciar()
        c.cliente.atual.por(_go_away("0s"))
        await _esperar(lambda: c.cliente.sessoes[0].fechada)
        await asyncio.sleep(0.5)
        assert len(c.cliente.sessoes) == 1  # espera 2 s antes de tentar de novo
        await c.parar()

    _rodar(cenario)


def test_google_encerra_sessao_estavel_volta_calado(
    cena: Callable[..., Cena], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live, "SESSAO_ESTAVEL_S", 0.0)
    c = cena()

    async def cenario() -> None:
        await c.iniciar()
        s1 = c.cliente.atual
        s1.por(_handle("h-2"), _api_error(1000, "session ended"))
        s2 = await c.conectou(2)
        assert _handle_de(c.cliente.configs[1]) == "h-2"
        assert live.RECONNECT_NOTICE not in s2.textos
        assert c.observador.sistema() == []
        assert c.jarvis.failures == 0
        await c.parar()

    _rodar(cenario)


def test_queda_longa_comeca_do_zero(cena: Callable[..., Cena]) -> None:
    c = cena()
    relogio = [1000.0]
    memoria = retomada.MemoriaDaSessao(lambda: relogio[0])
    memoria.registrar_turno("Oi", "Olá")
    memoria.atualizar(types.LiveServerSessionResumptionUpdate(new_handle="h", resumable=True))
    memoria.caiu()
    relogio[0] += retomada.VALIDADE_S - 1
    assert memoria.plano().handle == "h"  # ainda vale
    relogio[0] += 2
    assert memoria.plano().vazio  # passou de 10 min: conversa velha
    assert memoria.turnos == []
    assert c  # a cena so garante que o modulo do assistente importa


# =================================================================== resumo
def test_resumo_respeita_turnos_e_tamanho() -> None:
    memoria = retomada.MemoriaDaSessao(lambda: 0.0, max_turnos=3, max_caracteres=600)
    for i in range(10):
        memoria.registrar_turno(f"pergunta {i}", f"resposta {i}")
    texto = memoria.resumo()
    assert "pergunta 9" in texto and "pergunta 7" in texto
    assert "pergunta 6" not in texto  # so os ultimos 3 turnos
    memoria.registrar_turno("x" * 5_000, "")
    texto = memoria.resumo()
    assert len(texto) <= 600
    assert texto.startswith(retomada.CABECALHO_RESUMO)
    assert "Senhor: xxx" in texto  # a fala mais recente entra, cortada


def test_resumo_vazio_nao_reenvia_nada() -> None:
    memoria = retomada.MemoriaDaSessao(lambda: 0.0)
    memoria.registrar_turno("  ", "")
    assert memoria.resumo() == ""
    assert memoria.plano().vazio


def test_historico_recusado_nao_tenta_de_novo() -> None:
    memoria = retomada.MemoriaDaSessao(lambda: 0.0)
    memoria.registrar_turno("Oi", "Olá")
    memoria.historico_recusado()
    assert memoria.plano().vazio
