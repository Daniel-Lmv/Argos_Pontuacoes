"""Painel local de premiação. Execute com python Pontuacoes/painel.py."""

import argparse
from contextlib import closing
from decimal import Decimal
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
import json
import math
from pathlib import Path
import sqlite3
from urllib.parse import parse_qs, urlsplit

import pandas as pd

from gerar_pontuacoes import (
    CSV_PADRAO, FUSO, PASTA, TOLERANCIA_LOGIN_MINUTOS, apurar_plantoes, chave_alfabetica, colaboradora_desligada, criar_metodologia,
    ler_csv, montar_dataframe_pontuacoes, obter_periodo_utc,
)

CATEGORIAS = {
    "pontos_qualidade_e_procedimentos": "Qualidade e procedimentos",
    "pontos_agilidade": "Agilidade",
    "pontos_horas_improdutivas": "Horas improdutivas",
    "pontos_cumprimento_pausas": "Cumprimento das pausas",
    "pontos_pontualidade": "Pontualidade",
    "pontos_assiduidade": "Assiduidade",
}
TURNOS = ("Diurno", "Noturno")
ROTAS = ("/", "/pontuacoes", "/transparencia")
TAMANHO_PAGINA = 50


def ordenar_ranking(notas):
    ordenadas = sorted(notas, key=lambda item: (-item[1], chave_alfabetica(item[0])))
    resultado = []
    nota_anterior = None
    for indice, (agente, nota) in enumerate(ordenadas, 1):
        if nota != nota_anterior:
            posicao = indice
        resultado.append({"agente": agente, "nota": nota, "posicao": posicao})
        nota_anterior = nota
    return resultado


def calcular_rankings(colaboradores):
    rankings = {}
    for turno in TURNOS:
        grupo = [agente for agente in colaboradores if agente["turno"] == turno]
        completas = [
            chave for chave in CATEGORIAS
            if grupo and all(agente["notas"][chave] is not None for agente in grupo)
        ]
        geral = []
        for agente in grupo:
            if completas:
                notas = [Decimal(str(agente["notas"][chave])) for chave in completas]
                geral.append((agente["agente"], float(round(sum(notas) / len(notas), 2))))
        rankings[turno] = {
            "geral": ordenar_ranking(geral),
            "criterios": completas,
            "categorias": {
                chave: ordenar_ranking([
                    (agente["agente"], agente["notas"][chave]) for agente in grupo
                    if agente["notas"][chave] is not None
                ])
                for chave in CATEGORIAS
            },
        }
    return rankings


class Painel:
    def __init__(self, csv, banco, tolerancia):
        self.csv = csv
        self.banco = banco
        self.arquivo_html = (PASTA / "painel.html").read_bytes()
        self.bruto = pd.read_csv(csv, sep=";", encoding="utf-8-sig", dtype="string").fillna("")
        self.bruto = self.bruto.loc[~self.bruto["agente"].map(colaboradora_desligada)]
        dados = ler_csv(csv)
        periodo = obter_periodo_utc(dados)
        plantoes = apurar_plantoes(dados, periodo, tolerancia)
        tabela = montar_dataframe_pontuacoes(dados, periodo, plantoes)
        self.automaticas = json.loads(tabela.to_json(orient="records"))
        self.agentes = {linha["agente"] for linha in self.automaticas}
        self.periodo = [data.tz_convert(FUSO).strftime("%d/%m/%Y") for data in periodo]
        self.escopo = "/".join(data.isoformat() for data in periodo)
        self.metodologia = [
            [criterio, regra] for criterio, regra in criar_metodologia(tolerancia).itertuples(index=False, name=None)
            if criterio != "Nota provisória"
        ]
        with closing(self.conectar()) as conexao, conexao:
            conexao.execute("""
                CREATE TABLE IF NOT EXISTS notas (
                    periodo TEXT NOT NULL, agente TEXT NOT NULL, categoria TEXT NOT NULL,
                    nota REAL NOT NULL CHECK (nota BETWEEN 0 AND 10),
                    PRIMARY KEY (periodo, agente, categoria)
                )
            """)

    def conectar(self):
        return sqlite3.connect(self.banco)

    def salvar(self, categoria, notas):
        if categoria not in CATEGORIAS or not isinstance(notas, dict) or not notas:
            raise ValueError("Selecione uma categoria e informe as alterações.")
        for agente, nota in notas.items():
            if agente not in self.agentes:
                raise ValueError("Colaborador inválido.")
            if nota is not None and (
                type(nota) not in (int, float) or not 0 <= nota <= 10 or round(nota, 2) != nota
            ):
                raise ValueError("Informe notas de 0 a 10 com até duas casas decimais.")
        with closing(self.conectar()) as conexao, conexao:
            for agente, nota in notas.items():
                chave = (self.escopo, agente, categoria)
                if nota is None:
                    conexao.execute("DELETE FROM notas WHERE periodo=? AND agente=? AND categoria=?", chave)
                else:
                    conexao.execute("""
                        INSERT INTO notas VALUES (?, ?, ?, ?)
                        ON CONFLICT(periodo, agente, categoria) DO UPDATE SET nota=excluded.nota
                    """, (*chave, nota))

    def estado(self):
        with closing(self.conectar()) as conexao:
            manuais = {
                (agente, categoria): nota for agente, categoria, nota in conexao.execute(
                    "SELECT agente, categoria, nota FROM notas WHERE periodo=?", (self.escopo,)
                )
            }
        colaboradores = []
        for linha in self.automaticas:
            agente = linha["agente"]
            colaboradores.append({
                "agente": agente, "turno": linha["turno_premiacao"],
                "dias_trabalhados": linha["dias_trabalhados_registrados"],
                "dias_previstos": linha["dias_previstos_estimados"],
                "dias_sem_registro": linha["dias_previstos_sem_registro"],
                "plantoes_pausas": linha["plantoes_avaliados_pausas"],
                "excesso_pausas": linha["minutos_excedentes_pausas"],
                "media_excesso_pausas": linha["media_minutos_excedentes_pausa"],
                "dias_ferias": linha["dias_ferias_presumidas"],
                "periodos_ferias": linha["periodos_ferias_presumidas"],
                "automaticas": {chave: linha[chave] for chave in CATEGORIAS},
                "manuais": {chave: manuais[(agente, chave)] for chave in CATEGORIAS if (agente, chave) in manuais},
                "notas": {chave: manuais.get((agente, chave), linha[chave]) for chave in CATEGORIAS},
            })
        return {
            "categorias": CATEGORIAS, "colaboradores": colaboradores,
            "rankings": calcular_rankings(colaboradores), "periodo": self.periodo,
            "metodologia": self.metodologia, "arquivo": self.csv.name,
            "total_csv": len(self.bruto),
            "tipos_csv": sorted(self.bruto["tipo_registro"].unique().tolist()),
            "excluidos": sorted(set(self.bruto["agente"].str.split().str.join(" ")) - self.agentes, key=chave_alfabetica),
        }

    def consultar_csv(self, filtro, tipo, pagina):
        dados = self.bruto
        if filtro:
            nomes = dados["agente"].map(chave_alfabetica)
            dados = dados.loc[nomes.str.contains(chave_alfabetica(filtro), regex=False)]
        if tipo:
            dados = dados.loc[dados["tipo_registro"].eq(tipo)]
        paginas = max(1, math.ceil(len(dados) / TAMANHO_PAGINA))
        pagina = max(1, min(paginas, pagina))
        inicio = (pagina - 1) * TAMANHO_PAGINA
        return {"colunas": dados.columns.tolist(), "linhas": dados.iloc[inicio:inicio + TAMANHO_PAGINA].values.tolist(),
                "pagina": pagina, "paginas": paginas, "total": len(dados)}


