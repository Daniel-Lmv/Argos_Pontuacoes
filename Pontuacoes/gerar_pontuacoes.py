"""Gera a tabela de pontuações e o ranking provisório a partir da coleta."""

import argparse
from datetime import date
import re
import unicodedata
import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd
from openpyxl.styles import Alignment

PASTA = Path(__file__).resolve().parent
CSV_PADRAO = PASTA / "data" / "agentes_2026_jul_dez_ate_28.csv"
EXCEL_PADRAO = PASTA / "ranking_pontuacoes.xlsx"
FUSO = "America/Sao_Paulo"
JORNADAS_DIURNAS = {"PRISCYLLA AZEVEDO": (7, 16), "CLOVIS SILVA": (8, 17)}
NOTA_MAXIMA = 10
METAS_AGILIDADE_SEGUNDOS = {"Diurno": 6, "Noturno": 5}
DESCONTO_AGILIDADE_POR_SEGUNDO = 2
TOLERANCIA_LOGIN_MINUTOS = 5
BANCO_PADRAO = PASTA / "data" / "notas_painel.sqlite3"
ALTERACAO_JORNADA = pd.Timestamp("2026-12-16").date()
EXCESSO_PARA_ZERAR_PLANTAO_MINUTOS = 60


def jornada_especial(agente):
    nome = chave_alfabetica(agente)
    if nome.startswith("PRYSCILLA "):
        nome = nome.replace("PRYSCILLA ", "PRISCYLLA ", 1)
    return JORNADAS_DIURNAS.get(nome)


def chave_alfabetica(nome: str) -> str:
    normalizado = unicodedata.normalize("NFKD", nome)
    return "".join(
        letra for letra in normalizado if not unicodedata.combining(letra)
    ).upper()


def colaboradora_desligada(nome: str) -> bool:
    return chave_alfabetica(nome).split()[:1] == ["ADNA"]


def excluir_agente(nome: str) -> bool:
    chave = chave_alfabetica(nome)
    return colaboradora_desligada(nome) or bool(re.fullmatch(r"VANIA(?:\s+.*)?|TREINAMENTO(?:\s*[12])?", chave))


def ler_csv(caminho: Path) -> pd.DataFrame:
    dados = pd.read_csv(caminho, sep=";", encoding="utf-8-sig", dtype="string")
    dados["agente"] = dados["agente"].str.split().str.join(" ")
    if dados["agente"].isna().any() or dados["agente"].eq("").any():
        raise ValueError("O CSV contém registros sem agente.")
    return dados.loc[~dados["agente"].map(excluir_agente)].copy()


def obter_periodo_utc(dados: pd.DataFrame) -> tuple[pd.Timestamp, pd.Timestamp]:
    periodos = dados[["periodo_inicio_utc", "periodo_fim_utc"]].drop_duplicates()
    if len(periodos) != 1:
        raise ValueError("O ranking exige um único período de coleta no CSV.")
    inicio, fim = pd.to_datetime(periodos.iloc[0], utc=True)
    if pd.isna(inicio) or pd.isna(fim) or inicio >= fim:
        raise ValueError("O CSV contém um período de coleta inválido.")
    return inicio, fim


def obter_resumos(dados: pd.DataFrame) -> pd.DataFrame:
    colunas = [
        "ligacoes_concluidas",
        "tentativas_nao_atendidas",
        "tempo_medio_espera",
        "tempo_medio_ligacao",
    ]
    resumos = dados.loc[dados["tipo_registro"].eq("resumo"), ["agente", *colunas]]
    resumos = resumos.set_index("agente", verify_integrity=True)
    if set(resumos.index) != set(dados["agente"]):
        raise ValueError("Há agentes sem registro de resumo.")
    return resumos.apply(pd.to_numeric)


def unir_intervalos(inicios, fins, periodo):
    """Recorta no período e une intervalos sobrepostos, inclusive duplicatas."""
    unidos = []
    for inicio, fim in sorted(zip(inicios, fins)):
        inicio = max(inicio, periodo[0])
        fim = min(fim, periodo[1])
        if inicio >= fim:
            continue
        if unidos and inicio <= unidos[-1][1]:
            unidos[-1] = (unidos[-1][0], max(fim, unidos[-1][1]))
        else:
            unidos.append((inicio, fim))
    return unidos


def calcular_segundos_em_pausa_durante_sessoes(pausas, sessoes) -> float:
    segundos = 0.0
    indice_sessao = 0
    for inicio_pausa, fim_pausa in pausas:
        while (
            indice_sessao < len(sessoes) and sessoes[indice_sessao][1] <= inicio_pausa
        ):
            indice_sessao += 1
        for inicio_sessao, fim_sessao in sessoes[indice_sessao:]:
            if inicio_sessao >= fim_pausa:
                break
            inicio = max(inicio_sessao, inicio_pausa)
            fim = min(fim_sessao, fim_pausa)
            segundos += (fim - inicio).total_seconds()
    return segundos


