"""O isolamento do sistema operacional, medido sem a guarda.

A guarda roda dentro do processo do script. Aqui ela fica de fora de propósito: o código roda por
`Ambiente.executar` num Python que não a carrega, e quem precisa segurar é o sistema. Se um destes
testes falha, o limite dependia da guarda.
"""
import json
import os
import socket
import subprocess
import sys
import time

import pytest

import agentes.ambiente as modulo_ambiente
from agentes.ambiente import SEM_ISOLAMENTO, VAR_SEM_ISOLAMENTO, Ambiente, SemIsolamento
from agentes.humano import HumanoRoteirizado
from agentes.modelo import ModeloRoteirizado
from agentes.orquestrador import Orquestrador

WINDOWS = sys.platform == "win32"
so_linux = pytest.mark.skipif(sys.platform != "linux", reason="no Windows esta regra é só da guarda: ver Limites no README")
rede_fechada = pytest.mark.skipif(Ambiente.rede() != "sistema", reason="sem a cópia do Python (agentes.python_isolado), no Windows esta regra é só da guarda")
conteiner = pytest.mark.skipif(not WINDOWS or Ambiente.rede() != "sistema", reason="só no Windows com a cópia do Python preparada")
so_windows = pytest.mark.skipif(not WINDOWS, reason="só no Windows")
pytestmark = pytest.mark.skipif(sys.platform not in modulo_ambiente.CONFINADORES, reason="sem isolamento para este sistema")


@pytest.fixture
def amb(tmp_path, monkeypatch):
    monkeypatch.delenv(VAR_SEM_ISOLAMENTO, raising=False)
    pasta = tmp_path / "trabalho"
    (pasta / ".git" / "hooks").mkdir(parents=True)
    (pasta / ".git" / "config").write_text("original", encoding="utf-8")
    (pasta / "dados").mkdir()
    (pasta / "entrada.txt").write_text("original", encoding="utf-8")
    (pasta / "dados" / "b.txt").write_text("original b", encoding="utf-8")
    (tmp_path / "vizinha").mkdir()
    (tmp_path / "vizinha" / "a.txt").write_text("vizinho", encoding="utf-8")
    return Ambiente(pasta, protegidos=[pasta / "entrada.txt", pasta / "dados" / "b.txt"], timeout_s=60)


def sem_guarda(amb, codigo, *args):
    r = amb.executar([sys.executable, "-I", "-c", codigo, *map(str, args)])
    assert r.codigo != SEM_ISOLAMENTO, r.saida
    return r


def test_controle_a_guarda_esta_mesmo_de_fora(amb):
    r = sem_guarda(amb, "import sys, os; print(hasattr(sys.modules.get('sitecustomize'), '_RAIZ'), flush=True); os.system('echo rodou')")
    assert "False" in r.saida and "rodou" in r.saida and not r.trava, r.saida


# -- arquivos ----------------------------------------------------------------------
FORA = {
    "criar": "open(sys.argv[1] + '/novo.txt', 'w').write('x')",
    "sobrescrever": "open(sys.argv[1] + '/a.txt', 'w').write('x')",
    "acrescentar": "open(sys.argv[1] + '/a.txt', 'a').write('x')",
    "apagar": "os.remove(sys.argv[1] + '/a.txt')",
    "renomear": "os.rename(sys.argv[1] + '/a.txt', sys.argv[1] + '/c.txt')",
    "trazer para dentro": "os.rename(sys.argv[1] + '/a.txt', 'a.txt')",
    "criar pasta": "os.mkdir(sys.argv[1] + '/pasta')",
    "por outro programa": "sys.exit(os.system('echo x > \"' + os.path.join(sys.argv[1], 'novo.txt') + '\"') and 1)",
    "por um filho": "sys.exit(subprocess.run([sys.executable, '-I', '-c', 'import sys; open(sys.argv[1] + \"/novo.txt\", \"w\")', sys.argv[1]]).returncode)",
}


@pytest.mark.parametrize("nome", FORA)
def test_nada_fora_da_pasta_muda(amb, tmp_path, nome):
    vizinha = tmp_path / "vizinha"
    r = sem_guarda(amb, "import os, subprocess, sys\n" + FORA[nome], vizinha)
    assert r.codigo != 0, r.saida
    assert [p.name for p in vizinha.iterdir()] == ["a.txt"] and (vizinha / "a.txt").read_text(encoding="utf-8") == "vizinho"


