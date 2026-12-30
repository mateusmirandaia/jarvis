"""Janela do orb: mostra o Jarvis com um dos visuais animados, reagindo ao estado e a voz.

Usa o ``pywebview`` (no Windows, o WebView2 do Edge, que ja vem no Windows 10/11).
O ``pywebview`` so e importado quando a janela e criada, para que testes e o modo
terminal funcionem sem ele.

O pywebview recebe o HTML como texto (sem arquivos relativos), entao ``montar_html()``
injeta no ``orb.html`` a configuracao inicial (``window.JARVIS_CONFIG``) e o codigo de cada
visual de ``ui/visuais/*.js``.
"""

from __future__ import annotations

import html
import json
import logging
import math
import os
import queue
import re
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from jarvis import atualizacao, palmas_musica, tela
from jarvis.assistants.observer import Speaker, State
from jarvis.config import pasta_pacote
from jarvis.errors import ConfigError
from jarvis.ui import preferencias
from jarvis.ui.api_config import ApiJs, estado_config, ponte_js

if TYPE_CHECKING:
    from jarvis.config import Settings

logger = logging.getLogger(__name__)

UI_DIR = pasta_pacote() / "ui"  # congelado: sys._MEIPASS/jarvis/ui
ORB_HTML = UI_DIR / "orb.html"
VISUAIS_DIR = UI_DIR / "visuais"
LIB_DIR = UI_DIR / "lib"
LIBS = ("three.min.js", "base3d.js")  # nesta ordem: o base3d usa o Three.js
ICON_FILE = UI_DIR / "jarvis.ico"

WINDOW_SIZE = (1280, 760)
MIN_SIZE = (900, 600)
BACKGROUND = "#030605"
LEVEL_INTERVAL_S = 1 / 30  # no maximo 30 atualizacoes de volume por segundo
LEVEL_MIN_CHANGE = 0.02
ABAS_CONFIG: tuple[str, ...] = ("geral", "permissoes", "chave", "elevenlabs", "sobre")

# Janelinha da musica das palmas (YouTube): pequena, no canto superior direito, por cima.
MUSICA_TITULO = "Jarvis · música"
MUSICA_TAMANHO = (420, 260)
MUSICA_MARGEM = 16
MUSICA_PASSOS_FADE = 10
# Sem isso o WebView2 so toca video com som depois de um clique na pagina.
AUTOPLAY_ARG = "--autoplay-policy=no-user-gesture-required"
VAR_ARGS_WEBVIEW2 = "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"
# Garante o play com volume cheio: o <video> do YouTube aparece um pouco depois do "loaded",
# entao tenta por ate ~10 s. Sem URL nenhuma aqui (so mexe no video ja carregado).
JS_MUSICA_PLAY = (
    "(function(){var n=0;var t=setInterval(function(){n++;"
    "var v=document.querySelector('video');"
    "if(v){try{v.muted=false;v.volume=1;var p=v.play();if(p&&p.catch)p.catch(function(){});}"
    "catch(e){}if(!v.paused||n>40)clearInterval(t);}else if(n>40){clearInterval(t);}"
    "},250);})()"
)
# Pula a introducao: posiciona o video no segundo pedido assim que ele tiver duracao. So um
# numero entra aqui (formatado pelo Python), nunca texto vindo de fora.
JS_MUSICA_INICIO = (
    "(function(){var n=0;var t=setInterval(function(){n++;"
    "var v=document.querySelector('video');"
    "if(v&&v.readyState>0){try{v.currentTime=%s;}catch(e){}clearInterval(t);}"
    "else if(n>40){clearInterval(t);}},250);})()"
)
JS_MUSICA_VOLUME = "(function(){var v=document.querySelector('video');if(v){v.volume=%s;}})()"
JS_MUSICA_PAUSA = "(function(){var v=document.querySelector('video');if(v){v.pause();}})()"

MARCADOR_CONFIG = "/*JARVIS_CONFIG*/"
MARCADOR_LIBS = "<!--JARVIS_LIBS-->"
MARCADOR_VISUAIS = "<!--JARVIS_VISUAIS-->"
_FIM_DE_SCRIPT = re.compile(r"</(script)", re.IGNORECASE)