def carregar_intervalos_por_agente(dados, tipo, coluna_inicio, coluna_fim, periodo):
    registros = dados.loc[dados["tipo_registro"].eq(tipo)].copy()
    registros[coluna_inicio] = pd.to_datetime(registros[coluna_inicio], utc=True)
    registros[coluna_fim] = pd.to_datetime(registros[coluna_fim], utc=True)
    intervalos = {}
    for agente, grupo in registros.groupby("agente"):
        inicios, fins = grupo[coluna_inicio], grupo[coluna_fim]
        if inicios.isna().any() or fins.isna().any() or (fins < inicios).any():
            raise ValueError(f"Intervalo de {tipo} inválido para {agente}.")
        intervalos[agente] = unir_intervalos(inicios, fins, periodo)
    return intervalos


def calcular_indicadores_de_pausa(
    dados: pd.DataFrame, agentes: pd.Index, periodo
) -> pd.DataFrame:
    sessoes = carregar_intervalos_por_agente(
        dados, "sessao", "login", "logout", periodo
    )
    pausas = carregar_intervalos_por_agente(
        dados, "pausa", "inicio_pausa", "fim_pausa", periodo
    )
    resultados = []
    for agente in agentes:
        sessoes_agente = sessoes.get(agente, [])
        pausas_agente = pausas.get(agente, [])
        segundos_logados = sum(
            (fim - inicio).total_seconds() for inicio, fim in sessoes_agente
        )
        segundos_em_pausa = calcular_segundos_em_pausa_durante_sessoes(
            pausas_agente, sessoes_agente
        )
        segundos_pausa_registrada = sum(
            (fim - inicio).total_seconds() for inicio, fim in pausas_agente
        )
        resultados.append(
            {
                "agente": agente,
                "horas_logadas": segundos_logados / 3600,
                "horas_em_pausa_durante_login": segundos_em_pausa / 3600,
                "horas_em_pausa_fora_do_login": (
                    segundos_pausa_registrada - segundos_em_pausa
                )
                / 3600,
                "percentual_logado_em_pausa": (
                    100 * segundos_em_pausa / segundos_logados
                    if segundos_logados
                    else pd.NA
                ),
            }
        )
    return pd.DataFrame(resultados).set_index("agente").astype("Float64").round(2)


MUDANCA_ALMOCO = date(2026, 10, 8)
INICIO_REVEZAMENTO = date(2026, 10, 10)


def sabado_especial(agente, dia):
    return dia.weekday() == 5 and jornada_especial(agente) is not None


def minutos_refeicao(agente, turno, dia):
    if turno == "Noturno":
        return 20
    if sabado_especial(agente, dia) and dia < INICIO_REVEZAMENTO:
        return 0
    return 60 if jornada_especial(agente) and dia < MUDANCA_ALMOCO else 30


def janelas_de_plantao(agente, primeiro_login):
    dia = primeiro_login.normalize()
    for deslocamento in (-1, 0, 1):
        data = dia + pd.Timedelta(days=deslocamento)
        d = data.date()
        inicio, fim = jornada_especial(agente) or (7, 19)
        minutos_fim = 0
        if chave_alfabetica(agente) == "HENRIQUE ALVES" and date(2026, 7, 14) <= d <= date(2026, 8, 1):
            inicio, fim = 11, 23
        elif sabado_especial(agente, d):
            if d < INICIO_REVEZAMENTO:
                inicio, fim = 9, 13
            else:
                # Janelas observadas para agrupar sessões, sem inferir atraso.
                inicio = 8 if d == date(2026, 10, 24) else 7
                fim = inicio + 9
        elif jornada_especial(agente) and d >= ALTERACAO_JORNADA:
            minutos_fim = 24
        yield "Diurno", data + pd.Timedelta(hours=inicio), data + pd.Timedelta(hours=fim, minutes=minutos_fim)
        # A reconexão das 19h durante o apoio pertence ao mesmo plantão.
        yield "Noturno", data + pd.Timedelta(hours=max(19, fim)), data + pd.Timedelta(hours=31)


def identificar_plantao(agente, login, logout):
    def proximidade(janela):
        _, inicio, fim = janela
        sobreposicao = max(pd.Timedelta(0), min(logout, fim) - max(login, inicio))
        return sobreposicao, -abs(login - inicio)

    return max(janelas_de_plantao(agente, login), key=proximidade)


