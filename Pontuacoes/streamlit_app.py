"""Painel administrativo de leitura para Streamlit."""

import hmac
from html import escape
from pathlib import Path
import re

import pandas as pd
import streamlit as st

from gerar_pontuacoes import BANCO_PADRAO, CSV_PADRAO, TOLERANCIA_LOGIN_MINUTOS
from painel import CATEGORIAS, Painel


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
    [data-testid="stAppViewContainer"], [data-testid="stHeader"] {{ background: transparent; }}
    .block-container {{ max-width: 1240px; padding: 36px 5vw 80px; }}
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


def montar_tabela(estado, ranking):
    por_nome = {pessoa["agente"]: pessoa for pessoa in estado["colaboradores"]}
    partes = [
        '<details class="totais"><summary>Ver notas totais</summary><div class="scroll"><table>',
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
    partes.append("</tbody></table></div></details>")
    return "".join(partes)


def exibir_painel():
    try:
        painel = Painel(CSV_PADRAO, BANCO_PADRAO, TOLERANCIA_LOGIN_MINUTOS)
        estado = painel.estado()
    except Exception as erro:
        st.error(f"Não foi possível carregar o painel: {erro}")
        st.stop()

    st.markdown('<header><strong>ARGOS</strong><nav><a href="#regras">Critérios</a></nav></header>', unsafe_allow_html=True)
    st.markdown(
        f'<h1>Destaques do atendimento</h1><p>Premiação · {escape(" a ".join(estado["periodo"]))} · Resultado provisório</p>',
        unsafe_allow_html=True,
    )
    if st.button("Sair"):
        st.session_state.pop("admin_autenticado", None)
        st.rerun()

    turno = st.radio("Turno", ("Diurno", "Noturno"), horizontal=True, label_visibility="collapsed")
    grupo = estado["rankings"][turno]
    criterios = ", ".join(CATEGORIAS[chave] for chave in grupo["criterios"])
    partes = [
        f'<section><p>Média de {escape(criterios or "critérios pendentes")}.</p>',
        "<h2>Pódio geral</h2>",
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
    partes.append('<details id="regras"><summary>Critérios e metodologia</summary>')
    for titulo, regra in painel.metodologia:
        partes.append(f"<p><strong>{escape(titulo)}:</strong> {escape(regra)}</p>")
    partes.append("</details></section>")
    st.markdown("".join(partes), unsafe_allow_html=True)


aplicar_estilo()
if not st.session_state.get("admin_autenticado"):
    autenticar()
exibir_painel()
