"""Painel administrativo de leitura para Streamlit."""

import hmac
from html import escape
from pathlib import Path
import re

import pandas as pd
import streamlit as st

from gerar_pontuacoes import BANCO_PADRAO, CSV_PADRAO, TOLERANCIA_LOGIN_MINUTOS
from painel import CATEGORIAS, PESOS_CRITERIOS_PADRAO, Painel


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
LOGIN_DEMONSTRACAO = "1000"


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
    [data-testid="stLatex"] {{ display: flex; justify-content: center; }}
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
        senha_demonstracao = senhas_operadores.get(LOGIN_DEMONSTRACAO)
        if (
            usuario == LOGIN_DEMONSTRACAO
            and senha_demonstracao is not None
            and hmac.compare_digest(senha.encode(), str(senha_demonstracao).encode())
        ):
            st.session_state["perfil_argos"] = "operador_teste"
            st.session_state.pop("agente_argos", None)
            st.session_state.pop("admin_autenticado", None)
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
            partes.append("<th>Tempo médio de espera até atender (s)</th>")
        if chave == "pontos_taxa_atendimento":
            partes.append("<th>Total de chamadas atendidas</th><th>Total de chamadas perdidas</th>")
        if chave == "pontos_horas_improdutivas":
            partes.append("<th>Total de pausas improdutivas (h)</th>")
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
                partes.append(f"<td>{formatar_nota(pessoa['disponibilidade']['tempo_medio_espera'])}</td>")
            if chave == "pontos_taxa_atendimento":
                disp = pessoa["disponibilidade"]
                partes.append(f"<td>{formatar_quantidade(disp['ligacoes_concluidas'])}</td><td>{formatar_quantidade(disp['tentativas_nao_atendidas'])}</td>")
            if chave == "pontos_horas_improdutivas":
                disp = pessoa["disponibilidade"]
                total_pausas_horas = disp["minutos_pausas_comparacao"] / 60 if disp["minutos_pausas_comparacao"] is not None else None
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
           "<thead><tr><th>Posição</th><th>Colaborador</th><th>Nota</th><th>Tempo médio de espera até atender (s)</th></tr></thead><tbody>"
           if chave == "pontos_agilidade" else
           "<thead><tr><th>Posição</th><th>Colaborador</th><th>Nota geral do critério</th><th>Total de chamadas atendidas</th><th>Total de chamadas perdidas</th></tr></thead><tbody>"
           if chave == "pontos_taxa_atendimento" else
           "<thead><tr><th>Posição</th><th>Colaborador</th><th>Horas improdutivas</th><th>Total de pausas improdutivas (h)</th></tr></thead><tbody>"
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
            detalhe_horas = f"<td>{formatar_nota(disponibilidade['tempo_medio_espera'])}</td>"
        elif chave == "pontos_taxa_atendimento":
            disp = por_nome[item["agente"]]["disponibilidade"]
            detalhe_horas = f"<td>{formatar_quantidade(disp['ligacoes_concluidas'])}</td><td>{formatar_quantidade(disp['tentativas_nao_atendidas'])}</td>"
        elif chave == "pontos_horas_improdutivas":
            disp = por_nome[item["agente"]]["disponibilidade"]
            total_pausas_horas = disp["minutos_pausas_comparacao"] / 60 if disp["minutos_pausas_comparacao"] is not None else None
            detalhe_horas = f"<td>{formatar_nota(total_pausas_horas)}</td>"
        partes.append(
            f'<tr><td>{item["posicao"]}º</td><td>{escape(item["agente"])}</td>'
            f'<td>{formatar_nota(item["nota"])}</td>{detalhe_horas}</tr>'
        )
    partes.append("</tbody></table></div></details>")
    return "".join(partes)