def apurar_plantoes(dados, periodo, tolerancia_minutos=TOLERANCIA_LOGIN_MINUTOS):
    if tolerancia_minutos < 0:
        raise ValueError("A tolerância não pode ser negativa.")
    sessoes = dados.loc[
        dados["tipo_registro"].eq("sessao"), ["agente", "login", "logout"]
    ].copy()
    for coluna in ("login", "logout"):
        sessoes[coluna] = pd.to_datetime(sessoes[coluna], utc=True).dt.tz_convert(FUSO)

    registros = {}
    for agente, login, logout in sessoes.itertuples(index=False, name=None):
        if pd.isna(login) or pd.isna(logout) or logout < login:
            raise ValueError(f"Sessão inválida para {agente}.")
        if logout == login or login >= periodo[1] or logout <= periodo[0]:
            continue
        turno, inicio, fim = identificar_plantao(agente, login, logout)
        if inicio < periodo[0] or inicio > periodo[1] or min(logout, fim) <= max(login, inicio):
            continue
        registros.setdefault((agente, turno, inicio, fim), []).append((login, logout))

    colunas = [
        "agente",
        "turno",
        "inicio_previsto",
        "fim_previsto",
        "primeiro_login",
        "minutos_atraso",
        "pontual",
        "pontos_pontualidade_plantao",
        "horas_logadas_no_plantao",
        "avaliavel_pausas",
    ]
    linhas = []
    for (agente, turno, inicio, fim), intervalos in registros.items():
        primeiro_login = min(login for login, _ in intervalos)
        unidos = unir_intervalos(*zip(*intervalos), (inicio, min(fim, periodo[1])))
        duracao = sum(
            (fim_sessao - inicio_sessao).total_seconds()
            for inicio_sessao, fim_sessao in unidos
        )
        minutos_atraso = max(0, (primeiro_login - inicio).total_seconds() / 60)
        # Sessões muito curtas ou recortadas no fim podem representar só parte do plantão.
        cobertura = (
            fim <= periodo[1] + pd.Timedelta(milliseconds=1)
            and duracao >= (fim - inicio).total_seconds() / 2
        )
        entrada_incerta = (turno == "Diurno" and sabado_especial(agente, inicio.date())
                            and inicio.date() >= INICIO_REVEZAMENTO)
        avaliavel = cobertura and not entrada_incerta
        excesso = max(0, minutos_atraso - tolerancia_minutos)
        nota_plantao = NOTA_MAXIMA * max(0, 1 - excesso / EXCESSO_PARA_ZERAR_PLANTAO_MINUTOS)
        linhas.append(
            [
                agente,
                turno,
                inicio.tz_localize(None),
                fim.tz_localize(None),
                primeiro_login.tz_localize(None),
                round(minutos_atraso, 2) if avaliavel else pd.NA,
                minutos_atraso <= tolerancia_minutos if avaliavel else pd.NA,
                nota_plantao if avaliavel else pd.NA,
                round(duracao / 3600, 2),
                cobertura,
            ]
        )
    return (
        pd.DataFrame(linhas, columns=colunas)
        .astype({"pontual": "boolean", "inicio_previsto": "datetime64[ns]"})
        .sort_values(
            ["agente", "inicio_previsto"],
            key=lambda valores: (
                valores.map(chave_alfabetica) if valores.name == "agente" else valores
            ),
        )
        .reset_index(drop=True)
    )


def campanha_assiduidade(periodo):
    inicio, fim = (data.tz_convert(FUSO) for data in periodo)
    if inicio.date().isoformat() == "2026-07-01" and fim.year == 2026 and fim.month in (11, 12):
        return "2026-07-01/2026-12-31"
    return "/".join(data.isoformat() for data in periodo)


def calcular_assiduidade(faltas):
    if faltas is None:
        return None
    if type(faltas) is not int or not 0 <= faltas <= 365:
        raise ValueError("Informe uma quantidade inteira de faltas entre 0 e 365.")
    return max(0, NOTA_MAXIMA - 2 * faltas)


