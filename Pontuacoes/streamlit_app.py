"""Painel administrativo de leitura para Streamlit."""

import hmac
from html import escape
from pathlib import Path
import re

import pandas as pd
import streamlit as st

from gerar_pontuacoes import BANCO_PADRAO, CSV_PADRAO, TOLERANCIA_LOGIN_MINUTOS
from painel import CATEGORIAS, PESOS_CRITERIOS_PADRAO, PESOS_SUBCRITERIOS_PADRAO, Painel


st.set_page_config(page_title="Argos · Destaques do atendimento", page_icon="🏆", layout="wide")


def aplicar_estilo():
    modelo = (Path(__file__).with_name("apresentacao.html")).read_text("utf8")
    css = re.search(r"<style>(.*?)</style>", modelo, re.DOTALL).group(1)
    st.markdown(f"""
    <style>
    {css}
    .stApp {{
      color: #effaf4;
      background: radial-gradient(ellipse at top right,#144537,transparent 45rem),#091b17;
      font: 16px/1.55 system-ui,sans-serif;
    }}
    [data-testid="stAppViewContainer"] {{ background: transparent; }}
    [data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stDecoration"] {{
      display: none !important; height: 0 !important; visibility: hidden !important;
    }}
    footer {{ display: none !important; }}
    .block-container {{ max-width: 1240px; padding: 24px 5vw 80px; }}
    [data-testid="stRadio"] {{ margin: 25px 0; }}
    [data-testid="stRadio"] > label {{ display: none; }}
    [data-testid="stRadio"] [role="radiogroup"] {{ display: flex; gap: 10px; }}
    [data-testid="stRadio"] [role="radio"] {{
      min-height: 0; border: 1px solid #396158; border-radius: 999px;
      padding: 9px 18px; background: #112d26; color: #effaf4;
    }}
    [data-testid="stRadio"] [role="radio"][aria-checked="true"] {{
      background: #95efd0; color: #091b17; border-color: #95efd0; font-weight: 700;
    }}
    [data-testid="stRadio"] [role="radio"] > div:first-child {{ display: none; }}
    input {{ background: #112d26 !important; color: #effaf4 !important; }}
    button[kind="primary"] {{ background: #95efd0 !important; color: #091b17 !important; border-color: #95efd0 !important; }}
    [data-testid="stForm"] {{ border: 1px solid #285044; border-radius: 16px; background: #112d26; padding: 22px; }}
    section.criterio {{ margin-top: 58px; padding: 0 0 20px; border: 0; }}
    section.criterio h2, h2.criterion-heading {{ margin: 0 0 14px; font-size: 1.8rem; }}
    h2.criterion-heading {{ margin-top: 54px; padding: 0; border: 0; }}
    .totais {{ border-top: 0; }}
    section.criterio p {{ margin-bottom: 18px; }}
    table.criterion-table {{ min-width: 0; max-width: 760px; }}
    .formula {{ padding: 18px 22px; margin: 20px 0; background: #112d26; border: 1px solid #285044; border-radius: 14px; }}
    .formula h3 {{ margin: 0 0 14px; color: #95efd0; }}
    .formula-note {{ color: #bad1c9; }}
    @media(max-width:650px) {{ .block-container {{ padding: 24px 5vw 60px; }} }}
    </style>
    """, unsafe_allow_html=True)


def credenciais_configuradas():
    try:
        login = st.secrets["admin"]
        return str(login["username"]), str(login["password"])
    except Exception:
        return None


