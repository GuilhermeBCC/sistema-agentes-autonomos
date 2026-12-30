"""Isolamento do Executor no Windows, imposto pelo sistema. Uso interno do Ambiente:

    python -I -S -B confinar_windows.py '<json>' -- <comando...>

A guarda (sitecustomize) roda dentro do processo do script e serve para dar uma mensagem clara. Este
iniciador põe o script e todos os filhos dele em:

- integridade baixa: o Windows nega escrita em tudo o que tem integridade média, o padrão dos
  arquivos, do registro e dos processos do usuário. Só a pasta de trabalho recebe o rótulo baixo
  (`rotular`), e as entradas dentro dela ficam com o rótulo médio;
- um job que encerra todos os processos quando o comando termina ou o tempo acaba, sem acesso à área
  de transferência nem às janelas dos outros programas;
- um token sem privilégios.

Não precisa de administrador nem de instalar nada. Se algum passo falhar, o comando não roda e o
processo sai com o código 97.

O que isto NÃO faz: a integridade baixa não corta a rede nem a leitura de arquivos do usuário. No
Windows, essas duas regras continuam só na guarda. Veja "Limites" no README.
"""
import ctypes
import json
import os
import stat
import sys

SEM_ISOLAMENTO = 97

_BAIXO_PASTA, _BAIXO, _MEDIO = "S:(ML;OICI;NW;;;LW)", "S:(ML;;NW;;;LW)", "S:(ML;;NW;;;ME)"
_MEDIO_PASTA = "S:(ML;OICI;NW;;;ME)"


class Falha(OSError):
    pass


def _apis():
    """As funções usadas, com os tipos declarados: em 64 bits, um HANDLE sem tipo seria cortado."""
    from ctypes import wintypes as w

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    a = ctypes.WinDLL("advapi32", use_last_error=True)
    P, H, D, B, S = ctypes.c_void_p, w.HANDLE, w.DWORD, w.BOOL, w.LPCWSTR
    for dll, nome, ret, args in (
        (k, "GetCurrentProcess", H, []),
        (k, "CloseHandle", B, [H]),
        (k, "LocalFree", P, [P]),
        (k, "GetStdHandle", H, [D]),
        (k, "SetHandleInformation", B, [H, D, D]),
        (k, "CreateFileW", H, [S, D, D, P, D, D, H]),
        (k, "CreateJobObjectW", H, [P, S]),
        (k, "SetInformationJobObject", B, [H, ctypes.c_int, P, D]),
        (k, "AssignProcessToJobObject", B, [H, H]),
        (k, "TerminateJobObject", B, [H, w.UINT]),
        (k, "TerminateProcess", B, [H, w.UINT]),
        (k, "ResumeThread", D, [H]),
        (k, "WaitForSingleObject", D, [H, D]),
        (k, "GetExitCodeProcess", B, [H, P]),
        (k, "ExitProcess", None, [w.UINT]),
        (a, "OpenProcessToken", B, [H, D, P]),
        (a, "CreateRestrictedToken", B, [H, D, D, P, D, P, D, P, P]),
        (a, "ConvertStringSidToSidW", B, [S, P]),
        (a, "GetLengthSid", D, [P]),
        (a, "SetTokenInformation", B, [H, ctypes.c_int, P, D]),
        (a, "GetTokenInformation", B, [H, ctypes.c_int, P, D, P]),
        (a, "GetSidSubAuthority", P, [P, D]),
        (a, "CreateProcessAsUserW", B, [H, S, w.LPWSTR, P, P, B, D, P, S, P, P]),
        (a, "ConvertStringSecurityDescriptorToSecurityDescriptorW", B, [S, D, P, P]),
        (a, "SetKernelObjectSecurity", B, [H, D, P]),
    ):
        f = getattr(dll, nome)
        f.restype, f.argtypes = ret, args
    return k, a


def _ok(r, oque):
    if not r:
        e = ctypes.get_last_error()
        raise Falha(f"{oque}: {ctypes.FormatError(e)} ({e})")
    return r


