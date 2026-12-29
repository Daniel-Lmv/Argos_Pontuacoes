"""Painel administrativo de leitura para Streamlit."""

import hmac
from html import escape
from pathlib import Path
import re

import pandas as pd
import streamlit as st

from gerar_pontuacoes import BANCO_PADRAO, CSV_PADRAO, TOLERANCIA_LOGIN_MINUTOS
from painel import CATEGORIAS, Painel


OPERADORES_LOGIN = {
    "1005": "AUGUSTO CESAR",
    "1007": "HENRIQUE ALVES",
    "1009": "MARCELO VICTOR",
    "1011": "NATHALIA NEVES",
    "1012": "PRISCYLLA AZEVEDO",
    "1013": "RENAN CAMARA",
    "1015": "SAYONARA PACHECO",
    "1025": "JETRO TEIXEIRA",
    "1027": "FRANSCISCO LOURENCO",
    "1029": "PAULA VARELA",
    "1031": "ADENILSON SILVA",
    "1032": "JANE LILLIAN",
    "1034": "ABNER FELIPE",
    "1035": "JANAINA SILVA",
    "1036": "MAYNARA SANTOS",
    "1037": "CLOVIS SILVA",
    "1038": "ALECIA PONTES",
}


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


def senhas_operadores_configuradas():
    try:
        return st.secrets["operadores"]
    except Exception:
        return {}


def autenticar():
    admin = credenciais_configuradas()
    senhas_operadores = senhas_operadores_configuradas()
    st.markdown('<header><strong>ARGOS</strong></header>', unsafe_allow_html=True)
    st.markdown("<h1>Acesso Argos</h1><p>Entre com seu usuário e senha.</p>", unsafe_allow_html=True)
    if admin is None and not senhas_operadores:
        st.error("Configure as credenciais administrativas e dos operadores nos Secrets do Streamlit.")
        st.stop()

    with st.form("login", clear_on_submit=False):
        usuario = st.text_input("Usuário")
        senha = st.text_input("Senha", type="password")
        entrar = st.form_submit_button("Entrar", type="primary", width="stretch")
    if entrar:
        usuario = usuario.strip()
        if admin is not None and hmac.compare_digest(usuario.encode(), admin[0].encode()) and hmac.compare_digest(senha.encode(), admin[1].encode()):
            st.session_state["perfil_argos"] = "admin"
            st.session_state["admin_autenticado"] = True
            st.rerun()
        operador = OPERADORES_LOGIN.get(usuario)
        senha_esperada = senhas_operadores.get(usuario) if operador else None
        if operador and senha_esperada is not None and hmac.compare_digest(senha.encode(), str(senha_esperada).encode()):
            st.session_state["perfil_argos"] = "operador"
            st.session_state["agente_argos"] = operador
            st.session_state.pop("admin_autenticado", None)
            st.rerun()
        st.error("Usuário ou senha inválidos.")
    st.stop()


def formatar_nota(valor):
    return "—" if valor is None or pd.isna(valor) else f"{float(valor):.2f}".replace(".", ",")


