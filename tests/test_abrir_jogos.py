"""open_app acha JOGOS: atalhos da Area de Trabalho, .url de launcher e biblioteca da Steam.

Tudo com pastas temporarias e o Windows simulado (nada abre de verdade): ``open_with_shell``
so anota o que seria aberto.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from jarvis.os_integration import windows
from jarvis.tools import app_tools, atalhos_jogos
from jarvis.tools.app_tools import AppTools
from test_seguranca_ferramentas import _lnk  # noqa: F401 - escritor de .lnk reaproveitado

LIBRARYFOLDERS = """
"libraryfolders"
{
\t"0"
\t{
\t\t"path"\t\t"{steam}"
\t\t"label"\t\t""
\t\t"apps"
\t\t{
\t\t\t"730"\t\t"123"
\t\t}
\t}
\t"1"
\t{
\t\t"path"\t\t"{outra}"
\t}
}
"""


def _acf(pasta: Path, appid: str, nome: str) -> None:
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / f"appmanifest_{appid}.acf").write_text(
        f'"AppState"\n{{\n\t"appid"\t\t"{appid}"\n\t"name"\t\t"{nome}"\n'
        f'\t"installdir"\t\t"x"\n}}\n',
        encoding="utf-8",
    )


def _url(destino: Path, url: str, codificacao: str = "utf-8") -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(f"[InternetShortcut]\nURL={url}\nIconIndex=0\n", encoding=codificacao)
    return destino


@pytest.fixture
def pc(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Menu Iniciar, Area de Trabalho e Steam falsos; Windows simulado."""
    abertos: list[str] = []
    monkeypatch.setattr(windows, "IS_WINDOWS", True)
    monkeypatch.setattr(windows, "open_with_shell", lambda alvo: abertos.append(str(alvo)))
    menu = tmp_path / "menu"
    desktop = tmp_path / "Desktop"
    steam = tmp_path / "Steam"
    outra = tmp_path / "SteamLibrary"
    for pasta in (menu, desktop, steam / "steamapps", outra / "steamapps"):
        pasta.mkdir(parents=True)
    (steam / "steamapps" / "libraryfolders.vdf").write_text(
        LIBRARYFOLDERS.replace("{steam}", str(steam).replace("\\", "\\\\")).replace(
            "{outra}", str(outra).replace("\\", "\\\\")
        ),
        encoding="utf-8",
    )
    ferramentas = AppTools(start_menu=[menu], desktop=[desktop], steam=[steam])
    return ferramentas, abertos, menu, desktop, steam, outra


# =================================================================== Steam
def test_jogo_da_steam_abre_pelo_appid(pc) -> None:
    ferramentas, abertos, _, _, steam, outra = pc
    _acf(steam / "steamapps", "730", "Counter-Strike 2")
    _acf(outra / "steamapps", "1245620", "ELDEN RING")
    assert ferramentas.open_app("elden ring") == "ELDEN RING aberto."
    assert ferramentas.open_app("Counter Strike") == "Counter-Strike 2 aberto."
    assert abertos == ["steam://rungameid/1245620", "steam://rungameid/730"]


def test_steam_ignora_ferramentas_e_manifesto_estranho(pc) -> None:
    ferramentas, abertos, _, _, steam, _ = pc
    _acf(steam / "steamapps", "228980", "Steamworks Common Redistributables")
    (steam / "steamapps" / "appmanifest_99.acf").write_text(
        '"AppState" { "appid" "99; calc" "name" "Jogo Malvado" }', encoding="utf-8"
    )
    assert "não encontrei" in ferramentas.open_app("steamworks")
    assert "não encontrei" in ferramentas.open_app("jogo malvado")
    assert abertos == []


def test_ler_vdf_basico() -> None:
    dados = atalhos_jogos.ler_vdf('"A" { "b" "1" // comentario\n "c" { "d" "x\\"y" } }')
    assert dados == {"A": {"b": "1", "c": {"d": 'x"y'}}}
    assert atalhos_jogos.ler_vdf("{{{ lixo") == {}


# =================================================================== .url
@pytest.mark.parametrize(
    "url",
    [
        "steam://rungameid/570",
        "steam://run/570",
        "com.epicgames.launcher://apps/Fortnite?action=launch&silent=true",
        "com.epicgames.launcher://apps/0a2d9f6403244d12969e11da6713137b%3A3424d3a0?action=launch",
        "uplay://launch/635/0",
    ],
)
def test_url_de_launcher_aceita(url: str) -> None:
    assert atalhos_jogos.url_de_jogo_valida(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://exemplo.com/jogo",
        "http://steam.com",
        "file:///C:/Windows/System32/cmd.exe",
        "steam://rungameid/570; calc",
        "steam://open/console",
        "steam://install/570",
        "steam://rungameid/570 -console",
        "com.epicgames.launcher://apps/x?action=launch&args=cmd",
        "ms-settings:privacy",
        "search-ms:query=x",
        "javascript:alert(1)",
        "",
    ],
)
def test_url_fora_da_lista_recusada(url: str) -> None:
    assert not atalhos_jogos.url_de_jogo_valida(url)


