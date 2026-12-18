"""Gera a tabela de pontuações e o ranking provisório a partir da coleta."""

import argparse
import re
import unicodedata
from itertools import groupby
from pathlib import Path

import pandas as pd
from openpyxl.styles import Alignment

PASTA = Path(__file__).resolve().parent
CSV_PADRAO = PASTA / "data" / "agentes_2026_jul_nov.csv"
EXCEL_PADRAO = PASTA / "ranking_pontuacoes.xlsx"
FUSO = "America/Sao_Paulo"
JORNADAS_DIURNAS = {"PRISCYLLA AZEVEDO": (7, 16), "CLOVIS SILVA": (8, 17)}
NOTA_MAXIMA = 10
TOLERANCIA_LOGIN_MINUTOS = 5
LIMITE_FALTAS_CONSECUTIVAS = 5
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


def janelas_de_plantao(agente, primeiro_login):
    inicio_diurno, fim_diurno = jornada_especial(agente) or (7, 19)
    dia = primeiro_login.normalize()
    for deslocamento in (-1, 0, 1):
        data = dia + pd.Timedelta(days=deslocamento)
        minutos_fim = 24 if jornada_especial(agente) and data.date() >= ALTERACAO_JORNADA else 0
        yield (
            "Diurno",
            data + pd.Timedelta(hours=inicio_diurno),
            data + pd.Timedelta(hours=fim_diurno, minutes=minutos_fim),
        )
        yield "Noturno", data + pd.Timedelta(hours=19), data + pd.Timedelta(hours=31)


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
        avaliavel = (
            fim <= periodo[1] + pd.Timedelta(milliseconds=1)
            and duracao >= (fim - inicio).total_seconds() / 2
        )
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


def estimar_ferias(esperados, observados):
    """Agrupa ausências pela sequência de plantões, pulando as folgas da escala."""
    blocos = []
    for sem_login, dias in groupby(sorted(esperados), key=lambda dia: dia not in observados):
        if sem_login:
            bloco = list(dias)
            if len(bloco) > LIMITE_FALTAS_CONSECUTIVAS:
                blocos.append(bloco)
    return blocos


def calcular_assiduidade(agente, registros, turno, periodo):
    """Estima a escala no intervalo observado e conta dias com registro esperado."""
    observados = set(registros["inicio_previsto"].dt.normalize())
    if not observados:
        return pd.NA, pd.NA, pd.NA, pd.NA, pd.NA
    datas = pd.date_range(min(observados), max(observados), freq="D")
    especial = jornada_especial(agente)
    if especial:
        esperados = {dia for dia in datas if dia.dayofweek < 5}
        hora = especial[0]
    elif pd.notna(turno):
        # Usar dias corridos mantém a alternância nas viradas de mês.
        contagem = {paridade: sum(dia.date().toordinal() % 2 == paridade for dia in observados)
                    for paridade in (0, 1)}
        fases = [fase for fase, qtd in contagem.items() if qtd == max(contagem.values())]
        if len(fases) != 1:
            return pd.NA, pd.NA, pd.NA, pd.NA, pd.NA
        esperados = {dia for dia in datas if dia.date().toordinal() % 2 == fases[0]}
        hora = 7 if turno == "Diurno" else 19
    else:
        return pd.NA, pd.NA, pd.NA, pd.NA, pd.NA
    limite = periodo[1] + pd.Timedelta(milliseconds=1)
    esperados = {
        dia for dia in esperados
        if any(inicio.hour == hora and inicio >= periodo[0] and fim <= limite
               for _, inicio, fim in janelas_de_plantao(agente, dia.tz_localize(FUSO))
               if inicio.date() == dia.date())
    }
    if not esperados:
        return pd.NA, pd.NA, pd.NA, pd.NA, pd.NA
    presentes = len(esperados & observados)
    ferias = estimar_ferias(esperados, observados)
    dias_ferias = sum(len(bloco) for bloco in ferias)
    previstos_validos = len(esperados) - dias_ferias
    periodos_ferias = ", ".join(
        f"{bloco[0]:%d/%m/%Y} a {bloco[-1]:%d/%m/%Y}" for bloco in ferias
    )
    nota = NOTA_MAXIMA * presentes / previstos_validos if previstos_validos else pd.NA
    return previstos_validos, previstos_validos - presentes, dias_ferias, periodos_ferias, nota