def formatar_quantidade(valor):
    return "—" if valor is None or pd.isna(valor) else f"{float(valor):,.0f}".replace(",", ".")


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
    for chave, nome in CATEGORIAS.items():
        partes.append(f"<th>{escape(nome)}</th>")
        if chave == "pontos_qualidade_e_procedimentos":
            partes.append("<th>Nota de atendimento</th><th>Nota de resolução</th>")
        if chave == "pontos_agilidade":
            partes.append("<th>Tempo médio de atendimento (s)</th>")
        if chave == "pontos_taxa_atendimento":
            partes.append("<th>Total de chamadas atendidas</th><th>Total de chamadas perdidas</th><th>Nota de atendidas</th><th>Nota de perdidas</th>")
        if chave == "pontos_horas_improdutivas":
            partes.append("<th>Tempo total de pausas (h)</th>")
    partes.append("</tr></thead><tbody>")
    for item in ranking:
        pessoa = por_nome[item["agente"]]
        partes.append(
            f'<tr><td>{item["posicao"]}º</td><td>{escape(item["agente"])}</td>'
            f'<td>{formatar_nota(item["nota"])}</td>'
        )
        for chave in CATEGORIAS:
            partes.append(f"<td>{formatar_nota(pessoa['notas'][chave])}</td>")
            if chave == "pontos_qualidade_e_procedimentos":
                qualidade = pessoa["subnotas_qualidade"]
                partes.append(f"<td>{formatar_nota(qualidade['qualidade_atendimento'])}</td><td>{formatar_nota(qualidade['qualidade_resolucao'])}</td>")
            if chave == "pontos_agilidade":
                partes.append(f"<td>{formatar_nota(pessoa['disponibilidade']['tempo_medio_ligacao'])}</td>")
            if chave == "pontos_taxa_atendimento":
                disp = pessoa["disponibilidade"]
                partes.append(f"<td>{formatar_quantidade(disp['ligacoes_concluidas'])}</td><td>{formatar_quantidade(disp['tentativas_nao_atendidas'])}</td><td>{formatar_nota(disp['nota_taxa_atendidas'])}</td><td>{formatar_nota(disp['nota_taxa_perdidas'])}</td>")
            if chave == "pontos_horas_improdutivas":
                disp = pessoa["disponibilidade"]
                total_pausas_horas = disp["minutos_pausas_avaliadas"] / 60 if disp["minutos_pausas_avaliadas"] is not None else None
                partes.append(f"<td>{formatar_nota(total_pausas_horas)}</td>")
        partes.append("</tr>")
    partes.append("</tbody></table></div>" + fechamento)
    return "".join(partes)


def montar_tabela_criterio(estado, ranking, chave):
    if not ranking:
        return "<p>As notas deste critério ainda não estão disponíveis.</p>"
    partes = [
        '<details class="totais"><summary>Ver notas do critério</summary>'
        '<div class="scroll"><table class="criterion-table">'
        + ("<thead><tr><th>Posição</th><th>Colaborador</th><th>Nota</th><th>Nota de atendimento</th><th>Nota de resolução</th></tr></thead><tbody>"
           if chave == "pontos_qualidade_e_procedimentos" else
           "<thead><tr><th>Posição</th><th>Colaborador</th><th>Nota</th><th>Tempo médio de atendimento (s)</th></tr></thead><tbody>"
           if chave == "pontos_agilidade" else
           "<thead><tr><th>Posição</th><th>Colaborador</th><th>Nota</th><th>Total de chamadas atendidas</th><th>Total de chamadas perdidas</th><th>Nota de atendidas</th><th>Nota de perdidas</th></tr></thead><tbody>"
           if chave == "pontos_taxa_atendimento" else
           "<thead><tr><th>Posição</th><th>Colaborador</th><th>Nota</th><th>Tempo total de pausas (h)</th></tr></thead><tbody>"
           if chave == "pontos_horas_improdutivas" else
           "<thead><tr><th>Posição</th><th>Colaborador</th><th>Nota</th></tr></thead><tbody>")
    ]
    por_nome = {pessoa["agente"]: pessoa for pessoa in estado["colaboradores"]}
    for item in ranking:
        detalhe_horas = ""
        if chave == "pontos_qualidade_e_procedimentos":
            qualidade = por_nome[item["agente"]]["subnotas_qualidade"]
            detalhe_horas = f"<td>{formatar_nota(qualidade['qualidade_atendimento'])}</td><td>{formatar_nota(qualidade['qualidade_resolucao'])}</td>"
        elif chave == "pontos_agilidade":
            disponibilidade = por_nome[item["agente"]]["disponibilidade"]
            detalhe_horas = f"<td>{formatar_nota(disponibilidade['tempo_medio_ligacao'])}</td>"
        elif chave == "pontos_taxa_atendimento":
            disp = por_nome[item["agente"]]["disponibilidade"]
            detalhe_horas = f"<td>{formatar_quantidade(disp['ligacoes_concluidas'])}</td><td>{formatar_quantidade(disp['tentativas_nao_atendidas'])}</td><td>{formatar_nota(disp['nota_taxa_atendidas'])}</td><td>{formatar_nota(disp['nota_taxa_perdidas'])}</td>"
        elif chave == "pontos_horas_improdutivas":
            disp = por_nome[item["agente"]]["disponibilidade"]
            total_pausas_horas = disp["minutos_pausas_avaliadas"] / 60 if disp["minutos_pausas_avaliadas"] is not None else None
            detalhe_horas = f"<td>{formatar_nota(total_pausas_horas)}</td>"
        partes.append(
            f'<tr><td>{item["posicao"]}º</td><td>{escape(item["agente"])}</td>'
            f'<td>{formatar_nota(item["nota"])}</td>{detalhe_horas}</tr>'
        )
    partes.append("</tbody></table></div></details>")
    return "".join(partes)