def autenticar():
    esperadas = credenciais_configuradas()
    st.markdown('<header><strong>ARGOS</strong></header>', unsafe_allow_html=True)
    st.markdown("<h1>Destaques do atendimento</h1><p>Acesso administrativo · visualização do painel completo</p>", unsafe_allow_html=True)
    if esperadas is None:
        st.error("Configure [admin] username e password nos Secrets do Streamlit para habilitar o acesso.")
        st.stop()

    with st.form("login"):
        usuario = st.text_input("Usuário")
        senha = st.text_input("Senha", type="password")
        entrar = st.form_submit_button("Entrar", type="primary", width="stretch")
    if entrar:
        usuario_ok = hmac.compare_digest(usuario.encode(), esperadas[0].encode())
        senha_ok = hmac.compare_digest(senha.encode(), esperadas[1].encode())
        if usuario_ok and senha_ok:
            st.session_state["admin_autenticado"] = True
            st.rerun()
        st.error("Usuário ou senha inválidos.")
    st.stop()


def formatar_nota(valor):
    return "—" if valor is None or pd.isna(valor) else f"{float(valor):.2f}".replace(".", ",")


def cartao_podio(posicao, medalha, itens):
    partes = [f'<article class="lugar-{posicao}"><small>{medalha} · {posicao}º lugar</small>']
    if len(itens) > 1:
        partes.append("<small>Empate</small>")
    for item in itens:
        partes.append(f'<strong>{escape(item["agente"])}</strong>')
        partes.append(f'<b>{formatar_nota(item["nota"])} / 10</b>')
    partes.append("</article>")
    return "".join(partes)


def montar_tabela(estado, ranking, recolhivel=True):
    por_nome = {pessoa["agente"]: pessoa for pessoa in estado["colaboradores"]}
    abertura = '<details class="totais"><summary>Ver notas totais</summary>' if recolhivel else ""
    fechamento = "</details>" if recolhivel else ""
    partes = [
        abertura + '<div class="scroll"><table>',
        "<thead><tr><th>Posição</th><th>Colaborador</th><th>Nota geral</th>",
    ]
    partes.extend(f"<th>{escape(nome)}</th>" for nome in CATEGORIAS.values())
    partes.append("</tr></thead><tbody>")
    for item in ranking:
        pessoa = por_nome[item["agente"]]
        partes.append(
            f'<tr><td>{item["posicao"]}º</td><td>{escape(item["agente"])}</td>'
            f'<td>{formatar_nota(item["nota"])}</td>'
        )
        partes.extend(
            f"<td>{formatar_nota(pessoa['notas'][chave])}</td>"
            for chave in CATEGORIAS
        )
        partes.append("</tr>")
    partes.append("</tbody></table></div>" + fechamento)
    return "".join(partes)


def montar_tabela_criterio(ranking):
    if not ranking:
        return "<p>As notas deste critério ainda não estão disponíveis.</p>"
    partes = [
        '<details class="totais"><summary>Ver notas do critério</summary>'
        '<div class="scroll"><table class="criterion-table">'
        "<thead><tr><th>Posição</th><th>Colaborador</th><th>Nota</th></tr></thead><tbody>"
    ]
    for item in ranking:
        partes.append(
            f'<tr><td>{item["posicao"]}º</td><td>{escape(item["agente"])}</td>'
            f'<td>{formatar_nota(item["nota"])}</td></tr>'
        )
    partes.append("</tbody></table></div></details>")
    return "".join(partes)


FORMULAS = {
    "Qualidade e procedimentos": r"\text{Nota manual de 0 a 10, quando avaliada}",
    "Agilidade": r"A_g = \max\left(0,\;10 - 2\max(0, T-m)\right)",
    "Horas improdutivas": (
        r"R=100\frac{C}{C+N},\quad N_a=\operatorname{clip}_{[0,10]}"
        r"\left(10-0.5\max(0,98-R)\right)\\"
        r"E=\max(0,B-F),\quad I=100\frac{E}{60H},\quad"
        r"N_h=\operatorname{clip}_{[0,10]}\left(10-2\max(0,I-0.5)\right)\\"
        r"H_i=0.7N_a+0.3N_h"
    ),
    "Cumprimento das pausas": (
        r"D_i=\max\left(0,10-\frac{E_i}{H_i/2}\right),\quad"
        r"M=\lceil0.05n\rceil,\quad F_p=\max\left(0,10-50\frac{x}{n}\right)\\"
        r"P_{diurno}=0.8\,\overline{D}+0.2F_p,\quad"
        r"P_{noturno}=\overline{D}"
    ),
    "Pontualidade": (
        r"M=\lceil0.05n\rceil,\quad a_e=\max(0,a-M),\quad"
        r"F=10\left(1-\frac{a_e}{n}\right)\\"
        r"P=0.6F+0.4\,\overline{G}"
    ),
    "Assiduidade": r"A=\max(0,10-2f)",
}