def resumir_plantoes(plantoes, agentes, periodo):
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
        do_turno = registros.loc[
            registros["turno"].eq(turno).fillna(False), "pontual"
        ].dropna()
        notas_plantao = registros.loc[
            registros["turno"].eq(turno).fillna(False), "pontos_pontualidade_plantao"
        ].dropna()
        previstos, sem_registro, dias_ferias, periodos_ferias, assiduidade = calcular_assiduidade(
            agente, registros, turno, periodo
        )
        resultados.append(
            {
                "agente": agente,
                "turno_premiacao": turno,
                "dias_previstos_estimados": previstos,
                "dias_previstos_sem_registro": sem_registro,
                "dias_ferias_presumidas": dias_ferias,
                "periodos_ferias_presumidas": periodos_ferias,
                "pontos_assiduidade": assiduidade,
                "dias_trabalhados_registrados": registros["inicio_previsto"]
                .dt.normalize()
                .nunique(),
                "plantoes_diurnos_registrados": dias_diurnos,
                "plantoes_noturnos_registrados": dias_noturnos,
                "plantoes_avaliados_pontualidade": len(do_turno),
                "plantoes_pontuais": int(do_turno.sum()),
                "pontos_pontualidade": notas_plantao.mean()
                if len(do_turno)
                else pd.NA,
            }
        )
    return pd.DataFrame(resultados).set_index("agente")


def calcular_pontos_agilidade(resumos, turnos):
    espera = resumos["tempo_medio_espera"]
    espera = espera.where(espera.gt(0) & espera.lt(float("inf")))
    referencia = espera.groupby(turnos).transform("min")
    return (NOTA_MAXIMA * referencia / espera).astype("Float64")


def tipo_pausa_pontuada(motivo):
    nome = re.sub(r"[^A-Z0-9]", "", chave_alfabetica(str(motivo)))
    return {
        "PAUSA10": "curta", "PAUSA10MIN": "curta",
        "PAUSAREFEICAO": "refeicao", "REFEICAO": "refeicao",
        "PAUSANOTURNA": "noturna", "NOTURNA": "noturna",
    }.get(nome)


def calcular_cumprimento_pausas(dados, periodo, plantoes, turnos):
    colunas = ["agente", "inicio_pausa", "fim_pausa", "motivo_pausa"]
    pausas = dados.loc[dados["tipo_registro"].eq("pausa"), colunas].copy()
    pausas["tipo"] = pausas["motivo_pausa"].map(tipo_pausa_pontuada)
    pausas = pausas.dropna(subset=["tipo"])
    for coluna in ("inicio_pausa", "fim_pausa"):
        pausas[coluna] = pd.to_datetime(pausas[coluna], utc=True)
    pausas = pausas.drop_duplicates(["agente", "inicio_pausa", "fim_pausa", "tipo"])
    pausas = pausas.sort_values("inicio_pausa")
    nomes = ["plantoes_avaliados_pausas", "minutos_excedentes_pausas",
             "media_minutos_excedentes_pausa", "pontos_cumprimento_pausas"]
    if pausas.empty:
        return pd.DataFrame(pd.NA, index=turnos.index, columns=nomes, dtype="Float64")

    avaliados = {}
    for agente, turno, inicio, fim, horas in plantoes[
        ["agente", "turno", "inicio_previsto", "fim_previsto", "horas_logadas_no_plantao"]
    ].itertuples(index=False, name=None):
        turno_premiacao = turnos.loc[agente]
        if pd.isna(turno_premiacao) or turno != turno_premiacao or horas <= 0:
            continue
        inicio, fim = inicio.tz_localize(FUSO), fim.tz_localize(FUSO)
        if fim <= periodo[1] + pd.Timedelta(milliseconds=1):
            avaliados[(agente, inicio)] = 0.0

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
        minutos = (min(fim, periodo[1]) - inicio).total_seconds() / 60
        limites = {"curta": 10, "refeicao": 20 if turno == "Noturno" else 30,
                   "noturna": 60 if turno == "Noturno" else 0}
        limite = limites[tipo]
        if tipo != "curta":
            chave_tipo = (*chave, tipo)
            if chave_tipo in pausas_unicas_usadas:
                limite = 0
            pausas_unicas_usadas.add(chave_tipo)
        avaliados[chave] += max(0, minutos - limite)

    if not avaliados:
        return pd.DataFrame(pd.NA, index=turnos.index, columns=nomes, dtype="Float64")
    por_plantao = pd.DataFrame(
        [(agente, excesso) for (agente, _), excesso in avaliados.items()],
        columns=["agente", "excesso"],
    )
    por_plantao["nota"] = (NOTA_MAXIMA - por_plantao["excesso"] / 6).clip(lower=0)
    return por_plantao.groupby("agente").agg(
        plantoes_avaliados_pausas=("excesso", "size"),
        minutos_excedentes_pausas=("excesso", "sum"),
        media_minutos_excedentes_pausa=("excesso", "mean"),
        pontos_cumprimento_pausas=("nota", "mean"),
    ).reindex(turnos.index).astype("Float64")