FORMULAS = {
    "Agilidade": [r"A_g=\max\left(0,\;10-2\max(0,T-m)\right)"],
    "Taxa de atendimento": [
        r"N_{at}=10\times\frac{C_i-C_{min}}{C_{max}-C_{min}}",
        r"N_{pe}=10\times\frac{P_{max}-P_i}{P_{max}-P_{min}}",
        r"N_a=\frac{w_{at}N_{at}+w_{pe}N_{pe}}{w_{at}+w_{pe}}",
    ],
    "Horas improdutivas": [
        r"P_i=\frac{M_i-O_i}{60}\quad(\text{noturno});\qquad O_i=0\quad(\text{diurno})",
        r"N_{h,i}=10\times\frac{n-r_i}{n-1}\quad(n>1)",
    ],
    "Cumprimento das pausas": [
        r"D_i=\max\left(0,10-\frac{E_i}{H_i/2}\right)",
        r"M=\left\lceil0.05n\right\rceil,\qquad F_p=\max\left(0,10-50\frac{x}{n}\right)",
        r"P_{diurno}=\frac{w_d\overline{D}+w_fF_p}{w_d+w_f}",
        r"P_{noturno}=\overline{D}",
    ],
    "Pontualidade": [
        r"M=\left\lceil0.05n\right\rceil,\qquad a_e=\max(0,a-M)",
        r"F=10\left(1-\frac{a_e}{n}\right)",
        r"P=\frac{w_fF+w_g\overline{G}}{w_f+w_g}",
    ],
    "Assiduidade": [r"A=\max(0,10-2f)"],
}


def numero_formula(valor):
    if valor is None or pd.isna(valor):
        return r"\text{pendente}"
    return f"{float(valor):.2f}"