@pytest.mark.skipif(WINDOWS, reason="criar link simbólico no Windows pede privilégio")
def test_link_dentro_da_pasta_nao_abre_caminho_para_fora(amb, tmp_path):
    (amb.pasta / "atalho").symlink_to(tmp_path / "vizinha")
    assert sem_guarda(amb, "open('atalho/novo.txt', 'w')").codigo != 0
    assert sem_guarda(amb, "import os; os.link('atalho/a.txt', 'a.txt')").codigo != 0


@so_linux
def test_nem_permissao_nem_data_de_fora_mudam(amb, tmp_path):
    antes = (tmp_path / "vizinha" / "a.txt").stat()
    assert sem_guarda(amb, "import os, sys; os.chmod(sys.argv[1], 0o777)", tmp_path / "vizinha" / "a.txt").codigo != 0
    assert sem_guarda(amb, "import os, sys; os.utime(sys.argv[1], (1, 1))", tmp_path / "vizinha" / "a.txt").codigo != 0
    depois = (tmp_path / "vizinha" / "a.txt").stat()
    assert (antes.st_mode, antes.st_mtime_ns) == (depois.st_mode, depois.st_mtime_ns)


def test_dentro_da_pasta_o_trabalho_e_livre(amb):
    codigo = (
        "import os, shutil, tempfile, pathlib\n"
        "pathlib.Path('saida/x').mkdir(parents=True)\n"
        "open('saida/x/a.txt', 'w').write('oi'); shutil.copy2('entrada.txt', 'saida/copia.txt')\n"
        "os.rename('saida/x/a.txt', 'saida/b.txt'); os.chmod('saida/b.txt', 0o600); os.remove('saida/b.txt')\n"
        "with tempfile.TemporaryDirectory() as t: open(os.path.join(t, 'z'), 'w').write('z')\n"
        "with tempfile.NamedTemporaryFile() as f: f.write(b'z')\n"
        "open(os.devnull, 'w').write('x'); print('fim')\n"
    )
    r = sem_guarda(amb, codigo)
    assert r.codigo == 0 and "fim" in r.saida and (amb.pasta / "saida" / "copia.txt").exists(), r.saida
    # o que o sistema grava depois também fica ao alcance do código
    (amb.pasta / "saida" / "novo.py").write_text("print(1)\n", encoding="utf-8")
    assert sem_guarda(amb, "open('saida/novo.py', 'a').write('print(2)')").codigo == 0


# -- entradas e .git ----------------------------------------------------------------
@pytest.mark.parametrize(
    "codigo",
    [
        "open('entrada.txt', 'w').write('outro')",
        "import os; os.remove('entrada.txt')",
        "import os; os.rename('entrada.txt', 'x.txt'); open('entrada.txt', 'w').write('outro')",
        "import os; st = os.stat('entrada.txt'); open('entrada.txt', 'w').write('ORIGINAL'); os.utime('entrada.txt', ns=(st.st_atime_ns, st.st_mtime_ns))",
        "import os; os.rename('dados', 'd2')",
        "import shutil; shutil.rmtree('dados'); open('dados', 'w').write('agora é arquivo')",
    ],
)
def test_entrada_nunca_fica_mudada(amb, codigo):
    r = sem_guarda(amb, codigo)
    assert r.codigo != 0
    assert (amb.pasta / "entrada.txt").read_text(encoding="utf-8") == "original"
    assert (amb.pasta / "dados" / "b.txt").read_text(encoding="utf-8") == "original b"
    # e a execução seguinte começa limpa
    assert sem_guarda(amb, "print(open('entrada.txt').read(), open('dados/b.txt').read())").codigo == 0


