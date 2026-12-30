"""Isolamento do Executor no Linux, imposto pelo kernel. Uso interno do Ambiente:

    python -I -S -B confinar_linux.py '<json>' -- <comando...>

A guarda (sitecustomize) roda dentro do processo do script e serve para dar uma mensagem clara. Quem
segura de verdade é este iniciador, que o kernel aplica por fora e vale para qualquer código, Python
ou nativo, e para todos os filhos:

- arquivos: o sistema inteiro fica somente leitura; só a pasta de trabalho aceita escrita;
- rede: uma rede própria, vazia, só com o 127.0.0.1 dela; sockets locais (AF_UNIX) não abrem;
- processos: o script só enxerga os próprios filhos, e todos morrem quando ele termina;
- sem capacidades, sem ganhar privilégio, sem as chamadas do kernel que desfariam o que está acima.

Não precisa de administrador nem de instalar nada: usa namespaces de usuário (kernel 5.12 ou mais novo).
Se algum passo falhar, o comando não roda e o processo sai com o código 97.
"""
import ctypes
import fcntl
import json
import os
import platform
import signal
import socket
import struct
import sys

SEM_ISOLAMENTO = 97

MS_RDONLY, MS_NOSUID, MS_NODEV, MS_NOEXEC, MS_BIND, MS_REC, MS_PRIVATE = 1, 2, 4, 8, 4096, 16384, 1 << 18
_NOVOS = 0x00020000 | 0x04000000 | 0x08000000 | 0x10000000 | 0x20000000 | 0x40000000  # mnt uts ipc user pid net
_DISPOSITIVOS = ("null", "zero", "full", "random", "urandom")

libc = ctypes.CDLL(None, use_errno=True)


class Falha(Exception):
    pass


def _ok(r, oque):
    if r == -1:
        e = ctypes.get_errno()
        raise Falha(f"{oque}: {os.strerror(e)}")
    return r


def _montar(origem, destino, tipo=None, flags=0, dados=None):
    c = [None if x is None else os.fsencode(x) for x in (origem, destino, tipo, dados)]
    _ok(libc.mount(c[0], c[1], c[2], ctypes.c_ulong(flags), c[3]), f"montar {destino}")


def _atributos(caminho, por=0, tirar=0, recursivo=False):
    """mount_setattr(2): o número é o mesmo em todas as arquiteturas."""
    attr = struct.pack("QQQQ", por, tirar, 0, 0)
    r = libc.syscall(ctypes.c_long(442), ctypes.c_int(-100), os.fsencode(caminho), ctypes.c_uint(0x8000 if recursivo else 0), attr, ctypes.c_size_t(len(attr)))
    _ok(r, f"atributos de {caminho}")


def _prctl(opcao, a=0, b=0, c=0, d=0):
    return libc.prctl(ctypes.c_int(opcao), *(ctypes.c_ulong(x) for x in (a, b, c, d)))


# -- arquivos ------------------------------------------------------------------
def _arquivos(raiz, so_leitura, ocultos):
    if raiz == "/" or raiz.startswith(("/dev/", "/proc/", "/sys/")):
        raise Falha(f"a pasta de trabalho não pode ficar em {raiz}")
    _montar(None, "/", None, MS_REC | MS_PRIVATE)
    _montar(raiz, raiz, None, MS_BIND | MS_REC)
    for p in so_leitura:
        if os.path.lexists(p) and not os.path.islink(p):
            _montar(p, p, None, MS_BIND | MS_REC)
    for p in ocultos:
        if os.path.isdir(p):
            _montar("tmpfs", p, "tmpfs", MS_NOSUID | MS_NODEV, "mode=000,size=4k")
        elif os.path.exists(p):
            _montar("/dev/null", p, None, MS_BIND)
    # um /dev mínimo: sem discos, sem terminal, com memória compartilhada só deste processo
    fds = {n: os.open(f"/dev/{n}", os.O_PATH) for n in _DISPOSITIVOS}
    _montar("tmpfs", "/dev", "tmpfs", MS_NOSUID, "mode=755,size=64k")
    for n, fd in fds.items():
        os.close(os.open(f"/dev/{n}", os.O_CREAT | os.O_WRONLY, 0o666))
        _montar(f"/proc/self/fd/{fd}", f"/dev/{n}", None, MS_BIND)
        os.close(fd)
    for n, alvo in (("fd", ""), ("stdin", "/0"), ("stdout", "/1"), ("stderr", "/2")):
        os.symlink(f"/proc/self/fd{alvo}", f"/dev/{n}")
    os.mkdir("/dev/shm")
    _montar("tmpfs", "/dev/shm", "tmpfs", MS_NOSUID | MS_NODEV, "mode=1777")
    # /proc novo: os processos de fora (e o ambiente deles) deixam de aparecer
    _montar("proc", "/proc", "proc", MS_NOSUID | MS_NODEV | MS_NOEXEC)
    _atributos("/", por=MS_RDONLY | MS_NOSUID | MS_NODEV, recursivo=True)
    _atributos(raiz, tirar=MS_RDONLY)
    _atributos("/dev/shm", tirar=MS_RDONLY)
    for n in _DISPOSITIVOS:
        _atributos(f"/dev/{n}", tirar=MS_NODEV)