def montar_dataframe_pontuacoes(dados, periodo, plantoes):
    resumos = obter_resumos(dados)
    jornadas = resumir_plantoes(plantoes, resumos.index, periodo)
    turnos = jornadas["turno_premiacao"]
    agilidade = calcular_pontos_agilidade(resumos, turnos)
    pontualidade = jornadas["pontos_pontualidade"].astype("Float64")
    assiduidade = jornadas["pontos_assiduidade"].astype("Float64")
    pausas = calcular_cumprimento_pausas(dados, periodo, plantoes, turnos).round(2)
    criterios = pd.DataFrame({"pausas": pausas["pontos_cumprimento_pausas"],"agilidade": agilidade.round(2), "pontualidade": pontualidade.round(2),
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
            "pontos_horas_improdutivas": pd.NA,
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
                "Dias trabalhados",
                "Datas distintas de início dos plantões observados. A madrugada do noturno pertence à data do início. "
                "Férias, folgas e faltas exigem a escala oficial para classificação.",
            ),
            (
                "Pontualidade",
                f"Primeiro login por plantão do turno predominante. Tolerância de {tolerancia_minutos} minuto(s). "
                "Nota média dos plantões avaliados. Cada plantão começa com 10 e perde 1 ponto a cada 6 minutos além da tolerância, proporcionalmente, até zero. Exige cobertura de pelo menos metade da janela prevista. "
                "Plantões cortados pelo fim do período ficam fora da nota. O login serve como indicador operacional. A referência de cinco minutos vem do art. 58, § 1º, da CLT, que trata do registro de ponto e prevê limite diário de dez minutos.",
            ),
            (
                "Agilidade",
                "Nota de 0 a 10 calculada por 10 × menor espera média positiva do grupo ÷ espera média do agente. "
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
                "Horas improdutivas",
                "Pendente de classificação das atividades. O percentual de pausa "
                "é descritivo e inclui todos os motivos.",
            ),
            (
                "Cumprimento das pausas",
                "No turno predominante, avalia o excesso sobre 10 min por Pausa 10, sobre 30 min no dia ou 20 min à noite para a primeira refeição, e sobre 60 min para a primeira pausa noturna do plantão da noite. Refeições extras e pausas noturnas fora da regra contam integralmente. Banheiro, operacional e Pausa 2 ficam fora. A nota do plantão começa em 10 e perde 1 ponto a cada 6 minutos excedentes, com piso zero. A nota final é a média dos plantões avaliados.",
            ),
            (
                "Assiduidade",
                "Nota provisória de 0 a 10 pela proporção de dias previstos com login. Entre o primeiro e o último dia registrados, estima 12×36 pela alternância mais frequente e presume segunda a sexta para Priscylla e Clovis. Sequências de mais de cinco plantões previstos sem login são férias presumidas e saem do cálculo. Feriados, trocas e justificativas aguardam confirmação. Em caso de empate na alternância, a nota fica pendente.",
            ),
            (
                "Tentativas não atendidas",
                "Contagem de eventos RINGNOANSWER. As chamadas concluídas "
                "vêm de outra consulta, então essas contagens não formam uma taxa de atendimento.",
            ),
            (
                "Exclusões",
                "Nomes iniciados por Vânia e os registros Treinamento, Treinamento 1 "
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
            metodologia.row_dimensions[linha].height = 60


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=CSV_PADRAO)
    parser.add_argument("--excel", type=Path, default=EXCEL_PADRAO)
    parser.add_argument("--tolerancia-minutos", type=int, default=TOLERANCIA_LOGIN_MINUTOS)
    args = parser.parse_args()
    dados = ler_csv(args.csv)
    periodo = obter_periodo_utc(dados)
    plantoes = apurar_plantoes(dados, periodo, args.tolerancia_minutos)
    tabela = montar_dataframe_pontuacoes(dados, periodo, plantoes)
    exportar_excel(tabela, args.excel, plantoes, args.tolerancia_minutos)
    print(f"{len(tabela)} agentes. Excel gerado em {args.excel}")


if __name__ == "__main__":
    main()