def ler_faltas(banco, periodo):
    if not Path(banco).exists():
        return {}
    with closing(sqlite3.connect(banco)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='faltas'").fetchone():
            return {}
        return dict(db.execute("SELECT agente, quantidade FROM faltas WHERE campanha=?",
                               (campanha_assiduidade(periodo),)))


def calcular_pontualidade(avaliados):
    total = len(avaliados)
    pontuais = int(avaliados["pontual"].sum())
    atrasos = total - pontuais
    margem = (total + 19) // 20  # 5% arredondados para cima
    excedentes = max(0, atrasos - margem)
    frequencia = 10 * (1 - excedentes / total) if total else pd.NA
    gravidade = avaliados["pontos_pontualidade_plantao"].mean() if total else pd.NA
    return {
        "plantoes_avaliados_pontualidade": total,
        "plantoes_pontuais": pontuais,
        "atrasos_registrados": atrasos,
        "margem_atrasos": margem,
        "atrasos_excedentes": excedentes,
        "nota_frequencia_pontualidade": round(frequencia, 2) if total else pd.NA,
        "nota_gravidade_atrasos": round(gravidade, 2) if total else pd.NA,
        "pontos_pontualidade": 0.60 * frequencia + 0.40 * gravidade,
    }


def resumir_plantoes(plantoes, agentes, periodo, banco=BANCO_PADRAO):
    faltas = ler_faltas(banco, periodo)
    resultados = []
    for agente in agentes:
        registros = plantoes.loc[plantoes["agente"].eq(agente)]
        dias_diurnos = int(registros["turno"].eq("Diurno").sum())
        dias_noturnos = int(registros["turno"].eq("Noturno").sum())
        classificados = dias_diurnos != dias_noturnos
        turno = (
            ("Diurno" if dias_diurnos > dias_noturnos else "Noturno")
            if classificados
            else pd.NA
        )
        avaliados = registros.loc[registros["turno"].eq(turno).fillna(False)].dropna(
            subset=["pontual", "pontos_pontualidade_plantao"]
        )
        resultados.append(
            {
                "agente": agente,
                "turno_premiacao": turno,
                "faltas_injustificadas": faltas.get(agente),
                "pontos_assiduidade": calcular_assiduidade(faltas.get(agente)),
                "dias_trabalhados_registrados": registros["inicio_previsto"]
                .dt.normalize()
                .nunique(),
                "plantoes_diurnos_registrados": dias_diurnos,
                "plantoes_noturnos_registrados": dias_noturnos,
                **calcular_pontualidade(avaliados),
            }
        )
    return pd.DataFrame(resultados).set_index("agente")


def calcular_pontos_agilidade(resumos, turnos):
    espera = resumos["tempo_medio_espera"]
    espera = espera.where(espera.gt(0) & espera.lt(float("inf")))
    meta = turnos.map(METAS_AGILIDADE_SEGUNDOS).astype("Float64")
    excesso = (espera - meta).clip(lower=0)
    return (NOTA_MAXIMA - excesso * DESCONTO_AGILIDADE_POR_SEGUNDO).clip(lower=0)


def tipo_pausa_pontuada(motivo):
    nome = re.sub(r"[^A-Z0-9]", "", chave_alfabetica(str(motivo)))
    return {
        "PAUSA10": "curta", "PAUSA10MIN": "curta",
        "PAUSAREFEICAO": "refeicao", "REFEICAO": "refeicao", "REFEIO30": "refeicao",
        "PAUSANOTURNA": "noturna", "NOTURNA": "noturna", "PAUSANOTURNA45": "noturna",
        "PAUSAOPERACIONAL": "operacional", "OPERACIONAL": "operacional",
    }.get(nome)


def calcular_cumprimento_pausas(dados, periodo, plantoes, turnos):
    colunas = ["agente", "inicio_pausa", "fim_pausa", "motivo_pausa"]
    pausas = dados.loc[dados["tipo_registro"].eq("pausa"), colunas].copy()
    pausas["tipo"] = pausas["motivo_pausa"].map(tipo_pausa_pontuada)
    pausas = pausas.loc[pausas["tipo"].isin(("curta", "refeicao", "noturna"))]
    for coluna in ("inicio_pausa", "fim_pausa"):
        pausas[coluna] = pd.to_datetime(pausas[coluna], utc=True)
    pausas = pausas.drop_duplicates(["agente", "inicio_pausa", "fim_pausa", "tipo"])
    pausas = pausas.sort_values("inicio_pausa")
    avaliados = {}
    for agente, turno, inicio, fim, cobertura in plantoes[
        ["agente", "turno", "inicio_previsto", "fim_previsto", "avaliavel_pausas"]
    ].itertuples(index=False, name=None):
        turno_premiacao = turnos.loc[agente]
        if pd.isna(turno_premiacao) or turno != turno_premiacao or not cobertura:
            continue
        inicio, fim = inicio.tz_localize(FUSO), fim.tz_localize(FUSO)
        if fim <= periodo[1] + pd.Timedelta(milliseconds=1):
            avaliados[(agente, inicio)] = dict(
                excesso=0,
                curtas=0,
                segundos=0,
                pausa_s_disponibilidade=0,
                pausa_s_operacional=0,
                horas=(fim-inicio).total_seconds()/3600,
            )

    pausas_unicas_usadas = set()
    for agente, inicio, fim, _, tipo in pausas.itertuples(index=False, name=None):
        if pd.isna(inicio) or pd.isna(fim) or inicio >= fim:
            continue
        login = inicio.tz_convert(FUSO)
        turno, inicio_plantao, fim_plantao = identificar_plantao(
            agente, login, login + pd.Timedelta(milliseconds=1)
        )
        chave = (agente, inicio_plantao)
        if chave not in avaliados or not inicio_plantao <= login < fim_plantao:
            continue
        # Pausa 10 só existe no diurno; registros com esse motivo no noturno não pontuam.
        if turno == "Noturno" and tipo == "curta":
            continue
        registro = avaliados[chave]
        segundos = (min(fim, periodo[1]) - inicio).total_seconds()
        refeicao = minutos_refeicao(agente, turno, inicio_plantao.date())
        if tipo == "refeicao" and not refeicao:
            continue
        limites = {"curta": 10, "refeicao": refeicao, "noturna": 60 if turno == "Noturno" else 0}
        limite = limites[tipo]
        if tipo == "curta":
            registro["curtas"] += 1
            registro["segundos"] += min(segundos, 11 * 60)
        else:
            chave_tipo = (*chave, tipo)
            if chave_tipo in pausas_unicas_usadas:
                limite = 0
            pausas_unicas_usadas.add(chave_tipo)
        permitido = (limite + 1) * 60 if limite else 0
        registro["excesso"] += max(0, segundos - permitido) / 60

    pausas_disponibilidade = dados.loc[
        dados["tipo_registro"].eq("pausa"), colunas
    ].copy()
    pausas_disponibilidade["tipo"] = pausas_disponibilidade["motivo_pausa"].map(
        tipo_pausa_pontuada
    )
    pausas_disponibilidade = pausas_disponibilidade.loc[
        pausas_disponibilidade["tipo"].ne("refeicao").fillna(True)
    ]
    for coluna in ("inicio_pausa", "fim_pausa"):
        pausas_disponibilidade[coluna] = pd.to_datetime(
            pausas_disponibilidade[coluna], utc=True
        )
    pausas_disponibilidade = pausas_disponibilidade.drop_duplicates(
        ["agente", "inicio_pausa", "fim_pausa"]
    ).sort_values("inicio_pausa")
    for agente, inicio, fim, _, tipo in pausas_disponibilidade.itertuples(
        index=False, name=None
    ):
        if pd.isna(inicio) or pd.isna(fim) or inicio >= fim:
            continue
        login = inicio.tz_convert(FUSO)
        _, inicio_plantao, fim_plantao = identificar_plantao(
            agente, login, login + pd.Timedelta(milliseconds=1)
        )
        chave = (agente, inicio_plantao)
        if chave not in avaliados or not inicio_plantao <= login < fim_plantao:
            continue
        segundos = (min(fim, periodo[1]) - inicio).total_seconds()
        avaliados[chave]["pausa_s_disponibilidade"] += segundos
        if isinstance(tipo, str) and tipo == "operacional":
            avaliados[chave]["pausa_s_operacional"] += segundos

    linhas = []
    for (agente, inicio), r in avaliados.items():
        excepcional = r["curtas"] >= 3 and r["segundos"] > 20 * 60
        duracao = max(0, NOTA_MAXIMA - r["excesso"] / (r["horas"] / 2))
        franquia = 80 if turnos.loc[agente] == "Noturno" else 20 + minutos_refeicao(agente, "Diurno", inicio.date())
        linhas.append((agente, r["excesso"], duracao, int(excepcional), r["horas"],
                       r["pausa_s_disponibilidade"] / 60, franquia,
                       r["pausa_s_operacional"] / 60))
    base = pd.DataFrame(linhas, columns=["agente", "excesso", "duracao", "excepcional",
                                         "horas", "pausa_min", "franquia", "pausa_operacional_min"])
    resultado = base.groupby("agente").agg(
        plantoes_avaliados_pausas=("excesso", "size"),
        minutos_excedentes_pausas=("excesso", "sum"),
        media_minutos_excedentes_pausa=("excesso", "mean"),
        nota_duracao_pausas=("duracao", "mean"),
        dias_excepcionais=("excepcional", "sum"),
        horas_previstas_avaliadas=("horas", "sum"),
        minutos_pausas_avaliadas=("pausa_min", "sum"),
        minutos_pausas_operacionais=("pausa_operacional_min", "sum"),
        franquia_acumulada_minutos=("franquia", "sum"),
    ).astype("Float64").reindex(turnos.index)
    n = resultado["plantoes_avaliados_pausas"]
    margem = resultado["margem_pausas"] = (n + 19) // 20
    extras = (resultado["dias_excepcionais"] - margem).clip(lower=0)
    frequencia = (10 - 50 * extras / n).clip(lower=0)
    diurno = turnos.eq("Diurno")
    resultado["nota_frequencia_pausas"] = frequencia.where(diurno)
    duracao = resultado["nota_duracao_pausas"]
    resultado["pontos_cumprimento_pausas"] = duracao.where(~diurno, .8 * duracao + .2 * frequencia)
    return resultado


def calcular_disponibilidade(resumos, pausas, turnos):
    atendidas = resumos["ligacoes_concluidas"].astype("Float64")
    perdidas = resumos["tentativas_nao_atendidas"].astype("Float64")
    total = atendidas + perdidas
    taxa = 100 * atendidas / total.where((total > 0) & (atendidas >= 0) & (perdidas >= 0))
    nota_atendimento = (10 - (98 - taxa) * 0.5).clip(0, 10)
    # A franquia compensa os dias entre si, ao contrário do critério de pausas.
    desconto_operacional = pausas["minutos_pausas_operacionais"].where(turnos.eq("Noturno"), 0).fillna(0)
    minutos_comparacao = (pausas["minutos_pausas_avaliadas"] - desconto_operacional).clip(lower=0)
    excesso = (minutos_comparacao - pausas["franquia_acumulada_minutos"]).clip(lower=0)
    previstas = pausas["horas_previstas_avaliadas"]
    percentual = 100 * excesso / (60 * previstas.where(previstas > 0))
    return pd.DataFrame({
        "taxa_atendimento_percentual": taxa,
        "nota_taxa_atendimento": nota_atendimento,
        "horas_improdutivas": excesso / 60,
        "percentual_improdutivo": percentual,
        "minutos_pausas_comparacao": minutos_comparacao,
    }).round(2)


def calcular_nota_horas_improdutivas(minutos_pausas, turnos, plantoes_avaliados=None):
    """Compara a média de pausas improdutivas por plantão dentro de cada turno."""
    if plantoes_avaliados is None:
        plantoes_avaliados = pd.Series(1, index=minutos_pausas.index, dtype="Float64")
    medias = minutos_pausas / plantoes_avaliados.where(plantoes_avaliados > 0)
    notas = pd.Series(pd.NA, index=minutos_pausas.index, dtype="Float64")
    turnos_validos = turnos.dropna()
    for turno in turnos_validos.unique():
        indices_turno = turnos.index[turnos.eq(turno).fillna(False)]
        valores = medias.loc[indices_turno].dropna()
        if valores.empty:
            continue
        if len(valores) == 1:
            notas.loc[valores.index] = 10.0
        else:
            posicoes = valores.rank(method="average", ascending=True)
            notas.loc[valores.index] = (10 * (len(valores) - posicoes) / (len(valores) - 1)).round(2)
    return notas


def montar_dataframe_pontuacoes(dados, periodo, plantoes, banco=BANCO_PADRAO):
    resumos = obter_resumos(dados)
    jornadas = resumir_plantoes(plantoes, resumos.index, periodo, banco)
    turnos = jornadas["turno_premiacao"]
    agilidade = calcular_pontos_agilidade(resumos, turnos)
    pontualidade = jornadas["pontos_pontualidade"].astype("Float64")
    assiduidade = jornadas["pontos_assiduidade"].astype("Float64")
    pausas = calcular_cumprimento_pausas(dados, periodo, plantoes, turnos)
    disponibilidade = calcular_disponibilidade(resumos, pausas, turnos)
    disponibilidade["nota_horas_improdutivas"] = calcular_nota_horas_improdutivas(
        disponibilidade["minutos_pausas_comparacao"], turnos,
        pausas["plantoes_avaliados_pausas"],
    )
    pausas = pausas.round(2)
    criterios = pd.DataFrame({"taxa_atendimento": disponibilidade["nota_taxa_atendimento"],
                              "horas_improdutivas": disponibilidade["nota_horas_improdutivas"],
                              "pausas": pausas["pontos_cumprimento_pausas"],"agilidade": agilidade.round(2), "pontualidade": pontualidade.round(2),
                              "assiduidade": assiduidade.round(2)})
    nota_provisoria = pd.Series(pd.NA, index=turnos.index, dtype="Float64")
    for _, grupo in criterios.groupby(turnos):
        completas = grupo.dropna(axis=1)
        if len(completas.columns):
            nota_provisoria.loc[grupo.index] = completas.mean(axis=1).round(2)
    tabela = pd.DataFrame(
        {
            "turno_premiacao": turnos,
            "posicao_provisoria_no_turno": nota_provisoria.groupby(turnos)
            .rank(method="min", ascending=False)
            .astype("Int64"),
            "nota_provisoria": nota_provisoria,
            "pontos_qualidade_e_procedimentos": pd.NA,
            "pontos_agilidade": agilidade.round(2),
            "pontos_taxa_atendimento": criterios["taxa_atendimento"],
            "pontos_horas_improdutivas": criterios["horas_improdutivas"],
            "pontos_cumprimento_pausas": pausas["pontos_cumprimento_pausas"],
            "pontos_pontualidade": pontualidade.round(2),
            "pontos_assiduidade": assiduidade.round(2),
        }
    )
    indicadores = calcular_indicadores_de_pausa(dados, resumos.index, periodo)
    return (
        tabela.join(jornadas.drop(columns=["turno_premiacao", "pontos_pontualidade", "pontos_assiduidade"]))
        .join(resumos)
        .join(indicadores)
        .join(disponibilidade)
        .join(pausas.drop(columns="pontos_cumprimento_pausas"))
        .reset_index()
        .sort_values("agente", key=lambda nomes: nomes.map(chave_alfabetica))
        .reset_index(drop=True)
    )


def gerar_dataframe_pontuacoes(
    caminho_csv: Path = CSV_PADRAO, tolerancia_minutos: int = TOLERANCIA_LOGIN_MINUTOS
) -> pd.DataFrame:
    dados = ler_csv(caminho_csv)
    periodo = obter_periodo_utc(dados)
    plantoes = apurar_plantoes(dados, periodo, tolerancia_minutos)
    return montar_dataframe_pontuacoes(dados, periodo, plantoes)


def criar_metodologia(tolerancia_minutos) -> pd.DataFrame:
    return pd.DataFrame(
        [
            (
                "Turno de premiação",
                "Turno com mais plantões registrados no período. Em caso de empate, a classificação fica pendente. "
                "Cada sessão é atribuída à janela com maior sobreposição; os registros do mesmo plantão são agrupados.",
            ),
            (
                "Jornadas de referência",
                "Horário de São Paulo. Diurno das 07h às 19h. Noturno das 19h às 07h do dia seguinte. "
                "Priscylla das 07h às 16h e Clovis das 08h às 17h. Desde 16/12/2026, saídas às 16h24 e 17h24.",
            ),
            (
                "Exceções de jornada",
                "Apoio diurno de 14/07 a 01/08/2026 das 11h às 23h, incluindo a reconexão das 19h. "
                "Jornadas especiais aos sábados das 09h às 13h até 03/10. A partir de 10/10, revezamento com janela de 9h "
                "incluindo intervalo. Sem horário confirmado, esses sábados ficam fora da pontualidade.",
            ),
            (
                "Dias trabalhados",
                "Datas distintas de início dos plantões observados. A madrugada do noturno pertence à data do início. "
                "Férias, folgas e faltas exigem a escala oficial para classificação.",
            ),
            (
                "Pontualidade",
                f"Primeiro login por plantão do turno predominante. Tolerância de {tolerancia_minutos} minuto(s). "
                "Exige cobertura mínima de 50% e fim previsto dentro do período. Frequência (60%): "
                "margem de 5% dos plantões avaliados, arredondada para cima. Nota 10 × (1 − atrasos acima da margem / plantões avaliados). "
                "Gravidade (40%): média de todos os plantões avaliados, inclusive atrasos dentro da margem. "
                "Cada plantão começa com 10 e perde 1 ponto a cada 6 minutos além da tolerância, proporcionalmente, até zero.",
            ),
            (
                "Agilidade",
                f"Tempo médio do início do toque até o atendimento. Nota 10 até {METAS_AGILIDADE_SEGUNDOS['Diurno']} s "
                f"no diurno e {METAS_AGILIDADE_SEGUNDOS['Noturno']} s no noturno. Desconto proporcional de "
                f"{DESCONTO_AGILIDADE_POR_SEGUNDO} pontos por segundo excedente, até zero. "
                "A espera do CSV agrega os dois turnos quando o agente atuou em ambos.",
            ),
            (
                "Nota provisória",
                "Média simples dos critérios preenchidos para todos no turno. A posição compara notas dentro do turno. "
                "Empates compartilham a posição. Os demais critérios ficam pendentes e usam a mesma escala de 0 a 10 quando definidos.",
            ),
            (
                "Qualidade e procedimentos",
                "Pendente de avaliação das chamadas e dos procedimentos.",
            ),
            (
                "Volume de atendimento",
                "Comparamos operadores do mesmo turno em duas medidas: chamadas atendidas (mais é melhor) e chamadas perdidas (menos é melhor). "
                "Cada medida é convertida para uma nota de 0 a 10 pela posição entre o menor e o maior volume do turno. "
                "A nota final combina as duas notas pelos pesos configurados; sem contagens válidas, fica pendente.",
            ),
            (
                "Horas improdutivas",
                "Somamos as pausas contabilizadas, exceto refeição e, no noturno, pausas operacionais; dividimos pelos plantões avaliados. "
                "A nota compara a média por plantão entre pessoas do mesmo turno e distribui notas de 10 a 0 conforme a posição. "
                "Empates dividem as posições; sem plantões avaliáveis, a nota fica pendente.",
            ),
            (
                "Franquia e excesso de pausas",
                "Somam-se todas as pausas registradas nos plantões avaliados, exceto as de refeição. Franquia acumulada de 50 min por plantão diurno, "
                "nas jornadas especiais 20 min mais a refeição aplicável e 80 min por plantão noturno. "
                "O total que exceder a franquia é convertido em quantidade de horas improdutivas; essa quantidade é comparada dentro do turno.",
            ),
            (
                "Cumprimento das pausas",
                "Turno predominante e pelo menos metade da jornada registrada. Pausa 10 somente no diurno, "
                "primeira refeição de 30 min (dia), 20 min (noite) ou 60 min (jornada especial até 07/10/2026, depois 30 min, mudança estimada). Sábado de 4h sem avaliação de refeição. Primeira pausa noturna de 60 min à noite. "
                "Tolerância de 1 min por pausa permitida. Repetições de refeição ou pausa noturna e pausa noturna diurna contam integralmente. "
                "Banheiro, Pausa 2 e operacional ficam fora.",
            ),
            (
                "Duração das pausas",
                "Média das notas por plantão. De 10 até zero, desconto de 1 ponto a cada 6 min excedentes em 12h ou 4,5 min em 9h e 2 min em 4h. "
                "Vale 100% no noturno e 80% no diurno.",
            ),
            (
                "Frequência das pausas",
                "20% no diurno. Plantão diurno excepcional com 3 ou mais Pausas 10 somando mais de 20 min, computando até 11 min por pausa. "
                "Margem de 5% dos plantões avaliados arredondada para cima. Nota de 10 menos 50 vezes a fração de plantões acima da margem, com piso zero.",
            ),
            (
                "Assiduidade",
                "Nota 10 menos 2 pontos por falta injustificada confirmada pela administração na campanha, com mínimo zero. "
                "Férias, folgas e ausências justificadas ficam fora. Sem confirmação, a nota fica pendente.",
            ),
            (
                "Tentativas não atendidas",
                "Cada RINGNOANSWER representa uma tentativa que passou ao próximo operador. A taxa considera oportunidades individuais.",
            ),
            (
                "Exclusões",
                "Registros de ADNA, nomes iniciados por Vânia e os registros Treinamento, Treinamento 1 "
                "e Treinamento 2 foram excluídos antes dos cálculos. Colaboradores desligados são omitidos do painel e das pontuações.",
            ),
        ],
        columns=["criterio", "regra"],
    )


def exportar_excel(tabela, caminho_excel, plantoes, tolerancia_minutos) -> None:
    with pd.ExcelWriter(caminho_excel, engine="openpyxl") as writer:
        tabela.to_excel(writer, sheet_name="Ranking e pontuacoes", index=False)
        for turno in ("Diurno", "Noturno"):
            tabela.loc[tabela["turno_premiacao"].eq(turno)].to_excel(
                writer, sheet_name=turno, index=False
            )
        plantoes.to_excel(writer, sheet_name="Plantoes registrados", index=False)
        criar_metodologia(tolerancia_minutos).to_excel(
            writer, sheet_name="Metodologia", index=False
        )
        for nome in (
            "Ranking e pontuacoes",
            "Diurno",
            "Noturno",
            "Plantoes registrados",
        ):
            aba = writer.sheets[nome]
            aba.freeze_panes = "C2"
            aba.auto_filter.ref = aba.dimensions
            for coluna in aba.columns:
                largura = max(len(str(celula.value)) for celula in coluna) + 2
                aba.column_dimensions[coluna[0].column_letter].width = largura

        metodologia = writer.sheets["Metodologia"]
        metodologia.column_dimensions["A"].width = 29
        metodologia.column_dimensions["B"].width = 95
        for linha in range(2, metodologia.max_row + 1):
            metodologia[f"B{linha}"].alignment = Alignment(
                wrap_text=True, vertical="center"
            )
            metodologia.row_dimensions[linha].height = 100


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=CSV_PADRAO)
    parser.add_argument("--banco", type=Path, default=BANCO_PADRAO)
    parser.add_argument("--excel", type=Path, default=EXCEL_PADRAO)
    parser.add_argument("--tolerancia-minutos", type=int, default=TOLERANCIA_LOGIN_MINUTOS)
    args = parser.parse_args()
    dados = ler_csv(args.csv)
    periodo = obter_periodo_utc(dados)
    plantoes = apurar_plantoes(dados, periodo, args.tolerancia_minutos)
    tabela = montar_dataframe_pontuacoes(dados, periodo, plantoes, args.banco)
    exportar_excel(tabela, args.excel, plantoes, args.tolerancia_minutos)
    print(f"{len(tabela)} agentes. Excel gerado em {args.excel}")


if __name__ == "__main__":
    main()