# -- rótulos de integridade ------------------------------------------------------
class _Rotulador:
    def __init__(self):
        self.k, self.a = _apis()
        self.sds = {}

    def _sd(self, texto):
        if texto not in self.sds:
            p = ctypes.c_void_p()
            _ok(self.a.ConvertStringSecurityDescriptorToSecurityDescriptorW(texto, 1, ctypes.byref(p), None), "descritor")
            self.sds[texto] = p
        return self.sds[texto]

    def por(self, caminho, texto):
        # WRITE_OWNER; abre o próprio item, nunca o destino de um atalho (OPEN_REPARSE_POINT)
        h = self.k.CreateFileW("\\\\?\\" + str(caminho), 0x00080000, 7, None, 3, 0x02000000 | 0x00200000, None)
        if h in (None, ctypes.c_void_p(-1).value):
            _ok(0, f"abrir {caminho} para mudar o rótulo")
        try:
            _ok(self.a.SetKernelObjectSecurity(h, 0x10, self._sd(texto)), f"rótulo de {caminho}")
        finally:
            self.k.CloseHandle(h)


def _atalho(st):
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & 0x400)


def rotular(raiz, protegidos=(), so_leitura=(), prontos=None):
    """Põe o rótulo baixo na pasta de trabalho e no que há nela, e o médio nas entradas.

    Não segue atalhos nem junções, que poderiam apontar para fora, e não toca nos arquivos com mais de
    um nome (o outro nome pode estar fora). O que ficar sem rótulo continua médio: o código não o muda.
    O que nascer na pasta depois herda o rótulo dela. `prontos` guarda o que já foi feito, para não
    repetir a cada execução."""
    prontos = set() if prontos is None else prontos
    norm = os.path.normcase
    medio = {norm(str(p)) for p in protegidos}
    fechados = {norm(str(p)) for p in so_leitura}
    r = _Rotulador()
    if norm(raiz) not in prontos:
        r.por(raiz, _BAIXO_PASTA)
        prontos.add(norm(raiz))
    pilha = [raiz]
    while pilha:
        try:
            itens = list(os.scandir(pilha.pop()))
        except OSError:
            continue  # sem acesso para listar: fica como está, com o rótulo médio
        for e in itens:
            chave, st = norm(e.path), e.stat(follow_symlinks=False)
            if _atalho(st):
                continue
            pasta = stat.S_ISDIR(st.st_mode)
            if chave in fechados:
                texto, descer = (_MEDIO_PASTA if pasta else _MEDIO), False
            elif pasta:
                texto, descer = _BAIXO_PASTA, True
            elif chave in medio:
                texto, descer = _MEDIO, False
            elif chave in prontos or os.stat(e.path, follow_symlinks=False).st_nlink > 1:
                continue  # o st_nlink do scandir vem zerado no Windows: só o stat do caminho o traz
            else:
                texto, descer = _BAIXO, False
            if descer:
                pilha.append(e.path)
            if chave not in prontos:
                try:
                    r.por(e.path, texto)
                except Falha:
                    continue
                prontos.add(chave)
    return prontos


# -- processo ----------------------------------------------------------------------
def _token(k, a):
    atual, novo = ctypes.c_void_p(), ctypes.c_void_p()
    _ok(a.OpenProcessToken(k.GetCurrentProcess(), 0x0001 | 0x0002 | 0x0008 | 0x0080, ctypes.byref(atual)), "abrir o token")
    _ok(a.CreateRestrictedToken(atual, 0x1, 0, None, 0, None, 0, None, ctypes.byref(novo)), "token restrito")

    class Rotulo(ctypes.Structure):
        _fields_ = [("sid", ctypes.c_void_p), ("atributos", ctypes.c_uint32)]

    sid = ctypes.c_void_p()
    _ok(a.ConvertStringSidToSidW("S-1-16-4096", ctypes.byref(sid)), "integridade baixa")
    rot = Rotulo(sid, 0x20)
    _ok(a.SetTokenInformation(novo, 25, ctypes.byref(rot), ctypes.sizeof(rot) + a.GetLengthSid(sid)), "integridade baixa")
    # confere no próprio token: nada roda se ele não ficou baixo
    buf, n = ctypes.create_string_buffer(256), ctypes.c_uint32()
    _ok(a.GetTokenInformation(novo, 25, buf, 256, ctypes.byref(n)), "conferir a integridade")
    nivel = ctypes.cast(a.GetSidSubAuthority(Rotulo.from_buffer(buf).sid, 0), ctypes.POINTER(ctypes.c_uint32))[0]
    if nivel != 0x1000:
        raise Falha(f"o token ficou com a integridade {nivel:#x}")
    return novo