def exibir_criterios(painel, estado):
    regras = dict(painel.metodologia)
    st.markdown("<h1>Critérios e fórmulas</h1>", unsafe_allow_html=True)
    st.markdown(
        "<p>A nota geral pondera os critérios que têm nota completa para todos no turno:</p>",
        unsafe_allow_html=True,
    )
    st.latex(r"N_{geral}=\frac{\sum_j w_jN_j}{\sum_j w_j}")
    st.caption("Pesos atuais: " + " · ".join(
        f"{CATEGORIAS[chave]} {peso:g}" for chave, peso in estado["pesos_criterios"].items()
    ))
    explicacoes = {
        "Qualidade e procedimentos": "Nota de avaliação das chamadas e dos procedimentos. Ainda pendente de avaliação.",
        "Agilidade": "T é o tempo médio de espera em segundos. A meta m é 6 s no diurno e 5 s no noturno.",
        "Horas improdutivas": "C são ligações concluídas, N são tentativas não atendidas, B são os minutos de pausas contabilizados (todas, exceto refeição), F é a franquia acumulada e H são as horas previstas avaliadas.",
        "Cumprimento das pausas": "Dᵢ é a nota de duração do plantão i; Eᵢ é o excesso de minutos nesse plantão; Hᵢ são as horas do plantão. n é o número de plantões, M a margem de ocorrências excepcionais e x os dias excepcionais acima da margem.",
        "Pontualidade": "n é o número de plantões avaliados, a é o número de atrasos e aₑ são os atrasos acima da margem de 5%. G é a nota de gravidade por plantão.",
        "Assiduidade": "f é o total de faltas injustificadas confirmadas na campanha.",
    }
    for criterio in CATEGORIAS.values():
        st.markdown(f'<h2 class="criterion-heading">{escape(criterio)}</h2>', unsafe_allow_html=True)
        st.caption("Fórmula")
        if criterio == "Qualidade e procedimentos":
            st.latex(r"Q=\frac{w_aA+w_rR}{w_a+w_r}")
            st.caption(
                f"Atendimento {estado['pesos_subcriterios']['qualidade_atendimento']:g}% · "
                f"Resolução {estado['pesos_subcriterios']['qualidade_resolucao']:g}%"
            )
        elif criterio == "Horas improdutivas":
            st.latex(FORMULAS[criterio])
            st.caption(
                f"Atendimento {estado['pesos_subcriterios']['horas_atendimento']:g}% · "
                f"Horas improdutivas {estado['pesos_subcriterios']['horas_improdutivas']:g}%"
            )
        elif criterio == "Pontualidade":
            st.latex(FORMULAS[criterio])
            st.caption(
                f"Frequência {estado['pesos_subcriterios']['pontualidade_frequencia']:g}% · "
                f"Gravidade {estado['pesos_subcriterios']['pontualidade_gravidade']:g}%"
            )
        elif criterio == "Cumprimento das pausas":
            st.latex(FORMULAS[criterio])
            st.caption(
                f"Duração {estado['pesos_subcriterios']['pausas_duracao']:g}% · "
                f"Frequência {estado['pesos_subcriterios']['pausas_frequencia']:g}% (diurno; noturno usa duração)"
            )
        else:
            st.latex(FORMULAS[criterio])
        st.markdown(
            f'<p class="formula-note">{escape(explicacoes[criterio])}</p>',
            unsafe_allow_html=True,
        )
        regra = regras.get(criterio)
        regra_extra = regras.get("Franquia e excesso de pausas") if criterio == "Horas improdutivas" else None
        if regra:
            st.markdown(f"<p>{escape(regra)}</p>", unsafe_allow_html=True)
        if regra_extra:
            st.markdown(f"<p>{escape(regra_extra)}</p>", unsafe_allow_html=True)