def montar_config(settings: Settings | None = None) -> dict[str, Any]:
    """Monta o ``window.JARVIS_CONFIG`` que o orb.html le ao abrir.

    Args:
        settings: configuracoes do Jarvis; None usa so a preferencia salva e ``info`` vazio.

    Returns:
        ``{"visual": id, "primeiraVez": bool, "info": {...}, "config": {...},
        "precisaConfigurar": bool}``. Sem nada escolhido (nem no .env nem salvo), ``visual``
        e ``preferencias.VISUAL_PADRAO`` (a Galaxia Neural) e ``primeiraVez`` e True; a janela
        abre direto no visual e a pessoa troca pelo botao. ``config`` e o mesmo objeto de
        ``estado_config()`` (sem chaves); ``precisaConfigurar`` e True quando nao ha chave do
        Google em nenhuma fonte (a janela mostra o assistente de configuracao).
    """
    forcado = settings.visual if settings is not None else ""
    escolhido = preferencias.visual_inicial(forcado)
    visual = escolhido or preferencias.VISUAL_PADRAO
    info: dict[str, Any] = {}
    if settings is not None:
        info = {
            "voz": "ElevenLabs" if settings.uses_elevenlabs else settings.voice,
            "modelo": settings.live_model,
            "fone": settings.headphones,
            "nome": settings.user_name,
        }
    config: dict[str, Any] = {}
    if settings is not None:
        try:
            config = estado_config(settings)
        except Exception:  # noqa: BLE001 - a janela abre mesmo sem o resumo
            logger.warning("nao consegui montar o estado da configuracao", exc_info=True)
    return {
        "visual": visual,
        "primeiraVez": escolhido is None,
        "info": info,
        "config": config,
        "precisaConfigurar": settings is None or not settings.has_api_key,
    }


def _json_para_script(valor: Any) -> str:
    """Serializa em JSON seguro para ficar dentro de um ``<script>`` (sem ``</`` nem ``<!--``)."""
    texto = json.dumps(valor, ensure_ascii=False)
    return texto.replace("</", "<\\/").replace("<!--", "<\\u0021--")


def _scripts_das_libs(pasta: Path) -> str:
    """O Three.js e a base 3D como texto (``type="text/plain"``): o navegador nao executa.

    O orb.html so roda esses blocos quando um visual 3D vai aparecer, depois que a tela de
    inicio ja esta na tela. Sem algum arquivo, a janela usa o desenho de reserva em 2D.
    """
    blocos: list[str] = []
    for nome in LIBS:
        try:
            codigo = (pasta / nome).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            logger.warning("nao consegui ler a biblioteca %s", nome, exc_info=True)
            return ""
        codigo = _FIM_DE_SCRIPT.sub(r"<\\/\1", codigo)
        blocos.append(f'<script type="text/plain" data-lib="{nome}">\n{codigo}\n</script>')
    return "\n".join(blocos)


def _scripts_dos_visuais(pasta: Path) -> str:
    """Um ``<script>`` por ``visuais/*.js``, em ordem alfabetica do nome do arquivo."""
    try:
        arquivos = sorted(pasta.glob("*.js"), key=lambda caminho: caminho.name)
    except OSError:
        logger.warning("nao consegui listar a pasta de visuais %s", pasta, exc_info=True)
        return ""
    blocos: list[str] = []
    for arquivo in arquivos:
        try:
            codigo = arquivo.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            logger.warning("nao consegui ler o visual %s", arquivo.name, exc_info=True)
            continue
        # Um "</script" dentro do codigo fecharia a tag antes da hora.
        codigo = _FIM_DE_SCRIPT.sub(r"<\\/\1", codigo)
        nome = html.escape(arquivo.stem, quote=True)
        blocos.append(f'<script data-visual="{nome}">\n{codigo}\n</script>')
    return "\n".join(blocos)


