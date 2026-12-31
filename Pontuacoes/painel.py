"""Painel local de premiação. Execute com python Pontuacoes/painel.py."""

import argparse
from html import escape
from contextlib import closing
from decimal import Decimal
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
import json
import math
import ssl
import operadores
from pathlib import Path
import sqlite3
from urllib.parse import parse_qs, urlsplit

import pandas as pd

from gerar_pontuacoes import (
    CSV_PADRAO, FUSO, PASTA, TOLERANCIA_LOGIN_MINUTOS, apurar_plantoes, chave_alfabetica, colaboradora_desligada, criar_metodologia,
    calcular_assiduidade, campanha_assiduidade, ler_faltas, ler_csv, montar_dataframe_pontuacoes, obter_periodo_utc,
)

CATEGORIAS = {
    "pontos_qualidade_e_procedimentos": "Qualidade e procedimentos",
    "pontos_agilidade": "Agilidade",
    "pontos_taxa_atendimento": "Volume de atendimento",
    "pontos_horas_improdutivas": "Horas improdutivas",
    "pontos_cumprimento_pausas": "Cumprimento das pausas",
    "pontos_pontualidade": "Pontualidade",
    "pontos_assiduidade": "Assiduidade",
}
PESOS_CRITERIOS_PADRAO = {
    "pontos_qualidade_e_procedimentos": 1.5,
    "pontos_agilidade": 2,
    "pontos_taxa_atendimento": 1,
    "pontos_horas_improdutivas": 2,
    "pontos_cumprimento_pausas": 3,
    "pontos_pontualidade": 4,
    "pontos_assiduidade": 3,
}
PESOS_SUBCRITERIOS_PADRAO = {
    "qualidade_atendimento": 50,
    "qualidade_resolucao": 50,
    "taxa_atendidas": 80,
    "taxa_perdidas": 20,
    "pontualidade_frequencia": 60,
    "pontualidade_gravidade": 40,
    "pausas_duracao": 80,
    "pausas_frequencia": 20,
}
PESOS_PADRAO = {**PESOS_CRITERIOS_PADRAO, **PESOS_SUBCRITERIOS_PADRAO}
# Aumente esta versão sempre que os pesos padrão forem alterados. Assim,
# instalações que já possuem pesos salvos recebem a configuração correta.
VERSAO_PESOS_PADRAO = 3
NOTAS_QUALIDADE_INICIAIS = {
    "ABNER FELIPE": (9, 9),
    "AUGUSTO CESAR": (7, 10),
    "ADENILSON SILVA": (7, 9),
    "ALECIA PONTES": (10, 9),
    "CLOVIS SILVA": (10, 9),
    "FRANSCISCO LOURENCO": (7, 8),
    "HENRIQUE ALVES": (7, 8),
    "JANAINA SILVA": (7, 9),
    "JANE LILLIAN": (8, 8),
    "JETRO TEIXEIRA": (5, 8),
    "MARCELO VICTOR": (10, 8),
    "MAYNARA SANTOS": (9, 9),
    "NATHALIA NEVES": (8, 8),
    "PAULA VARELA": (10, 9),
    "PRISCYLLA AZEVEDO": (10, 9),
    "RENAN CAMARA": (9, 9),
    "SAYONARA PACHECO": (10, 10),
}
CAMPOS_PONTUALIDADE = {
    "plantoes_avaliados_pontualidade": "Plantões avaliados para pontualidade",
    "atrasos_registrados": "Atrasos além da tolerância",
    "margem_atrasos": "Margem de 5% (plantões)",
    "atrasos_excedentes": "Atrasos acima da margem",
    "nota_frequencia_pontualidade": "Frequência (60%)",
    "nota_gravidade_atrasos": "Gravidade (40%)",
}
CAMPOS_DISPONIBILIDADE = {
    "tempo_medio_espera": "Tempo médio de espera até atender (s)",
    "ligacoes_concluidas": "Concluídas",
    "tentativas_nao_atendidas": "Não atendidas",
    "nota_taxa_atendidas": "Nota de chamadas atendidas",
    "nota_taxa_perdidas": "Nota de chamadas perdidas",
    "taxa_atendimento_percentual": "Taxa percentual de atendimento (%)",
    "nota_taxa_atendimento": "Nota de volume de atendimento",
    "horas_previstas_avaliadas": "Horas previstas avaliadas",
    "minutos_pausas_avaliadas": "Pausas avaliadas, exceto refeição e operacionais no noturno (min)",
    "minutos_pausas_operacionais": "Pausas operacionais (min)",
    "minutos_pausas_comparacao": "Pausas consideradas na nota (min)",
    "franquia_acumulada_minutos": "Franquia acumulada (min)",
    "horas_improdutivas": "Quantidade de horas improdutivas",
    "percentual_improdutivo": "Improdutividade (%)",
    "nota_horas_improdutivas": "Nota de hora improdutiva",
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


def nota_ponderada(componentes, pesos, permitir_ausentes=False):
    ativos = [(componentes[chave], pesos.get(chave, 0)) for chave in componentes if pesos.get(chave, 0) > 0]
    if not ativos or (not permitir_ausentes and any(valor is None for valor, _ in ativos)):
        return None
    validos = [(Decimal(str(valor)), Decimal(str(peso))) for valor, peso in ativos if valor is not None]
    if not validos:
        return None
    return float(round(sum(valor * peso for valor, peso in validos) / sum(peso for _, peso in validos), 2))


def calcular_notas_taxa_atendimento(linhas, pesos):
    dados = pd.DataFrame(linhas)
    saida = {}
    for turno, grupo in dados.groupby("turno_premiacao", dropna=True):
        atendidas = pd.to_numeric(grupo["ligacoes_concluidas"], errors="coerce")
        perdidas = pd.to_numeric(grupo["tentativas_nao_atendidas"], errors="coerce")
        def normalizar(valores, maior_melhor):
            validos = valores.dropna()
            if validos.empty:
                return pd.Series(None, index=valores.index, dtype="object")
            minimo, maximo = validos.min(), validos.max()
            if maximo == minimo:
                return pd.Series(10.0, index=valores.index)
            score = (valores - minimo) / (maximo - minimo) if maior_melhor else (maximo - valores) / (maximo - minimo)
            return (score * 10).round(2)
        nota_atendidas = normalizar(atendidas, True)
        nota_perdidas = normalizar(perdidas, False)
        for indice in grupo.index:
            valores = (nota_atendidas.get(indice), nota_perdidas.get(indice))
            componentes = {
                chave: None if pd.isna(valor) else float(valor)
                for chave, valor in zip(("taxa_atendidas", "taxa_perdidas"), valores)
            }
            saida[dados.loc[indice, "agente"]] = {
                **componentes,
                "nota": nota_ponderada(componentes, pesos),
            }
    return saida


def calcular_rankings(colaboradores, pesos=None):
    pesos = pesos or PESOS_CRITERIOS_PADRAO
    rankings = {}
    for turno in TURNOS:
        grupo = [agente for agente in colaboradores if agente["turno"] == turno]
        completas = [
            chave for chave in CATEGORIAS
            if grupo and pesos.get(chave, 0) > 0
            and all(agente["notas"][chave] is not None for agente in grupo)
        ]
        geral = []
        for agente in grupo:
            if completas:
                notas = [(Decimal(str(agente["notas"][chave])), Decimal(str(pesos[chave]))) for chave in completas]
                total_pesos = sum(peso for _, peso in notas)
                geral.append((agente["agente"], float(round(sum(nota * peso for nota, peso in notas) / total_pesos, 2))))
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
        self.intervalo = periodo
        tabela = montar_dataframe_pontuacoes(dados, periodo, plantoes, banco)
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

            conexao.execute("""
                CREATE TABLE IF NOT EXISTS justificativas (
                    periodo TEXT, agente TEXT, categoria TEXT, motivo TEXT NOT NULL,
                    PRIMARY KEY (periodo, agente, categoria)
                )
            """)

            conexao.execute("""
                CREATE TABLE IF NOT EXISTS faltas (
                    campanha TEXT, agente TEXT, quantidade INTEGER NOT NULL CHECK(quantidade BETWEEN 0 AND 365),
                    PRIMARY KEY (campanha, agente)
                )
            """)
            conexao.execute("""
                CREATE TABLE IF NOT EXISTS subnotas_qualidade (
                    periodo TEXT NOT NULL, agente TEXT NOT NULL, subcriterio TEXT NOT NULL,
                    nota REAL NOT NULL CHECK (nota BETWEEN 0 AND 10),
                    PRIMARY KEY (periodo, agente, subcriterio)
                )
            """)
            conexao.execute("""
                CREATE TABLE IF NOT EXISTS pesos_painel (
                    periodo TEXT NOT NULL, chave TEXT NOT NULL, peso REAL NOT NULL CHECK (peso >= 0),
                    PRIMARY KEY (periodo, chave)
                )
            """)
            conexao.execute("""
                CREATE TABLE IF NOT EXISTS versao_pesos_painel (
                    periodo TEXT PRIMARY KEY, versao INTEGER NOT NULL
                )
            """)
            conexao.execute("""
                CREATE TABLE IF NOT EXISTS inicializacao_painel (
                    periodo TEXT PRIMARY KEY, notas_qualidade_inseridas INTEGER NOT NULL DEFAULT 0
                )
            """)
            conexao.execute("""
                CREATE TABLE IF NOT EXISTS liberacao_avaliacao (
                    periodo TEXT PRIMARY KEY, finalizada INTEGER NOT NULL DEFAULT 0 CHECK(finalizada IN (0, 1))
                )
            """)
            versao_pesos = conexao.execute(
                "SELECT versao FROM versao_pesos_painel WHERE periodo=?", (self.escopo,)
            ).fetchone()
            if not versao_pesos or versao_pesos[0] < VERSAO_PESOS_PADRAO:
                conexao.executemany("""
                    INSERT INTO pesos_painel VALUES (?, ?, ?)
                    ON CONFLICT(periodo, chave) DO UPDATE SET peso=excluded.peso
                """, [(self.escopo, chave, peso) for chave, peso in PESOS_PADRAO.items()])
                conexao.execute("""
                    INSERT INTO versao_pesos_painel VALUES (?, ?)
                    ON CONFLICT(periodo) DO UPDATE SET versao=excluded.versao
                """, (self.escopo, VERSAO_PESOS_PADRAO))
            for chave, peso in PESOS_PADRAO.items():
                conexao.execute(
                    "INSERT OR IGNORE INTO pesos_painel VALUES (?, ?, ?)",
                    (self.escopo, chave, peso),
                )
            conexao.execute(
                "INSERT OR IGNORE INTO liberacao_avaliacao(periodo, finalizada) VALUES (?, 0)",
                (self.escopo,),
            )
            inicializadas = conexao.execute(
                "SELECT notas_qualidade_inseridas FROM inicializacao_painel WHERE periodo=?",
                (self.escopo,),
            ).fetchone()
            if not inicializadas or not inicializadas[0]:
                for agente, notas in NOTAS_QUALIDADE_INICIAIS.items():
                    if agente not in self.agentes:
                        continue
                    for subcriterio, nota in zip(("qualidade_atendimento", "qualidade_resolucao"), notas):
                        conexao.execute(
                            "INSERT OR IGNORE INTO subnotas_qualidade VALUES (?, ?, ?, ?)",
                            (self.escopo, agente, subcriterio, nota),
                        )
                conexao.execute(
                    "INSERT INTO inicializacao_painel VALUES (?, 1) "
                    "ON CONFLICT(periodo) DO UPDATE SET notas_qualidade_inseridas=1",
                    (self.escopo,),
                )

    def conectar(self):
        return sqlite3.connect(self.banco)

    def salvar(self, categoria, notas, motivos):
        if not isinstance(motivos, dict) or categoria not in CATEGORIAS or not isinstance(notas, dict) or not notas:
            raise ValueError("Selecione uma categoria e informe as alterações.")
        if categoria == "pontos_assiduidade":
            with closing(self.conectar()) as db, db:
                for agente, quantidade in notas.items():
                    if agente not in self.agentes or quantidade is None:
                        raise ValueError("Informe as faltas confirmadas de cada participante alterado.")
                    calcular_assiduidade(quantidade)
                    db.execute("INSERT OR REPLACE INTO faltas VALUES (?, ?, ?)",
                               (campanha_assiduidade(self.intervalo), agente, quantidade))
            return
        for agente, nota in notas.items():
            motivo = motivos.get(agente, "")
            if not isinstance(motivo, str) or len(motivo) > 500:
                raise ValueError("Use até 500 caracteres para a justificativa.")
            if agente not in self.agentes:
                raise ValueError("Colaborador inválido.")
            if nota is not None and (
                type(nota) not in (int, float) or not 0 <= nota <= 10 or round(nota, 2) != nota
            ):
                raise ValueError("Informe notas de 0 a 10 com até duas casas decimais.")
        with closing(self.conectar()) as conexao, conexao:
            for agente, nota in notas.items():
                chave = (self.escopo, agente, categoria)
                conexao.execute("DELETE FROM justificativas WHERE periodo=? AND agente=? AND categoria=?", chave)
                if nota is not None and motivos.get(agente, "").strip():
                    conexao.execute("INSERT INTO justificativas VALUES (?, ?, ?, ?)", (*chave, motivos[agente].strip()))
                if nota is None:
                    conexao.execute("DELETE FROM notas WHERE periodo=? AND agente=? AND categoria=?", chave)
                else:
                    conexao.execute("""
                        INSERT INTO notas VALUES (?, ?, ?, ?)
                        ON CONFLICT(periodo, agente, categoria) DO UPDATE SET nota=excluded.nota
                    """, (*chave, nota))

    def salvar_subnotas_qualidade(self, notas):
        if not isinstance(notas, dict):
            raise ValueError("Notas de qualidade inválidas.")
        permitidos = {"qualidade_atendimento", "qualidade_resolucao"}
        with closing(self.conectar()) as conexao, conexao:
            for agente, componentes in notas.items():
                if agente not in self.agentes or not isinstance(componentes, dict):
                    raise ValueError("Colaborador inválido.")
                for subcriterio, nota in componentes.items():
                    if subcriterio not in permitidos:
                        raise ValueError("Subcritério inválido.")
                    if nota is None or pd.isna(nota):
                        conexao.execute(
                            "DELETE FROM subnotas_qualidade WHERE periodo=? AND agente=? AND subcriterio=?",
                            (self.escopo, agente, subcriterio),
                        )
                    elif type(nota) in (int, float) and 0 <= nota <= 10:
                        conexao.execute("""
                            INSERT INTO subnotas_qualidade VALUES (?, ?, ?, ?)
                            ON CONFLICT(periodo, agente, subcriterio) DO UPDATE SET nota=excluded.nota
                        """, (self.escopo, agente, subcriterio, nota))
                    else:
                        raise ValueError("Informe notas de 0 a 10.")

    def salvar_pesos(self, pesos):
        if not isinstance(pesos, dict) or set(pesos) != set(PESOS_PADRAO):
            raise ValueError("Conjunto de pesos inválido.")
        for chave, peso in pesos.items():
            limite = 100 if chave in PESOS_SUBCRITERIOS_PADRAO else 10
            if type(peso) not in (int, float) or not 0 <= peso <= limite:
                raise ValueError("Peso fora do intervalo permitido.")
        with closing(self.conectar()) as conexao, conexao:
            conexao.executemany("""
                INSERT INTO pesos_painel VALUES (?, ?, ?)
                ON CONFLICT(periodo, chave) DO UPDATE SET peso=excluded.peso
            """, [(self.escopo, chave, peso) for chave, peso in pesos.items()])

    def definir_avaliacao_finalizada(self, finalizada):
        if type(finalizada) is not bool:
            raise ValueError("O status da avaliação deve ser verdadeiro ou falso.")
        with closing(self.conectar()) as conexao, conexao:
            conexao.execute("""
                INSERT INTO liberacao_avaliacao(periodo, finalizada) VALUES (?, ?)
                ON CONFLICT(periodo) DO UPDATE SET finalizada=excluded.finalizada
            """, (self.escopo, int(finalizada)))

    def estado(self):
        with closing(self.conectar()) as conexao:
            manuais = {
                (agente, categoria): nota for agente, categoria, nota in conexao.execute(
                    "SELECT agente, categoria, nota FROM notas WHERE periodo=? AND categoria != 'pontos_assiduidade'", (self.escopo,)
                )
            }
            motivos = {(a, c): m for a, c, m in conexao.execute(
                "SELECT agente, categoria, motivo FROM justificativas WHERE periodo=?", (self.escopo,)
            )}
            subnotas = {(agente, sub): nota for agente, sub, nota in conexao.execute(
                "SELECT agente, subcriterio, nota FROM subnotas_qualidade WHERE periodo=?", (self.escopo,)
            )}
            pesos = dict(PESOS_PADRAO)
            pesos.update(dict(conexao.execute(
                "SELECT chave, peso FROM pesos_painel WHERE periodo=?", (self.escopo,)
            )))
            liberacao = conexao.execute(
                "SELECT finalizada FROM liberacao_avaliacao WHERE periodo=?", (self.escopo,)
            ).fetchone()
        notas_taxa = calcular_notas_taxa_atendimento(self.automaticas, pesos)
        faltas = ler_faltas(self.banco, self.intervalo)
        colaboradores = []
        for linha in self.automaticas:
            agente = linha["agente"]
            componentes_taxa = notas_taxa.get(agente, {"taxa_atendidas": None, "taxa_perdidas": None, "nota": None})
            linha = {**linha, "nota_taxa_atendimento": componentes_taxa["nota"]}
            linha["nota_taxa_atendidas"] = componentes_taxa["taxa_atendidas"]
            linha["nota_taxa_perdidas"] = componentes_taxa["taxa_perdidas"]
            linha = {**linha, "pontos_assiduidade": calcular_assiduidade(faltas.get(agente))}
            componentes_qualidade = {
                "qualidade_atendimento": subnotas.get((agente, "qualidade_atendimento")),
                "qualidade_resolucao": subnotas.get((agente, "qualidade_resolucao")),
            }
            nota_qualidade = nota_ponderada(componentes_qualidade, pesos)
            nota_pontualidade = nota_ponderada({
                "pontualidade_frequencia": linha["nota_frequencia_pontualidade"],
                "pontualidade_gravidade": linha["nota_gravidade_atrasos"],
            }, pesos)
            componentes_pausas = {"pausas_duracao": linha["nota_duracao_pausas"]}
            pesos_pausas = {"pausas_duracao": pesos["pausas_duracao"]}
            if linha["turno_premiacao"] != "Noturno":
                componentes_pausas["pausas_frequencia"] = linha["nota_frequencia_pausas"]
                pesos_pausas["pausas_frequencia"] = pesos["pausas_frequencia"]
            nota_pausas = nota_ponderada(componentes_pausas, pesos_pausas)
            notas_derivadas = {
                "pontos_qualidade_e_procedimentos": nota_qualidade,
                "pontos_taxa_atendimento": linha["nota_taxa_atendimento"],
                "pontos_horas_improdutivas": linha["nota_horas_improdutivas"],
                "pontos_pontualidade": nota_pontualidade,
                "pontos_cumprimento_pausas": nota_pausas,
            }
            linha.update(notas_derivadas)
            colaboradores.append({
                "agente": agente, "turno": linha["turno_premiacao"],
                "dias_trabalhados": linha["dias_trabalhados_registrados"],
                "faltas_injustificadas": faltas.get(agente),
                "plantoes_pausas": linha["plantoes_avaliados_pausas"],
                "excesso_pausas": linha["minutos_excedentes_pausas"],
                "media_excesso_pausas": linha["media_minutos_excedentes_pausa"],
                "justificativas": {c: motivos.get((agente, c), "") for c in CATEGORIAS},
                "pontualidade": {k: linha[k] for k in CAMPOS_PONTUALIDADE},
                "disponibilidade": {k: linha[k] for k in CAMPOS_DISPONIBILIDADE},
                "pausas": {k: linha[k] for k in ("nota_duracao_pausas", "dias_excepcionais", "margem_pausas", "nota_frequencia_pausas")},
                "subnotas_qualidade": componentes_qualidade,
                "automaticas": {chave: linha[chave] for chave in CATEGORIAS},
                "manuais": {chave: manuais[(agente, chave)] for chave in CATEGORIAS if (agente, chave) in manuais},
                "notas": {chave: manuais.get((agente, chave), linha[chave]) for chave in CATEGORIAS},
            })
        return {
            "categorias": CATEGORIAS, "colaboradores": colaboradores,
            "campos_pontualidade": CAMPOS_PONTUALIDADE,
            "campos_disponibilidade": CAMPOS_DISPONIBILIDADE,
            "rankings": calcular_rankings(
                colaboradores, {chave: pesos[chave] for chave in CATEGORIAS}
            ), "periodo": self.periodo,
            "pesos_criterios": {chave: pesos[chave] for chave in CATEGORIAS},
            "pesos_subcriterios": {chave: pesos[chave] for chave in PESOS_SUBCRITERIOS_PADRAO},
            "avaliacao_finalizada": bool(liberacao and liberacao[0]),
            "metodologia": self.metodologia, "arquivo": self.csv.name,
            "total_csv": len(self.bruto),
            "tipos_csv": sorted(self.bruto["tipo_registro"].unique().tolist()),
            "excluidos": sorted(set(self.bruto["agente"].str.split().str.join(" ")) - self.agentes, key=chave_alfabetica),
        }

    def regras_individuais(self):
        for titulo, regra in self.metodologia:
            if titulo not in ("Exclusões", "Jornadas de referência", "Tentativas não atendidas"):
                yield titulo, regra.replace("Priscylla e Clovis", "jornadas especiais")

    def apresentacao(self):
        estado = self.estado()
        regras = dict(self.metodologia)
        regras["Assiduidade"] = regras["Assiduidade"].replace("Priscylla e Clovis", "jornadas especiais")
        partes = ['<div class="tabs" role="group" aria-label="Turno"><button type="button" data-turno="Diurno" aria-pressed="true">Diurno</button><button type="button" data-turno="Noturno" aria-pressed="false">Noturno</button></div>']
        for turno, grupo in estado["rankings"].items():
            criterios = ", ".join(CATEGORIAS[c] for c in grupo["criterios"])
            partes.append(f'<section class="turno" data-turno-painel="{turno}"{(" hidden" if turno != "Diurno" else "")}><p>Média de {escape(criterios or "critérios pendentes")}.</p><h2>Pódio geral</h2>')
            partes.append('<div class="podio">')
            # Keep the podium to three visible people, even when a tie adds names.
            for item in grupo["geral"][:3]:
                partes.append(cartao(item, "Geral"))
            partes.append('</div><details class="totais"><summary>Ver notas totais</summary><div class="scroll"><table><thead><tr><th>Posição</th><th>Colaborador</th><th>Nota geral</th>')
            partes.extend(f'<th>{escape(CATEGORIAS[chave])}</th>' for chave in CATEGORIAS)
            partes.append('</tr></thead><tbody>')
            for item in grupo["geral"]:
                colaborador = next(c for c in estado["colaboradores"] if c["agente"] == item["agente"])
                total = f'{item["nota"]:.2f}'.replace(".", ",")
                partes.append(f'<tr><td>{item["posicao"]}º</td><td>{escape(item["agente"])}</td><td>{total}</td>')
                for chave in CATEGORIAS:
                    nota_categoria = colaborador["notas"][chave]
                    exibicao = f"{nota_categoria:.2f}".replace(".", ",") if nota_categoria is not None else "—"
                    partes.append(f"<td>{exibicao}</td>")
                partes.append('</tr>')
            partes.append('</tbody></table></div></details></section>')
        partes.append('<section id="regras"><h2>Como calculamos as notas</h2><p>Média simples dos critérios com notas para todo o turno. Empates compartilham a posição.</p>')
        for chave in ("Turno de premiação", "Agilidade", "Pontualidade", "Assiduidade",
                      "Cumprimento das pausas", "Duração das pausas", "Frequência das pausas",
                      "Qualidade e procedimentos", "Horas improdutivas", "Franquia e excesso de pausas"):
            partes.append(f"<details><summary>{chave}</summary><p>{escape(regras[chave])}</p></details>")
        modelo = (PASTA / "apresentacao.html").read_text("utf8")
        return modelo.replace("{{periodo}}", " a ".join(self.periodo)).replace("{{conteudo}}", "".join(partes) + "</section>").encode()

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


def cartao(item, categoria):
    nota = f"{item['nota']:.2f}".replace(".", ",")
    medalha = {1: "🥇", 2: "🥈", 3: "🥉"}.get(item["posicao"], "")
    return (f'<article class="lugar-{item["posicao"]}"><small>{medalha} {escape(categoria)} · {item["posicao"]}º</small>'
            f'<strong>{escape(item["agente"])}</strong><b>{nota} / 10</b></article>')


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
        if self.server.operadores:
            return operadores.atender(self, url.path)
        if url.path == "/apresentacao" or (url.path == "/" and not self.server.administrativo):
            self.responder(painel.apresentacao(), "text/html; charset=utf-8")
        elif not self.server.administrativo:
            self.json({"erro": "Página não encontrada."}, HTTPStatus.NOT_FOUND)
        elif url.path in ROTAS:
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
        esquema = "https" if self.server.https else "http"
        if not self.host_permitido() or self.headers.get("Origin") != f"{esquema}://{self.headers.get('Host')}":
            return self.json({"erro": "Origem inválida."}, HTTPStatus.FORBIDDEN)
        if self.server.operadores:
            return operadores.atender(self, urlsplit(self.path).path)
        if not self.server.administrativo or urlsplit(self.path).path != "/api/notas":
            return self.json({"erro": "Página não encontrada."}, HTTPStatus.NOT_FOUND)
        try:
            tamanho = int(self.headers.get("Content-Length", "0"))
            if self.headers.get_content_type() != "application/json" or not 0 < tamanho <= 65536:
                raise ValueError("Envio inválido.")
            payload = json.loads(self.rfile.read(tamanho))
            if not isinstance(payload, dict) or not isinstance(payload.get("categoria"), str):
                raise ValueError("Selecione uma categoria válida.")
            self.server.painel.salvar(payload["categoria"], payload.get("notas"), payload.get("motivos", {}))
        except ValueError as erro:
            return self.json({"erro": str(erro)}, HTTPStatus.BAD_REQUEST)
        except sqlite3.Error:
            return self.json({"erro": "Falha ao gravar as notas. Tente novamente."}, HTTPStatus.INTERNAL_SERVER_ERROR)
        self.json(self.server.painel.estado())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=CSV_PADRAO)
    parser.add_argument("--banco", type=Path, default=PASTA / "data" / "notas_painel.sqlite3")
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument("--operadores", action="store_true")
    modo.add_argument("--emitir", metavar="NOME")
    modo.add_argument("--revogar", metavar="NOME")
    parser.add_argument("--empresa", default="Argos")
    parser.add_argument("--certificado", type=Path)
    parser.add_argument("--chave", type=Path)
    modo.add_argument("--apresentacao", action="store_true", help="Disponibiliza somente os destaques.")
    parser.add_argument("--porta", type=int, default=8000)
    parser.add_argument(
        "--host", type=IPv4Address, default="127.0.0.1",
        help="IPv4 da máquina na rede. Por padrão o acesso fica restrito à máquina local.",
    )
    parser.add_argument("--tolerancia-minutos", type=int, default=TOLERANCIA_LOGIN_MINUTOS)
    args = parser.parse_args()
    if args.host.is_unspecified:
        parser.error("--host deve ser o IPv4 da máquina na rede, como 192.168.1.50.")
    if bool(args.certificado) != bool(args.chave):
        parser.error("Informe --certificado e --chave juntos.")
    if not args.host.is_loopback and not args.apresentacao and not (args.operadores and args.certificado):
        parser.error("Administração somente local. Na rede, use --operadores com certificado e chave ou --apresentacao.")
    painel = Painel(args.csv, args.banco, args.tolerancia_minutos)
    acessos = None
    if args.operadores or args.emitir is not None or args.revogar is not None:
        acessos = operadores.Acessos(args.banco.with_suffix(".acessos.sqlite3"))
    if args.emitir is not None or args.revogar is not None:
        nome = args.emitir if args.emitir is not None else args.revogar
        nomes = [a for a in painel.agentes if chave_alfabetica(a) == chave_alfabetica(nome)]
        if len(nomes) != 1:
            parser.error("Informe o nome completo de um participante deste período.")
        print(acessos.emitir(nomes[0], args.revogar is not None) or "Acesso revogado.")
        return
    with ThreadingHTTPServer((str(args.host), args.porta), Requisicoes) as servidor:
        servidor.painel = painel
        servidor.operadores = args.operadores
        servidor.empresa = args.empresa
        servidor.acessos = acessos
        servidor.https = bool(args.certificado)
        if servidor.https:
            contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            contexto.load_cert_chain(args.certificado, args.chave)
            servidor.socket = contexto.wrap_socket(servidor.socket, server_side=True)
        servidor.administrativo = args.host.is_loopback and not (args.apresentacao or args.operadores)
        print("Administração local" if servidor.administrativo else "Área individual" if args.operadores else "Somente apresentação")
        esquema = "https" if servidor.https else "http"
        print(f"Painel disponível em {esquema}://{args.host}:{servidor.server_port}", flush=True)
        try:
            servidor.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