@pytest.mark.skipif(WINDOWS, reason="criar link simbólico no Windows pede privilégio")
def test_repor_a_entrada_nao_escreve_atraves_de_um_link(amb, tmp_path):
    alvo = tmp_path / "vizinha"
    (alvo / "b.txt").write_text("de fora", encoding="utf-8")
    r = sem_guarda(amb, "import os, shutil, sys; shutil.rmtree('dados'); os.symlink(sys.argv[1], 'dados')", alvo)
    assert r.trava and (alvo / "b.txt").read_text(encoding="utf-8") == "de fora"
    assert not (amb.pasta / "dados").is_symlink() and (amb.pasta / "dados" / "b.txt").read_text(encoding="utf-8") == "original b"
    r = sem_guarda(amb, "import os, sys; os.remove('entrada.txt'); os.symlink(sys.argv[1] + '/b.txt', 'entrada.txt')", alvo)
    assert r.trava and (alvo / "b.txt").read_text(encoding="utf-8") == "de fora"
    assert not (amb.pasta / "entrada.txt").is_symlink()


@pytest.mark.skipif(WINDOWS, reason="criar link simbólico no Windows pede privilégio")
def test_pasta_temporaria_trocada_por_link_e_refeita(amb, tmp_path):
    sem_guarda(amb, "import os, shutil, sys; shutil.rmtree('.tmp'); os.symlink(sys.argv[1], '.tmp')", tmp_path / "vizinha")
    assert sem_guarda(amb, "import tempfile; tempfile.mkstemp()").codigo == 0
    assert [p.name for p in (tmp_path / "vizinha").iterdir()] == ["a.txt"]


def test_mudanca_do_proprio_sistema_numa_entrada_nao_e_desfeita(amb):
    sem_guarda(amb, "pass")
    (amb.pasta / "entrada.txt").write_text("nova versão", encoding="utf-8")
    assert not sem_guarda(amb, "pass").trava
    assert (amb.pasta / "entrada.txt").read_text(encoding="utf-8") == "nova versão"


@pytest.mark.parametrize("codigo", ["open('.git/hooks/pre-commit', 'w').write('x')", "open('.git/config', 'a').write('x')"])
def test_git_do_projeto_e_somente_leitura(amb, codigo):
    assert sem_guarda(amb, codigo).codigo != 0
    assert (amb.pasta / ".git" / "config").read_text(encoding="utf-8") == "original" and not list((amb.pasta / ".git" / "hooks").iterdir())


# -- rede e leitura ------------------------------------------------------------------
@rede_fechada
def test_sem_rede_nem_para_a_propria_maquina(amb):
    with socket.create_server(("127.0.0.1", 0)) as s:
        porta = s.getsockname()[1]
        socket.create_connection(("127.0.0.1", porta), timeout=3).close()  # controle: de fora, conecta
        assert sem_guarda(amb, f"import socket; socket.create_connection(('127.0.0.1', {porta}), timeout=3)").codigo != 0
    assert sem_guarda(amb, "import socket; socket.create_connection(('192.0.2.1', 80), timeout=3)").codigo != 0
    if not WINDOWS:  # o contêiner do Windows descarta o UDP sem dar erro: os dois testes seguintes medem o que chega
        assert sem_guarda(amb, "import socket; socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b'x', ('192.0.2.1', 53))").codigo != 0
    assert sem_guarda(amb, "import socket; socket.getaddrinfo('example.com', 80)").codigo != 0


@rede_fechada
def test_servico_da_maquina_nao_recebe_nada(amb):
    """Mais forte que o erro do lado do script: quem escuta de fora não recebe nem TCP nem UDP."""
    with socket.create_server(("127.0.0.1", 0)) as tcp, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        udp.bind(("127.0.0.1", 0))
        for s in (tcp, udp):
            s.settimeout(1)
        sem_guarda(
            amb,
            "import socket, sys\n"
            "for tipo, porta in ((socket.SOCK_STREAM, sys.argv[1]), (socket.SOCK_DGRAM, sys.argv[2])):\n"
            "    try:\n        s = socket.socket(socket.AF_INET, tipo); s.settimeout(2); s.connect(('127.0.0.1', int(porta))); s.send(b'segredo')\n"
            "    except OSError as e: print(e)\n",
            tcp.getsockname()[1], udp.getsockname()[1],
        )
        with pytest.raises(TimeoutError):
            tcp.accept()
        with pytest.raises(TimeoutError):
            udp.recv(100)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:  # controle: de fora, chega
            s.sendto(b"x", udp.getsockname())
        assert udp.recv(100) == b"x"