def test_atalho_url_da_area_de_trabalho_abre(pc) -> None:
    ferramentas, abertos, _, desktop, _, _ = pc
    _url(desktop / "Fortnite.url", "com.epicgames.launcher://apps/Fortnite?action=launch")
    _url(desktop / "Jogos" / "Dota 2.url", "steam://rungameid/570", "utf-16")
    assert ferramentas.open_app("fortnite") == "Fortnite aberto."
    assert ferramentas.open_app("dota") == "Dota 2 aberto."
    assert abertos == [
        "com.epicgames.launcher://apps/Fortnite?action=launch",
        "steam://rungameid/570",
    ]


def test_atalho_url_da_steam_no_menu_iniciar(pc) -> None:
    ferramentas, abertos, menu, _, _, _ = pc
    _url(menu / "Steam" / "Hades.url", "steam://rungameid/1145360")
    assert ferramentas.open_app("Hades") == "Hades aberto."
    assert abertos == ["steam://rungameid/1145360"]


def test_url_perigosa_na_area_de_trabalho_e_ignorada(pc) -> None:
    ferramentas, abertos, _, desktop, _, _ = pc
    _url(desktop / "Jogo Gratis.url", "https://golpe.example/baixar.exe")
    _url(desktop / "Atalho.url", "file:///C:/Windows/System32/cmd.exe")
    assert "não encontrei" in ferramentas.open_app("jogo gratis")
    assert "não encontrei" in ferramentas.open_app("atalho")
    assert abertos == []


def test_url_conferida_de_novo_na_hora_de_abrir(pc, monkeypatch: pytest.MonkeyPatch) -> None:
    ferramentas, abertos, _, _, _, _ = pc
    falso = atalhos_jogos.AtalhoUrl("Jogo", "https://x.example", Path("x.url"))
    monkeypatch.setattr(ferramentas, "_candidatos", lambda: [falso])
    assert ferramentas.open_app("jogo") == app_tools.MSG_BLOQUEADO
    assert abertos == []


# =================================================================== .lnk da Area de Trabalho
def test_lnk_da_area_de_trabalho_abre(pc) -> None:
    ferramentas, abertos, _, desktop, _, _ = pc
    lnk = _lnk(desktop / "Minecraft Launcher.lnk", r"C:\Jogos\Minecraft\MinecraftLauncher.exe")
    assert ferramentas.open_app("minecraft") == "Minecraft Launcher aberto."
    assert abertos == [str(lnk)]


def test_lnk_perigoso_na_area_de_trabalho_recusado(pc) -> None:
    ferramentas, abertos, _, desktop, _, _ = pc
    _lnk(desktop / "Meu Jogo.lnk", r"C:\Windows\System32\cmd.exe")
    _lnk(desktop / "Outro Jogo.lnk", r"C:\Jogos\x.bat")
    assert ferramentas.open_app("meu jogo") == app_tools.MSG_BLOQUEADO
    assert ferramentas.open_app("outro jogo") == app_tools.MSG_BLOQUEADO
    assert abertos == []


def test_nome_bloqueado_mesmo_como_jogo(pc) -> None:
    ferramentas, abertos, _, desktop, steam, _ = pc
    _url(desktop / "PowerShell.url", "steam://rungameid/1")
    assert ferramentas.open_app("powershell") == app_tools.MSG_BLOQUEADO
    assert abertos == []


def test_ambiguidade_pergunta(pc) -> None:
    ferramentas, abertos, _, desktop, steam, _ = pc
    _acf(steam / "steamapps", "1", "Far Cry 5")
    _acf(steam / "steamapps", "2", "Far Cry 6")
    resposta = ferramentas.open_app("far cry")
    assert resposta.startswith("Senhor, achei mais de um:")
    assert "Far Cry 5" in resposta and "Far Cry 6" in resposta
    assert abertos == []


def test_mesmo_jogo_em_dois_lugares_nao_e_ambiguo(pc) -> None:
    ferramentas, abertos, _, desktop, steam, _ = pc
    _acf(steam / "steamapps", "570", "Dota 2")
    _url(desktop / "Dota 2.url", "steam://rungameid/570")
    assert ferramentas.open_app("dota 2") == "Dota 2 aberto."
    assert abertos == ["steam://rungameid/570"]


def test_menu_iniciar_continua_primeiro(pc) -> None:
    ferramentas, abertos, menu, desktop, _, _ = pc
    lnk = _lnk(menu / "Notion.lnk", r"C:\Apps\Notion.exe")
    _lnk(desktop / "Notion.lnk", r"C:\Outro\Notion.exe")
    assert ferramentas.open_app("notion") == "Notion aberto."
    assert abertos == [str(lnk)]


def test_pastas_da_area_de_trabalho() -> None:
    pastas = atalhos_jogos.pastas_area_de_trabalho(
        {"USERPROFILE": "/u/ana", "PUBLIC": "/u/Public", "OneDrive": "/u/ana/OneDrive"}
    )
    nomes = [p.as_posix() for p in pastas]
    assert "/u/ana/Desktop" in nomes
    assert "/u/ana/OneDrive/Desktop" in nomes
    assert "/u/ana/OneDrive/Área de Trabalho" in nomes
    assert "/u/Public/Desktop" in nomes
    assert len(nomes) == len(set(nomes))


def test_nao_achou_fala_onde_procurou(pc) -> None:
    ferramentas, _, _, _, _, _ = pc
    resposta = ferramentas.open_app("jogo inexistente")
    assert "Área de Trabalho" in resposta and "Steam" in resposta