# -- rede ------------------------------------------------------------------------
def _ligar_loopback():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        fcntl.ioctl(s, 0x8914, struct.pack("16sh14x", b"lo", 0x1 | 0x40))  # SIOCSIFFLAGS, UP | RUNNING


# -- chamadas do kernel -----------------------------------------------------------
# nome: (x86_64, aarch64). O que daria para usar contra o isolamento, ou para alcançar outro processo.
_PROIBIDAS = {
    "ptrace": (101, 117), "process_vm_readv": (310, 270), "process_vm_writev": (311, 271), "pidfd_getfd": (438, 438), "kcmp": (312, 272),
    "mount": (165, 40), "umount2": (166, 39), "pivot_root": (155, 41), "chroot": (161, 51), "unshare": (272, 97), "setns": (308, 268),
    "open_tree": (428, 428), "move_mount": (429, 429), "fsopen": (430, 430), "fsconfig": (431, 431), "fsmount": (432, 432), "fspick": (433, 433),
    "mount_setattr": (442, 442), "open_by_handle_at": (304, 265),
    "io_uring_setup": (425, 425), "io_uring_enter": (426, 426), "io_uring_register": (427, 427),
    "bpf": (321, 280), "perf_event_open": (298, 241), "userfaultfd": (323, 282),
    "add_key": (248, 217), "request_key": (249, 218), "keyctl": (250, 219),
    "kexec_load": (246, 104), "kexec_file_load": (320, 294), "init_module": (175, 105), "finit_module": (313, 273), "delete_module": (176, 106),
    "swapon": (167, 224), "reboot": (169, 142), "acct": (163, 89), "quotactl": (179, 60),
}
_ARQUITETURAS = {"x86_64": (0, 0xC000003E, {"clone": 56, "socket": 41, "socketpair": 53}), "aarch64": (1, 0xC00000B7, {"clone": 220, "socket": 198, "socketpair": 199})}


def _filtro():
    maquina = platform.machine()
    if maquina not in _ARQUITETURAS or sys.maxsize < 2**32:
        raise Falha(f"arquitetura sem filtro de chamadas: {maquina}")
    col, arch, nr = _ARQUITETURAS[maquina]
    LD, JEQ, JGE, JSET, AND, RET = 0x20, 0x15, 0x35, 0x45, 0x54, 0x06
    ALLOW = 0x7FFF0000
    erro = lambda e: 0x00050000 | e  # noqa: E731
    EPERM, ENOSYS, EAFNOSUPPORT = 1, 38, 97
    prog = [(LD, 0, 0, 4), (JEQ, 1, 0, arch), (RET, 0, 0, erro(EPERM)), (LD, 0, 0, 0)]
    if maquina == "x86_64":
        prog += [(JGE, 0, 1, 0x40000000), (RET, 0, 0, erro(EPERM))]  # a numeração x32
    for numeros in _PROIBIDAS.values():
        prog += [(JEQ, 0, 1, numeros[col]), (RET, 0, 0, erro(EPERM))]
    prog += [(JEQ, 0, 1, 435), (RET, 0, 0, erro(ENOSYS))]  # clone3: a libc volta para o clone, que dá para conferir
    prog += [(JEQ, 0, 4, nr["clone"]), (LD, 0, 0, 16), (JSET, 0, 1, _NOVOS | 0x02000000), (RET, 0, 0, erro(EPERM)), (RET, 0, 0, ALLOW)]
    # socket: só IPv4 e IPv6, que aqui dentro só alcançam a rede vazia
    prog += [(JEQ, 0, 5, nr["socket"]), (LD, 0, 0, 16), (JEQ, 2, 0, 2), (JEQ, 1, 0, 10), (RET, 0, 0, erro(EAFNOSUPPORT)), (RET, 0, 0, ALLOW)]
    # socketpair: sem datagrama, que poderia ser redirecionado para um socket local de fora
    prog += [(JEQ, 0, 6, nr["socketpair"]), (LD, 0, 0, 24), (AND, 0, 0, 0xF), (JEQ, 2, 0, 1), (JEQ, 1, 0, 5), (RET, 0, 0, erro(EPERM)), (RET, 0, 0, ALLOW)]
    prog += [(RET, 0, 0, ALLOW)]
    bruto = ctypes.create_string_buffer(b"".join(struct.pack("HBBI", *i) for i in prog))

    class Prog(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.c_void_p)]

    p = Prog(len(prog), ctypes.addressof(bruto))
    _ok(libc.prctl(22, ctypes.c_ulong(2), ctypes.byref(p), ctypes.c_ulong(0), ctypes.c_ulong(0)), "filtro de chamadas")