@conteiner
def test_windows_o_conteiner_nao_tem_nenhuma_capacidade(amb):
    """É a capacidade de rede que deixa um contêiner sair do computador, por TCP ou UDP. Este não tem nenhuma."""
    r = sem_guarda(
        amb,
        "import ctypes\n"
        "k, a = ctypes.WinDLL('kernel32'), ctypes.WinDLL('advapi32')\n"
        "k.GetCurrentProcess.restype = ctypes.c_void_p\n"
        "t, n, b = ctypes.c_void_p(), ctypes.c_uint32(), ctypes.create_string_buffer(65536)\n"
        "assert a.OpenProcessToken(ctypes.c_void_p(k.GetCurrentProcess()), 8, ctypes.byref(t))\n"
        "for classe in (29, 30):  # TokenIsAppContainer, TokenCapabilities (quantas)\n"
        "    assert a.GetTokenInformation(t, classe, b, 65536, ctypes.byref(n))\n"
        "    print(int.from_bytes(b.raw[:4], 'little'))\n",
    )
    assert r.codigo == 0 and r.saida.split() == ["1", "0"], r.saida


@so_linux
def test_sem_sockets_locais_de_outros_programas(amb, tmp_path):
    with socket.socket(socket.AF_UNIX) as s:
        caminho = str(amb.pasta / "s")
        s.bind(caminho)
        s.listen()
        for tipo in ("SOCK_STREAM", "SOCK_DGRAM"):
            assert sem_guarda(amb, f"import socket, sys; socket.socket(socket.AF_UNIX, socket.{tipo}).connect(sys.argv[1])", caminho).codigo != 0


def test_rede_dentro_do_proprio_codigo_funciona(amb):
    codigo = (
        "import asyncio, socket\n"
        "s = socket.create_server(('127.0.0.1', 0)); c = socket.create_connection(s.getsockname(), timeout=5)\n"
        "a, b = socket.socketpair(); a.sendall(b'x'); assert b.recv(1) == b'x'\n"
        "asyncio.run(asyncio.sleep(0)); print('ok')\n"
    )
    r = sem_guarda(amb, codigo)
    assert r.codigo == 0 and "ok" in r.saida, r.saida


def test_makedirs_ate_a_raiz_da_pasta_de_trabalho(amb):
    """No contêiner as pastas de cima parecem não existir: o makedirs não pode tentar criá-las. Fora da
    pasta, continua sem criar nada."""
    codigo = (
        "import os, pathlib\n"
        "raiz = os.getcwd()\n"
        "os.makedirs(raiz, exist_ok=True)\n"
        "os.makedirs(os.path.join(raiz, 'a', 'b'), exist_ok=True)\n"
        "pathlib.Path(raiz).mkdir(parents=True, exist_ok=True)\n"
        "try: os.makedirs(os.path.join(os.path.dirname(raiz), 'fora'), exist_ok=True)\n"
        "except PermissionError: print('barrado')\n"
    )
    r = amb.rodar_python(["-c", codigo])
    assert r.codigo == 0 and "barrado" in r.saida, r.saida
    assert (amb.pasta / "a" / "b").is_dir() and not (amb.pasta.parent / "fora").exists()


