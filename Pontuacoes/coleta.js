(() => {
  "use strict";

  // A avaliação termina ao fim do plantão noturno iniciado em 28/12.
  const INCLUIR_DEZEMBRO = true;

  if (location.origin !== "https://callmetrics.pabxflex.cloud") {
    console.error("[Coleta] Abra o dashboard do CallMetrics nesta aba.");
    return;
  }

  const chave = Symbol.for("callmetrics.coleta.em.andamento");
  if (window[chave]) {
    console.warn("[Coleta] Já existe uma coleta em andamento nesta aba.");
    return;
  }
  window[chave] = true;

  const inicio = Date.parse("2026-07-01T00:00:00-03:00");
  const dezembro = Date.parse("2026-12-01T00:00:00-03:00");
  const fimAvaliacao = Date.parse("2026-12-29T07:00:00-03:00") - 1;
  const agora = Date.now();
  const fim = INCLUIR_DEZEMBRO ? fimAvaliacao : dezembro - 1;

  function consulta(refId, rawSql, opcoes = {}) {
    return {
      refId,
      datasource: { type: "mysql", uid: "eg6uq9qo364n4f" },
      rawSql,
      format: "table",
      ...opcoes,
    };
  }

  function lerLinhas(resultado) {
    return (resultado.frames ?? []).flatMap(({ schema, data }) => {
      const nomes = schema.fields.map(campo => campo.name);
      const colunas = data.values;
      const quantidade = colunas[0]?.length ?? 0;
      if (nomes.length !== colunas.length || colunas.some(c => c.length !== quantidade)) {
        throw new Error("O Grafana retornou colunas com tamanhos incompatíveis.");
      }
      return Array.from({ length: quantidade }, (_, linha) =>
        Object.fromEntries(nomes.map((nome, coluna) => [nome, colunas[coluna][linha]]))
      );
    });
  }

  async function buscar(consultas) {
    const resposta = await fetch("/api/ds/query", {
      method: "POST",
      mode: "same-origin",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-Grafana-Org-Id": "5",
      },
      signal: AbortSignal.timeout(60000),
      body: JSON.stringify({ from: String(inicio), to: String(fim), queries: consultas }),
    });

    if (resposta.redirected) {
      throw new Error("O Grafana redirecionou a consulta. Confira se a sessão está ativa.");
    }
    if (!resposta.ok) {
      throw new Error(`POST /api/ds/query retornou HTTP ${resposta.status}.`);
    }
    if (!resposta.headers.get("Content-Type")?.includes("json")) {
      throw new Error("A resposta do Grafana não veio em JSON. Confira a sessão nesta aba.");
    }

    const { results } = await resposta.json();
    return Object.fromEntries(consultas.map(({ refId }) => {
      const resultado = results?.[refId];
      if (!resultado || resultado.error || Number(resultado.status) >= 400) {
        const detalhe = resultado?.error || resultado?.status || "resultado ausente";
        throw new Error(`Consulta ${refId}: ${detalhe}`);
      }
      return [refId, lerLinhas(resultado)];
    }));
  }

  function literalNome(nome) {
    if (/[\\\u0000-\u001f]/.test(nome)) {
      throw new Error("O seletor retornou um nome com caracteres de controle ou barra invertida.");
    }
    return "'" + nome.replaceAll("'", "''") + "'";
  }

  function dataCsv(valor) {
    return typeof valor === "number" ? new Date(valor).toISOString() : valor;
  }

  function celula(valor) {
    let texto = String(valor ?? "");
    if (typeof valor === "string" && /^[=+@-]/.test(texto.trimStart())) {
      texto = "'" + texto;
    }
    return '"' + texto.replaceAll('"', '""') + '"';
  }

  function baixarCsv(linhas, nome) {
    const texto = linhas.map(linha => linha.map(celula).join(";")).join("\r\n");
    const blob = new Blob(["\uFEFF", texto], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = nome;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }

  async function coletar() {
    if (INCLUIR_DEZEMBRO && agora < dezembro) {
      throw new Error("Dezembro de 2026 ainda não começou.");
    }
    if (INCLUIR_DEZEMBRO && agora < fimAvaliacao) {
      throw new Error("Execute a coleta depois das 07:00 de 29/12/2026, quando o plantão noturno terminar.");
    }
    console.info("[Coleta] Iniciando consulta da lista de agentes…");

    const lista = await buscar([consulta("agente", `
      SELECT DISTINCT agent_name
      FROM agent_session
      WHERE $__timeFilter(start_time)
         OR (end_time IS NULL OR $__timeFilter(end_time))
      ORDER BY agent_name
    `)]);
    const agentes = [...new Set(lista.agente.map(linha => linha.agent_name)
      .filter(nome => typeof nome === "string" && nome.trim() && !/^ADNA(?:\s|$)/i.test(nome.trim())))];

    if (!agentes.length) {
      throw new Error("O seletor não retornou agentes para o período.");
    }

    const colunas = [
      "agente", "tipo_registro", "ligacoes_concluidas", "inicio_pausa",
      "fim_pausa", "motivo_pausa", "duracao_segundos", "periodo_inicio_utc",
      "periodo_fim_utc", "tentativas_nao_atendidas", "tempo_medio_espera",
      "tempo_medio_ligacao", "total_pausas_painel", "total_pausas_detalhadas",
      "tempo_total_pausas_detalhadas_segundos", "quantidade_pausas_motivo",
      "tempo_pausas_motivo_segundos", "login", "logout", "duracao_sessao_segundos",
    ];
    const linhas = [colunas];
    const opcoesResumo = { datasourceId: 763, intervalMs: 1800000, maxDataPoints: 100 };
    const opcoesDetalhe = { datasourceId: 763, intervalMs: 300000, maxDataPoints: 411 };

    function valorPainel(registros, painel, aceitarNulo = false) {
      const valores = Object.values(registros[0] ?? {});
      if (registros.length !== 1 || valores.length !== 1 ||
          (valores[0] == null ? !aceitarNulo : !Number.isFinite(Number(valores[0])))) {
        throw new Error(`Resposta inválida do painel ${painel}.`);
      }
      return valores[0] == null ? null : Number(valores[0]);
    }

    for (const [indice, agente] of agentes.entries()) {
      console.info(`[Coleta] Consultando agente ${indice + 1}/${agentes.length}…`);
      const nome = literalNome(agente);
      const dados = await buscar([
        consulta("ligacoes", `
          SELECT COUNT(*) FROM call_status
          WHERE status IN ("COMPLETECALLER", "COMPLETEAGENT")
            AND $__timeFilter(time) AND agent = ${nome}
        `, opcoesResumo),
        consulta("naoAtendidas", `
          SELECT COUNT(*) FROM queue_log
          WHERE event LIKE 'RINGNOANSWER'
            AND $__timeFilter(time) AND agent LIKE ${nome}
        `, opcoesResumo),
        consulta("espera", `
          SELECT AVG(holdtime) FROM call_status
          WHERE $__timeFilter(time) AND agent LIKE ${nome}
        `, opcoesResumo),
        consulta("duracaoLigacao", `
          SELECT AVG(callduration) FROM call_status
          WHERE $__timeFilter(time) AND agent LIKE ${nome}
        `, opcoesResumo),
        consulta("totalPausas", `
          SELECT COUNT(*) FROM agent_pause
          WHERE agent_name = ${nome}
            AND ($__timeFilter(start_time) OR end_time IS NULL OR $__timeFilter(end_time))
        `, opcoesResumo),
        consulta("pausas", `
          SELECT start_time AS start_time, end_time AS end_time, reason,
            COALESCE(duration_seconds,
              TIMESTAMPDIFF(SECOND, start_time, NOW())) AS duration_seconds
          FROM agent_pause
          WHERE agent_name = ${nome}
            AND ($__timeFilter(start_time) OR $__timeFilter(end_time))
          ORDER BY id DESC
        `, opcoesDetalhe),
        consulta("sessoes", `
          SELECT start_time AS start_time, end_time AS end_time,
            COALESCE(duration_seconds,
              TIMESTAMPDIFF(SECOND, start_time, NOW())) AS duration_seconds
          FROM agent_session
          WHERE agent_name = ${nome}
            AND ($__timeFilter(start_time) OR $__timeFilter(end_time))
          ORDER BY id DESC
        `, opcoesDetalhe),
      ]);

      const base = { agente, periodo_inicio_utc: dataCsv(inicio), periodo_fim_utc: dataCsv(fim) };
      const adicionar = registro => {
        const linha = { ...base, ...registro };
        linhas.push(colunas.map(coluna => linha[coluna]));
      };

      let tempoTotalPausas = 0;
      const pausasPorMotivo = new Map();
      for (const pausa of dados.pausas) {
        const duracao = Number(pausa.duration_seconds);
        if (pausa.duration_seconds == null || !Number.isFinite(duracao)) {
          throw new Error(`Duração de pausa inválida para o agente ${indice + 1}.`);
        }
        tempoTotalPausas += duracao;
        const motivo = pausa.reason ?? "";
        const grupo = pausasPorMotivo.get(motivo) ?? { quantidade: 0, duracao: 0 };
        grupo.quantidade += 1;
        grupo.duracao += duracao;
        pausasPorMotivo.set(motivo, grupo);
      }

      adicionar({
        tipo_registro: "resumo",
        ligacoes_concluidas: valorPainel(dados.ligacoes, "ligações atendidas"),
        tentativas_nao_atendidas: valorPainel(dados.naoAtendidas, "tentativas não atendidas"),
        tempo_medio_espera: valorPainel(dados.espera, "tempo médio de espera", true),
        tempo_medio_ligacao: valorPainel(dados.duracaoLigacao, "tempo médio de ligação", true),
        total_pausas_painel: valorPainel(dados.totalPausas, "total de pausas"),
        total_pausas_detalhadas: dados.pausas.length,
        tempo_total_pausas_detalhadas_segundos: tempoTotalPausas,
      });
      for (const pausa of dados.pausas) {
        adicionar({
          tipo_registro: "pausa", inicio_pausa: dataCsv(pausa.start_time),
          fim_pausa: dataCsv(pausa.end_time), motivo_pausa: pausa.reason,
          duracao_segundos: pausa.duration_seconds,
        });
      }
      for (const [motivo, grupo] of pausasPorMotivo) {
        adicionar({
          tipo_registro: "pausa_por_motivo", motivo_pausa: motivo,
          quantidade_pausas_motivo: grupo.quantidade,
          tempo_pausas_motivo_segundos: grupo.duracao,
        });
      }
      for (const sessao of dados.sessoes) {
        const loginMs = Date.parse(sessao.start_time);
        const logoutOriginalMs = sessao.end_time == null ? fim : Date.parse(sessao.end_time);
        if (!Number.isFinite(loginMs) || !Number.isFinite(logoutOriginalMs)) {
          throw new Error(`Horário de sessão inválido para o agente ${indice + 1}.`);
        }
        const logoutMs = Math.min(logoutOriginalMs, fim);
        if (loginMs >= fim || logoutMs <= loginMs) continue;
        adicionar({
          tipo_registro: "sessao", login: new Date(loginMs).toISOString(),
          logout: new Date(logoutMs).toISOString(),
          duracao_sessao_segundos: (logoutMs - loginMs) / 1000,
        });
      }
    }

    const arquivo = INCLUIR_DEZEMBRO
      ? "agentes_2026_com_dezembro.csv"
      : "agentes_2026_jul_nov.csv";
    baixarCsv(linhas, arquivo);
    console.info(`[Coleta] Concluída. ${agentes.length} agentes, ${linhas.length - 1} linhas. Download: ${arquivo}`);
  }

  return coletar()
    .catch(erro => {
      const mensagem = erro.name === "TimeoutError"
        ? "O Grafana levou mais de 60 segundos para responder à consulta."
        : erro.message;
      console.error("[Coleta] Interrompida. " + mensagem);
    })
    .finally(() => { delete window[chave]; });
})();