class Requisicoes(BaseHTTPRequestHandler):
    def responder(self, corpo, tipo, status=HTTPStatus.OK):
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(corpo)

    def json(self, dados, status=HTTPStatus.OK):
        self.responder(json.dumps(dados, ensure_ascii=False, allow_nan=False).encode(), "application/json; charset=utf-8", status)

    def host_permitido(self):
        ip, porta = self.server.server_address
        enderecos = {f"{ip}:{porta}"}
        if ip == "127.0.0.1":
            enderecos.add(f"localhost:{porta}")
        return self.headers.get("Host") in enderecos

    def do_GET(self):
        if not self.host_permitido():
            return self.json({"erro": "Endereço inválido."}, HTTPStatus.FORBIDDEN)
        url = urlsplit(self.path)
        painel = self.server.painel
        if url.path in ROTAS:
            self.responder(painel.arquivo_html, "text/html; charset=utf-8")
        elif url.path == "/api/painel":
            self.json(painel.estado())
        elif url.path == "/api/csv":
            params = parse_qs(url.query)
            try:
                pagina = int(params.get("pagina", ["1"])[0])
            except ValueError:
                pagina = 1
            self.json(painel.consultar_csv(params.get("nome", [""])[0], params.get("tipo", [""])[0], pagina))
        else:
            self.json({"erro": "Página não encontrada."}, HTTPStatus.NOT_FOUND)

    def do_POST(self):
        if urlsplit(self.path).path != "/api/notas":
            return self.json({"erro": "Página não encontrada."}, HTTPStatus.NOT_FOUND)
        if not self.host_permitido() or self.headers.get("Origin") != f"http://{self.headers.get('Host')}":
            return self.json({"erro": "Abra o painel pelo endereço exibido no terminal para editar."}, HTTPStatus.FORBIDDEN)
        try:
            tamanho = int(self.headers.get("Content-Length", "0"))
            if self.headers.get_content_type() != "application/json" or not 0 < tamanho <= 65536:
                raise ValueError("Envio inválido.")
            payload = json.loads(self.rfile.read(tamanho))
            if not isinstance(payload, dict) or not isinstance(payload.get("categoria"), str):
                raise ValueError("Selecione uma categoria válida.")
            self.server.painel.salvar(payload["categoria"], payload.get("notas"))
        except ValueError as erro:
            return self.json({"erro": str(erro)}, HTTPStatus.BAD_REQUEST)
        except sqlite3.Error:
            return self.json({"erro": "Falha ao gravar as notas. Tente novamente."}, HTTPStatus.INTERNAL_SERVER_ERROR)
        self.json(self.server.painel.estado())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=CSV_PADRAO)
    parser.add_argument("--banco", type=Path, default=PASTA / "data" / "notas_painel.sqlite3")
    parser.add_argument("--porta", type=int, default=8000)
    parser.add_argument(
        "--host", type=IPv4Address, default="127.0.0.1",
        help="IPv4 da máquina na rede. Por padrão o acesso fica restrito à máquina local.",
    )
    parser.add_argument("--tolerancia-minutos", type=int, default=TOLERANCIA_LOGIN_MINUTOS)
    args = parser.parse_args()
    if args.host.is_unspecified:
        parser.error("--host deve ser o IPv4 da máquina na rede, como 192.168.1.50.")
    painel = Painel(args.csv, args.banco, args.tolerancia_minutos)
    with ThreadingHTTPServer((str(args.host), args.porta), Requisicoes) as servidor:
        servidor.painel = painel
        print(f"Painel disponível em http://{args.host}:{servidor.server_port}", flush=True)
        try:
            servidor.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