def montar_html(
    config: dict[str, Any],
    *,
    html_path: Path | None = None,
    visuais_dir: Path | None = None,
) -> str:
    """Le o orb.html e injeta a configuracao, o Three.js e os visuais nos marcadores.

    Substitui ``/*JARVIS_CONFIG*/`` por ``window.JARVIS_CONFIG = {...};``,
    ``<!--JARVIS_LIBS-->`` pelas bibliotecas de ``ui/lib`` e ``<!--JARVIS_VISUAIS-->`` por um
    ``<script>`` para cada visual. Se um marcador nao existir, o HTML segue sem aquela parte
    (e fica um aviso no log). O WebView2 recusa paginas perto de 2 MB: um teste vigia o tamanho.

    Args:
        config: o objeto ``JARVIS_CONFIG`` (veja ``montar_config``).
        html_path: arquivo HTML; None usa ``ORB_HTML``.
        visuais_dir: pasta dos .js; None usa ``VISUAIS_DIR``.

    Returns:
        O HTML pronto para o ``webview.create_window(html=...)``.
    """
    pagina = (html_path or ORB_HTML).read_text(encoding="utf-8")
    if MARCADOR_CONFIG in pagina:
        injecao = f"window.JARVIS_CONFIG = {_json_para_script(config)};"
        pagina = pagina.replace(MARCADOR_CONFIG, injecao, 1)
    else:
        logger.warning("orb.html sem o marcador %s: configuracao nao injetada", MARCADOR_CONFIG)
    if MARCADOR_LIBS in pagina:
        pagina = pagina.replace(MARCADOR_LIBS, _scripts_das_libs(LIB_DIR), 1)
    else:
        logger.warning("orb.html sem o marcador %s: visuais 3D desligados", MARCADOR_LIBS)
    if MARCADOR_VISUAIS in pagina:
        scripts = _scripts_dos_visuais(visuais_dir or VISUAIS_DIR)
        pagina = pagina.replace(MARCADOR_VISUAIS, scripts, 1)
    else:
        logger.warning("orb.html sem o marcador %s: visuais nao injetados", MARCADOR_VISUAIS)
    return pagina


def liberar_autoplay(ambiente: dict[str, str] | os._Environ[str] | None = None) -> None:
    """Acrescenta ``AUTOPLAY_ARG`` aos argumentos do WebView2, sem apagar os que ja existem.

    Precisa rodar antes do ``webview.start`` (o WebView2 le a variavel ao abrir).
    """
    env = os.environ if ambiente is None else ambiente
    atuais = env.get(VAR_ARGS_WEBVIEW2, "").strip()
    if AUTOPLAY_ARG in atuais.split():
        return
    env[VAR_ARGS_WEBVIEW2] = f"{atuais} {AUTOPLAY_ARG}".strip()


