"""Testes do empacotamento (spec do PyInstaller, Inno Setup, build.ps1) e das amostras de voz.

Rodam em qualquer sistema, sem PyInstaller, sem Inno Setup e sem internet (SDK mockado).
"""

from __future__ import annotations

import ast
import importlib.util
import io
import re
import sys
import wave
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

RAIZ = Path(__file__).resolve().parents[1]
PACKAGING = RAIZ / "packaging"
SPEC = PACKAGING / "jarvis.spec"
ISS = PACKAGING / "jarvis.iss"
BUILD = PACKAGING / "build.ps1"
SCRIPT = RAIZ / "scripts" / "gerar_amostras_voz.py"
UI = RAIZ / "src" / "jarvis" / "ui"

CHAVE_FALSA = "AIzaSyTESTE_chave_super_secreta_1234567890"


def _ler(caminho: Path) -> str:
    return caminho.read_text(encoding="utf-8-sig")


@pytest.fixture
def gerador() -> ModuleType:
    """Importa scripts/gerar_amostras_voz.py como modulo (a pasta scripts nao e pacote)."""
    spec = importlib.util.spec_from_file_location("gerar_amostras_voz", SCRIPT)
    assert spec and spec.loader
    modulo = importlib.util.module_from_spec(spec)
    sys.modules["gerar_amostras_voz"] = modulo
    spec.loader.exec_module(modulo)
    yield modulo
    sys.modules.pop("gerar_amostras_voz", None)


def _secao(texto: str, nome: str) -> str:
    """Conteudo de uma secao [nome] do .iss (ate a proxima secao)."""
    achado = re.search(rf"^\[{nome}\]\s*$(.*?)(?=^\[\w+\]\s*$|\Z)", texto, re.M | re.S)
    assert achado, f"secao [{nome}] nao encontrada"
    return achado.group(1)


def _pcm(segundos: float = 0.1, taxa: int = 24_000) -> bytes:
    return b"\x01\x00" * int(segundos * taxa)


def _wav_bytes(pcm: bytes, taxa: int = 24_000) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(taxa)
        w.writeframes(pcm)
    return buffer.getvalue()


class _ClienteFalso:
    """Imita genai.Client: client.models.generate_content(...) devolve audio."""

    def __init__(self, dados: bytes, mime: str = "audio/wav", erro: Exception | None = None):
        self.chamadas: list[dict] = []
        self._dados, self._mime, self._erro = dados, mime, erro
        self.models = self

    def generate_content(self, **kwargs):
        self.chamadas.append(kwargs)
        if self._erro is not None:
            raise self._erro
        inline = SimpleNamespace(data=self._dados, mime_type=self._mime)
        parte = SimpleNamespace(inline_data=inline)
        return SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[parte]))])