# Fórmulas e textos exibidos na página pública "Critérios e fórmulas".
# Edite este bloco para ajustar a explicação que será vista pelos operadores.
FORMULA_GERAL = r"N_{\mathrm{geral}}=\frac{\sum_j w_jN_j}{\sum_j w_j}"
FORMULAS = {
    "Qualidade e procedimentos": [r"Q=\frac{w_aA+w_rR}{w_a+w_r}"],
    "Agilidade": [
        r"A_g=\max\left(0,10-2\max(0,T-m)\right)",
        r"m=6\,s\;(\text{diurno})\qquad m=5\,s\;(\text{noturno})",
    ],
    "Volume de atendimento": [
        r"N_{at}=10\times\frac{C_i-C_{min}}{C_{max}-C_{min}}",
        r"N_{na}=10\times\frac{P_{max}-P_i}{P_{max}-P_{min}}",
        r"V=\frac{w_{at}N_{at}+w_{na}N_{na}}{w_{at}+w_{na}}",
    ],
    "Horas improdutivas": [
        r"M_i=\begin{cases}P_i,&\text{diurno}\\ \max(0,P_i-O_i),&\text{noturno}\end{cases}",
        r"\overline{M_i}=\frac{M_i}{d_i}\qquad I_i=\frac{\max(0,M_i-F_i)}{60}",
        r"N_{h,i}=10\times\frac{k-r_i}{k-1}\;(k>1)\qquad k=1\Longrightarrow N_{h,i}=10",
    ],
    "Cumprimento das pausas": [
        r"D_i=\max\left(0,10-\frac{E_i}{H_i/2}\right)",
        r"M=\left\lceil0.05n\right\rceil\qquad F_p=\max\left(0,10-50\frac{x}{n}\right)",
        r"P_{diurno}=\frac{w_d\overline{D}+w_fF_p}{w_d+w_f}\qquad P_{noturno}=\overline{D}",
    ],
    "Pontualidade": [
        r"M=\left\lceil0.05n\right\rceil\qquad a_e=\max(0,a-M)",
        r"F=10\left(1-\frac{a_e}{n}\right)\qquad G_j=\max\left(0,10-\frac{10(L_j-t)}{60}\right)",
        r"P=\frac{w_fF+w_g\overline{G}}{w_f+w_g}",
    ],
    "Assiduidade": [r"A=\max(0,10-2f)"],
}

TEXTOS_CRITERIOS = {
    "Qualidade e procedimentos": (
        "A supervisora atribui duas notas de 0 a 10: uma para **Atendimento**, que avalia a forma como a ligação foi conduzida, "
        "e outra para **Resolução**, que avalia se a demanda foi tratada corretamente. A nota do critério é a média ponderada "
        "dessas duas avaliações: cada nota recebe seu peso, e o resultado é dividido pela soma dos pesos."
    ),
    "Agilidade": (
        "Mede o tempo médio, em segundos, entre o momento em que a ligação começa a tocar para o operador e o momento em que ela é atendida. "
        "O tempo que a ligação passou aguardando na fila antes de tocar para o operador não entra neste critério. "
        "A referência é de 6 segundos no diurno e 5 segundos no noturno. Até a referência, a nota é 10. Cada segundo acima da referência reduz 2 pontos, "
        "sem permitir nota menor que zero."
    ),
    "Volume de atendimento": (
        "Compara pessoas do mesmo turno em duas medidas: quantidade de chamadas concluídas e quantidade de chamadas não atendidas. "
        "Uma chamada só entra como não atendida quando passa para o próximo operador. Mais chamadas concluídas aumentam a nota; menos chamadas não atendidas aumentam a nota. "
        "Cada medida é convertida para uma escala de 0 a 10 usando os menores e maiores valores do próprio turno. A nota final combina as duas medidas pelos pesos definidos."
    ),
    "Horas improdutivas": (
        "Considera o tempo de pausas que poderia ter sido usado para atender, respeitando a franquia prevista para cada jornada. "
        "As pausas de refeição ficam fora desta conta. No noturno, as pausas operacionais também são retiradas da comparação. "
        "O cálculo divide o tempo considerado pela quantidade de plantões avaliados e compara essa média somente com pessoas do mesmo turno. "
        "Menos tempo improdutivo resulta em nota maior."
    ),
    "Cumprimento das pausas": (
        "Foi contabilizado o tempo que ultrapassou a duração prevista de cada pausa nas jornadas avaliadas. Existe uma tolerância de 1 minuto por pausa, "
        "para evitar que pequenas diferenças de registro prejudiquem a nota. A nota de duração começa em 10 e diminui conforme aumenta o excesso. "
        "No diurno, a nota também considera a frequência de dias excepcionais com uso excessivo de Pausa 10, descontando uma margem de 5% dos plantões avaliados. "
        "No noturno, a nota usa somente a duração das pausas."
    ),
    "Pontualidade": (
        "Usa o primeiro login registrado no CallMetrics como referência de início do atendimento. A tolerância é de 5 minutos. "
        "Os atrasos são avaliados apenas em plantões cobertos e compatíveis com o turno predominante da pessoa; trocas eventuais sem horário confirmado não são forçadas para uma avaliação. "
        "A nota combina a frequência dos atrasos acima de uma margem de 5% e a gravidade de cada atraso. Quanto menos atrasos e menor o tempo excedente, maior a nota."
    ),
    "Assiduidade": (
        "Considera somente faltas injustificadas confirmadas pela administração durante a campanha. Férias, folgas e ausências justificadas não reduzem a nota. "
        "A avaliação começa em 10 pontos e desconta 2 pontos por falta injustificada, com nota mínima igual a zero."
    ),
}