def _job(k):
    class Basico(ctypes.Structure):
        _fields_ = [
            ("a", ctypes.c_int64), ("b", ctypes.c_int64), ("LimitFlags", ctypes.c_uint32), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t),
            ("ActiveProcessLimit", ctypes.c_uint32), ("e", ctypes.c_size_t), ("f", ctypes.c_uint32), ("g", ctypes.c_uint32),
        ]

    class Estendido(ctypes.Structure):
        _fields_ = [("basico", Basico), ("io", ctypes.c_uint64 * 6), ("m", ctypes.c_size_t * 4)]

    job = _ok(k.CreateJobObjectW(None, None), "criar o job")
    lim = Estendido()
    lim.basico.LimitFlags = 0x2000 | 0x400  # encerra tudo ao fechar; sem caixa de erro na tela
    _ok(k.SetInformationJobObject(job, 9, ctypes.byref(lim), ctypes.sizeof(lim)), "limites do job")
    ui = ctypes.c_uint32(0xFF)  # janelas de outros, área de transferência, configurações, desligar
    _ok(k.SetInformationJobObject(job, 4, ctypes.byref(ui), 4), "limites de tela do job")
    return job


def _principal():
    from ctypes import wintypes as w
    from subprocess import list2cmdline

    conf, comando = json.loads(sys.argv[1]), sys.argv[3:]
    k, a = _apis()

    class Inicio(ctypes.Structure):
        _fields_ = [("cb", w.DWORD), ("r", w.LPWSTR), ("desktop", w.LPWSTR), ("titulo", w.LPWSTR)] + [(f"x{i}", w.DWORD) for i in range(7)] + [
            ("dwFlags", w.DWORD), ("mostrar", w.WORD), ("r2", w.WORD), ("r3", ctypes.c_void_p), ("entrada", w.HANDLE), ("saida", w.HANDLE), ("erro", w.HANDLE),
        ]

    class Processo(ctypes.Structure):
        _fields_ = [("processo", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]

    token, job = _token(k, a), _job(k)
    ini, proc = Inicio(), Processo()
    ini.cb, ini.dwFlags = ctypes.sizeof(ini), 0x100  # STARTF_USESTDHANDLES
    ini.entrada, ini.saida, ini.erro = (k.GetStdHandle(n & 0xFFFFFFFF) for n in (-10, -11, -12))
    for h in (ini.entrada, ini.saida, ini.erro):
        if h:
            k.SetHandleInformation(h, 1, 1)
    linha = ctypes.create_unicode_buffer(list2cmdline(comando))
    # nasce suspenso: só começa a rodar depois de entrar no job
    _ok(a.CreateProcessAsUserW(token, comando[0], linha, None, None, True, 0x4, None, conf["raiz"], ctypes.byref(ini), ctypes.byref(proc)), "criar o processo")
    try:
        _ok(k.AssignProcessToJobObject(job, proc.processo), "pôr o processo no job")
    except Falha:
        k.TerminateProcess(proc.processo, SEM_ISOLAMENTO)
        raise
    if k.ResumeThread(proc.thread) == 0xFFFFFFFF:
        _ok(0, "iniciar o processo")
    k.WaitForSingleObject(proc.processo, 0xFFFFFFFF)
    codigo = w.DWORD()
    _ok(k.GetExitCodeProcess(proc.processo, ctypes.byref(codigo)), "código de saída")
    k.TerminateJobObject(job, 1)  # o que o script deixou rodando
    return codigo.value


if __name__ == "__main__":
    try:
        _codigo = _principal()
    except BaseException as e:
        print(f"[TRAVA] nada rodou: o isolamento do sistema não pôde ser montado ({type(e).__name__}: {e})", file=sys.stderr, flush=True)
        _codigo = SEM_ISOLAMENTO
    if sys.platform == "win32":
        ctypes.WinDLL("kernel32").ExitProcess(ctypes.c_uint(_codigo))
    os._exit(_codigo & 0xFF)