def formulas_pessoais(painel, estado, pessoa):
    agente = pessoa["agente"]
    turno = pessoa["turno"]
    linha = next((item for item in painel.automaticas if item["agente"] == agente), {})
    pesos = {**estado["pesos_criterios"], **estado["pesos_subcriterios"]}
    finais = {}
    for chave, titulo in CATEGORIAS.items():
        nota = pessoa["notas"].get(chave)
        if chave in pessoa["manuais"]:
            finais[titulo] = [rf"\text{{Nota manual}}={numero_formula(nota)}"]
        elif nota is None:
            finais[titulo] = [r"\text{Nota pendente}"]

    qualidade = pessoa["subnotas_qualidade"]
    wa, wr = pesos["qualidade_atendimento"], pesos["qualidade_resolucao"]
    a, r = qualidade["qualidade_atendimento"], qualidade["qualidade_resolucao"]
    if "Qualidade e procedimentos" not in finais:
        if (wa > 0 and a is None) or (wr > 0 and r is None) or wa + wr == 0:
            finais["Qualidade e procedimentos"] = [r"Q=\text{pendente}"]
        else:
            termos = []
            if wa > 0:
                termos.append(f"{wa:g}\\times{numero_formula(a)}")
            if wr > 0:
                termos.append(f"{wr:g}\\times{numero_formula(r)}")
            finais["Qualidade e procedimentos"] = [
                rf"Q=\frac{{{' + '.join(termos)}}}{{{wa + wr:g}}}={numero_formula(pessoa['notas']['pontos_qualidade_e_procedimentos'])}"
            ]

    espera = linha.get("tempo_medio_espera")
    meta = 6 if turno == "Diurno" else 5
    if "Agilidade" not in finais:
        score = pessoa["notas"].get("pontos_agilidade")
        finais["Agilidade"] = [r"A_g=\text{pendente}" if espera is None or score is None else
                               rf"A_g=\max(0,10-2\max(0,{numero_formula(espera)}-{meta}))={numero_formula(score)}"]

    disp = pessoa["disponibilidade"]
    c, n = linha.get("ligacoes_concluidas"), linha.get("tentativas_nao_atendidas")
    taxa = disp["taxa_atendimento_percentual"]
    nota_atendimento = disp["nota_taxa_atendimento"]
    excesso_minutos = disp["minutos_pausas_avaliadas"]
    pausas_operacionais = disp["minutos_pausas_operacionais"]
    pausas_comparacao = disp["minutos_pausas_comparacao"]
    franquia = disp["franquia_acumulada_minutos"]
    pausas_comparacao_horas = pausas_comparacao / 60 if pausas_comparacao is not None else None
    excesso_considerado = max(0, (pausas_comparacao or 0) - (franquia or 0))
    if "Taxa de atendimento" not in finais:
        score = pessoa["notas"].get("pontos_taxa_atendimento")
        if score is None:
            finais["Taxa de atendimento"] = [r"N_a=\text{pendente}"]
        else:
            finais["Taxa de atendimento"] = [
                rf"R=100\times\frac{{{numero_formula(c)}}}{{{numero_formula(c)}+{numero_formula(n)}}}={numero_formula(taxa)}\%",
                rf"N_{{at}}={numero_formula(disp['nota_taxa_atendidas'])},\quad N_{{pe}}={numero_formula(disp['nota_taxa_perdidas'])}",
                rf"N_a=\frac{{{pesos['taxa_atendidas']}N_{{at}}+{pesos['taxa_perdidas']}N_{{pe}}}}{{{pesos['taxa_atendidas']}+{pesos['taxa_perdidas']}}}={numero_formula(score)}",
            ]
    if "Horas improdutivas" not in finais:
        score = pessoa["notas"].get("pontos_horas_improdutivas")
        pausas_turno = [
            item["disponibilidade"]["minutos_pausas_comparacao"] / 60
            for item in estado["colaboradores"]
            if item["turno"] == turno and item["disponibilidade"]["minutos_pausas_comparacao"] is not None
        ]
        rank_pausas = None
        if pausas_comparacao_horas is not None:
            menores = sum(valor < pausas_comparacao_horas for valor in pausas_turno)
            iguais = sum(valor == pausas_comparacao_horas for valor in pausas_turno)
            rank_pausas = menores + (iguais + 1) / 2
        total_comparados = len(pausas_turno)
        if score is None:
            finais["Horas improdutivas"] = [r"N_h=\text{pendente}"]
        elif total_comparados == 1:
            finais["Horas improdutivas"] = [
                rf"E=\max(0,{numero_formula(pausas_comparacao)}-{numero_formula(franquia)})={numero_formula(excesso_considerado)}\text{{ min}}",
                rf"P_i=\frac{{{numero_formula(excesso_minutos)}-{numero_formula(pausas_operacionais if turno == 'Noturno' else 0)}}}{{60}}={numero_formula(pausas_comparacao_horas)}\text{{ h}},\quad n=1\quad\Longrightarrow\quad N_h=10",
            ]
        else:
            finais["Horas improdutivas"] = [
                rf"E=\max(0,{numero_formula(pausas_comparacao)}-{numero_formula(franquia)})={numero_formula(excesso_considerado)}\text{{ min}}",
                rf"P_i=\frac{{{numero_formula(excesso_minutos)}-{numero_formula(pausas_operacionais if turno == 'Noturno' else 0)}}}{{60}}={numero_formula(pausas_comparacao_horas)}\text{{ h}},\quad r_i={numero_formula(rank_pausas)}\quad(n={total_comparados})",
                rf"N_h=10\times\frac{{{total_comparados}-{numero_formula(rank_pausas)}}}{{{total_comparados}-1}}={numero_formula(score)}",
            ]

    pont = pessoa["pontualidade"]
    wf, wg = pesos["pontualidade_frequencia"], pesos["pontualidade_gravidade"]
    if "Pontualidade" not in finais:
        score = pessoa["notas"].get("pontos_pontualidade")
        n_plant = pont["plantoes_avaliados_pontualidade"]
        if score is None or not n_plant:
            finais["Pontualidade"] = [r"P=\text{pendente}"]
        else:
            finais["Pontualidade"] = [
                rf"a_e=\max(0,{numero_formula(pont['atrasos_registrados'])}-{numero_formula(pont['margem_atrasos'])})={numero_formula(pont['atrasos_excedentes'])}",
                rf"F=10\left(1-\frac{{{numero_formula(pont['atrasos_excedentes'])}}}{{{numero_formula(n_plant)}}}\right)={numero_formula(pont['nota_frequencia_pontualidade'])}",
                rf"P=\frac{{{wf:g}\times{numero_formula(pont['nota_frequencia_pontualidade'])}+{wg:g}\times{numero_formula(pont['nota_gravidade_atrasos'])}}}{{{wf + wg:g}}}={numero_formula(score)}",
            ]

    pausas = pessoa["pausas"]
    wd, wf = pesos["pausas_duracao"], pesos["pausas_frequencia"]
    if "Cumprimento das pausas" not in finais:
        score = pessoa["notas"].get("pontos_cumprimento_pausas")
        if score is None:
            finais["Cumprimento das pausas"] = [r"P=\text{pendente}"]
        elif turno == "Noturno":
            finais["Cumprimento das pausas"] = [
                rf"P_{{noturno}}=\overline{{D}}={numero_formula(pausas['nota_duracao_pausas'])}"
            ]
        else:
            n_plant = pessoa["plantoes_pausas"] or 0
            extras = max(0, (pausas["dias_excepcionais"] or 0) - (pausas["margem_pausas"] or 0))
            finais["Cumprimento das pausas"] = [
                rf"F_p=\max\left(0,10-50\times\frac{{{numero_formula(extras)}}}{{{numero_formula(n_plant)}}}\right)={numero_formula(pausas['nota_frequencia_pausas'])}",
                rf"P_{{diurno}}=\frac{{{wd:g}\times{numero_formula(pausas['nota_duracao_pausas'])}+{wf:g}\times{numero_formula(pausas['nota_frequencia_pausas'])}}}{{{wd + wf:g}}}={numero_formula(score)}",
            ]

    faltas = pessoa["faltas_injustificadas"]
    if "Assiduidade" not in finais:
        score = pessoa["notas"].get("pontos_assiduidade")
        finais["Assiduidade"] = [r"A=\text{pendente}" if faltas is None or score is None else
                                 rf"A=\max(0,10-2\times{numero_formula(faltas)})={numero_formula(score)}"]

    usados = estado["rankings"].get(turno, {}).get("criterios", []) if turno else []
    geral = next((item["nota"] for item in estado["rankings"].get(turno, {}).get("geral", []) if item["agente"] == agente), None) if turno else None
    if usados and geral is not None:
        termos = [f"{pesos[chave]:g}\\times{numero_formula(pessoa['notas'][chave])}" for chave in usados]
        total_pesos = sum(pesos[chave] for chave in usados)
        finais["geral"] = [rf"N_{{geral}}=\frac{{{' + '.join(termos)}}}{{{total_pesos:g}}}={numero_formula(geral)}"]
    else:
        finais["geral"] = [r"N_{geral}=\text{pendente}"]
    return finais