def exibir_criterios(painel, estado, pessoa=None):
    st.markdown("<h1>Critérios e fórmulas</h1>", unsafe_allow_html=True)
    st.markdown(
        "<p>Esta página explica como as notas são formadas. As fórmulas são apresentadas de forma geral, "
        "sem mostrar os números ou os registros individuais de qualquer operador.</p>",
        unsafe_allow_html=True,
    )
    st.latex(FORMULA_GERAL)
    st.markdown(
        "**Nota geral:** cada nota de critério é multiplicada pelo seu peso, os resultados são somados "
        "e a soma é dividida pelo total dos pesos. A classificação é feita separadamente por turno. "
        "Só entram na média os critérios que estiverem disponíveis para todas as pessoas daquele turno."
    )
    st.caption("Pesos atuais dos critérios: " + " · ".join(
        f"{CATEGORIAS[chave]} {peso:g}" for chave, peso in estado["pesos_criterios"].items()
    ))
    st.caption(
        "Os registros de ADNA, contas de treinamento e pessoas excluídas são retirados antes dos cálculos."
    )

    # A área técnica é útil para a administração, mas não é exibida no acesso do operador.
    regras = dict(painel.metodologia) if pessoa is None else {}
    for criterio in CATEGORIAS.values():
        st.markdown(f'<h2 class="criterion-heading">{escape(criterio)}</h2>', unsafe_allow_html=True)
        st.caption("Fórmula geral")
        for formula in FORMULAS[criterio]:
            st.latex(formula)
        st.markdown(TEXTOS_CRITERIOS[criterio])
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
    st.caption("Pesos padrão salvos no código. Você pode ajustar os valores aqui; as alterações passam a valer ao clicar em Atualizar pesos.")
    pesos = {**estado["pesos_criterios"], **estado["pesos_subcriterios"]}
    with st.form("form_pesos"):
        novas = dict(pesos)
        colunas = st.columns(3)
        for indice, (chave, nome) in enumerate(CATEGORIAS.items()):
            with colunas[indice % 3]:
                novas[chave] = st.number_input(
                    nome, min_value=0.0, max_value=10.0, step=0.25, value=float(pesos[chave]),
                    key=f"peso_v2_{chave}", help="Peso usado no resultado geral; zero remove o critério da média.",
                )
        st.markdown('<h2 class="criterion-heading">Pesos dos subcritérios</h2>', unsafe_allow_html=True)
        st.caption("Os subpesos são normalizados pela soma. Os valores padrão são 50/50 em qualidade e 80/20 em chamadas atendidas e perdidas.")
        grupos = {
            "Qualidade e procedimentos": (("qualidade_atendimento", "Atendimento"), ("qualidade_resolucao", "Resolução")),
            "Volume de atendimento": (("taxa_atendidas", "Chamadas atendidas"), ("taxa_perdidas", "Chamadas perdidas")),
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
                        value=float(pesos[chave]), key=f"peso_v2_{chave}",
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
    st.success("A página Critérios e fórmulas está disponível para todos os operadores e mostra somente a metodologia geral, sem dados individuais.")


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


def ranking_mockup_teste():
    return [
        {"posicao": 1, "agente": "TESTE", "nota": 9.80},
        {"posicao": 2, "agente": "TESTE", "nota": 9.40},
        {"posicao": 3, "agente": "TESTE", "nota": 9.10},
        {"posicao": 4, "agente": "TESTE", "nota": 8.70},
    ]


def tabela_mockup_teste(ranking, titulo="Nota geral"):
    linhas = [
        '<div class="scroll"><table class="criterion-table">'
        f"<thead><tr><th>Posição</th><th>Colaborador</th><th>{escape(titulo)}</th></tr></thead><tbody>"
    ]
    for item in ranking:
        linhas.append(
            f'<tr><td>{item["posicao"]}º</td><td>TESTE</td><td>{formatar_nota(item["nota"])}</td></tr>'
        )
    linhas.append("</tbody></table></div>")
    return "".join(linhas)


def exibir_operador_teste():
    st.markdown('<header><strong>ARGOS</strong></header>', unsafe_allow_html=True)
    paginas = ["Página inicial", "Critérios e fórmulas", "Sobre"]
    col_nav, col_sair = st.columns([5, 1], vertical_alignment="center")
    with col_nav:
        pagina = st.radio(
            "Página", paginas, horizontal=True, label_visibility="collapsed", key="pagina_operador_teste"
        )
    with col_sair:
        sair = st.button("Sair", width="stretch", key="sair_operador_teste")
    if sair:
        st.session_state.pop("perfil_argos", None)
        st.session_state.pop("agente_argos", None)
        st.session_state.pop("admin_autenticado", None)
        st.rerun()

    if pagina == "Sobre":
        exibir_sobre()
        return
    if pagina == "Critérios e fórmulas":
        estado_demo = {"pesos_criterios": PESOS_CRITERIOS_PADRAO}
        exibir_criterios(None, estado_demo, {"agente": "TESTE"})
        return

    st.markdown(
        '<h1>Olá, Teste</h1><p>Resultado individual · Modo demonstração</p>',
        unsafe_allow_html=True,
    )
    st.info("Esta é uma demonstração. Todos os nomes, posições e notas mostrados aqui são fictícios.")
    turno = st.radio(
        "Turno dos destaques", ("Diurno", "Noturno"), horizontal=True, key="turno_operador_teste"
    )
    ranking = ranking_mockup_teste()
    partes = [f'<section><h2>Ranking geral · {escape(turno)}</h2><div class="podio">']
    destaques = {1: [], 2: [], 3: []}
    for item in ranking:
        if item["posicao"] <= 3:
            destaques[item["posicao"]].append(item)
    for posicao, medalha in ((2, "🥈"), (1, "🥇"), (3, "🥉")):
        if destaques[posicao]:
            partes.append(cartao_podio(posicao, medalha, destaques[posicao]))
    partes.append("</div>")
    partes.append(tabela_mockup_teste(ranking))
    partes.append("</section>")

    notas_criterios = {
        titulo: [9.80, 9.40, 9.10, 8.70] for titulo in CATEGORIAS.values()
    }
    for titulo, notas in notas_criterios.items():
        ranking_criterio = [
            {"posicao": indice, "agente": "TESTE", "nota": nota}
            for indice, nota in enumerate(notas, 1)
        ]
        partes.append(
            f'<section class="criterio"><h2>{escape(titulo)}</h2>'
            f'{tabela_mockup_teste(ranking_criterio, "Nota do critério")}</section>'
        )
    st.markdown("".join(partes), unsafe_allow_html=True)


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
    paginas = ["Página inicial", "Critérios e fórmulas", "Sobre"]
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
if st.session_state.get("perfil_argos") == "operador_teste":
    exibir_operador_teste()
elif st.session_state.get("perfil_argos") == "operador":
    exibir_operador()
else:
    exibir_painel()
