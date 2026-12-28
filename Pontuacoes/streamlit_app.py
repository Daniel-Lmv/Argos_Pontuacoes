"""Painel administrativo de leitura para Streamlit."""

import hmac

import pandas as pd
import streamlit as st

from gerar_pontuacoes import BANCO_PADRAO, CSV_PADRAO, TOLERANCIA_LOGIN_MINUTOS
from painel import CATEGORIAS, Painel


st.set_page_config(page_title="Argos · Premiação", page_icon="🏆", layout="wide")


def credenciais_configuradas():
    try:
        login = st.secrets["admin"]
        return str(login["username"]), str(login["password"])
    except Exception:
        return None


def autenticar():
    esperadas = credenciais_configuradas()
    st.title("Argos · Painel administrativo")
    st.caption("Acesso restrito à visualização do painel completo.")
    if esperadas is None:
        st.error("Configure [admin] username e password em .streamlit/secrets.toml para habilitar o acesso.")
        st.stop()

    with st.form("login"):
        usuario = st.text_input("Usuário")
        senha = st.text_input("Senha", type="password")
        entrar = st.form_submit_button("Entrar", type="primary", use_container_width=True)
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


def montar_tabela(estado, ranking):
    por_nome = {pessoa["agente"]: pessoa for pessoa in estado["colaboradores"]}
    linhas = []
    for item in ranking:
        pessoa = por_nome[item["agente"]]
        linha = {
            "Posição": f'{item["posicao"]}º',
            "Colaborador": item["agente"],
            "Nota geral": formatar_nota(item["nota"]),
        }
        linha.update({
            nome: formatar_nota(pessoa["notas"][chave])
            for chave, nome in CATEGORIAS.items()
        })
        linhas.append(linha)
    return pd.DataFrame(linhas)


def exibir_painel():
    try:
        painel = Painel(CSV_PADRAO, BANCO_PADRAO, TOLERANCIA_LOGIN_MINUTOS)
        estado = painel.estado()
    except Exception as erro:
        st.error(f"Não foi possível carregar o painel: {erro}")
        st.stop()

    cabecalho, acao = st.columns([5, 1])
    with cabecalho:
        st.title("Premiação de Atendimento")
        st.caption(f"Período: {' a '.join(estado['periodo'])} · Resultado provisório")
    with acao:
        st.write("")
        if st.button("Sair", width="stretch"):
            st.session_state.pop("admin_autenticado", None)
            st.rerun()

    turnos = st.radio("Turno", ("Diurno", "Noturno"), horizontal=True)
    grupo = estado["rankings"][turnos]
    pessoas_turno = [pessoa for pessoa in estado["colaboradores"] if pessoa["turno"] == turnos]
    criterio_texto = ", ".join(CATEGORIAS[chave] for chave in grupo["criterios"])
    metricas = st.columns(2)
    metricas[0].metric("Colaboradores no turno", len(pessoas_turno))
    metricas[1].metric("Critérios na média", len(grupo["criterios"]))

    st.subheader("Pódio geral")
    if not grupo["geral"]:
        st.info("O ranking geral aparecerá quando houver notas completas em pelo menos um critério para todo o turno.")
    else:
        st.caption(f"Média simples de: {criterio_texto}.")
        destaques = {item["posicao"]: item for item in grupo["geral"][:3]}
        colunas = st.columns(3)
        for coluna, posicao, medalha in zip(colunas, (2, 1, 3), ("🥈", "🥇", "🥉")):
            item = destaques.get(posicao)
            if item:
                with coluna:
                    st.markdown(f"### {medalha} {posicao}º lugar")
                    st.subheader(item["agente"])
                    st.metric("Nota", f'{item["nota"]:.2f}'.replace(".", ",") + " / 10")
            else:
                with coluna:
                    st.markdown(f"### {medalha} {posicao}º lugar")
                    st.caption("Sem classificação")

        with st.expander("Ver notas totais", expanded=False):
            tabela = montar_tabela(estado, grupo["geral"])
            st.dataframe(tabela, hide_index=True, width="stretch")

    with st.expander("Critérios e metodologia", expanded=False):
        for titulo, regra in painel.metodologia:
            st.markdown(f"**{titulo}.** {regra}")


if not st.session_state.get("admin_autenticado"):
    autenticar()
exibir_painel()
