from contextlib import ExitStack
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase

import operadores
import painel


class TestPainel(TestCase):
    def test_separacao(self):
        with TemporaryDirectory() as pasta, painel.ThreadingHTTPServer(("127.0.0.1", 0), painel.Requisicoes) as srv, ExitStack() as stack:
            p = srv.painel = painel.Painel(painel.CSV_PADRAO, Path(pasta)/"teste.db", 5)
            srv.acessos = operadores.Acessos(Path(pasta)/"acessos.db")
            srv.empresa = "Argos"
            srv.operadores = True
            srv.administrativo = srv.https = False
            host = f"127.0.0.1:{srv.server_port}"
            Thread(target=srv.serve_forever, daemon=True).start()
            stack.callback(srv.shutdown)

            def pedir(url, cookie="", dados=None, status=200):
                with painel.closing(HTTPConnection(host, timeout=5)) as cliente:
                    cliente.request("GET" if dados is None else "POST", url, dados,
                                    {"Cookie": cookie, "Origin": "http://" + host})
                    resposta = cliente.getresponse()
                    corpo = resposta.read().decode()
                    self.assertEqual(resposta.status, status, corpo[:100])
                    return corpo, resposta.getheader("Set-Cookie", "").split(";")[0]

            self.assertIn("Código individual", pedir("/")[0])
            pedir("/entrar", dados="codigo=invalido", status=401)
            for rota in ("/api/csv", "/api/painel", "/apresentacao", "/pontuacoes"):
                pedir(rota, status=404)
            categoria = "pontos_assiduidade"
            a, b = sorted(p.agentes)[:2]
            p.salvar(categoria, {a: 3, b: 6}, {})
            with self.assertRaises(ValueError):
                p.salvar(categoria, {a: 1, b: 1.5}, {})
            pessoas = {c["agente"]: c for c in p.estado()["colaboradores"]}
            self.assertEqual(pessoas[a]["notas"][categoria], 4)
            self.assertEqual(pessoas[b]["notas"][categoria], 0)
            self.assertIsNone(pessoas[sorted(p.agentes)[2]]["notas"][categoria])
            for nome in sorted(p.agentes)[:2]:
                chave = "pontos_agilidade"
                p.salvar(chave, {nome: 9}, {nome: "RESERVADO"})
                self.assertEqual(next(c for c in p.estado()["colaboradores"] if c["agente"] == nome)["justificativas"][chave], "RESERVADO")
                codigo = srv.acessos.emitir(nome)
                _, cookie = pedir("/entrar", dados="codigo="+codigo, status=303)
                for rota in ("/", "/calculos", "/privacidade"):
                    corpo = pedir(rota, cookie)[0]
                    if rota != "/privacidade":
                        self.assertIn(nome, corpo)
                    self.assertNotIn("RESERVADO", corpo)
                    for outro in p.agentes - {nome}:
                        self.assertNotIn(outro, corpo)
                pedir("/sair", cookie, "", 303)
                self.assertNotIn(nome, pedir("/", cookie)[0])
            srv.operadores = False
            publico = pedir("/")[0]
            self.assertNotIn("RESERVADO", publico)
            self.assertNotIn("api/csv", publico)
            pedir("/api/painel", status=404)
            srv.administrativo = True
            self.assertIn("RESERVADO", pedir("/api/painel")[0])
            for c in p.estado()["colaboradores"]:
                self.assertIsNotNone(c["automaticas"]["pontos_cumprimento_pausas"])
                if c["turno"] == "Noturno":
                    self.assertEqual(c["automaticas"]["pontos_cumprimento_pausas"], c["pausas"]["nota_duracao_pausas"])

    def test_pausas(self):
        import pandas as pd
        import gerar_pontuacoes as g

        dia = pd.Timestamp("2026-07-01 07:00")
        periodo = (dia.tz_localize(g.FUSO), (dia + pd.Timedelta(days=2)).tz_localize(g.FUSO))
        turnos = pd.Series({"A": "Diurno", "B": "Noturno", "C": "Diurno"})
        noite = dia + pd.Timedelta(hours=12)
        plantoes = pd.DataFrame([
            ("A", "Diurno", dia, noite, False),
            ("B", "Noturno", noite, noite + pd.Timedelta(hours=12), True),
            ("C", "Diurno", dia, noite, pd.NA),
        ], columns=["agente", "turno", "inicio_previsto", "fim_previsto", "pontual"])
        plantoes["avaliavel_pausas"] = plantoes.pontual.notna()
        registros = []
        for agente, inicio, motivo, minutos in [
            ("A", dia, "REFEIO30", 37), ("A", dia, "BANHEIRO05", 50),
            ("B", noite, "PAUSANOTURNA45", 67),
            ("B", noite + pd.Timedelta(hours=3), "PAUSA10", 17),
        ]:
            inicio = inicio.tz_localize(g.FUSO)
            registros.append((agente, inicio, inicio+pd.Timedelta(minutes=minutos), motivo, "pausa"))
        dados = pd.DataFrame(registros, columns=["agente","inicio_pausa","fim_pausa","motivo_pausa","tipo_registro"])
        notas = g.calcular_cumprimento_pausas(dados, periodo, plantoes, turnos)["pontos_cumprimento_pausas"]
        self.assertAlmostEqual(notas["A"], 9.2)
        self.assertAlmostEqual(notas["B"], 9)
        self.assertTrue(pd.isna(notas["C"]))

        apuracao = g.calcular_cumprimento_pausas(dados, periodo, plantoes, turnos)
        self.assertEqual(apuracao.loc["B", "franquia_acumulada_minutos"], 80)
        self.assertEqual(apuracao.loc["B", "minutos_pausas_avaliadas"], 84)
        self.assertEqual(apuracao.loc["A", "minutos_pausas_avaliadas"], 50)
        extras_esperados = 0
        for hora, minutos in [(5, 4), (7, 9)]:
            inicio = noite.tz_localize(g.FUSO) + pd.Timedelta(hours=hora)
            dados.loc[len(dados)] = ["B", inicio, inicio+pd.Timedelta(minutes=minutos), "PAUSA10", "pausa"]
            extras_esperados += minutos
            apuracao = g.calcular_cumprimento_pausas(dados, periodo, plantoes, turnos)
            self.assertEqual(apuracao.loc["B", "franquia_acumulada_minutos"], 80)
            self.assertEqual(apuracao.loc["B", "minutos_pausas_avaliadas"], 84 + extras_esperados)
            self.assertEqual(apuracao.loc["B", "nota_duracao_pausas"], 9)

    def test_disponibilidade(self):
        import pandas as pd
        import gerar_pontuacoes as g
        dados = pd.DataFrame({"ligacoes_concluidas": [96, 98, 0, 0, 99],
                              "tentativas_nao_atendidas": [4, 2, 0, 5, 1]})
        pausas = pd.DataFrame({"horas_previstas_avaliadas": [100, 100, 100, 100, 0],
                               "minutos_pausas_avaliadas": [170, 110, 70, 440, 0],
                               "franquia_acumulada_minutos": [80, 80, 80, 80, 0]})
        notas = g.calcular_disponibilidade(dados, pausas)["pontos_horas_improdutivas"]
        self.assertEqual(notas[0], 8.7)
        self.assertEqual(notas[1], 10)
        self.assertTrue(pd.isna(notas[2]))
        self.assertEqual(notas[3], 0)
        self.assertTrue(pd.isna(notas[4]))

    def test_jornadas_especiais(self):
        import gerar_pontuacoes as g
        from datetime import date
        import pandas as pd
        for nome in g.JORNADAS_DIURNAS:
            self.assertEqual(g.minutos_refeicao(nome, "Diurno", date(2026,10,7)), 60)
            self.assertEqual(g.minutos_refeicao(nome, "Diurno", date(2026,10,8)), 30)
            self.assertEqual(g.minutos_refeicao(nome, "Diurno", date(2026,10,3)), 0)
        sessoes = [
            ("HENRIQUE ALVES", "07-14 11:02", "07-14 18:58"),
            ("HENRIQUE ALVES", "07-14 19:00", "07-14 23:01"),
            ("CLOVIS SILVA", "09-26 09:02", "09-26 13:00"),
            ("CLOVIS SILVA", "10-10 07:02", "10-10 16:00"),
        ]
        dados = pd.DataFrame(sessoes, columns=["agente","login","logout"])
        dados["tipo_registro"] = "sessao"
        for coluna in ["login","logout"]:
            dados[coluna] = pd.to_datetime("2026-"+dados[coluna]).dt.tz_localize(g.FUSO)
        t = g.apurar_plantoes(dados, (dados.login.min().normalize(),dados.logout.max()))
        self.assertEqual(len(t),3)
        curto, longo, apoio = t.itertuples(index=False)
        self.assertEqual(curto.inicio_previsto.hour,9)
        self.assertTrue(curto.pontual)
        self.assertTrue(pd.isna(longo.pontual) and longo.avaliavel_pausas)
        self.assertEqual((apoio.turno, apoio.inicio_previsto.hour, apoio.fim_previsto.hour), ("Diurno",11,23))
        self.assertGreater(apoio.horas_logadas_no_plantao,11)

    def test_pontualidade(self):
        import pandas as pd
        from gerar_pontuacoes import calcular_pontualidade

        def simular(n, atrasos, nota_atraso):
            return calcular_pontualidade(pd.DataFrame({
                "pontual": [False] * atrasos + [True] * (n - atrasos),
                "pontos_pontualidade_plantao": [nota_atraso] * atrasos + [10] * (n - atrasos),
            }))

        self.assertTrue(pd.isna(simular(0, 0, 0)["pontos_pontualidade"]))
        self.assertEqual(simular(20, 1, 0)["margem_atrasos"], 1)
        self.assertEqual(simular(21, 2, 0)["margem_atrasos"], 2)
        self.assertAlmostEqual(simular(20, 1, 0)["pontos_pontualidade"], 9.8)
        self.assertAlmostEqual(simular(75, 45, 10 - 1/6)["pontos_pontualidade"], 6.68)