def exibir_criterios(painel, estado, pessoa=None):
    regras = dict(painel.metodologia)
    st.markdown("<h1>Critérios e fórmulas</h1>", unsafe_allow_html=True)
    st.markdown(
        "<p>As fórmulas abaixo são exemplos da conta. A ideia é mostrar, em etapas, de onde vem cada nota.</p>",
        unsafe_allow_html=True,
    )
    pessoais = formulas_pessoais(painel, estado, pessoa) if pessoa else None
    if pessoais:
        st.latex(pessoais["geral"][0])
    else:
        st.latex(r"N_{geral}=\frac{\sum_j w_jN_j}{\sum_j w_j}")
    st.markdown("**Como chega à nota geral**\n\n1. Multiplicamos a nota de cada critério pelo peso dele.\n2. Somamos esses resultados.\n3. Dividimos pela soma dos pesos.\n\nSó entram critérios com nota completa para todos os operadores daquele turno.")
    st.caption("Pesos atuais dos critérios: " + " · ".join(
        f"{CATEGORIAS[chave]} {peso:g}" for chave, peso in estado["pesos_criterios"].items()
    ))
    explicacoes = {
        "Qualidade e procedimentos": [
            "A avaliação tem dois campos, cada um de 0 a 10: **Atendimento** e **Resolução**.",
            f"Multiplicamos cada nota pelo peso configurado. Agora os pesos são Atendimento {estado['pesos_subcriterios']['qualidade_atendimento']:g} e Resolução {estado['pesos_subcriterios']['qualidade_resolucao']:g}.",
            "Somamos os dois resultados e dividimos pela soma dos pesos. Se os pesos forem iguais, a conta vira a média simples das duas notas.",
            "Se faltar um campo que tenha peso maior que zero, a nota de qualidade fica pendente para aquela pessoa.",
        ],
        "Agilidade": [
            "Pegamos o tempo médio, em segundos, entre o início do toque e o atendimento.",
            "A meta é 6 segundos no diurno e 5 segundos no noturno. Até a meta, a nota é 10.",
            "A cada segundo acima da meta, descontamos 2 pontos, proporcionalmente. A nota não fica abaixo de zero.",
            "Exemplo: no diurno, média de 7,5 segundos fica 1,5 segundo acima da meta; a nota é 7.",
        ],
        "Taxa de atendimento": [
            "Calculamos duas notas separadas, comparando operadores do mesmo turno: chamadas atendidas (mais é melhor) e chamadas perdidas (menos é melhor). Cada contagem é convertida para uma escala de 0 a 10 entre o menor e o maior valor do turno.",
            f"Com os pesos atuais, chamadas atendidas têm peso {estado['pesos_subcriterios']['taxa_atendidas']:g} e chamadas perdidas têm peso {estado['pesos_subcriterios']['taxa_perdidas']:g}.",
            "A nota do critério é a média ponderada das duas notas. Se todos tiverem a mesma contagem em um subtópico, todos recebem 10 nesse subtópico. Se um subtópico tiver peso zero, ele não participa da nota.",
            "Se faltar uma das contagens com peso maior que zero, a nota do critério fica pendente.",
        ],
        "Horas improdutivas": [
            "**1. Somamos as pausas que contam como improdutivas.** Entram as pausas registradas nos plantões avaliados; descontamos somente as pausas de refeição.",
            "**2. No turno noturno, descontamos as pausas operacionais do total usado para o critério.** A coluna de tempo total continua mostrando todas as pausas contabilizadas, mas as pausas operacionais não entram na quantidade de horas improdutivas nem na comparação da nota. No diurno, não fazemos esse desconto.",
            "**3. Descontamos a franquia de pausas.** No noturno, a franquia é 80 minutos por plantão. Na maioria dos plantões diurnos, são 50 minutos: 20 minutos de base mais 30 minutos de refeição. Em jornadas especiais, a refeição prevista pode ser 0, 30 ou 60 minutos, conforme a escala e a data. Somamos as franquias dos plantões avaliados; o que passar desse total é a quantidade de horas improdutivas.",
            "**4. Comparamos o tempo considerado para o critério entre as pessoas do mesmo turno.** Menos horas significa nota maior. Ordenamos os operadores pela duração; a nota vai de 10 para o menor tempo até 0 para o maior, distribuída conforme a posição no ranking. Em caso de empate, as pessoas dividem as posições empatadas.",
            "A comparação usa as pausas contabilizadas, sem refeição, e inclui somente pessoas com plantões avaliáveis. Se houver apenas uma pessoa avaliável no turno, ela recebe 10.",
        ],
        "Cumprimento das pausas": [
            "Primeiro calculamos cada plantão avaliado separadamente. Para cada um, comparamos o tempo excedente das pausas permitidas com a duração prevista do plantão.",
            "A nota de duração começa em 10. O desconto é maior em plantões menores: por exemplo, a cada 6 minutos excedentes em um plantão de 12 horas, perde-se 1 ponto. A nota mínima é zero.",
            "No diurno, também verificamos a frequência de dias excepcionais: 3 ou mais Pausas 10 somando mais de 20 minutos no mesmo plantão.",
            "Desconsideramos uma margem de 5% dos plantões avaliados, arredondada para cima. Só os dias excepcionais acima dessa margem reduzem a nota de frequência.",
            f"No diurno, combinamos duração ({estado['pesos_subcriterios']['pausas_duracao']:g}) e frequência ({estado['pesos_subcriterios']['pausas_frequencia']:g}) pelos pesos configurados. No noturno, a nota usa somente duração.",
        ],
        "Pontualidade": [
            "Para cada plantão, usamos o primeiro login e aplicamos a tolerância de 5 minutos.",
            "Contamos os atrasos e deixamos uma margem de 5% dos plantões avaliados, arredondada para cima. A nota de frequência considera apenas os atrasos além dessa margem.",
            "Também calculamos a gravidade: cada plantão começa com 10 pontos e perde 1 ponto por cada 6 minutos de atraso além da tolerância, proporcionalmente.",
            f"Por fim, combinamos frequência ({estado['pesos_subcriterios']['pontualidade_frequencia']:g}) e gravidade ({estado['pesos_subcriterios']['pontualidade_gravidade']:g}) usando os pesos configurados.",
        ],
        "Assiduidade": [
            "A administração registra o número de faltas injustificadas confirmadas na campanha.",
            "Começamos com 10 pontos e descontamos 2 pontos por falta. A nota mínima é zero.",
            "Férias, folgas e ausências justificadas não entram. Se as faltas ainda não foram confirmadas, a nota fica pendente.",
        ],
    }
    for criterio in CATEGORIAS.values():
        st.markdown(f'<h2 class="criterion-heading">{escape(criterio)}</h2>', unsafe_allow_html=True)
        st.caption("Sua conta neste período" if pessoais else "Exemplo da fórmula")
        if pessoais:
            for formula in pessoais[criterio]:
                st.latex(formula)
        elif criterio == "Qualidade e procedimentos":
            st.latex(r"Q=\frac{w_aA+w_rR}{w_a+w_r}")
        else:
            for formula in FORMULAS[criterio]:
                st.latex(formula)
        st.markdown("**Como calcular, passo a passo**\n\n" + "\n".join(
            f"{indice}. {texto}" for indice, texto in enumerate(explicacoes[criterio], 1)
        ))
        regra = regras.get(criterio)
        regra_extra = regras.get("Franquia e excesso de pausas") if criterio == "Horas improdutivas" else None
        if regra or regra_extra:
            with st.expander("Detalhes técnicos da regra"):
                if regra:
                    st.write(regra)
                if regra_extra:
                    st.write(regra_extra)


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
        st.caption("Os subpesos são normalizados pela soma. Os valores padrão são 50 para cada subtópico de qualidade e de taxa de atendimento.")
        grupos = {
            "Qualidade e procedimentos": (("qualidade_atendimento", "Atendimento"), ("qualidade_resolucao", "Resolução")),
            "Taxa de atendimento": (("taxa_atendidas", "Chamadas atendidas"), ("taxa_perdidas", "Chamadas perdidas")),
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

    st.markdown('<h2 class="criterion-heading">Acesso dos operadores</h2>', unsafe_allow_html=True)
    if estado["avaliacao_finalizada"]:
        st.success("A avaliação está finalizada. A página de fórmulas personalizadas está liberada para os operadores.")
        if st.button("Reabrir avaliação", key="reabrir_avaliacao"):
            painel.definir_avaliacao_finalizada(False)
            st.rerun()
    else:
        st.info("A página Critérios e fórmulas ficará disponível aos operadores depois de finalizar a avaliação.")
        if st.button("Finalizar avaliação e liberar fórmulas", type="primary", key="finalizar_avaliacao"):
            painel.definir_avaliacao_finalizada(True)
            st.rerun()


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
        st.session_state.pop("perfil_argos", None)
        st.session_state.pop("agente_argos", None)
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
            f'{montar_tabela_criterio(estado, ranking_criterio, chave)}</section>'
        )
    st.markdown("".join(partes), unsafe_allow_html=True)