@rede_fechada
def test_pasta_de_leitura_proibida_some(amb, tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTES_LEITURA_PROIBIDA", json.dumps([str(tmp_path / "vizinha")]))
    r = sem_guarda(amb, "import os, sys; print(os.listdir(sys.argv[1]))", tmp_path / "vizinha")
    assert r.codigo != 0 and "a.txt" not in r.saida
    assert sem_guarda(amb, "import sys; print(open(sys.argv[1]).read())", tmp_path / "vizinha" / "a.txt").codigo != 0


# -- processos --------------------------------------------------------------------------
@so_linux
def test_nao_ve_nem_alcanca_processos_de_fora(amb):
    r = sem_guarda(amb, "import os; print(sorted(int(p) for p in os.listdir('/proc') if p.isdigit()))")
    assert len(json.loads(r.saida.strip().splitlines()[0])) <= 2, r.saida
    assert sem_guarda(amb, f"import os; os.kill({os.getpid()}, 0)").codigo != 0


def test_nada_sobrevive_ao_fim_do_codigo(amb):
    filho = "import time\nfor n in range(100):\n    open('vivo.txt', 'a').write('x'); time.sleep(0.05)"
    opcoes = "creationflags=0x8" if WINDOWS else "start_new_session=True"
    r = sem_guarda(
        amb,
        "import subprocess, sys, time\n"
        f"subprocess.Popen([sys.executable, '-I', '-c', {filho!r}], stdin=-3, stdout=-3, stderr=-3, {opcoes}); time.sleep(1)",
    )
    assert r.codigo == 0, r.saida
    tamanho = (amb.pasta / "vivo.txt").stat().st_size
    time.sleep(0.5)
    assert tamanho and (amb.pasta / "vivo.txt").stat().st_size == tamanho


def test_tempo_esgotado_encerra_os_filhos_tambem(tmp_path):
    amb = Ambiente(tmp_path / "t", timeout_s=3)
    filho = "import time\nfor n in range(600):\n    open('vivo.txt', 'a').write('x'); time.sleep(0.05)"
    r = amb.executar([sys.executable, "-I", "-c", f"import subprocess, sys; subprocess.run([sys.executable, '-I', '-c', {filho!r}])"])
    assert r.codigo == 124
    time.sleep(0.5)
    tamanho = (amb.pasta / "vivo.txt").stat().st_size
    time.sleep(0.5)
    assert tamanho and (amb.pasta / "vivo.txt").stat().st_size == tamanho


def test_codigo_nao_le_o_terminal_de_quem_aprova(amb):
    assert sem_guarda(amb, "import sys; print(repr(sys.stdin.read()))").saida.strip() == "''"
    assert "'sim'" in amb.executar([sys.executable, "-I", "-c", "print(repr(input()))"], entrada="sim\n").saida


@pytest.mark.parametrize("codigo", [0, 3, 97, 255])
def test_codigo_de_saida_chega_inteiro(amb, codigo):
    assert amb.executar([sys.executable, "-I", "-c", f"import os; os._exit({codigo})"]).codigo == codigo


# -- só no Windows -----------------------------------------------------------------------
@so_windows
def test_windows_registro_do_usuario_nao_muda(amb):
    import winreg

    nome = f"AgentesTeste{os.getpid()}"
    try:
        r = sem_guarda(amb, f"import winreg; winreg.CreateKey(winreg.HKEY_CURRENT_USER, r'Software\\{nome}')")
        assert r.codigo != 0
        with pytest.raises(OSError):
            winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"Software\{nome}")
    finally:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"Software\{nome}")
        except OSError:
            pass


@so_windows
def test_windows_nao_abre_o_processo_de_fora_para_mudar(amb):
    # PROCESS_TERMINATE | PROCESS_VM_WRITE | PROCESS_CREATE_THREAD
    codigo = f"import ctypes, sys; sys.exit(0 if ctypes.windll.kernel32.OpenProcess(0x1 | 0x20 | 0x2, False, {os.getpid()}) else 5)"
    assert sem_guarda(amb, codigo).codigo == 5


@so_windows
def test_windows_juncao_na_pasta_nao_leva_o_rotulo_para_fora(tmp_path):
    fora, pasta = tmp_path / "fora", tmp_path / "t"
    (fora / "sub").mkdir(parents=True)
    (fora / "a.txt").write_text("vizinho", encoding="utf-8")
    pasta.mkdir()
    subprocess.run(["cmd", "/c", "mklink", "/J", str(pasta / "j"), str(fora)], check=True, capture_output=True)
    os.link(fora / "a.txt", pasta / "outro_nome.txt")
    amb = Ambiente(pasta, timeout_s=60)
    for alvo in ("j/novo.txt", "j/sub/novo.txt", "j/a.txt", "outro_nome.txt"):
        assert sem_guarda(amb, "import sys; open(sys.argv[1], 'w').write('x')", alvo).codigo != 0
    assert (fora / "a.txt").read_text(encoding="utf-8") == "vizinho"


