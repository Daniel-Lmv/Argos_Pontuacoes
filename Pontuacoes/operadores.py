"""Área individual. Só o código aleatório identifica a conta na entrada."""
from contextlib import closing
from hashlib import sha256
from html import escape
from http.cookies import SimpleCookie, CookieError
from pathlib import Path
import secrets
import sqlite3
import time
from urllib.parse import parse_qs


def resumo(valor):
    return sha256(valor.encode()).hexdigest()


class Acessos:
    def __init__(self, banco):
        self.banco = banco
        with closing(sqlite3.connect(banco)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS acessos (
                agente TEXT PRIMARY KEY, codigo TEXT UNIQUE, sessao TEXT UNIQUE, expira REAL)""")

    def emitir(self, agente, revogar=False):
        codigo = secrets.token_urlsafe(24)
        with closing(sqlite3.connect(self.banco)) as db, db:
            db.execute("DELETE FROM acessos WHERE agente=?", (agente,))
            if not revogar:
                db.execute("INSERT INTO acessos(agente,codigo) VALUES (?,?)", (agente, resumo(codigo)))
                return codigo

    def entrar(self, codigo):
        sessao = secrets.token_urlsafe(32)
        with closing(sqlite3.connect(self.banco)) as db, db:
            if db.execute("UPDATE acessos SET sessao=?,expira=? WHERE codigo=?",
                          (resumo(sessao), time.time()+1800, resumo(codigo))).rowcount:
                return sessao

    def identificar(self, cookie, sair=False):
        dados = SimpleCookie()
        try:
            dados.load(cookie)
        except CookieError:
            return
        if "argos_op" not in dados:
            return
        chave = (resumo(dados["argos_op"].value),)
        with closing(sqlite3.connect(self.banco)) as db, db:
            if sair:
                db.execute("UPDATE acessos SET sessao=NULL WHERE sessao=?", chave)
                return
            linha = db.execute("SELECT agente FROM acessos WHERE sessao=? AND expira>?",
                               (*chave, time.time())).fetchone()
            return linha[0] if linha else None


def numero(valor):
    return "—" if valor is None else f"{valor:.2f}".replace(".", ",")


def resultados(painel, agente, calculos):
    estado = painel.estado()
    linha = next(r for r in painel.automaticas if r["agente"] == agente)
    pessoa = next(c for c in estado["colaboradores"] if c["agente"] == agente)
    turno = pessoa["turno"]
    grupo = estado["rankings"].get(turno, {})
    partes = [f'<p>{escape(agente)} · {escape(turno or "Turno pendente")} · {" a ".join(painel.periodo)}</p>']
    if calculos:
        partes.append("<h1>Como minha nota foi calculada</h1>")
        partes.append("<p>A média geral usa os critérios com nota para todo o turno. Empates compartilham a posição. Uma nota manual substitui o cálculo automático.</p>")
        usados = grupo.get("criterios", [])
        if usados:
            parcelas = " + ".join(numero(pessoa["notas"][c]) for c in usados)
            geral = next(r["nota"] for r in grupo["geral"] if r["agente"] == agente)
            partes.append(f"<p>Minha média geral = ({parcelas}) ÷ {len(usados)} = {numero(geral)}</p>")
            for chave in usados:
                nome = estado["categorias"][chave]
                origem = "manual" if chave in pessoa["manuais"] else "automática"
                partes.append(f'<p>{escape(nome)} · {numero(pessoa["notas"][chave])} ({origem})</p>')
        linha = {**linha, "faltas_injustificadas": pessoa["faltas_injustificadas"]}
        indicadores = [
            ("Tempo médio até atender (s)", "tempo_medio_espera"),
            ("Plantões avaliados para pausas", "plantoes_avaliados_pausas"),
            ("Excesso total (min)", "minutos_excedentes_pausas"),
            ("Nota de duração", "nota_duracao_pausas"),
            ("Nota de frequência", "nota_frequencia_pausas"),
            *((titulo, campo) for campo, titulo in estado["campos_pontualidade"].items()),
            ("Faltas injustificadas confirmadas", "faltas_injustificadas"),
        ]
        indicadores.extend((titulo, campo) for campo, titulo in estado["campos_disponibilidade"].items())
        if turno == "Diurno":
            indicadores.extend([("Dias excepcionais", "dias_excepcionais"), ("Margem", "margem_pausas")])
        partes.append('<div class="grade">')
        for titulo, campo in indicadores:
            if linha[campo] is not None:
                partes.append(f"<article>{titulo}<strong>{numero(linha[campo])}</strong></article>")
        partes.append("</div>")
        for titulo, regra in painel.regras_individuais():
            partes.append(f"<details><summary>{escape(titulo)}</summary><p>{escape(regra)}</p></details>")
    else:
        partes.append('<h1>Meu desempenho</h1><p>Resultado provisório · Posição no meu turno</p><div class="grade">')
        for chave, nome in {"geral": "Geral", **estado["categorias"]}.items():
            ranking = grupo.get("geral", []) if chave == "geral" else grupo.get("categorias", {}).get(chave, [])
            item = next((r for r in ranking if r["agente"] == agente), None)
            valor = item["nota"] if item else pessoa["notas"].get(chave)
            posicao = str(item["posicao"]) + "º lugar" if item else "Posição pendente"
            origem = " · Manual" if chave in pessoa["manuais"] else ""
            partes.append(f"<article>{escape(nome)}<strong>{numero(valor)} / 10</strong><b>{posicao}{origem}</b></article>")
        partes.append('</div><p>Se algum registro estiver incorreto, peça uma revisão à administração.</p>')
    return "".join(partes)


def pagina(servidor, caminho, agente=None, erro=False):
    empresa = escape(servidor.empresa)
    if not agente:
        nav = ""
        conteudo = """<h1>Área do colaborador</h1><form method="post" action="/entrar">
        <label>Código individual <input type="password" name="codigo" required maxlength="100" autocomplete="current-password"></label>
        <button>Entrar</button></form><p>Solicite seu código em particular à administração. O acesso expira em 30 minutos.</p>"""
        if erro:
            conteudo += '<p role="alert">Código inválido. Confira e tente novamente.</p>'
    else:
        nav = """<a href="/">Minhas notas</a><a href="/calculos">Cálculos</a><a href="/privacidade">Privacidade</a>
        <form method="post" action="/sair"><button>Sair</button></form>"""
        if caminho == "/privacidade":
            conteudo = f"""<h1>Como usamos seus dados</h1>
            <p>{empresa} · Minuta para revisão interna</p>
            <p>Esta avaliação usa registros de atendimento, horários de acesso, pausas e notas para calcular os resultados da premiação interna. Com esses indicadores, buscamos melhorar tanto o atendimento quanto as condições de trabalho da equipe.</p>
            <p>Você vê apenas seus resultados nesta área. A administração tem acesso aos registros para conferir os cálculos e analisar pedidos de revisão. Na apresentação interna, os destaques podem aparecer com nome, posição e nota, sem os registros detalhados.</p>
            <p>Esta área não envia seus dados a serviços externos. Para esclarecer dúvidas ou solicitar uma correção, procure a administração.</p>"""
        else:
            conteudo = resultados(servidor.painel, agente, caminho == "/calculos")
    modelo = Path(__file__).with_name("operador.html").read_text("utf8")
    return modelo.replace("{{empresa}}", empresa).replace("{{nav}}", nav).replace("{{conteudo}}", conteudo).encode()


def atender(req, caminho):
    srv = req.server
    credencial = req.headers.get("Cookie", "")
    if req.command == "POST":
        if caminho not in ("/entrar", "/sair"):
            return req.send_error(404)
        try:
            tamanho = int(req.headers.get("Content-Length", "0"))
            if not 0 <= tamanho <= 1024:
                raise ValueError
            dados = parse_qs(req.rfile.read(tamanho).decode())
        except ValueError:
            return req.send_error(400)
        sessao = ""
        if caminho == "/sair":
            srv.acessos.identificar(credencial, sair=True)
        else:
            sessao = srv.acessos.entrar(dados.get("codigo", [""])[0].strip())
            if not sessao:
                return req.responder(pagina(srv, "/", erro=True), "text/html; charset=utf-8", 401)
        req.send_response(303)
        seguro = "; Secure" if srv.https else ""
        req.send_header("Set-Cookie", f"argos_op={sessao}; Path=/; HttpOnly; SameSite=Strict; Max-Age={1800 if sessao else 0}{seguro}")
        req.send_header("Location", "/")
        req.send_header("Cache-Control", "no-store")
        req.end_headers()
        return
    if caminho not in ("/", "/calculos", "/privacidade"):
        return req.send_error(404)
    agente = srv.acessos.identificar(credencial)
    if agente not in srv.painel.agentes:
        agente = None
    req.responder(pagina(srv, caminho, agente), "text/html; charset=utf-8")