@pytest.fixture
def sem_chave(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, gerador: ModuleType) -> None:
    """Nenhuma fonte de chave: sem variavel, sem .env do projeto e sem pasta do usuario."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(gerador, "RAIZ_PROJETO", tmp_path / "projeto")
    monkeypatch.setattr(gerador, "pasta_usuario", lambda: tmp_path / "usuario")


# ------------------------------------------------------------------ spec do PyInstaller


def test_spec_e_python_valido() -> None:
    ast.parse(_ler(SPEC))


def test_spec_referencia_arquivos_que_existem() -> None:
    texto = _ler(SPEC)
    for trecho in ('"orb.html"', '"visuais"', '"jarvis.ico"', '"amostras"', "jarvis_entry.py"):
        assert trecho in texto
    assert (UI / "orb.html").is_file()
    assert (UI / "jarvis.ico").is_file()
    assert list((UI / "visuais").glob("*.js"))
    # Three.js, a licenca dele e a base 3D vao para o instalador e para o pacote Python
    assert '"jarvis/ui/lib"' in SPEC.read_text(encoding="utf-8")
    for nome in ("three.min.js", "three-LICENSE.txt", "base3d.js"):
        assert (UI / "lib" / nome).is_file(), nome
    projeto = (SPEC.parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    assert '"ui/lib/*.js"' in projeto and '"ui/lib/*.txt"' in projeto
    assert (UI / "amostras" / "LEIA.md").is_file()
    assert (PACKAGING / "jarvis_entry.py").is_file()


def test_spec_onedir_sem_console_e_coleta_dependencias() -> None:
    texto = _ler(SPEC)
    assert "console=False" in texto
    assert "COLLECT(" in texto  # onedir
    assert 'name="Jarvis"' in texto
    for pacote in ("google.genai", "webview", "send2trash", "pyaudio"):
        assert f'"{pacote}"' in texto
    assert "webview.platforms.edgechromium" in texto
    assert "webview.platforms.winforms" in texto


def test_entry_chama_main() -> None:
    texto = _ler(PACKAGING / "jarvis_entry.py")
    ast.parse(texto)
    assert "from jarvis.__main__ import main" in texto


# ------------------------------------------------------------------ Inno Setup


def test_iss_sem_admin_e_na_pasta_do_usuario() -> None:
    texto = _ler(ISS)
    assert re.search(r"^PrivilegesRequired=lowest\s*$", texto, re.MULTILINE)
    assert re.search(r"^DefaultDirName=\{localappdata\}\\Programs\\Jarvis\s*$", texto, re.MULTILINE)
    assert "BrazilianPortuguese.isl" in texto
    assert "AppVersion={#AppVersion}" in texto
    assert "#ifndef AppVersion" in texto


def test_iss_atalhos_com_icone() -> None:
    texto = _ler(ISS)
    assert "{autodesktop}" in texto
    assert "{autoprograms}" in texto
    assert texto.count("IconFilename:") >= 2


def test_iss_nao_apaga_configuracao_sem_perguntar() -> None:
    texto = _ler(ISS)
    secao = _secao(texto, "UninstallDelete")
    linhas = [linha for linha in secao.splitlines() if linha.strip() and not linha.startswith(";")]
    assert linhas, "deveria apagar ao menos a pasta do programa"
    for linha in linhas:
        assert "userappdata" not in linha.lower()
        assert "appdata" not in linha.lower()
    assert 'Name: "{app}"' in secao
    codigo = _secao(texto, "Code")
    assert "{userappdata}\\Jarvis" in codigo
    # O DelTree so roda dentro do "if MsgBox(...) = IDYES".
    assert codigo.index("MsgBox(") < codigo.index("IDYES") < codigo.index("DelTree(")
    assert "MB_DEFBUTTON2" in codigo  # "Nao" e o botao padrao


def test_iss_pasta_fixa_porque_o_desinstalador_apaga_app_inteiro() -> None:
    # Com {app} apagado inteiro no [UninstallDelete], escolher "Documentos" como pasta de
    # instalacao apagaria os documentos ao desinstalar.
    texto = _ler(ISS)
    assert re.search(r"^DisableDirPage=yes\s*$", texto, re.MULTILINE)


# ------------------------------------------------------------------ build.ps1


def test_build_referencia_spec_iss_e_versao() -> None:
    texto = _ler(BUILD)
    assert "jarvis.spec" in texto
    assert "jarvis.iss" in texto
    assert "pyproject.toml" in texto
    assert "/DAppVersion=" in texto
    assert "ISCC.exe" in texto
    assert "jrsoftware.org" in texto
    assert "SHA256" in texto
    assert ".venv-build" in texto
    assert "pyinstaller" in texto.lower()


def test_build_ps1_so_ascii() -> None:
    """O PowerShell 5.1 le .ps1 sem BOM como ANSI: sem acentos para nao virar lixo."""
    assert all(ord(c) < 128 for c in _ler(BUILD))


def test_versao_do_pyproject_bate_com_regex_do_build() -> None:
    padrao = r'^\s*version\s*=\s*"([^"]+)"'
    achado = re.search(padrao, (RAIZ / "pyproject.toml").read_text(encoding="utf-8"), re.MULTILINE)
    assert achado and re.fullmatch(r"\d+\.\d+\.\d+.*", achado.group(1))


# ------------------------------------------------------------------ gerar_amostras_voz.py


def test_script_importa_sem_chave_e_tem_opcoes(gerador: ModuleType, sem_chave: None) -> None:
    ajuda = gerador._parser().format_help()
    assert "--forcar" in ajuda
    assert "--vozes" in ajuda
    assert "--modelo" in ajuda
    assert gerador.VOZES == ("Charon", "Puck", "Kore", "Fenrir", "Aoede", "Leda", "Orus", "Zephyr")
    assert gerador.FRASE == "Olá, senhor. Eu sou o Jarvis, seu assistente pessoal."


def test_vozes_do_script_batem_com_jarvis_vozes(gerador: ModuleType) -> None:
    vozes = pytest.importorskip("jarvis.vozes")
    texto = Path(vozes.__file__).read_text(encoding="utf-8")
    for voz in gerador.VOZES:
        assert f'"{voz}"' in texto


def test_sem_chave_sai_com_erro_claro(
    gerador: ModuleType, sem_chave: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    codigo = gerador.main(["--saida", str(tmp_path / "amostras"), "--pausa", "0"])
    assert codigo == 2
    assert "GEMINI_API_KEY" in capsys.readouterr().err


def test_voz_desconhecida(gerador: ModuleType, tmp_path: Path) -> None:
    assert gerador.main(["--vozes", "Jarvisson", "--saida", str(tmp_path)]) == 2


def test_gera_wav_valido_e_nao_sobrescreve(
    gerador: ModuleType,
    sem_chave: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", CHAVE_FALSA)
    cliente = _ClienteFalso(_wav_bytes(_pcm()))
    chaves_usadas: list[str] = []

    def criar(chave: str):
        chaves_usadas.append(chave)
        return cliente

    monkeypatch.setattr(gerador, "_criar_cliente", criar)
    saida = tmp_path / "amostras"

    assert gerador.main(["--vozes", "Puck", "--saida", str(saida), "--pausa", "0"]) == 0
    arquivo = saida / "Puck.wav"
    with wave.open(str(arquivo), "rb") as w:
        assert w.getnchannels() == 1
        assert w.getsampwidth() == 2
        assert w.getframerate() == 24_000
        assert w.getnframes() > 0
    assert chaves_usadas == [CHAVE_FALSA]
    assert len(cliente.chamadas) == 1
    chamada = cliente.chamadas[0]
    assert chamada["model"] == gerador.MODELO_PADRAO
    assert chamada["config"].response_modalities == ["AUDIO"]

    # Segunda vez: ja existe -> pula, sem chamar o Google e sem mexer no arquivo.
    arquivo.write_bytes(b"conteudo antigo")
    assert gerador.main(["--vozes", "Puck", "--saida", str(saida), "--pausa", "0"]) == 0
    assert arquivo.read_bytes() == b"conteudo antigo"
    assert len(cliente.chamadas) == 1

    # Com --forcar: refaz.
    assert gerador.main(["--vozes", "Puck", "--saida", str(saida), "--pausa", "0", "--forcar"]) == 0
    assert arquivo.read_bytes() != b"conteudo antigo"
    assert len(cliente.chamadas) == 2

    saida_total = capsys.readouterr()
    assert CHAVE_FALSA not in saida_total.out + saida_total.err


def test_pcm_cru_vira_wav(gerador: ModuleType, tmp_path: Path) -> None:
    destino = tmp_path / "Kore.wav"
    gerador.gravar_wav(destino, _pcm(0.2, 16_000), "audio/L16;codec=pcm;rate=16000")
    with wave.open(str(destino), "rb") as w:
        assert w.getframerate() == 16_000
        assert w.getnframes() == int(0.2 * 16_000)
    assert not list(tmp_path.glob("*.tmp"))


def test_pedido_do_modelo_novo_usa_estilo_separado(gerador: ModuleType) -> None:
    contents, config = gerador.montar_pedido("gemini-3.8-flash-tts", "Charon")
    parte = contents[0].parts[0]
    assert parte.text == gerador.FRASE  # o texto e lido ao pe da letra
    assert "mordomo" in parte.speech_metadata.style
    assert config.speech_config.voice_config.voice == "Charon"


def test_pedido_do_modelo_legado_usa_prebuilt(gerador: ModuleType) -> None:
    contents, config = gerador.montar_pedido("gemini-3.1-flash-tts-preview", "Orus")
    assert config.speech_config.voice_config.prebuilt_voice_config.voice_name == "Orus"
    assert gerador.FRASE in contents[0].parts[0].text


def test_erro_nao_mostra_a_chave_e_da_exit_1(
    gerador: ModuleType,
    sem_chave: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", CHAVE_FALSA)
    erro = RuntimeError(f"400 API key invalid: key={CHAVE_FALSA}")
    monkeypatch.setattr(gerador, "_criar_cliente", lambda chave: _ClienteFalso(b"", erro=erro))
    codigo = gerador.main(["--vozes", "Puck,Kore", "--saida", str(tmp_path), "--pausa", "0"])
    assert codigo == 1
    saida = capsys.readouterr()
    assert CHAVE_FALSA not in saida.out + saida.err
    assert "Puck" in saida.err and "Kore" in saida.err
    assert not list(tmp_path.glob("*.wav"))


def test_cota_para_com_mensagem_clara(
    gerador: ModuleType,
    sem_chave: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    class ErroApi(Exception):
        code = 429

    monkeypatch.setenv("GEMINI_API_KEY", CHAVE_FALSA)
    monkeypatch.setattr(gerador, "ESPERA_COTA_S", 0)
    cliente = _ClienteFalso(b"", erro=ErroApi("RESOURCE_EXHAUSTED"))
    monkeypatch.setattr(gerador, "_criar_cliente", lambda chave: cliente)
    codigo = gerador.main(["--vozes", "Puck,Kore", "--saida", str(tmp_path), "--pausa", "0"])
    assert codigo == 1
    assert len(cliente.chamadas) == 2  # tentou Puck, esperou, tentou de novo e parou
    assert "limite" in capsys.readouterr().err


def test_chave_do_env_do_projeto(
    gerador: ModuleType, sem_chave: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    projeto = tmp_path / "projeto"
    projeto.mkdir()
    (projeto / ".env").write_text(f"GEMINI_API_KEY={CHAVE_FALSA}\n", encoding="utf-8")
    chave, origem = gerador.carregar_chave(projeto)
    assert chave == CHAVE_FALSA
    assert CHAVE_FALSA not in origem
    import os

    assert "GEMINI_API_KEY" not in os.environ  # nao vaza para o ambiente do processo


def test_chave_da_pasta_do_usuario_e_placeholder(
    gerador: ModuleType, sem_chave: None, tmp_path: Path
) -> None:
    usuario = tmp_path / "usuario"
    usuario.mkdir()
    (usuario / ".env").write_text("GEMINI_API_KEY=cole_sua_chave_aqui\n", encoding="utf-8")
    assert gerador.carregar_chave(tmp_path / "projeto") == ("", "")
    (usuario / ".env").write_text(f"GEMINI_API_KEY={CHAVE_FALSA}\n", encoding="utf-8")
    assert gerador.carregar_chave(tmp_path / "projeto")[0] == CHAVE_FALSA


def test_carregar_chave_le_a_raiz_do_projeto_na_hora(
    gerador: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Trocar RAIZ_PROJETO vale na hora (antes o padrao ficava preso e lia o .env real)."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(gerador, "pasta_usuario", lambda: tmp_path / "usuario")
    vazio = tmp_path / "vazio"
    vazio.mkdir()
    monkeypatch.setattr(gerador, "RAIZ_PROJETO", vazio)
    assert gerador.carregar_chave() == ("", "")
    com_chave = tmp_path / "com_chave"
    com_chave.mkdir()
    (com_chave / ".env").write_text("GEMINI_API_KEY=" + "AIza" + "x" * 35 + "\n", encoding="utf-8")
    monkeypatch.setattr(gerador, "RAIZ_PROJETO", com_chave)
    assert gerador.carregar_chave()[1] == ".env do projeto"


def test_cliente_de_tts_usa_a_api_v1beta(gerador: ModuleType) -> None:
    """A fala (speech_config) so existe na v1beta; na v1 o Google responde 400."""
    import inspect

    assert 'api_version="v1beta"' in inspect.getsource(gerador._criar_cliente)


# ------------------------------------------------- cadeia de build (hashes e Actions por SHA)
REQUISITOS_BUILD = PACKAGING / "requirements-build.txt"
WORKFLOW = RAIZ / ".github" / "workflows" / "testes.yml"
_REQUISITO = re.compile(
    r"(?P<nome>[A-Za-z0-9][A-Za-z0-9_.\-]*)==(?P<versao>[0-9][A-Za-z0-9_.!+\-]*)"
)
_HASH = re.compile(r"--hash=sha256:[0-9a-f]{64}")
_USES = re.compile(r"^\s*-?\s*uses:\s*(?P<alvo>\S+)(?P<resto>.*)$")


def _nome_canonico(nome: str) -> str:
    return re.sub(r"[-_.]+", "-", nome).lower()


def _requisitos(texto: str) -> list[tuple[str, list[str]]]:
    """Junta as linhas continuadas (\\) e devolve [(requisito, [opcoes])] sem comentarios."""
    logicas: list[str] = []
    atual = ""
    for linha in texto.splitlines():
        linha = linha.split(" #", 1)[0].rstrip() if not linha.lstrip().startswith("#") else ""
        if linha.endswith("\\"):
            atual += linha[:-1] + " "
            continue
        atual += linha
        if atual.strip():
            logicas.append(atual.strip())
        atual = ""
    if atual.strip():
        logicas.append(atual.strip())
    saida = []
    for logica in logicas:
        partes = logica.split()
        saida.append((partes[0], partes[1:]))
    return saida


def _problemas_dos_requisitos(texto: str) -> list[str]:
    """Lista o que impede o 'pip install --require-hashes' de garantir o build."""
    problemas: list[str] = []
    vistos: set[str] = set()
    itens = _requisitos(texto)
    if not itens:
        return ["arquivo sem requisitos"]
    for requisito, opcoes in itens:
        achado = _REQUISITO.fullmatch(requisito)
        if not achado:
            problemas.append(f"sem versao fixa (==) ou linha estranha: {requisito}")
            continue
        nome = _nome_canonico(achado["nome"])
        if nome in vistos:
            problemas.append(f"repetido: {nome}")
        vistos.add(nome)
        if not opcoes:
            problemas.append(f"sem --hash=sha256: {requisito}")
        problemas += [
            f"opcao nao permitida em {requisito}: {o}" for o in opcoes if not _HASH.fullmatch(o)
        ]
        if len(set(opcoes)) != len(opcoes):
            problemas.append(f"hash repetido em {requisito}")
    return problemas


def test_requisitos_do_build_tem_versao_fixa_e_hash_sha256() -> None:
    texto = _ler(REQUISITOS_BUILD)
    assert _problemas_dos_requisitos(texto) == []
    # Nenhuma linha solta fora do formato (ex.: -e, --index-url, URL, nome sem ==).
    for linha in texto.splitlines():
        s = linha.strip()
        if s and not s.startswith("#"):
            assert _HASH.match(s) or _REQUISITO.match(s), linha


def test_requisitos_do_build_cobrem_o_pyproject_e_o_build() -> None:
    import tomllib

    nomes = {
        _nome_canonico(_REQUISITO.match(r)["nome"]) for r, _ in _requisitos(_ler(REQUISITOS_BUILD))
    }
    projeto = tomllib.loads(_ler(RAIZ / "pyproject.toml"))["project"]
    for dep in projeto["dependencies"]:
        nome = re.match(r"[A-Za-z0-9][A-Za-z0-9_.\-]*", dep)
        assert nome and _nome_canonico(nome.group(0)) in nomes, dep
    for dep in ("pyinstaller", "pyinstaller-hooks-contrib", "pip", "setuptools", "psutil"):
        assert dep in nomes, dep


def test_requisitos_do_build_explicam_como_regenerar() -> None:
    cabecalho = _ler(REQUISITOS_BUILD).split("\n\n", 1)[0]
    assert "--require-hashes" in cabecalho and "--generate-hashes" in cabecalho
    assert "3.12" in cabecalho and "Windows" in cabecalho


@pytest.mark.parametrize(
    "texto",
    [
        "requests==2.0\n",  # sem hash
        "requests>=2.0 \\\n    --hash=sha256:" + "a" * 64 + "\n",  # sem versao fixa
        "requests==2.0 \\\n    --hash=sha256:" + "a" * 63 + "\n",  # hash curto
        "requests==2.0 \\\n    --hash=md5:" + "a" * 32 + "\n",  # outro algoritmo
        "requests==2.0 --index-url https://exemplo.invalid \\\n    --hash=sha256:"
        + "a" * 64
        + "\n",
        "-e .\n",
        "",
    ],
)
def test_conferencia_dos_requisitos_pega_formato_errado(texto: str) -> None:
    assert _problemas_dos_requisitos(texto)


def test_build_instala_com_require_hashes_e_explica_a_falha() -> None:
    texto = _ler(BUILD)
    linhas = [ln for ln in texto.splitlines() if "pip install" in ln and "$Requisitos" in ln]
    assert linhas and all("--require-hashes" in ln for ln in linhas)
    assert "THESE PACKAGES DO NOT MATCH THE HASHES" in texto
    assert "--no-build-isolation" in texto  # o Jarvis usa o setuptools ja conferido


def _usos_do_workflow(texto: str) -> list[tuple[str, str]]:
    return [(m["alvo"], m["resto"]) for ln in texto.splitlines() if (m := _USES.match(ln))]


def test_workflow_fixa_actions_por_sha_completo() -> None:
    usos = _usos_do_workflow(_ler(WORKFLOW))
    assert usos
    for alvo, resto in usos:
        assert re.fullmatch(r"[\w.\-]+/[\w.\-/]+@[0-9a-f]{40}", alvo), alvo
        assert re.search(r"#\s*v\d+(\.\d+)*", resto), f"falta o comentario com a versao: {alvo}"


@pytest.mark.parametrize(
    "linha",
    [
        "      - uses: actions/checkout@v4",
        "      - uses: actions/checkout@main",
        "      - uses: actions/checkout@11d5960",
        "      - uses: actions/checkout@" + "A" * 40,
    ],
)
def test_conferencia_do_workflow_pega_tag_ou_sha_curto(linha: str) -> None:
    ((alvo, _),) = _usos_do_workflow(linha)
    assert not re.fullmatch(r"[\w.\-]+/[\w.\-/]+@[0-9a-f]{40}", alvo)


def test_workflow_manual_e_so_leitura() -> None:
    texto = _ler(WORKFLOW)
    assert re.search(r"^  workflow_dispatch:", texto, re.M)
    assert re.search(r"^permissions:\n  contents: read\s*$", texto, re.M)
    assert "persist-credentials: false" in texto