def _largar_privilegios():
    _prctl(47, 4)  # capacidades "ambient"
    for c in range(64):
        if _prctl(24, c) == -1:
            break
    _ok(libc.capset(struct.pack("Ii", 0x20080522, 0), struct.pack("IIIIII", 0, 0, 0, 0, 0, 0)), "largar capacidades")
    _ok(_prctl(38, 1), "no_new_privs")


def _conferir(raiz):
    """Prova, antes de rodar qualquer coisa, que o isolamento está de pé."""
    if not os.statvfs("/").f_flag & os.ST_RDONLY:
        raise Falha("o sistema de arquivos continuou aberto à escrita")
    if os.statvfs(raiz).f_flag & os.ST_RDONLY:
        raise Falha("a pasta de trabalho ficou somente leitura")
    if sorted(n for _, n in socket.if_nameindex()) != ["lo"]:
        raise Falha("a rede de fora continua visível")


def _codigo(status):
    return 128 + os.WTERMSIG(status) if os.WIFSIGNALED(status) else os.WEXITSTATUS(status)


def _dentro(conf, comando, pronto):
    """O processo 1 do isolamento: arruma tudo, larga os privilégios, roda o comando e espera."""
    _prctl(1, signal.SIGKILL)  # se o iniciador morrer (tempo esgotado), tudo aqui dentro morre
    if os.read(pronto, 1) != b"1":
        os._exit(SEM_ISOLAMENTO)
    os.close(pronto)
    os.setsid()  # solta o terminal de quem roda o sistema
    raiz = conf["raiz"]
    cwd = os.getcwd()
    _arquivos(raiz, conf.get("so_leitura", []), conf.get("ocultos", []))
    os.chdir(cwd)  # entra de novo pela montagem nova
    _ligar_loopback()
    _conferir(raiz)
    _largar_privilegios()
    _filtro()
    filho = os.fork()
    if filho == 0:
        try:
            os.execv(comando[0], comando)
        except OSError as e:
            print(f"não foi possível rodar {comando[0]}: {e}", file=sys.stderr, flush=True)
            os._exit(127)
    os.closerange(0, 3)
    while True:
        pid, status = os.wait()
        if pid == filho:
            os._exit(_codigo(status))  # o kernel encerra o que tiver sobrado


def _principal():
    conf, comando = json.loads(sys.argv[1]), sys.argv[3:]
    uid, gid = os.geteuid(), os.getegid()
    _ok(libc.unshare(_NOVOS), "criar o isolamento (namespaces de usuário)")
    for arq, texto in (("setgroups", "deny"), ("uid_map", f"{uid} {uid} 1"), ("gid_map", f"{gid} {gid} 1")):
        with open(f"/proc/self/{arq}", "w") as f:
            f.write(texto)
    le, escreve = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(escreve)
        _dentro(conf, comando, le)
    os.close(le)
    os.write(escreve, b"1")
    return _codigo(os.waitpid(pid, 0)[1])


if __name__ == "__main__":
    try:
        _codigo_final = _principal()
    except BaseException as e:
        print(f"[TRAVA] nada rodou: o isolamento do sistema não pôde ser montado ({type(e).__name__}: {e})", file=sys.stderr, flush=True)
        _codigo_final = SEM_ISOLAMENTO
    os._exit(_codigo_final)