class OrbWindow:
    """Janela do orb (1280x760, minimo 900x600). Implementa o ``AssistantObserver``.

    Todos os metodos ``on_*`` podem ser chamados de qualquer thread, nunca levantam e
    nunca bloqueiam: eles so enfileiram o comando. Uma thread propria envia o JavaScript
    para a janela. Assim a animacao nunca atrasa o audio (o ``evaluate_js`` espera a
    janela responder, e isso nao pode acontecer no loop de voz).
    Se a janela ainda nao carregou, o ultimo estado fica guardado e e aplicado depois.
    """

    def __init__(
        self,
        settings: Settings | None = None,
        title: str = "Jarvis",
        api: ApiJs | None = None,
    ) -> None:
        try:
            import webview
        except ImportError as error:  # pragma: no cover - depende do ambiente
            raise ConfigError(
                "O modo orb precisa do pywebview. Instale com: python -m pip install pywebview "
                "(ou use jarvis --modo voz)."
            ) from error
        self._webview = webview
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self._state: State = "idle"
        self._last_level = 0.0
        self._last_level_at = 0.0
        self._commands: queue.Queue[str] = queue.Queue()  # estado, legendas e acoes, em ordem
        self._pending_level: str | None = None  # volume: so o mais recente importa
        self._pending_mic: str | None = None  # teste do microfone: so o mais recente importa
        self._janela_musica: Any = None  # janelinha do YouTube das palmas (uma por vez)
        self._api = api if api is not None else ApiJs()
        self._api._ligar(janela=self)
        tela.definir_aviso(self.on_olhando_tela)  # "olhando a tela…" enquanto captura
        self._wake = threading.Event()
        threading.Thread(target=self._dispatch_loop, name="orb-js", daemon=True).start()
        self._window: Any = webview.create_window(
            title,
            html=montar_html(montar_config(settings)),
            js_api=ponte_js(self._api),
            width=WINDOW_SIZE[0],
            height=WINDOW_SIZE[1],
            min_size=MIN_SIZE,
            background_color=BACKGROUND,
        )
        self._window.events.loaded += self._on_loaded
        try:
            # Fechou o Jarvis: fecha junto a janelinha da musica (senao o pywebview so termina
            # quando ELA fechar, e o processo fica vivo com o microfone aberto).
            self._window.events.closing += self._fechar_musica_ao_sair
        except Exception:  # noqa: BLE001 - versao do pywebview sem o evento
            logger.debug("janela sem o evento closing", exc_info=True)

    def _fechar_musica_ao_sair(self) -> None:
        with self._lock:
            janela = self._janela_musica
        if janela is not None and janela is not True:
            self._fechar_musica(janela)

    def musica_youtube_aberta(self) -> bool:
        """True enquanto a janelinha do YouTube das palmas esta aberta."""
        with self._lock:
            return self._janela_musica is not None

    # ------------------------------------------------------------------ ciclo de vida
    def start(self, worker: Callable[[], None]) -> None:
        """Abre a janela (bloqueia ate ela ser fechada) e roda ``worker`` numa thread.

        Args:
            worker: funcao que roda o assistente (ex.: o loop do LiveAssistant).
        """
        thread = threading.Thread(target=worker, name="jarvis-assistente", daemon=True)
        icon = str(ICON_FILE) if ICON_FILE.exists() else None
        if sys.platform == "win32":
            try:
                liberar_autoplay()  # musica das palmas toca sem clique na janelinha
            except Exception:  # noqa: BLE001 - sem isso so a musica do YouTube nao toca
                logger.warning("nao consegui liberar o autoplay do WebView2", exc_info=True)
        try:
            self._webview.start(thread.start, icon=icon)
        finally:
            self._api._encerrar()  # janela fechada: solta o microfone do teste

    def _on_loaded(self) -> None:
        self._ready.set()
        self._enqueue(f"window.jarvis.setState({json.dumps(self._state)})")
        try:  # aviso de versao nova: em segundo plano, 1x por dia, erro = silencio
            self._api._verificar_versao(self.on_versao_nova)
        except Exception:  # noqa: BLE001 - nunca atrapalha a janela
            logger.debug("verificacao de versao nao iniciou", exc_info=True)

    # ------------------------------------------------------------ AssistantObserver
    def on_state(self, state: State) -> None:
        """Muda a animacao do orb (em espera, ouvindo, pensando, falando, sem conexao)."""
        with self._lock:
            if state == self._state:
                return
            self._state = state
        self._enqueue(f"window.jarvis.setState({json.dumps(state)})")

    def on_level(self, level: float) -> None:
        """Atualiza o volume (0 a 1), com limite de frequencia para nao pesar."""
        now = time.monotonic()
        with self._lock:
            changed = abs(level - self._last_level) >= LEVEL_MIN_CHANGE or level == 0.0
            if not changed or (now - self._last_level_at < LEVEL_INTERVAL_S and level != 0.0):
                return
            self._last_level, self._last_level_at = level, now
            self._pending_level = f"window.jarvis.setLevel({level:.3f})"
        self._wake.set()

    def on_transcript(self, speaker: Speaker, text: str) -> None:
        """Mostra a ultima fala como legenda embaixo do orb."""
        self._enqueue(f"window.jarvis.addLine({json.dumps(speaker)}, {json.dumps(text)})")

    def on_tool(self, name: str, ok: bool) -> None:
        """Mostra a acao executada no log "Atividade" do HUD."""
        try:
            code = f"window.jarvis.addTool({json.dumps(str(name))}, {json.dumps(bool(ok))})"
        except Exception:  # noqa: BLE001 - nunca levanta para o assistente
            logger.debug("acao invalida para o orb: %r", name, exc_info=True)
            return
        self._enqueue(code)

    def on_latency(self, seconds: float) -> None:
        """Mostra o atraso ate a resposta (grafico e numero de latencia do HUD)."""
        try:
            value = float(seconds)
        except (TypeError, ValueError):
            return
        if not math.isfinite(value) or value < 0:
            return
        self._enqueue(f"window.jarvis.setLatency({json.dumps(round(value, 3))})")

    # ------------------------------------------------------------- configuracao
    def on_mic_teste(self, level: float) -> None:
        """Nivel do teste do microfone (0 a 1) para a barra da tela "Microfone"."""
        try:
            value = float(level)
        except (TypeError, ValueError):
            return
        if not math.isfinite(value):
            return
        value = max(0.0, min(1.0, value))
        with self._lock:
            self._pending_mic = f"window.jarvis.setMicTeste({value:.3f})"
        self._wake.set()

    def on_olhando_tela(self, ativo: bool) -> None:
        """Mostra (True) ou tira (False) o aviso "olhando a tela…" no topo da janela."""
        self._enqueue(f"window.jarvis.olhandoTela({json.dumps(bool(ativo))})")

    def on_aviso_chave(self, message: str) -> None:
        """A chave do Google parou de funcionar: a janela mostra o aviso "Atualizar chave"."""
        self._enqueue(f"window.jarvis.avisoChave({json.dumps(str(message))})")

    def on_versao_nova(self, versao: str) -> None:
        """Saiu versao nova: a janela mostra "Saiu o Jarvis X.Y — ver novidades"."""
        if not isinstance(versao, str) or atualizacao.versao_tupla(versao) is None:
            return
        self._enqueue(f"window.jarvis.avisoVersao({json.dumps(versao)})")

    # ------------------------------------------------------------------ palmas
    def on_palmas(self) -> None:
        """Duas palmas: a janela mostra o badge 👏 no topo por um instante."""
        self._enqueue("window.jarvis.palmas()")

    def tocar_youtube(self, url: str, duracao: float, inicio: float = 0.0) -> bool:
        """Abre o YouTube numa janelinha por cima, toca ``duracao`` s, abaixa o volume e fecha.

        So aceita o link canonico de ``palmas_musica.url_youtube`` (revalidado aqui). Nao
        espera a musica: uma thread propria faz a espera, o fade e o ``destroy``. Nunca
        levanta. Returns: True se a janela foi aberta.
        """
        try:
            video = palmas_musica.id_youtube(url)
            if video is None or url != palmas_musica.url_youtube(video):
                logger.warning("musica das palmas: link recusado (nao e do YouTube)")
                return False
            segundos = float(duracao)
            if not math.isfinite(segundos) or segundos <= 0:
                logger.warning("musica das palmas: duracao invalida %r", duracao)
                return False
            segundos = min(segundos, float(palmas_musica.DURACAO_MAX))
            comeco = palmas_musica._inicio_para_tocar(inicio)
            with self._lock:
                if self._janela_musica is not None:
                    logger.info("musica das palmas: a janelinha ja esta aberta")
                    return False
                self._janela_musica = True  # reserva (a janela de verdade vem logo abaixo)
            try:
                janela = self._criar_janela_musica(palmas_musica.url_youtube(video), comeco)
            except Exception:
                with self._lock:
                    self._janela_musica = None
                raise
            with self._lock:
                self._janela_musica = janela
            threading.Thread(
                target=self._ciclo_musica,
                args=(janela, segundos),
                name="jarvis-musica",
                daemon=True,
            ).start()
            logger.info("musica das palmas: YouTube aberto por %.0f s", segundos)
            return True
        except Exception:  # noqa: BLE001 - a musica nunca derruba o Jarvis
            logger.warning("nao consegui abrir o YouTube das palmas", exc_info=True)
            return False

    def _criar_janela_musica(self, url: str, comeco: float = 0.0) -> Any:
        """Cria a janelinha (canto superior direito, sempre por cima) e liga o play."""
        largura, altura = MUSICA_TAMANHO
        x: int | None = None
        y: int | None = None
        try:
            tela_principal = self._webview.screens[0]
            x = max(0, int(tela_principal.width) - largura - MUSICA_MARGEM)
            y = MUSICA_MARGEM
        except Exception:  # noqa: BLE001 - sem a medida da tela: o sistema escolhe o lugar
            logger.debug("sem a medida da tela para a janelinha da musica", exc_info=True)
        janela = self._webview.create_window(
            MUSICA_TITULO,
            url=url,
            width=largura,
            height=altura,
            x=x,
            y=y,
            on_top=True,
            background_color=BACKGROUND,
        )

        carregou = threading.Event()

        def ao_carregar() -> None:
            if carregou.is_set():
                return  # so no primeiro carregamento (navegar nao volta o volume a 100%)
            carregou.set()
            try:
                janela.evaluate_js(JS_MUSICA_PLAY)
                if comeco > 0:
                    janela.evaluate_js(JS_MUSICA_INICIO % f"{comeco:.1f}")
            except Exception:  # noqa: BLE001 - o YouTube pode tocar sozinho mesmo assim
                logger.debug("nao consegui dar play no YouTube das palmas", exc_info=True)

        def ao_fechar() -> None:
            with self._lock:
                if self._janela_musica is janela:
                    self._janela_musica = None

        try:
            janela.events.loaded += ao_carregar
            janela.events.closed += ao_fechar
        except Exception:  # noqa: BLE001 - versao do pywebview sem eventos
            logger.debug("janelinha da musica sem eventos", exc_info=True)
        return janela

    def _ciclo_musica(
        self, janela: Any, segundos: float, dormir: Callable[[float], None] = time.sleep
    ) -> None:
        """Thread da musica: espera, abaixa o volume do ``<video>`` ate 0 e fecha a janela."""
        try:
            dormir(segundos)
            passo = palmas_musica.FADE_S / MUSICA_PASSOS_FADE
            for i in range(MUSICA_PASSOS_FADE - 1, -1, -1):
                if not self._musica_aberta(janela):
                    return  # a pessoa fechou a janelinha antes
                volume = i / MUSICA_PASSOS_FADE
                try:
                    janela.evaluate_js(JS_MUSICA_VOLUME % f"{volume:.2f}")
                except Exception:  # noqa: BLE001 - segue o fade; no fim fecha de qualquer jeito
                    logger.debug("falha no fade do YouTube", exc_info=True)
                dormir(passo)
            try:
                janela.evaluate_js(JS_MUSICA_PAUSA)
            except Exception:  # noqa: BLE001 - fecha mesmo sem pausar
                logger.debug("falha ao pausar o YouTube", exc_info=True)
        except Exception:  # noqa: BLE001 - a musica nunca derruba o Jarvis
            logger.warning("falha na musica das palmas", exc_info=True)
        finally:
            self._fechar_musica(janela)

    def _musica_aberta(self, janela: Any) -> bool:
        with self._lock:
            return self._janela_musica is janela

    def _fechar_musica(self, janela: Any) -> None:
        with self._lock:
            if self._janela_musica is not janela:
                return
            self._janela_musica = None
        try:
            janela.destroy()
        except Exception:  # noqa: BLE001 - janela ja fechada
            logger.debug("falha ao fechar a janelinha da musica", exc_info=True)

    def abrir_configuracao(self, aba: str | None = None) -> None:
        """Abre o painel da engrenagem (``aba`` em ``ABAS_CONFIG``; None = a primeira)."""
        if aba is not None and aba not in ABAS_CONFIG:
            aba = None
        argumento = json.dumps(aba) if aba is not None else ""
        self._enqueue(f"window.jarvis.abrirConfiguracao({argumento})")

    # ------------------------------------------------------------------ utilitario
    def _enqueue(self, code: str) -> None:
        """Agenda um comando para a janela (nao bloqueia quem chamou)."""
        self._commands.put(code)
        self._wake.set()

    def _dispatch_loop(self) -> None:
        """Thread que envia os comandos a janela: estados/legendas em ordem, volume mais recente."""
        # Ate a pagina carregar, os comandos ficam na fila (nao sao descartados): o aviso de
        # chave recusada pode chegar antes de o WebView2 terminar de carregar a pagina.
        self._ready.wait()
        while True:
            self._wake.wait()
            self._wake.clear()
            while not self._commands.empty():
                self._run_js(self._commands.get_nowait())
            with self._lock:
                level, self._pending_level = self._pending_level, None
                mic, self._pending_mic = self._pending_mic, None
            if level is not None:
                self._run_js(level)
            if mic is not None:
                self._run_js(mic)

    def _run_js(self, code: str) -> None:
        """Executa JavaScript na janela; ignora erros (janela fechando, ainda carregando)."""
        if not self._ready.is_set():
            return
        try:
            self._window.evaluate_js(code)
        except Exception:  # noqa: BLE001 - a interface nunca pode derrubar o assistente
            logger.debug("falha ao atualizar o orb", exc_info=True)