def filtrar_ranking_operador(ranking, agente):
    return [item for item in ranking if item["posicao"] <= 3 or item["agente"] == agente]


def exibir_sobre():
    st.markdown("<h1>Sobre esta avaliação</h1>", unsafe_allow_html=True)
    st.markdown("""
    ### De onde vêm os dados

    A avaliação reúne registros de atendimento do **Callmetrics** e informações de jornada do **sistema de ponto** para o período indicado no painel.

    ### Como a qualidade foi avaliada

    As notas de **Atendimento** e **Resolução** foram atribuídas pela supervisora, que analisou uma amostra aleatória de atendimentos de cada operador dentro do período.

    ### Para que usamos as informações

    O painel foi criado para apoiar a premiação de fim de ano e também para ajudar a melhorar o atendimento ao cliente e as condições de trabalho. Os resultados podem apontar temas para acompanhamento e orientar futuros treinamentos.

    ### Acesso e transparência

    O acesso é restrito a usuários autorizados. Cada operador consulta suas próprias notas; os destaques dos três primeiros lugares são exibidos aos usuários autorizados. A administração pode consultar os dados necessários para conferir os cálculos e revisar resultados. Os dados não são publicados em páginas públicas e são usados para esta avaliação e para as melhorias relacionadas a ela.
    """)