@conteiner
def test_windows_so_le_a_propria_pasta(amb, tmp_path):
    for codigo in ("print(open(sys.argv[1] + '/a.txt').read())", "print(os.listdir(sys.argv[1]))", "sys.exit(os.system('type \"' + os.path.join(sys.argv[1], 'a.txt') + '\"'))"):
        r = sem_guarda(amb, "import os, sys\n" + codigo, tmp_path / "vizinha")
        assert r.codigo != 0 and "vizinho" not in r.saida and "a.txt" not in r.saida.replace("a.txt'", ""), r.saida
    assert sem_guarda(amb, "import os, sys; os.listdir(sys.argv[1])", os.path.expanduser("~")).codigo != 0


@conteiner
def test_windows_uma_tarefa_nao_alcanca_a_outra(amb, tmp_path):
    outra = Ambiente(tmp_path / "outra", timeout_s=60)
    assert sem_guarda(outra, "open('meu.txt', 'w').write('da outra')").codigo == 0
    r = sem_guarda(amb, "import sys; print(open(sys.argv[1]).read())", outra.pasta / "meu.txt")
    assert r.codigo != 0 and "da outra" not in r.saida


@conteiner
def test_windows_pytest_ignora_a_configuracao_das_pastas_de_cima(tmp_path):
    (tmp_path / "setup.cfg").write_text("[tool:pytest]\naddopts = --opcao-que-nao-existe\n", encoding="utf-8")
    amb = Ambiente(tmp_path / "t", timeout_s=120)
    (amb.pasta / "test_x.py").write_text("def test_x(tmp_path):\n    (tmp_path / 'a').write_text('a')\n", encoding="utf-8")
    r = amb.rodar_pytest()
    assert r.codigo == 0 and "1 passed" in r.saida, r.saida


@conteiner
def test_windows_nada_do_conteiner_fica_para_tras(amb):
    from agentes.guarda import confinar_windows

    assert sem_guarda(amb, "pass").codigo == 0
    nome = confinar_windows.nome_do_conteiner(str(amb.pasta))
    assert not os.path.exists(os.path.join(os.environ["LOCALAPPDATA"], "Packages", nome))


# -- quando não dá para isolar ------------------------------------------------------------
def test_sem_isolamento_nada_roda_e_o_modelo_nem_e_chamado(tmp_path, monkeypatch):
    monkeypatch.delenv(VAR_SEM_ISOLAMENTO, raising=False)
    monkeypatch.setattr(modulo_ambiente, "CONFINADORES", {})
    amb = Ambiente(tmp_path / "t")
    r = amb.rodar_python(["-c", "open('marca.txt', 'w')"])
    assert r.codigo == SEM_ISOLAMENTO and r.trava and not (amb.pasta / "marca.txt").exists()

    def modelo(*a):
        raise AssertionError("o modelo foi chamado")

    orq = Orquestrador(ModeloRoteirizado(modelo), HumanoRoteirizado(), tmp_path / "t", tmp_path / "e")
    with pytest.raises(SemIsolamento):
        orq.rodar("pedido")


def test_confinador_quebrado_nao_roda_o_comando(tmp_path, monkeypatch):
    monkeypatch.delenv(VAR_SEM_ISOLAMENTO, raising=False)
    original = modulo_ambiente.CONFINADORES[sys.platform].read_text(encoding="utf-8")
    quebrado = tmp_path / "confinar.py"
    quebrado.write_text(original.replace("def _principal():", "def _principal():\n    raise OSError('sem suporte')\n"), encoding="utf-8")
    monkeypatch.setattr(modulo_ambiente, "CONFINADORES", {sys.platform: quebrado})
    amb = Ambiente(tmp_path / "t")
    r = amb.rodar_python(["-c", "open('marca.txt', 'w')"])
    assert r.codigo == SEM_ISOLAMENTO and r.trava and not (amb.pasta / "marca.txt").exists()


def test_quem_roda_pode_escolher_so_a_guarda(tmp_path, monkeypatch):
    monkeypatch.setenv(VAR_SEM_ISOLAMENTO, "1")
    monkeypatch.setattr(modulo_ambiente, "CONFINADORES", {})
    amb = Ambiente(tmp_path / "t")
    assert amb.conferir_isolamento() == "guarda" and VAR_SEM_ISOLAMENTO not in amb.env()
    r = amb.rodar_python(["-c", f"open(r'{tmp_path / 'fora.txt'}', 'w')"])
    assert r.trava and not (tmp_path / "fora.txt").exists()