def exibir_cadastro(painel, estado):
    st.markdown("<h1>Cadastrar</h1>", unsafe_allow_html=True)
    st.markdown(
        "<p>Edite as notas de qualidade e os pesos. Os resultados abaixo acompanham cada alteração.</p>",
        unsafe_allow_html=True,
    )
    st.markdown('<h2 class="criterion-heading">Qualidade e procedimentos</h2>', unsafe_allow_html=True)
    registros = []
    por_agente = {pessoa["agente"]: pessoa for pessoa in estado["colaboradores"]}
    for agente in sorted(por_agente, key=str.casefold):
        componentes = por_agente[agente]["subnotas_qualidade"]
        registros.append({
            "Callmetrics": agente,
            "Atendimento": componentes["qualidade_atendimento"],
            "Resolução": componentes["qualidade_resolucao"],
        })
    editado = st.data_editor(
        pd.DataFrame(registros), hide_index=True, num_rows="fixed", width="stretch",
        disabled=["Callmetrics"], key="notas_qualidade_editor",
        column_config={
            "Atendimento": st.column_config.NumberColumn("Atendimento", min_value=0, max_value=10, step=0.1, format="%.1f"),
            "Resolução": st.column_config.NumberColumn("Resolução", min_value=0, max_value=10, step=0.1, format="%.1f"),
        },
    )
    mudou = {}
    for _, linha in editado.iterrows():
        agente = linha["Callmetrics"]
        atual = por_agente[agente]["subnotas_qualidade"]
        for rotulo, chave in (("Atendimento", "qualidade_atendimento"), ("Resolução", "qualidade_resolucao")):
            valor = None if pd.isna(linha[rotulo]) else float(linha[rotulo])
            if valor != atual[chave]:
                mudou.setdefault(agente, {})[chave] = valor
    if mudou:
        painel.salvar_subnotas_qualidade(mudou)
        estado = painel.estado()
        st.rerun()

    st.markdown('<h2 class="criterion-heading">Pesos dos critérios</h2>', unsafe_allow_html=True)
    st.caption("Padrão inicial: prioridade 1 = peso 3, prioridade 2 = peso 2 e prioridade 3 = peso 1. Você pode ajustar os valores aqui.")
    pesos = {**estado["pesos_criterios"], **estado["pesos_subcriterios"]}
    with st.form("form_pesos"):
        novas = dict(pesos)
        colunas = st.columns(3)
        for indice, (chave, nome) in enumerate(CATEGORIAS.items()):
            with colunas[indice % 3]:
                novas[chave] = st.number_input(
                    nome, min_value=0.0, max_value=10.0, step=0.25, value=float(pesos[chave]),
                    key=f"peso_{chave}", help="Peso usado no resultado geral; zero remove o critério da média.",
                )
        st.markdown('<h2 class="criterion-heading">Pesos dos subcritérios</h2>', unsafe_allow_html=True)
        st.caption("Os subpesos são normalizados pela soma. Para qualidade, o padrão é 50% para cada subtópico.")
        grupos = {
            "Qualidade e procedimentos": (("qualidade_atendimento", "Atendimento"), ("qualidade_resolucao", "Resolução")),
            "Horas improdutivas": (("horas_atendimento", "Atendimento"), ("horas_improdutivas", "Horas improdutivas")),
            "Pontualidade": (("pontualidade_frequencia", "Frequência"), ("pontualidade_gravidade", "Gravidade")),
            "Cumprimento das pausas": (("pausas_duracao", "Duração"), ("pausas_frequencia", "Frequência (diurno)")),
        }
        for grupo, itens in grupos.items():
            st.markdown(f"**{grupo}**")
            colunas = st.columns(len(itens))
            for coluna, (chave, rotulo) in zip(colunas, itens):
                with coluna:
                    novas[chave] = st.number_input(
                        rotulo, min_value=0.0, max_value=100.0, step=5.0,
                        value=float(pesos[chave]), key=f"peso_{chave}",
                    )
        aplicar_pesos = st.form_submit_button("Atualizar pesos", type="primary")
    if aplicar_pesos and novas != pesos:
        painel.salvar_pesos(novas)
        st.rerun()

    st.markdown('<h2 class="criterion-heading">Resultado atualizado</h2>', unsafe_allow_html=True)
    turno = st.radio("Turno para os resultados", ("Diurno", "Noturno"), horizontal=True, key="cadastro_turno")
    ranking = estado["rankings"][turno]["geral"]
    st.markdown(f"<p>Resultado geral · {escape(turno)}</p>", unsafe_allow_html=True)
    if ranking:
        st.markdown(montar_tabela(estado, ranking, recolhivel=False), unsafe_allow_html=True)
    else:
        st.info("O resultado geral aparecerá quando os critérios ativos tiverem notas completas para o turno.")