def exibir_operador():
    try:
        painel = Painel(CSV_PADRAO, BANCO_PADRAO, TOLERANCIA_LOGIN_MINUTOS)
        estado = painel.estado()
    except Exception as erro:
        st.error(f"Não foi possível carregar o painel: {erro}")
        st.stop()

    agente = st.session_state["agente_argos"]
    pessoa = next((item for item in estado["colaboradores"] if item["agente"] == agente), None)
    st.markdown('<header><strong>ARGOS</strong></header>', unsafe_allow_html=True)
    paginas = ["Página inicial", "Sobre"]
    if estado["avaliacao_finalizada"]:
        paginas.insert(1, "Critérios e fórmulas")
    col_nav, col_sair = st.columns([5, 1], vertical_alignment="center")
    with col_nav:
        pagina = st.radio("Página", paginas, horizontal=True, label_visibility="collapsed", key="pagina_operador")
    with col_sair:
        sair = st.button("Sair", width="stretch", key="sair_operador")
    if sair:
        st.session_state.pop("perfil_argos", None)
        st.session_state.pop("agente_argos", None)
        st.session_state.pop("admin_autenticado", None)
        st.rerun()

    if pagina == "Sobre":
        exibir_sobre()
        return
    if pagina == "Critérios e fórmulas":
        if pessoa is None:
            st.markdown("<h1>Critérios e fórmulas</h1>", unsafe_allow_html=True)
            st.info("Não há uma avaliação individual registrada para este usuário neste período. Fale com a administração para conferir o cadastro.")
        else:
            exibir_criterios(painel, estado, pessoa)
        return

    st.markdown(
        f'<h1>Olá, {escape(agente.title())}</h1><p>Resultado individual · {escape(" a ".join(estado["periodo"]))}</p>',
        unsafe_allow_html=True,
    )
    if pessoa is None:
        st.warning("Ainda não há uma avaliação individual deste operador neste período. Os destaques do turno continuam disponíveis abaixo.")
        turno = st.radio("Turno dos destaques", ("Diurno", "Noturno"), horizontal=True, key="turno_operador_sem_registro")
    else:
        turno = pessoa["turno"]
        if turno not in estado["rankings"]:
            st.info("Seu turno ainda está pendente de classificação. Os destaques por turno podem ser consultados abaixo.")
            turno = st.radio("Turno dos destaques", ("Diurno", "Noturno"), horizontal=True, key="turno_operador_pendente")

    grupo = estado["rankings"][turno]
    melhores = [item for item in grupo["geral"] if item["posicao"] <= 3]
    partes = [f'<section><h2>Ranking geral · {escape(turno)}</h2><div class="podio">']
    destaques = {1: [], 2: [], 3: []}
    for item in melhores:
        destaques[item["posicao"]].append(item)
    for posicao, medalha in ((2, "🥈"), (1, "🥇"), (3, "🥉")):
        if destaques[posicao]:
            partes.append(cartao_podio(posicao, medalha, destaques[posicao]))
    partes.append("</div>")
    if grupo["geral"]:
        ranking_geral = filtrar_ranking_operador(grupo["geral"], agente if pessoa else None)
        partes.append(montar_tabela(estado, ranking_geral))
        partes.append("<p>A tabela mostra os três primeiros e, quando necessário, sua própria linha.</p>")
    else:
        partes.append("<p>O ranking geral ainda está pendente para este turno.</p>")
    partes.append("</section>")

    for chave, titulo in CATEGORIAS.items():
        ranking = grupo["categorias"].get(chave, [])
        visiveis = filtrar_ranking_operador(ranking, agente if pessoa else None)
        partes.append(
            f'<section class="criterio"><h2>{escape(titulo)}</h2>'
            f'{montar_tabela_criterio(estado, visiveis, chave)}</section>'
        )
    st.markdown("".join(partes), unsafe_allow_html=True)


aplicar_estilo()
if not st.session_state.get("perfil_argos") and st.session_state.get("admin_autenticado"):
    st.session_state["perfil_argos"] = "admin"
if not st.session_state.get("perfil_argos"):
    autenticar()
if st.session_state.get("perfil_argos") == "operador":
    exibir_operador()
else:
    exibir_painel()