def exibir_painel():
    try:
        painel = Painel(CSV_PADRAO, BANCO_PADRAO, TOLERANCIA_LOGIN_MINUTOS)
        estado = painel.estado()
    except Exception as erro:
        st.error(f"Não foi possível carregar o painel: {erro}")
        st.stop()

    st.markdown("<header><strong>ARGOS</strong></header>", unsafe_allow_html=True)
    col_nav, col_sair = st.columns([5, 1], vertical_alignment="center")
    with col_nav:
        pagina = st.radio(
            "Página", ("Painel", "Cadastrar", "Critérios e fórmulas"), horizontal=True,
            label_visibility="collapsed", key="pagina_argos",
        )
    with col_sair:
        sair = st.button("Sair", width="stretch")
    if sair:
        st.session_state.pop("admin_autenticado", None)
        st.rerun()
    if pagina == "Critérios e fórmulas":
        exibir_criterios(painel, estado)
        return
    if pagina == "Cadastrar":
        exibir_cadastro(painel, estado)
        return

    st.markdown(
        f'<h1>Destaques do atendimento</h1><p>Premiação · {escape(" a ".join(estado["periodo"]))} · Resultado provisório</p>',
        unsafe_allow_html=True,
    )
    turno = st.radio("Turno", ("Diurno", "Noturno"), horizontal=True, label_visibility="collapsed")
    grupo = estado["rankings"][turno]
    criterios = ", ".join(CATEGORIAS[chave] for chave in grupo["criterios"])
    partes = [
        f'<section><p>Média de {escape(criterios or "critérios pendentes")}.</p>',
        "<h2>Resultados gerais</h2><h3>Pódio geral</h3>",
    ]
    destaques = {1: [], 2: [], 3: []}
    for item in grupo["geral"]:
        if item["posicao"] <= 3:
            destaques[item["posicao"]].append(item)
    partes.append('<div class="podio">')
    for posicao, medalha in ((2, "🥈"), (1, "🥇"), (3, "🥉")):
        if destaques[posicao]:
            partes.append(cartao_podio(posicao, medalha, destaques[posicao]))
    partes.append("</div>")
    if grupo["geral"]:
        partes.append(montar_tabela(estado, grupo["geral"]))
    else:
        partes.append("<p>O ranking aparecerá quando houver notas completas em pelo menos um critério para todo o turno.</p>")
    partes.append("</section>")
    for chave, titulo in CATEGORIAS.items():
        ranking_criterio = grupo["categorias"].get(chave, [])
        partes.append(
            f'<section class="criterio"><h2>{escape(titulo)}</h2>'
            f'{montar_tabela_criterio(ranking_criterio)}</section>'
        )
    st.markdown("".join(partes), unsafe_allow_html=True)


aplicar_estilo()
if not st.session_state.get("admin_autenticado"):
    autenticar()
exibir_painel()
